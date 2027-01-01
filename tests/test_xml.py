import shutil
from xml.etree import ElementTree as ET

import pytest

from paperedit import media, placeholders, settings, xml

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") or settings.path("FFMPEG")), reason="needs ffmpeg")


@pytest.fixture
def no_render(monkeypatch):
    monkeypatch.setattr(placeholders, "make", lambda folder, kind, label, frames, fps: (folder / f"{kind}.mp4", frames + 60))


def read(path):
    return ET.fromstring(path.read_text(encoding="utf-8").split("<!DOCTYPE xmeml>")[1])


def test_clips_land_on_the_right_frames(make_edit, no_render):
    root = read(xml.write(make_edit([(10, 12), (20, 21)])))
    items = root.findall(".//video/track[1]/clipitem")
    assert [[int(i.findtext(k)) for k in ("start", "end", "in", "out")] for i in items] == [[0, 120, 600, 720], [120, 180, 1200, 1260]]


def test_every_audio_track_is_there_but_one_is_heard(make_edit, no_render):
    root = read(xml.write(make_edit([(10, 12)], tracks=3)))
    assert [i.findtext("enabled") for i in root.findall(".//audio/track/clipitem")] == ["TRUE", "FALSE", "FALSE"]


def test_ntsc_rates(make_edit, no_render):
    rate = read(xml.write(make_edit([(10, 12)], fps=59.94))).find("sequence/rate")
    assert (rate.findtext("timebase"), rate.findtext("ntsc")) == ("60", "TRUE")


def test_labels_with_odd_characters_are_still_valid_xml(make_edit, no_render):
    state = {"memes": {"1-01": [{"at": 10, "sec": 1, "text": 'a <b> & "c" \x07'}]}}
    root = read(xml.write(make_edit([(10, 12)], state)))
    assert 'Meme: a <b> & "c" ' in [e.text for e in root.iter("name")]


def test_an_earlier_file_is_never_overwritten(make_edit, no_render):
    folder = make_edit([(10, 12)])
    assert [xml.write(folder).name, xml.write(folder).name] == ["demo.xml", "demo (2).xml"]


@needs_ffmpeg
def test_a_placeholder_is_a_real_video_and_is_reused(tmp_path):
    out, frames = placeholders.make(tmp_path / "p", "Card", "Hello", 30, 30)
    made = out.stat().st_mtime_ns
    assert frames == 60
    with pytest.raises(SystemExit, match="no sound"):           # it's read as a video, just a silent one
        media.probe(out)
    assert placeholders.make(tmp_path / "p", "Card", "Hello", 30, 30)[0].stat().st_mtime_ns == made
