"""scripts/make_voices.py without Piper: which lines get a voice, the voiced script, the noise."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_voices.py"
spec = importlib.util.spec_from_file_location("make_voices", SCRIPT)
mv = importlib.util.module_from_spec(spec)
sys.modules["make_voices"] = mv   # its dataclasses look their module up there
spec.loader.exec_module(mv)


def test_spoken_lines_follow_the_speaker_and_unsure():
    lines, voiced = mv.spoken_lines([
        "# a comment", "/as nonna", "Bring me my mug", "@luca Give me the bowl", "/unsure",
        "It's me, Nonna", "/time 16:30",
    ])
    assert [(l.who, l.text, l.far) for l in lines] == [
        ("nonna", "Bring me my mug", False), ("luca", "Give me the bowl", False),
        ("nonna", "It's me, Nonna", True)]
    assert [l.file for l in lines] == ["lines/01_nonna.wav", "lines/02_luca.wav", "lines/03_nonna_far.wav"]
    assert voiced == ["# a comment", "/as nonna", "/hear lines/01_nonna.wav", "/as luca",
                      "/hear lines/02_luca.wav", "/as nonna", "/unsure", "/hear lines/03_nonna_far.wav",
                      "/time 16:30"]


def test_no_useless_speaker_switches():
    _, voiced = mv.spoken_lines(["/as nonna", "@luca Hi", "@luca Yes"])
    assert voiced == ["/as luca", "/hear lines/01_luca.wav", "/hear lines/02_luca.wav", "/as nonna"]


def test_every_line_of_the_video_has_a_voice():
    script = SCRIPT.parent / "video_demo.txt"
    lines, voiced = mv.spoken_lines(script.read_text().splitlines())
    assert lines and all(l.who in mv.VOICES for l in lines)
    assert sum(v.startswith("/hear ") for v in voiced) == len(lines)


def test_noise_is_mixed_at_the_chosen_level():
    t = np.arange(mv.RATE) / mv.RATE
    speech = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    mixed = mv.with_noise(speech, snr_db=12.0)
    scale = np.dot(mixed, speech) / np.dot(speech, speech)   # undo the final normalisation
    noise = mixed - scale * speech
    snr = 10 * np.log10(np.mean((scale * speech) ** 2) / np.mean(noise ** 2))
    assert abs(snr - 12.0) < 1.0 and np.abs(mixed).max() <= 0.81


def test_another_room_echoes_and_muffles():
    pytest.importorskip("scipy")
    speech = np.zeros(mv.RATE, dtype=np.float32)
    speech[:1600] = np.sin(2 * np.pi * 1000 * np.arange(1600) / mv.RATE)     # 0.1 s, then silence
    far = mv.far_field(speech)
    assert len(far) == len(speech) + int(mv.ROOM_RT60_S * mv.RATE) // 2
    assert np.isfinite(far).all() and np.abs(far).max() <= 0.81
    # the echo goes on after the sound stopped (the noise alone is 12 dB below the speech)
    tail = far[3200:4800]
    assert np.sqrt(np.mean(tail ** 2)) > 2 * np.sqrt(np.mean(far[-1600:] ** 2))
    assert mv.far_field(speech, seed=1).tolist() != far.tolist()   # another room, another echo
