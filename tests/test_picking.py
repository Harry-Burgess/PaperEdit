import random

import pytest

from paperedit import picking, settings


def word(start, end, text="word"):
    return {"start": start, "end": end, "text": text}


@pytest.mark.parametrize("value, expected", [(90, 90), ("90", 90), ("1:30", 90), ("0:01:30", 90), ("1:00:00.5", 3600.5)])
def test_seconds(value, expected):
    assert picking.seconds(value) == expected


def test_tidy_picks_drops_bad_ones_and_sorts():
    raw = [{"start": 50, "end": 60}, {"start": "0:10", "end": "0:20", "title": "first"}, {"end": 5}, {"start": "x", "end": 9},
           {"start": 30, "end": 30.5}, "nonsense"]
    assert [(p["in"], p["out"]) for p in picking.tidy_picks(raw, 100)] == [(10, 20), (50, 60)]


def test_tidy_picks_never_overlap_or_leave_the_recording():
    picks = picking.tidy_picks([{"start": -5, "end": 10}, {"start": 8, "end": 20}, {"start": 90, "end": 500}], 100)
    assert [(p["in"], p["out"]) for p in picks] == [(0, 10), (10, 20), (90, 100)]


def test_tidy_picks_needs_a_list():
    with pytest.raises(ValueError):
        picking.tidy_picks({"start": 1, "end": 2}, 100)


def test_snap_takes_in_the_whole_sentence():
    segments = [{"start": 9.5, "end": 20.6}]
    (p,) = picking.snap([{"in": 10.0, "out": 20.0}], segments)
    assert p["in"] == pytest.approx(9.5 - picking.PAD_IN)
    assert p["out"] == pytest.approx(20.6 + picking.PAD_OUT)


def test_snap_leaves_far_away_edges_alone():
    (p,) = picking.snap([{"in": 10.0, "out": 20.0}], [{"start": 5.0, "end": 30.0}])
    assert (p["in"], p["out"]) == (10.0, 20.0)


def test_split_prefers_the_end_of_a_sentence():
    words = [word(k, k + 0.8, "end." if k == 4 else "word") for k in range(10)]
    first, second = picking.split(words, 6)
    assert first[-1]["text"] == "end."
    assert first + second == words


def test_without_picks_speech_is_on_and_quiet_is_off():
    words = [word(10, 11), word(11.2, 12), word(40, 41)]
    got = picking.clips(words, 60)
    assert [(c["kind"], c["off"]) for c in got] == [("quiet", True), ("talk", False), ("quiet", True), ("talk", False), ("quiet", True)]


def test_with_picks_everything_else_starts_off():
    words = [word(10, 11), word(40, 41)]
    got = picking.clips(words, 60, [{"in": 39.0, "out": 42.0, "title": "the one", "why": "because"}])
    assert [c["title"] for c in got if not c["off"]] == ["the one"]
    assert [c["kind"] for c in got if c["in"] < 39 and c["kind"] != "quiet"] == ["talk"]


def test_a_silent_recording_is_one_quiet_clip():
    assert [(c["in"], c["out"], c["kind"]) for c in picking.clips([], 3)] == [(0, 3, "quiet")]


@pytest.mark.parametrize("seed", range(40))
def test_clips_are_in_order_inside_the_recording_and_lose_no_words(seed):
    r = random.Random(seed)
    words, t = [], r.uniform(0, 10)
    for _ in range(r.randint(1, 300)):
        end = t + r.uniform(0.1, 0.9)
        words.append(word(t, end, r.choice(["word", "stop."])))
        t = end + r.choice([0, 0.05, 0.3, 2, 8])
    length = words[-1]["end"] + r.uniform(0, 10)
    raw = [{"start": a, "end": a + r.uniform(2, 90)} for a in (r.uniform(0, length) for _ in range(r.randint(0, 4)))]
    got = picking.clips(words, length, picking.tidy_picks(raw, length))

    assert all(0 <= c["in"] < c["out"] <= round(length, 3) for c in got)
    assert all(a["out"] <= b["in"] + 0.002 for a, b in zip(got, got[1:]))
    for w in words:
        assert any(c["in"] - 0.002 <= w["start"] < c["out"] + 0.002 for c in got), f"{w} isn't in any clip"
    assert all(c["out"] - c["in"] <= settings.MAX_CLIP + 1 for c in got if c["kind"] == "talk")
