"""Builds the timeline in the project that's open in DaVinci Resolve. Always a new timeline: nothing in the project is changed."""
import importlib
import math
import os
import sys
from fractions import Fraction
from pathlib import Path

from . import placeholders, settings, timeline

BIN = "Paper Edit"
PLACES = {                                                      # where Resolve keeps its scripting files
    "win32": (r"%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting",
              r"%PROGRAMFILES%\Blackmagic Design\DaVinci Resolve\fusionscript.dll"),
    "darwin": ("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting",
               "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"),
    "linux": ("/opt/resolve/Developer/Scripting", "/opt/resolve/libs/Fusion/fusionscript.so")}


def connect():
    api, lib = PLACES.get(sys.platform, PLACES["linux"])
    api = os.environ.setdefault("RESOLVE_SCRIPT_API", os.path.expandvars(api))
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", os.path.expandvars(lib))
    sys.path.append(str(Path(api) / "Modules"))
    try:
        resolve = importlib.import_module("DaVinciResolveScript").scriptapp("Resolve")
    except Exception as e:
        raise SystemExit(f"Resolve's scripting files couldn't be loaded ({e}). See README.md, or use the xml command instead.")
    if not resolve:
        raise SystemExit("Can't reach Resolve. Open it with a project, and set Preferences > System > General > External scripting "
                         "using to Local. The free version doesn't allow this: use the xml command instead.")
    project = resolve.GetProjectManager().GetCurrentProject()
    if not project:
        raise SystemExit("Open a project in Resolve first.")
    return project


def build(folder):
    project = connect()
    pool = project.GetMediaPool()
    if project.GetTimelineCount():                              # the project's frame rate is fixed once it has a timeline
        fps = timeline.rate(project.GetSetting("timelineFrameRate"))
    else:
        fps = first_rate(folder)
        project.SetSetting("timelineFrameRate", f"{float(fps):.3f}".rstrip("0").rstrip("."))
    edit, plan = timeline.build(folder, fps)
    names = {project.GetTimelineByIndex(i).GetName() for i in range(1, project.GetTimelineCount() + 1)}
    base = name = timeline.name_of(edit)
    k = 2
    while name in names:
        name, k = f"{base} ({k})", k + 1

    root, was = pool.GetRootFolder(), pool.GetCurrentFolder()
    bin_ = next((f for f in root.GetSubFolderList() or [] if f.GetName() == BIN), None) or pool.AddSubFolder(root, BIN)
    pool.SetCurrentFolder(bin_)
    try:
        return fill(project, pool, bin_, folder, plan, name, timeline.sounds(edit))
    finally:
        pool.SetCurrentFolder(was or root)


def first_rate(folder):
    from . import media
    return timeline.rate(settings.FPS or media.read_json(folder / "edit.json")["recordings"][0]["fps"])


def fill(project, pool, bin_, folder, plan, name, sounds):
    have, problems = {os.path.normcase(c.GetClipProperty("File Path") or ""): c for c in bin_.GetClipList() or []}, []

    def item(path):
        key = os.path.normcase(str(path))
        if key not in have:
            have[key] = (pool.ImportMedia([str(path)]) or [None])[0] if Path(path).exists() else None
            if have[key] is None:
                raise SystemExit(f"Resolve couldn't import {path}. Has it been moved?")
        return have[key]

    for f in plan.footage:
        item(f["rec"]["file"])
    boxes = [(b, item(placeholders.make(folder / "placeholders", b["kind"], b["label"], b["frames"], plan.fps)[0])) for b in plan.boxes]

    tl = pool.CreateEmptyTimeline(name)
    if not tl:
        raise SystemExit("Resolve couldn't make a timeline.")
    project.SetCurrentTimeline(tl)
    for _ in plan.tracks[1:]:
        tl.AddTrack("video")
    for i, track in enumerate(plan.tracks, 1):
        tl.SetTrackName("video", i, track)
    for i in range(1, sounds + 2):
        if i > 1:
            tl.AddTrack("audio", "stereo")
        tl.SetTrackName("audio", i, "VO / SFX" if i > sounds else "Recording" if sounds == 1 else f"Recording, track {i}")
    zero = tl.GetStartFrame()
    width, height = (float(tl.GetSetting(k)) for k in ("timelineResolutionWidth", "timelineResolutionHeight"))

    def put(media_item, kind, track, frame, a, n):
        got = pool.AppendToTimeline([{"mediaPoolItem": media_item, "mediaType": kind, "trackIndex": track,
                                      "recordFrame": zero + frame, "startFrame": a, "endFrame": a + n}]) or []
        if not got or not got[0]:
            problems.append(f"nothing was placed at {clock(frame / plan.fps)} on {'video' if kind == 1 else 'audio'} track {track}")
            return []
        return got

    pictures = {}
    for f in plan.footage:
        source = item(f["rec"]["file"])
        n = math.ceil(Fraction(f["frames"]) * f["fps"] / plan.fps)
        put(source, 2, 1, f["frame"], f["source"], n)
        for part in put(source, 1, 1, f["frame"], f["source"], n):
            pictures[zero + f["frame"]] = (f, part)
            if part.GetDuration() != f["frames"]:
                problems.append(f"{f['label']} at {clock(f['frame'] / plan.fps)} is {part.GetDuration()} frames long instead of {f['frames']}")
            if f["zoom"]:
                part.SetProperty("ZoomX", timeline.PUNCH_IN)
                part.SetProperty("ZoomY", timeline.PUNCH_IN)
    parts = {}
    for i in range(1, sounds + 1):                              # Resolve puts each audio track of a recording on its own track
        for part in tl.GetItemListInTrack("audio", i) or []:
            f, _ = pictures.get(part.GetStart(), (None, None))
            if f is None:
                continue
            parts.setdefault(part.GetStart(), []).append(part)
            if (f["mute"] or i != timeline.heard(f["rec"])) and not part.SetClipEnabled(False):
                problems.append(f"couldn't switch off the sound of {f['label']}")
    for start, (_, picture) in pictures.items():
        if start in parts:
            tl.SetClipsLinked([picture, *parts[start]], True)
    for b, source in boxes:
        got = next(iter(put(source, 1, b["track"], b["frame"], 0, b["frames"])), None)
        if got and b["pos"] != "full":
            x, y, z = timeline.place(b["pos"], b["size"])
            for key, value in (("ZoomX", z), ("ZoomY", z), ("Pan", (x - 0.5) * width), ("Tilt", (0.5 - y) * height)):
                if not got.SetProperty(key, value):
                    problems.append(f"couldn't set {key} on the {b['kind']} at {clock(b['frame'] / plan.fps)}")
    for m in plan.markers:
        if not tl.AddMarker(m["frame"], m["colour"], m["name"], m["note"], 1):
            problems.append(f"no marker for {m['name']}")
    print(f"\"{name}\" is in the Resolve project \"{project.GetName()}\": {clock(plan.end / plan.fps)}, {len(plan.footage)} pieces")
    for p in problems:
        print("  !!", p)
    return tl


def clock(sec):
    return f"{int(sec // 3600)}:{int(sec % 3600 // 60):02d}:{int(sec % 60):02d}"
