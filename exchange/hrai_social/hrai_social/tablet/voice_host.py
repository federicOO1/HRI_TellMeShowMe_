"""Speak the robot's sentences for a tablet that has no sound: the tablet in the simulation's container.

Run it on the computer whose speakers should be heard, with only the standard library:
    cd exchange/hrai_social
    python -m hrai_social.tablet.voice_host            # Windows (its own voice), macOS (say), Linux (Piper, espeak)
then, in the container's shell, before starting the tablet:
    export HRAI_VOICE_HOST=http://host.docker.internal:5005   # Docker Desktop (Windows, macOS)
    export HRAI_VOICE_HOST=http://127.0.0.1:5005              # Docker on Linux (--net host)

The tablet sends each sentence with POST /say and waits until it has been said; one sentence is said at a
time, so they never overlap. GET / answers with the engine, at once, also while a sentence is being said.
It listens on 127.0.0.1 only (Docker Desktop passes host.docker.internal to it), and refuses requests
from web pages (they carry an Origin header; the tablet's do not).
"""
from __future__ import annotations

import argparse
import sys
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from hrai_social.tablet.voice import detect_engine

PORT = 5005
MAX_TEXT = 2000   # bytes: a robot's sentence, not a book


def make_server(speak: Callable[[str], None], engine: str, port: int = PORT,
                bind: str = "127.0.0.1", log: Callable[[str], None] = print) -> ThreadingHTTPServer:
    one_at_a_time = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 10   # s, to read a request: a client that sends nothing holds only its own thread

        def do_GET(self):
            self._reply(200, engine)

        def do_POST(self):
            if self.path != "/say":
                self._reply(404, "POST /say")
                return
            if self.headers.get("Origin"):
                self._reply(403, "not from a web page")
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= MAX_TEXT:
                self._reply(413 if n > MAX_TEXT else 400, f"Content-Length must be 0 to {MAX_TEXT}")
                return
            text = " ".join(self.rfile.read(n).decode("utf-8", "replace").split())
            if text:
                with one_at_a_time:
                    log(f"says: {text}")
                    try:
                        speak(text)
                    except Exception as err:   # report it, keep serving
                        log(f"could not say it: {type(err).__name__}: {err}")
                        self._reply(500, f"{type(err).__name__}: {err}")
                        return
            self._reply(200, "ok")

        def _reply(self, code: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:   # one line per sentence is enough
            pass

    return ThreadingHTTPServer((bind, port), Handler)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Speak the robot's sentences sent by a tablet without sound.")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--bind", default="127.0.0.1", help="address to listen on (default: this computer only)")
    p.add_argument("--voice", default="auto", help="piper, say, sapi, espeak (default: the first available)")
    a = p.parse_args(argv)
    engine, speak = detect_engine(a.voice, use_host=False)   # never forward to another voice host
    if speak is None:
        print("No voice engine on this computer (Piper, say, Windows' voice or espeak).", file=sys.stderr)
        return 1
    server = make_server(speak, engine, a.port, a.bind)
    print(f"Voice host: {engine}, on http://{a.bind}:{a.port} (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
