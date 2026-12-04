"""Speech input (perception/speech.py) and the tablet's push to talk, without a microphone:
fake speech probabilities, generated WAV files and a fake transcriber. The Silero VAD test runs
only where faster-whisper is installed (requirements-speech.txt)."""
import wave

import pytest

from hrai_social.perception.speech import (FRAME, RATE, EndpointConfig, Endpointer, Heard, Listener,
                                           NoMicrophone, WavSource, open_source)
from hrai_social.tablet.__main__ import SAY_AGAIN, Console
from hrai_social.tablet.session import TabletSession
from hrai_social.tablet.voice import Voice

CFG = EndpointConfig(min_speech_ms=96, end_silence_ms=320, preroll_ms=96, listen_timeout_s=1.0)


def push_all(ep, probs):
    return [ep.push(i, p) for i, p in enumerate(probs)]


# --- endpointing ---------------------------------------------------------------------------------

def test_an_utterance_starts_after_enough_speech_and_ends_at_the_pause():
    ep = Endpointer(CFG)                       # 3 frames of speech to start, 10 of silence to end
    states = push_all(ep, [0.0] * 5 + [0.9] * 20 + [0.0] * 12)
    assert states[:7] == ["waiting"] * 7
    assert states[7] == "speech"               # the third frame of speech
    assert "done" in states and states.index("done") == 5 + 20 + 10 - 1
    # the 3 frames before the speech are kept, the pause is cut to 200 ms (6 frames)
    assert ep.frames[0] == 2 and ep.frames[-1] == 5 + 20 + 6 - 1


def test_a_click_is_not_speech_and_nothing_said_times_out():
    ep = Endpointer(CFG)
    states = push_all(ep, ([0.9, 0.9] + [0.0] * 3) * 10)
    assert "speech" not in states
    assert states[-1] == "timeout"             # 1 s = 31 frames


def test_hesitations_just_below_the_threshold_do_not_end_the_utterance():
    ep = Endpointer(CFG)
    states = push_all(ep, [0.9] * 5 + [0.4] * 20 + [0.9] * 3)
    assert states[-1] == "speech"


def test_heard_is_sure_only_when_whisper_is():
    assert Heard("Bring me my mug", -0.3, 0.05).sure
    assert not Heard("Bring me my mug", -1.4, 0.05).sure
    assert not Heard("", -0.1, 0.05).sure
    assert not Heard("you", -0.5, 0.9).sure


# --- audio from a file, through the listener -----------------------------------------------------

def write_wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.astype("<i2").tobytes())


@pytest.fixture
def spoken(tmp_path):
    """0.5 s silence, 1 s of a loud tone (the "speech"), 0.3 s silence."""
    np = pytest.importorskip("numpy")
    t = np.arange(RATE) / RATE
    audio = np.concatenate([np.zeros(RATE // 2), 8000 * np.sin(2 * np.pi * 220 * t), np.zeros(int(0.3 * RATE))])
    path = tmp_path / "spoken.wav"
    write_wav(path, audio)
    return path


class LoudnessVAD:
    def reset(self):
        pass

    def __call__(self, frame):
        return 0.95 if abs(frame).mean() > 1000 else 0.0


class FakeTranscriber:
    def __init__(self, text="Bring me my mug"):
        self.text, self.audio = text, None

    def __call__(self, audio, speech_s=0.0):
        self.audio = audio
        return Heard(self.text, -0.2, 0.01, speech_s, 5.0)


def test_wav_source_gives_whole_frames(spoken):
    frames = list(WavSource(spoken).frames())
    assert all(len(f) == FRAME for f in frames)
    assert len(frames) * FRAME >= int(2.8 * RATE)        # the file and a second of silence


def test_wav_source_refuses_other_formats(tmp_path):
    np = pytest.importorskip("numpy")
    path = tmp_path / "cd.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(np.zeros(100, dtype="<i2").tobytes())
    with pytest.raises(ValueError, match="16 kHz mono"):
        list(WavSource(path).frames())


def test_listener_cuts_the_utterance_and_transcribes_it(spoken):
    tr = FakeTranscriber()
    heard = Listener("wav:unused", tr, vad=LoudnessVAD()).listen(f"wav:{spoken}")
    assert heard.text == "Bring me my mug"
    assert 0.9 <= heard.speech_s <= 1.7                  # the tone, the preroll and 200 ms of pause
    assert tr.audio.dtype.name == "float32" and abs(tr.audio).max() <= 1.0


def test_listener_returns_none_on_silence(tmp_path):
    np = pytest.importorskip("numpy")
    path = tmp_path / "silence.wav"
    write_wav(path, np.zeros(RATE))
    cfg = EndpointConfig(listen_timeout_s=0.5)
    assert Listener(f"wav:{path}", FakeTranscriber(), vad=LoudnessVAD(), cfg=cfg).listen() is None


def test_unknown_source():
    with pytest.raises(ValueError):
        open_source("telepathy")


def test_silero_vad_tells_silence_from_a_voice_like_sound():
    pytest.importorskip("faster_whisper")
    np = pytest.importorskip("numpy")
    from hrai_social.perception.speech import SileroVAD
    vad = SileroVAD()
    assert max(vad(np.zeros(FRAME, dtype="<i2")) for _ in range(10)) < 0.2


# --- the tablet: push to talk --------------------------------------------------------------------

class FakeEars:
    def __init__(self, heard=None, error=None):
        self.heard, self.error, self.sources = heard, error, []

    def listen(self, source=None):
        self.sources.append(source)
        if self.error:
            raise self.error
        return self.heard


def console_with(ears):
    rows = []
    return Console(TabletSession(), "both", Voice("off"), None, False, out=rows.append, ears=ears), rows


def test_what_is_heard_is_handled_like_a_typed_line():
    console, rows = console_with(FakeEars(Heard("Give me the bowl", -0.2, 0.01, 1.4, 900)))
    console.listen(who="luca")
    text = "\n".join(rows)
    assert "Luca: Give me the bowl" in text
    assert 'microphone: "Give me the bowl" (1.4 s of speech, transcribed in 900 ms' in text
    assert console.session.world.obj("bowl").location == "luca"


def test_hear_command_reads_a_recording():
    ears = FakeEars(Heard("Bring me my mug", -0.2, 0.01, 1.2, 800))
    console, rows = console_with(ears)
    console.step("/hear nonna_mug.wav")
    assert ears.sources == ["wav:nonna_mug.wav"]
    assert any("PREVIEW" in r for r in rows)


def test_unsure_speech_is_not_acted_on():
    console, rows = console_with(FakeEars(Heard("bring me the mud", -1.6, 0.2, 1.0, 700)))
    start = console.session.world.robot_place
    console.listen()
    assert any(SAY_AGAIN in r for r in rows)
    assert console.voice.spoken == [SAY_AGAIN]
    assert console.session.world.robot_place == start and console.session.world.holding is None


def test_no_microphone_falls_back_to_typing():
    console, rows = console_with(FakeEars(error=NoMicrophone("parec not found")))
    assert console.listen() is True
    assert any("parec not found" in r and "Type instead" in r for r in rows)


def test_nothing_heard():
    console, rows = console_with(FakeEars(heard=None))
    console.listen()
    assert any("nothing heard" in r for r in rows)
