"""Settings: environment variables, or the same names in a .env file next to README.md (real variables win)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = Path(__file__).resolve().parent


def _load_env_file(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (x.strip() for x in line.split("=", 1))
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


_load_env_file(ROOT / ".env")


def text(name, default=""):
    return os.environ.get(f"PAPEREDIT_{name}", "").strip() or default


def number(name, default):
    value = text(name)
    try:
        return type(default)(value) if value else default
    except ValueError:
        raise SystemExit(f"PAPEREDIT_{name} should be a number, not {value!r}")


def path(name, default=None):
    value = text(name)
    if not value:
        return default
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p


DATA = path("DATA", ROOT / "edits")
PORT = number("PORT", 8766)
MIC_TRACK = number("MIC_TRACK", 1)            # counted from 1, like OBS
MIX_TRACK = number("MIX_TRACK", 1)
LANGUAGE = text("LANGUAGE", "en")
MODEL = text("WHISPER_MODEL")                 # empty: large-v3 on an NVIDIA GPU, small on a CPU
DEVICE = text("DEVICE", "auto").lower()       # auto, cuda or cpu
NAMES = text("NAMES")                         # names and words Whisper should know
MAX_CLIP = number("MAX_CLIP_SECONDS", 40.0)
QUIET = number("QUIET_SECONDS", 5.0)          # nobody speaking for this long is a clip of its own, switched off
AI_COMMAND = text("AI_COMMAND")
ABOUT = text("ABOUT")
FPS = number("FPS", 0.0)                      # 0: the first recording's
FONT = path("FONT", PACKAGE / "fonts" / "BigShouldersDisplay-Black.ttf")
