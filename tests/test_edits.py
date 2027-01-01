import json

import pytest

from paperedit import ai, edits, media, settings, transcribe


def w(start, end, text="word"):
    return {"start": start, "end": end, "text": text}


def test_slug():
    assert edits.slug("My video: part 2!") == "My-video-part-2"
    assert edits.slug("???") == "edit"


def test_folder_of_only_finds_real_edits(make_edit):
    folder = make_edit([(1, 2)])
    assert edits.folder_of("demo") == folder
    assert edits.folder_of("other") is None
    assert edits.folder_of("../demo") is None


def test_events_are_read_and_sorted(make_edit):
    folder = make_edit([(1, 2)])
    event = {"recording": 1, "title": "M", "start": "0:10", "end": "1:00", "events": {"late": "0:50", "early": 20}}
    media.write_json(folder / "events.json", [event])
    (got,) = edits.load_events(folder, media.read_json(folder / "edit.json"))
    assert [(m["name"], m["t"]) for m in got["events"]] == [("early", 20), ("late", 50)]


@pytest.mark.parametrize("bad", [[{"recording": 9, "start": 1, "end": 2}], [{"recording": 1, "start": 5, "end": 2}], [{}], 7])
def test_a_mistake_in_events_is_skipped_not_fatal(make_edit, bad):
    folder = make_edit([(1, 2)])
    media.write_json(folder / "events.json", bad)
    assert edits.load_events(folder, media.read_json(folder / "edit.json")) == []


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    """A recording's folder where only choosing the clips is left to do."""
    folder = tmp_path / "1"
    folder.mkdir()
    (folder / "preview.mp4").touch()
    media.write_json(folder / "levels.json", {})
    words = [w(10, 11), w(30, 31)]
    media.write_json(folder / "transcript.json", {"segments": [{"start": x["start"], "end": x["end"], "text": "word", "words": [x]} for x in words]})
    return folder, {"n": 1, "file": "rec.mp4", "seconds": 60.0, "audio_tracks": 1}


def on(folder):
    return [c["title"] for c in media.read_json(folder / "clips.json") if not c["off"]]


def test_the_ais_picks_are_used(prepared, monkeypatch):
    monkeypatch.setattr(settings, "AI_COMMAND", "some-ai")
    monkeypatch.setattr(ai, "ask", lambda prompt: 'Sure! [{"start": 29, "end": 32, "title": "best bit"}] Enjoy')
    edits.prepare(*prepared, None)
    assert on(prepared[0]) == ["best bit"]


def test_if_the_ai_fails_everything_said_is_in(prepared, monkeypatch):
    monkeypatch.setattr(settings, "AI_COMMAND", "some-ai")
    monkeypatch.setattr(ai, "ask", lambda prompt: "I can't do that")
    edits.prepare(*prepared, None)
    assert on(prepared[0]) == ["word", "word"]


def test_finished_clips_are_never_made_again(prepared):
    media.write_json(prepared[0] / "clips.json", ["mine"])
    edits.prepare(*prepared, None)
    assert media.read_json(prepared[0] / "clips.json") == ["mine"]
    with pytest.raises(SystemExit, match="already has its clips"):
        edits.prepare(*prepared, [{"start": 1, "end": 5}])


def test_long_transcripts_are_read_in_parts(monkeypatch):
    prompts = []
    monkeypatch.setattr(ai, "MAX_CHARS", 50)
    monkeypatch.setattr(ai, "ask", lambda p: prompts.append(p) or json.dumps([{"start": len(prompts), "end": 9}]))
    picks = ai.pick([{"start": float(k), "text": "x" * 30} for k in range(3)])
    assert len(prompts) == 3
    assert [p["start"] for p in picks] == [1, 2, 3]


def test_a_word_stretched_over_a_silence_is_cut_down():
    start_wrong, end_wrong = transcribe.tidy([w(0, 10, "so"), w(10.1, 10.5, "yes.")]), transcribe.tidy([w(0, 10, "so"), w(20, 20.5)])
    assert start_wrong[0]["start"] == 9.5
    assert end_wrong[0]["end"] == 0.5


def test_segments_break_at_sentences_and_pauses():
    got = transcribe.tidy([w(0, 1, "One."), w(1.1, 2, "two"), w(2.1, 3, "three"), w(6, 7, "four")])
    assert [s["text"] for s in got] == ["One.", "two three", "four"]
