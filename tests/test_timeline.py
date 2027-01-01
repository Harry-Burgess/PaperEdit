from fractions import Fraction

import pytest

from paperedit import timeline

SIXTY = Fraction(60)


def pieces(plan):
    return [(f["label"], f["frame"], f["frames"]) for f in plan.footage]


@pytest.mark.parametrize("measured, standard", [(59.94, Fraction(60000, 1001)), (60.0, SIXTY), (29.97, Fraction(30000, 1001)),
                                                (23.976, Fraction(24000, 1001)), (25, Fraction(25))])
def test_rate_is_the_nearest_standard_one(measured, standard):
    assert timeline.rate(measured) == standard


def test_name_has_no_characters_resolve_refuses():
    assert timeline.name_of({"title": 'Part 1: "Lost" <it>/all?'}) == "Part 1 - Lost it - all - paper edit"
    assert timeline.name_of({"title": "???"}) == "Untitled - paper edit"


def test_clips_follow_each_other_without_gaps(make_edit):
    _, plan = timeline.build(make_edit([(10, 12), (20, 21)]), SIXTY)
    assert pieces(plan) == [("1-01", 0, 120), ("1-02", 120, 60)]
    assert [f["source"] for f in plan.footage] == [600, 1200]
    assert plan.end == 180


def test_order_dropped_clips_and_cuts(make_edit):
    state = {"order": ["1-02", "1-01", "1-03"], "drop": ["1-03"], "segs": {"1-01": [[10, 11], [11.5, 12]]}}
    _, plan = timeline.build(make_edit([(10, 12), (20, 21), (30, 31)], state), SIXTY)
    assert pieces(plan) == [("1-02", 0, 60), ("1-01", 60, 60), ("1-01", 120, 30)]


def test_before_the_page_has_saved_switched_off_clips_are_left_out(make_edit):
    _, plan = timeline.build(make_edit([(10, 12), (20, 21)], off=(1,)), SIXTY)
    assert [f["label"] for f in plan.footage] == ["1-02"]


def test_clips_added_since_the_last_save_go_in_recording_order(make_edit):
    _, plan = timeline.build(make_edit([(10, 12), (20, 21), (30, 31)], {"order": ["1-01", "1-03"], "drop": []}), SIXTY)
    assert [f["label"] for f in plan.footage] == ["1-01", "1-02", "1-03"]


def test_30_fps_footage_in_a_60_fps_timeline_gets_even_lengths(make_edit):
    _, plan = timeline.build(make_edit([(10, 11.01), (20, 20.55)], fps=30.0), SIXTY)
    assert all(f["frames"] % 2 == 0 for f in plan.footage)
    assert all(f["source_frames"] * 2 == f["frames"] for f in plan.footage)


def test_a_slot_between_clips_takes_time_and_one_over_a_clip_does_not(make_edit):
    slot = {"type": "Card", "label": "Later", "sec": 2}
    _, between = timeline.build(make_edit([(10, 12), (20, 21)], {"inserts": {"^1-02": [slot]}}, name="a"), SIXTY)
    assert pieces(between)[1] == ("1-02", 240, 60)
    _, over = timeline.build(make_edit([(10, 12), (20, 21)], {"inserts": {"~1-01": [{**slot, "at": 11.5}]}}, name="b"), SIXTY)
    assert over.end == 180
    assert (over.boxes[0]["frame"], over.boxes[0]["frames"]) == (90, 30)          # stops where the clip does


def test_overlapping_memes_get_a_track_each(make_edit):
    memes = {"1-01": [{"at": 10, "sec": 2, "text": "a"}, {"at": 11, "sec": 2, "text": "b"}, {"at": 14, "sec": 1, "text": "c"}]}
    _, plan = timeline.build(make_edit([(10, 20)], {"memes": memes}), SIXTY)
    tracks = {b["label"]: plan.tracks[b["track"] - 1] for b in plan.boxes}
    assert tracks == {"a": "Memes", "b": "Memes 2", "c": "Memes"}


def test_a_meme_on_a_part_that_was_cut_moves_to_the_next_kept_moment(make_edit):
    state = {"segs": {"1-01": [[10, 12], [15, 20]]}, "memes": {"1-01": [{"at": 13, "sec": 1, "text": "m"}]}}
    _, plan = timeline.build(make_edit([(10, 20)], state), SIXTY)
    assert plan.boxes[0]["frame"] == 120


def test_broll_over_clips_in_a_row_is_one_placeholder(make_edit):
    state = {"broll": {"1-01": "city", "1-02": "", "1-04": "sea"}}
    _, plan = timeline.build(make_edit([(10, 11), (20, 21), (30, 31), (40, 41)], state), SIXTY)
    assert [(b["label"], b["frame"], b["frames"]) for b in plan.boxes] == [("city / over 1-02", 0, 120), ("sea", 180, 60)]


def test_voiceover_switches_the_clips_sound_off(make_edit):
    _, plan = timeline.build(make_edit([(10, 11), (20, 21)], {"vo": {"1-01": "intro"}}), SIXTY)
    assert [f["mute"] for f in plan.footage] == [True, False]


def test_markers_never_share_a_frame(make_edit):
    memes = {"1-01": [{"at": 10, "sec": 1, "text": "a"}, {"at": 10, "sec": 1, "text": "b"}]}
    _, plan = timeline.build(make_edit([(10, 20)], {"memes": memes}), SIXTY)
    frames = [m["frame"] for m in plan.markers]
    assert len(frames) == 3 == len(set(frames))


def test_dropping_everything_is_refused(make_edit):
    with pytest.raises(SystemExit, match="nothing in this edit"):
        timeline.build(make_edit([(10, 12)], {"drop": ["1-01"]}), SIXTY)


@pytest.mark.parametrize("pos", ["tl", "t", "tr", "l", "c", "r", "bl", "b", "br"])
def test_overlays_stay_inside_the_frame(pos):
    x, y, z = timeline.place(pos, 40)
    assert z / 2 <= x <= 1 - z / 2 and z / 2 <= y <= 1 - z / 2
