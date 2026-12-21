"""Works out the whole timeline from a paper edit, in frames, without touching any editor. resolve.py and xml.py place it.

Tracks, bottom to top: the recordings, Cards / VO, B-roll, VO over, Memes, then extra ones where overlays overlap.
"""
import re
from fractions import Fraction

from . import edits, media, settings

PUNCH_IN = 1.12
BASE = ["Recording", "Cards / VO", "B-roll", "VO over", "Memes"]
RATES = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(50),
         Fraction(60000, 1001), Fraction(60)]
COLOURS = {"pick": "Green", "talk": "Blue", "quiet": "Cream", "Meme": "Purple", "insert": "Lavender"}


def rate(fps):
    """The standard frame rate nearest to a measured one."""
    return min(RATES, key=lambda r: abs(float(r) - float(fps)))


def name_of(edit):
    """The timeline's name. Resolve refuses to make one with any of these characters in it."""
    title = re.sub(r"\s*[:/\\|]+\s*", " - ", re.sub(r'[<>"?*]', "", edit["title"])).strip(" -")
    return f"{title or 'Untitled'} - paper edit"


def sounds(edit):
    """How many audio tracks the timeline needs: every track of a recording goes on one of its own."""
    return max(r["audio_tracks"] for r in edit["recordings"])


def heard(rec):
    """The one audio track of a recording that's switched on (counted from 1). The others are there, switched off."""
    return settings.MIX_TRACK if 1 <= settings.MIX_TRACK <= rec["audio_tracks"] else 1


class Plan:
    def __init__(self, fps):
        self.fps, self.end, self.tracks = fps, 0, list(BASE)
        self.footage, self.boxes, self.markers = [], [], []
        self.busy = {}                                          # track -> frame it's used up to, for overlays

    def frames(self, sec):
        return round(sec * self.fps)

    def cut(self, rec, a, b, **extra):
        """One kept piece of a recording at the end of the timeline."""
        fps = rate(rec["fps"])
        step = (fps / self.fps).limit_denominator(1001).denominator
        step = step if step <= 4 else 1                         # 30 in 60: even lengths, so whole frames of the recording
        n = max(step, round(self.frames(b - a) / step) * step)
        self.footage.append({"rec": rec, "fps": fps, "source": round(a * fps), "source_frames": round(n * fps / self.fps),
                             "frame": self.end, "frames": n, **extra})
        self.end += n
        return self.footage[-1]

    def box(self, kind, label, frame, frames, track, pos="full", size=100):
        """A labelled placeholder. On a track that's taken at that moment, it goes on a new one above."""
        name, at, k = BASE[track - 1], track, 1
        while self.busy.get(at, 0) > frame:
            k += 1
            extra = f"{name} {k}"
            if extra not in self.tracks:
                self.tracks.append(extra)
            at = self.tracks.index(extra) + 1
        self.busy[at] = frame + frames
        self.boxes.append({"kind": kind, "label": label, "frame": frame, "frames": frames, "track": at, "pos": pos, "size": size})

    def slot(self, i):
        """A placeholder between clips: it takes up time of its own."""
        n = max(1, self.frames(float(i["sec"])))
        self.box(i["type"], i["label"] or "(no label yet)", self.end, n, 2)
        self.end += n

    def mark(self, frame, colour, name, note=""):
        used = {m["frame"] for m in self.markers}
        while frame in used:                                    # one marker per frame
            frame += 1
        self.markers.append({"frame": frame, "colour": colour, "name": name[:80], "note": note})


def place(pos, size):
    """Centre (0 to 1 across and down) and scale of an overlay: the page's 3x3 grid with a 3% margin."""
    if pos == "full":
        return 0.5, 0.5, 1.0
    z = size / 100
    col = {"l": 0, "tl": 0, "bl": 0, "r": 2, "tr": 2, "br": 2}.get(pos, 1)
    row = {"tl": 0, "t": 0, "tr": 0, "bl": 2, "b": 2, "br": 2}.get(pos, 1)
    spots = [0.03 + z / 2, 0.5, 0.97 - z / 2]
    return spots[col], spots[row], z


def build(folder, fps):
    edit, listed = edits.load_clips(folder)
    recs = {r["n"]: r for r in edit["recordings"]}
    clips = {c["label"]: c for c in listed}
    st = media.read_json(folder / "state.json", {}).get("state") or {}
    drop = set(st.get("drop", [])) if st else {l for l, c in clips.items() if c["off"]}
    order = [l for l in st.get("order", []) if l in clips]
    for l, c in clips.items():                                  # clips added since the page last saved, as the page does it
        if l not in order:
            before = [x for x in order if (clips[x]["rec"], clips[x]["in"]) <= (c["rec"], c["in"])]
            order.insert(order.index(before[-1]) + 1 if before else 0, l)
            if c["off"]:
                drop.add(l)
    inserts, memes = st.get("inserts", {}), st.get("memes", {})
    p, runs, later = Plan(fps), {"B-roll": [], "VO": []}, []

    def slots(anchor):
        for i in inserts.get(anchor, []):
            p.slot(i)
    slots("_start")
    for l in order:
        slots("^" + l)
        if l not in drop:
            c, placed, start = clips[l], [], p.end
            segs = st.get("segs", {}).get(l) or [[c["in"], c["out"]]]
            for a, b in segs:
                got = p.cut(recs[c["rec"]], a, b, label=l, kind=c["kind"], zoom=l in st.get("zoom", []), mute=l in st.get("vo", {}))
                placed.append((a, b, got["frame"], got["frames"]))
            note = "\n".join(x for x in (c["why"], st.get("notes", {}).get(l, "")) if x)
            p.mark(start, COLOURS[c["kind"]], f"{l} {c['title']}", note)

            def frame_at(at, sec):
                """A moment in the recording as a timeline frame. If it was cut out: the next kept moment, or the clip's end."""
                for a, b, frame, n in placed:
                    if a <= at < b:
                        return min(frame + p.frames(at - a), frame + n - 1)
                return next((frame for a, _, frame, _ in placed if a > at), max(placed[-1][2], p.end - p.frames(sec)))
            for i in inserts.get("~" + l, []):
                frame = frame_at(float(i.get("at", placed[0][0])), float(i["sec"]))
                n = min(p.frames(float(i["sec"])), p.end - frame)               # not past the clip's end
                later.append((frame, max(1, n), i["type"], i["label"], 2, i.get("pos", "b"), int(i.get("size", 25))))
            for m in memes.get(l, []):
                sound = m.get("pos") == "sound"
                later.append((frame_at(float(m["at"]), float(m["sec"])), max(1, p.frames(float(m["sec"]))), "Sound" if sound else "Meme",
                              m.get("text", ""), 5, "tl" if sound else m.get("pos", "c"), 25 if sound else int(m.get("size", 40))))
            for kind, marks in (("B-roll", st.get("broll", {})), ("VO", st.get("vo", {}))):
                if l in marks and p.end > start:
                    if runs[kind] and runs[kind][-1][1] == start:               # straight on from the last one: one placeholder
                        runs[kind][-1][1] = p.end
                        runs[kind][-1][2].append(marks[l] or f"over {l}")
                    else:
                        runs[kind].append([start, p.end, [marks[l] or f"over {l}"]])
        slots(l)
    slots("_end")
    for kind, track in (("B-roll", 3), ("VO", 4)):
        for a, b, labels in runs[kind]:
            p.box(kind, " / ".join(labels), a, b - a, track)
    for frame, n, kind, label, track, pos, size in sorted(later, key=lambda x: x[0]):
        label = label or "(no label yet)"
        p.box(kind, label, frame, n, track, pos, size)
        p.mark(frame, COLOURS["Meme" if track == 5 else "insert"], f"{kind.upper()}: {label}", label)
    if not p.end:
        raise SystemExit("There's nothing in this edit: every clip is dropped.")
    return edit, p
