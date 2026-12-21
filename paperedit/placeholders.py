"""Labelled placeholder clips. Real video files, so any editor places them at exact lengths and you can drop footage over them."""
import hashlib
import math

from PIL import Image, ImageDraw, ImageFont

from . import media, settings

COLOURS = {"B-roll": "#1f6b3a", "Clip": "#5b2bb5", "Card": "#2f5bd3", "Meme": "#c2185b", "VO": "#d2691e", "Sound": "#b08900"}


def _picture(kind, label, out):
    im = Image.new("RGB", (1920, 1080), COLOURS.get(kind, "#444444"))
    d, words = ImageDraw.Draw(im), f"{kind.upper()}: {label}".split()
    for size in range(150, 30, -10):                            # the biggest text that fits
        font, lines = ImageFont.truetype(str(settings.FONT), size), [""]
        for w in words:
            wider = f"{lines[-1]} {w}".strip()
            if d.textlength(wider, font=font) <= 1640:
                lines[-1] = wider
            else:
                lines.append(w)
        text = "\n".join(lines).strip()
        box = d.multiline_textbbox((960, 540), text, font=font, anchor="mm", align="center", spacing=16)
        if box[3] - box[1] <= 860 and box[2] - box[0] <= 1760:
            break
    d.multiline_text((960, 540), text, font=font, fill="white", anchor="mm", align="center", spacing=16)
    im.save(out)


def make(folder, kind, label, frames, fps):
    """The placeholder's file and its length in frames (a little longer than asked, made once and then reused)."""
    folder.mkdir(exist_ok=True)
    seconds = math.ceil(frames / fps) + 1
    key = hashlib.sha1(f"{kind}|{label}|{seconds}|{fps}".encode()).hexdigest()[:10]
    out, picture = folder / f"{kind} {key}.mp4", folder / f"{key}.png"
    if not out.exists():
        _picture(kind, label, picture)
        part = folder / f"{key}.part.mp4"
        media.ffmpeg("-loop", "1", "-framerate", fps, "-i", picture, "-t", seconds, "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "28", "-pix_fmt", "yuv420p", part)
        part.replace(out)
        picture.unlink()
    return out, round(seconds * fps)
