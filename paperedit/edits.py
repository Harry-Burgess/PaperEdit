"""A paper edit's folder, and adding recordings to it.

edits/<name>/
  edit.json      title and recordings
  1/, 2/...      a folder per recording: preview.mp4, levels.json, transcript.json, clips.json
  events.json    optional: moments the video must cover (see README.md)
  state.json     your work, saved by the page. Nothing here ever rewrites it
"""
import json
import re
from pathlib import Path

from . import ai, media, picking, settings, transcribe


def slug(text):
    return re.sub(r"[^\w-]+", "-", text, flags=re.ASCII).strip("-")[:80] or "edit"


def folder_of(name):
    return settings.DATA / name if re.fullmatch(r"[A-Za-z0-9_-]+", name) and (settings.DATA / name / "edit.json").is_file() else None


def every():
    """Every edit's name, the last one worked on first."""
    saved = lambda f: max(p.stat().st_mtime for p in (f / "edit.json", f / "state.json") if p.exists())
    return [f.name for f in sorted((p.parent for p in settings.DATA.glob("*/edit.json")), key=saved, reverse=True)]


def ready(folder, edit):
    return [r for r in edit["recordings"] if (folder / str(r["n"]) / "clips.json").exists()]


def load_clips(folder):
    """Every clip of every finished recording. Labels ("2-07": recording 2, clip 7) never change once made."""
    edit = media.read_json(folder / "edit.json")
    return edit, [{**c, "rec": r["n"], "label": f"{r['n']}-{k:02d}"} for r in ready(folder, edit)
                  for k, c in enumerate(media.read_json(folder / str(r["n"]) / "clips.json"), 1)]


def load_events(folder, edit):
    """events.json as the page wants it. A mistake in it is reported, never a broken page."""
    try:
        raw, known, out = media.read_json(folder / "events.json", []), {r["n"] for r in edit["recordings"]}, []
        for e in raw:
            start, end = picking.seconds(e["start"]), picking.seconds(e["end"])
            if int(e["recording"]) not in known or end <= start:
                raise ValueError(f"check recording, start and end of {e.get('title')!r}")
            marks = [{"name": str(k), "t": picking.seconds(t)} for k, t in e.get("events", {}).items()]
            out.append({"rec": int(e["recording"]), "title": str(e.get("title", "")), "result": str(e.get("result", "")),
                        "start": start, "end": end, "events": sorted(marks, key=lambda m: m["t"])})
        return out
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"{folder.name}/events.json was skipped: {type(e).__name__}: {e}", flush=True)
        return []


def add(name, files, title=None, picks_file=None):
    files = [Path(f).expanduser().resolve() for f in files]
    for f in files:
        if not f.is_file():
            raise SystemExit(f"No such file: {f}")
    if picks_file and len(files) != 1:
        raise SystemExit("--clips goes with one recording at a time")
    own = None
    if picks_file:
        try:
            own = json.loads(Path(picks_file).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            raise SystemExit(f"Can't read {picks_file}: {e}")
    folder = settings.DATA / slug(name)
    folder.mkdir(parents=True, exist_ok=True)
    edit = media.read_json(folder / "edit.json", {"title": name, "recordings": []})
    if title:
        edit["title"] = title
    for f in files:
        rec = next((r for r in edit["recordings"] if r["file"] == str(f)), None)
        if rec is None:
            rec = {"n": len(edit["recordings"]) + 1, "file": str(f), "title": f.stem, **media.probe(f)}
            edit["recordings"].append(rec)
        media.write_json(folder / "edit.json", edit)
        prepare(folder / str(rec["n"]), rec, own)
    print(f"Ready: http://localhost:{settings.PORT}/edits/{folder.name}/  (python -m paperedit serve)", flush=True)


def prepare(folder, rec, own):
    """Every step is skipped if its file is already there, so a stopped run carries on."""
    folder.mkdir(exist_ok=True)
    file = Path(rec["file"])
    print(f"{rec['n']}: {file.name}, {rec['seconds'] / 60:.0f} minutes, {rec['audio_tracks']} audio track(s)", flush=True)
    mic, mix = (media.track(t, rec["audio_tracks"]) for t in (settings.MIC_TRACK, settings.MIX_TRACK))
    if not (folder / "preview.mp4").exists():
        print("  1/4 making the preview...", flush=True)
        media.preview(file, folder / "preview.mp4", mix)
    if not (folder / "levels.json").exists():
        print("  2/4 measuring loudness...", flush=True)
        media.write_json(folder / "levels.json", {"step": media.STEP, "mix": media.levels(file, mix).tolist()})
    if not (folder / "transcript.json").exists():
        print("  3/4 transcribing...", flush=True)
        transcribe.transcribe(file, folder / "transcript.json", mic)
    if (folder / "clips.json").exists():
        if own is not None:
            raise SystemExit("  This recording already has its clips, and your edit is built on them. To use your own list, "
                             "start a new edit with another name.")
        return
    print("  4/4 making the clips...", flush=True)
    segments = media.read_json(folder / "transcript.json")["segments"]
    picks = []
    if own is not None:
        try:
            picks = picking.tidy_picks(own, rec["seconds"])
        except ValueError as e:
            raise SystemExit(f"  Your clip list can't be used: {e}")
        if not picks:
            raise SystemExit("  Your clip list has no usable clips. Each needs a start and an end.")
        print(f"  {len(picks)} of the {len(own)} clips in your list are in", flush=True)
    elif settings.AI_COMMAND and segments:
        try:
            picks = picking.snap(picking.tidy_picks(ai.pick(segments), rec["seconds"]), segments)
            print(f"  the AI picked {len(picks)}", flush=True)
        except Exception as e:
            print(f"  the AI step didn't work, so everything said is in ({e})", flush=True)
    clips = picking.clips([w for s in segments for w in s["words"]], rec["seconds"], picks)
    media.write_json(folder / "clips.json", clips)
    print(f"  {len(clips)} clips, {sum(not c['off'] for c in clips)} switched on", flush=True)
