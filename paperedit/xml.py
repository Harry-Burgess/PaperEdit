"""Writes the timeline as Final Cut Pro 7 XML, which Premiere Pro and DaVinci Resolve (the free version too) can import."""
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET

from . import placeholders, timeline
from .resolve import clock, first_rate


def add(parent, tag, text=None, **attributes):
    e = ET.SubElement(parent, tag, {k: str(v) for k, v in attributes.items()})
    if text is not None:                                        # XML can't hold control characters
        e.text = "".join(ch for ch in str(text) if ch >= " " or ch in "\n\t")
    return e


def add_rate(parent, fps):
    r = add(parent, "rate")
    add(r, "timebase", round(fps))
    add(r, "ntsc", "TRUE" if fps.denominator == 1001 else "FALSE")


def write(folder):
    fps = first_rate(folder)
    edit, plan = timeline.build(folder, fps)
    first = plan.footage[0]["rec"] if plan.footage else edit["recordings"][0]
    root = ET.Element("xmeml", version="5")
    seq = add(root, "sequence", id="paper-edit")
    add(seq, "name", timeline.name_of(edit))
    add(seq, "duration", plan.end)
    add_rate(seq, fps)
    code = add(seq, "timecode")
    add_rate(code, fps)
    add(code, "string", "00:00:00:00")
    add(code, "frame", 0)
    add(code, "displayformat", "NDF")
    both = add(seq, "media")
    video, audio = add(both, "video"), add(both, "audio")

    files = {}

    def file(parent, path, rate, frames, w, h, channels, start="00:00:00:00"):
        """Described in full the first time, by number after that."""
        path = str(path)
        if path in files:
            return add(parent, "file", id=files[path])
        files[path] = f"file-{len(files) + 1}"
        f = add(parent, "file", id=files[path])
        add(f, "duration", frames)
        add_rate(f, rate)
        add(f, "name", Path(path).name)
        add(f, "pathurl", "file://localhost/" + quote(Path(path).as_posix().lstrip("/"), safe="/:"))
        code = add(f, "timecode")                               # without this, Resolve refuses the whole file
        add(code, "string", start)
        add(code, "displayformat", "DF" if ";" in start else "NDF")
        add_rate(code, rate)
        m = add(f, "media")
        v = add(m, "video")
        add(v, "duration", frames)
        s = add(v, "samplecharacteristics")
        add(s, "width", w)
        add(s, "height", h)
        if channels:
            add(add(m, "audio"), "channelcount", channels)

    def clip(track, name, number, frame, frames, source, length, on=True):
        """Every number is in the timeline's frames, whatever the file's own rate: that's how Resolve writes them."""
        c = add(track, "clipitem", id=number)
        add(c, "name", name)
        add(c, "duration", length)
        add_rate(c, fps)
        for k, v in (("start", frame), ("end", frame + frames), ("enabled", "TRUE" if on else "FALSE"), ("in", source), ("out", source + frames)):
            add(c, k, v)
        return c

    def motion(c, scale, x=0.5, y=0.5):
        """x and y: the centre, 0 to 1 of the frame. In this format it's measured from the middle, in frame widths and heights."""
        e = add(add(c, "filter"), "effect")
        for k, v in (("name", "Basic Motion"), ("effectid", "basic"), ("effectcategory", "motion"), ("effecttype", "motion"), ("mediatype", "video")):
            add(e, k, v)
        p = add(e, "parameter")
        add(p, "parameterid", "scale")
        add(p, "name", "Scale")
        add(p, "value", f"{scale * 100:g}")
        if (x, y) != (0.5, 0.5):
            p = add(e, "parameter")
            add(p, "parameterid", "center")
            add(p, "name", "Center")
            v = add(p, "value")
            add(v, "horiz", f"{x - 0.5:.5f}")
            add(v, "vert", f"{y - 0.5:.5f}")

    rows = [add(video, "track") for _ in plan.tracks]
    sounds = [add(audio, "track") for _ in range(timeline.sounds(edit))]
    for k, f in enumerate(plan.footage, 1):
        r, source, length = f["rec"], round(f["source"] / f["fps"] * fps), plan.frames(f["rec"]["seconds"])
        name, channels = Path(r["file"]).name, sum(r.get("channels") or [2] * r["audio_tracks"])
        items = [("video", 1, clip(rows[0], name, f"v-{k}", f["frame"], f["frames"], source, length))]
        for n, row in enumerate(sounds[:r["audio_tracks"]], 1):
            on = n == timeline.heard(r) and not f["mute"]
            items.append(("audio", n, clip(row, name, f"a{n}-{k}", f["frame"], f["frames"], source, length, on)))
        for kind, n, c in items:
            file(c, r["file"], f["fps"], round(r["seconds"] * f["fps"]), r["width"], r["height"], channels, r.get("timecode") or "00:00:00:00")
            if kind == "audio":
                s = add(c, "sourcetrack")
                add(s, "mediatype", "audio")
                add(s, "trackindex", n)
            elif f["zoom"]:
                motion(c, timeline.PUNCH_IN)
            for _, _, other in items:
                add(add(c, "link"), "linkclipref", other.get("id"))
    for k, b in enumerate(sorted(plan.boxes, key=lambda b: b["frame"]), 1):
        path, length = placeholders.make(folder / "placeholders", b["kind"], b["label"], b["frames"], fps)
        c = clip(rows[b["track"] - 1], f"{b['kind']}: {b['label']}", f"p-{k}", b["frame"], b["frames"], 0, length)
        file(c, path, fps, length, 1920, 1080, 0)
        x, y, z = timeline.place(b["pos"], b["size"])
        if z != 1:
            motion(c, z, x, y)
    shape = add(add(video, "format"), "samplecharacteristics")
    add_rate(shape, fps)
    for k in ("width", "height"):
        add(shape, k, first[k])
    add(shape, "pixelaspectratio", "square")
    for m in plan.markers:
        e = add(seq, "marker")
        add(e, "name", m["name"])
        add(e, "comment", m["note"])
        add(e, "in", m["frame"])
        add(e, "out", -1)

    out, k = folder / f"{folder.name}.xml", 2
    while out.exists():
        out, k = folder / f"{folder.name} ({k}).xml", k + 1
    ET.indent(root)
    out.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(root, encoding="unicode") + "\n", encoding="utf-8")
    print(f"{out}\n{clock(plan.end / fps)}, {len(plan.footage)} pieces")
    return out
