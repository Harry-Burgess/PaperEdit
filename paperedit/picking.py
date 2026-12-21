"""Turns a recording into clips.

With no list of picks, everything said becomes clips, cut at the pauses, all switched on: drop what you don't want.
With picks (from an AI or your own file), only the picks are switched on and the rest is there to bring back.
Quiet stretches are always listed and always start switched off, so nothing in the recording is out of reach.
"""
from . import settings

PAD_IN, PAD_OUT = 0.25, 0.4         # breathing room round the words
SECTION_GAP = 4.0                   # nobody speaking for this long always starts a new clip


def seconds(value):
    """90, "90" or "1:30" or "0:01:30"."""
    total = 0.0
    for part in str(value).split(":"):
        total = total * 60 + float(part)
    return total


def tidy_picks(raw, length):
    """The picks that make sense, in recording order and never overlapping."""
    if not isinstance(raw, list):
        raise ValueError("it should be a list of clips")
    picks = []
    for p in raw:
        try:
            a, b = max(0.0, seconds(p["start"])), min(length, seconds(p["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if b - a >= 1:
            picks.append({"in": a, "out": b, "title": str(p.get("title") or "")[:200], "why": str(p.get("why") or "")[:600]})
    out = []
    for p in sorted(picks, key=lambda p: p["in"]):
        if out and p["in"] < out[-1]["out"]:
            p["in"] = out[-1]["out"]
        if p["out"] - p["in"] >= 1:
            out.append(p)
    return out


def snap(picks, segments):
    """An AI's times are rough: a pick that starts or ends up to a second inside a sentence takes in the whole sentence."""
    for p in picks:
        for s in segments:
            if 0 < p["in"] - s["start"] <= 1:
                p["in"] = max(0.0, s["start"] - PAD_IN)
            if 0 < s["end"] - p["out"] <= 1:
                p["out"] = s["end"] + PAD_OUT
    for p, q in zip(picks, picks[1:]):
        p["out"] = min(p["out"], q["in"])
    return picks


def split(words, longest):
    """A run of words as parts no longer than `longest`, cut at the longest pauses (ends of sentences first)."""
    if len(words) < 2 or words[-1]["end"] - words[0]["start"] <= longest:
        return [words]
    a, span = words[0]["start"], words[-1]["end"] - words[0]["start"]

    def score(k):                                              # a cut before word k
        where = (words[k]["start"] - a) / span
        ends = words[k - 1]["text"][-1:] in ".?!"
        return (words[k]["start"] - words[k - 1]["end"]) + ends * 1.5 - abs(where - 0.5) * 2
    k = max(range(1, len(words)), key=score)
    return split(words[:k], longest) + split(words[k:], longest)


def title(words):
    text = " ".join(w["text"] for w in words[:12])
    return text + ("..." if len(words) > 12 else "")


def clips(words, length, picks=()):
    """Every clip of a recording, in order: {in, out, title, why, kind, off}."""
    longest = max(5.0, settings.MAX_CLIP - PAD_IN - PAD_OUT)
    out = []
    for p in picks:
        inside = [w for w in words if p["in"] <= w["start"] < p["out"]]
        parts, at = split(inside, longest) if inside and p["out"] - p["in"] > settings.MAX_CLIP else [inside], p["in"]
        for k, part in enumerate(parts):
            end = p["out"] if k == len(parts) - 1 else (part[-1]["end"] + parts[k + 1][0]["start"]) / 2
            name = p["title"] or title(part) or "Pick"
            out.append({"in": at, "out": end, "title": name + (f" (part {k + 1}/{len(parts)})" if len(parts) > 1 else ""),
                        "why": p["why"], "kind": "pick", "off": False})
            at = end

    run, runs, taken = [], [], lambda w: next((k for k, p in enumerate(picks) if p["in"] <= w["start"] < p["out"]), None)
    for w in words:                                            # what's said outside the picks, in runs without long pauses
        if taken(w) is not None:
            run = []
            continue
        if not run or w["start"] - run[-1]["end"] >= SECTION_GAP:
            run = []
            runs.append(run)
        run.append(w)
    parts = [p for r in runs for p in split(r, longest)]
    spoken = sorted([(w["start"], w["end"]) for w in words])
    for p in parts:
        before = max((e for s, e in spoken if s < p[0]["start"]), default=0.0)
        after = min((s for s, e in spoken if s > p[-1]["start"]), default=length)
        a = max(p[0]["start"] - PAD_IN, min((before + p[0]["start"]) / 2, p[0]["start"]), 0.0)
        b = min(p[-1]["end"] + PAD_OUT, max((after + p[-1]["end"]) / 2, p[-1]["end"]), length)
        for q in picks:                                        # never into a pick
            if a < q["out"] <= p[0]["start"] + 0.01:
                a = q["out"]
            if p[-1]["start"] < q["in"] < b:
                b = q["in"]
        if b - a > 0.2:
            out.append({"in": a, "out": b, "title": title(p), "why": "", "kind": "talk", "off": bool(picks)})

    out.sort(key=lambda c: c["in"])
    quiet, at = [], 0.0
    for c in [*out, {"in": length, "out": length}]:
        if c["in"] - at >= settings.QUIET or (not out and c["in"] > at):
            quiet.append({"in": at, "out": c["in"], "title": f"Nobody speaking for {c['in'] - at:.0f} seconds", "why": "",
                          "kind": "quiet", "off": True})
        at = max(at, c["out"])
    result = sorted(out + quiet, key=lambda c: c["in"])
    for c in result:
        c["in"], c["out"] = round(c["in"], 3), round(c["out"], 3)
    return result
