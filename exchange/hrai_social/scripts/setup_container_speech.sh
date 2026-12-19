#!/usr/bin/env bash
# Speech for the tablet in the simulation's container: Whisper (what is said) and speaker
# identification (who says it), for /hear, the voiced scripts and --speaker-id.
#
# Run inside the container, once per new container (it is safe to run again):
#   bash /root/exchange/exchange/hrai_social/scripts/setup_container_speech.sh
#
# ROS Humble's Python has apt's numpy 1.21.5 and onnxruntime needs 1.21.6 or later, so the tablet gets
# its own venv that still sees ROS and the workspace (--system-site-packages), with numpy below 2.
# ROS, the social node and the walker keep apt's numpy. Then the models are downloaded, so the first
# line heard is not slow:
#   Whisper ($HRAI_ASR_MODEL, default small, about 460 MB) to ~/.cache/huggingface/hub
#   the speaker model (26 MB) to ~/.local/share/speaker-models ($HRAI_SPEAKER_MODEL)
# With --no-models, the models download themselves on first use instead. Without internet in the
# container, copy them from the computer (README, "Speech in the simulation's container").
set -euo pipefail

VENV=${HRAI_SPEECH_VENV:-/root/speech-venv}
PKG=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)    # exchange/hrai_social
MODELS=1
for arg in "$@"; do
  case $arg in
    --no-models) MODELS=0 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

if ! python3 -m venv --help >/dev/null 2>&1 || ! dpkg -s python3.10-venv >/dev/null 2>&1; then
  echo "== apt: python3-pip, python3.10-venv"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-pip python3.10-venv >/dev/null
fi

if [ ! -x "$VENV/bin/python" ]; then
  echo "== venv: $VENV"
  python3 -m venv --system-site-packages "$VENV"
fi

echo "== packages"
"$VENV/bin/pip" install -q --upgrade pip
# Wheels only: an old pip once tried to build PyAV from source. No sounddevice: no microphone here.
"$VENV/bin/pip" install -q --only-binary=:all: "numpy<2" "faster-whisper>=1.1" "sherpa-onnx>=1.10"

if [ "$MODELS" = 1 ]; then
  echo "== models"
  PYTHONPATH="$PKG" "$VENV/bin/python" - <<'EOF'
import os
from faster_whisper import WhisperModel
from hrai_social.perception.voice_id import model_path
name = os.environ.get("HRAI_ASR_MODEL", "small")
WhisperModel(name, device="cpu", compute_type="int8")
print(f"whisper {name}: ready")
print(f"speaker model: {model_path()}")
EOF
fi

echo "== check"
PYTHONPATH="$PKG" "$VENV/bin/python" - <<'EOF'
import faster_whisper, numpy, sherpa_onnx
import hrai_social.perception.voice_id, hrai_social.perception.speech  # noqa: F401
print(f"tablet's python: numpy {numpy.__version__}, faster-whisper {faster_whisper.__version__}, "
      f"sherpa-onnx {sherpa_onnx.__version__}")
EOF
echo "ROS's python:    numpy $(python3 -c 'import numpy; print(numpy.__version__)') (unchanged)"
cat <<EOF

Ready. With the social node running:
  source /root/sim_ws/install/setup.bash && cd $PKG
  HRAI_ASR_DEVICE=cpu $VENV/bin/python -m hrai_social.tablet --robot ros --speaker-id voices/enroll
(voices/ is made on the computer by scripts/make_voices.py; the repo is mounted, so it is already here.)
EOF
