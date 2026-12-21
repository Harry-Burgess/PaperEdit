"""Everything that talks to ffmpeg."""
import json
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import settings

STEP = 0.1          # seconds per loudness reading


@lru_cache(None)
def tool(name):
    """Full path of ffmpeg or ffprobe: PAPEREDIT_FFMPEG (its folder, or ffmpeg itself), otherwise the PATH."""
    given = settings.path("FFMPEG")
    if given:
        folder = given if given.is_dir() else given.parent
        found = shutil.which(name, path=str(folder))
        if not found:
            raise SystemExit(f"{name} isn't in {folder} (PAPEREDIT_FFMPEG)")
        return found
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} wasn't found. Install ffmpeg (see README.md), or set PAPEREDIT_FFMPEG to its folder.")
    return found


def ffmpeg(*args, cwd=None):
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-y", *map(str, args)], cwd=cwd,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr.strip()[-800:]}")


def probe(path):
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"Can't read {path}: {r.stderr.strip()[-300:]}")
    data = json.loads(r.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise SystemExit(f"{path} has no video in it")
    audio = [s.get("channels", 2) for s in data["streams"] if s["codec_type"] == "audio"]
    if not audio:
        raise SystemExit(f"{path} has no sound in it, and Paper Edit works from the sound")
    top, _, bottom = video.get("avg_frame_rate", "0/1").partition("/")
    fps = float(top) / float(bottom or 1) if float(bottom or 1) else 0
    return {"seconds": float(data["format"]["duration"]), "width": video["width"], "height": video["height"],
            "fps": fps or 30.0, "audio_tracks": len(audio), "channels": audio,
            "timecode": next((s["tags"]["timecode"] for s in [*data["streams"], data["format"]] if "timecode" in s.get("tags", {})), "")}


def track(number, available):
    """ffmpeg's 0-based number for an audio track counted from 1; the first track if there aren't that many."""
    if 1 <= number <= available:
        return number - 1
    print(f"  the recording has {available} audio track(s), so track 1 is used instead of track {number}")
    return 0


def levels(path, audio):
    """Loudness (dB) of an audio track, one reading every STEP seconds."""
    rate, out = 8000, []
    n = int(rate * STEP)
    with subprocess.Popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(path), "-map", f"0:a:{audio}", "-ac", "1",
                           "-ar", str(rate), "-f", "s16le", "-"], stdout=subprocess.PIPE) as p:
        while True:                                   # ten minutes at a time, so a long stream doesn't fill the memory
            raw = p.stdout.read(n * 2 * 6000)
            x = np.frombuffer(raw[: len(raw) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768
            x = x[: len(x) // n * n].reshape(-1, n)
            if not len(x):
                break
            out.append(20 * np.log10(np.maximum(np.sqrt((x ** 2).mean(axis=1)), 1e-5)))
    if p.returncode:
        raise RuntimeError(f"ffmpeg couldn't read audio track {audio + 1} of {path}")
    return np.round(np.concatenate(out), 1) if out else np.zeros(0)


@lru_cache(None)
def has_nvenc():
    r = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=s=320x240:d=0.2",
                        "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
    return r.returncode == 0


def preview(recording, out, audio):
    """A small copy for the paper edit page, with a keyframe every second so jumping around is quick."""
    enc = (["-c:v", "h264_nvenc", "-preset", "p5", "-b:v", "650k", "-maxrate", "1000k", "-bufsize", "2000k"] if has_nvenc()
           else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-maxrate", "1000k", "-bufsize", "2000k"])
    part = out.with_name("preview.part.mp4")
    ffmpeg("-i", recording, "-map", "0:v:0", "-map", f"0:a:{audio}", "-vf", "fps=30,scale=-2:540,format=yuv420p", *enc,
           "-g", "30", "-c:a", "aac", "-ac", "2", "-b:a", "96k", "-movflags", "+faststart", part)
    part.replace(out)


def write_json(path, data):
    """Written to one side first, so a crash never leaves half a file."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
