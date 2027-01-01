import json

import pytest

from paperedit import media, server

EMPTY = {k: t() for k, t in server.SHAPE.items()}
JSON = {"Content_Type": "application/json"}


def save(request_, rev, state=EMPTY, **headers):
    return request_("POST", "/api/state?edit=demo", json.dumps({"rev": rev, "state": state}), **{**JSON, **headers})


def test_pages(request_, make_edit):
    make_edit([(1, 2)])
    assert b"Demo" in request_("GET", "/")[2]
    status, _, page = request_("GET", "/edits/demo/")
    assert status == 200 and b"/*DATA*/null" not in page


def test_other_sites_cannot_reach_it(request_, make_edit):
    make_edit([(1, 2)])
    assert request_("GET", "/", Host="evil.example")[0] == 403
    assert save(request_, 0, Host="evil.example")[0] == 403


@pytest.mark.parametrize("path", ["/.env", "/edits/../.env", "/edits/demo/edit.json", "/edits/demo/1/transcript.json", "/edits/nope/"])
def test_other_files_are_not_served(request_, make_edit, path):
    make_edit([(1, 2)])
    assert request_("GET", path)[0] == 404


def test_a_second_tab_cannot_overwrite_the_first(request_, make_edit):
    folder = make_edit([(1, 2)])
    assert save(request_, 0, {**EMPTY, "notes": {"1-01": "first"}})[0] == 200
    assert save(request_, 0, {**EMPTY, "notes": {"1-01": "second"}})[0] == 409
    saved = media.read_json(folder / "state.json")
    assert saved["rev"] == 1 and saved["state"]["notes"] == {"1-01": "first"}


def test_bad_saves_are_refused(request_, make_edit):
    folder = make_edit([(1, 2)])
    assert save(request_, 0, {**EMPTY, "order": "not a list"})[0] == 400
    assert save(request_, 0, Content_Type="text/plain")[0] == 400
    assert request_("POST", "/api/state?edit=demo", "{", **JSON)[0] == 400
    assert not (folder / "state.json").exists()


def test_video_ranges(request_, make_edit):
    make_edit([(1, 2)])
    path, whole = "/edits/demo/1/preview.mp4", bytes(range(256)) * 4
    assert request_("GET", path)[2] == whole
    status, headers, part = request_("GET", path, Range="bytes=10-19")
    assert (status, part, headers["Content-Range"]) == (206, whole[10:20], "bytes 10-19/1024")
    assert request_("GET", path, Range="bytes=1020-")[2] == whole[1020:]
    assert request_("GET", path, Range="bytes=5000-")[0] == 416


def test_a_title_cannot_break_out_of_the_page(request_, make_edit):
    folder = make_edit([(1, 2)])
    edit = media.read_json(folder / "edit.json")
    media.write_json(folder / "edit.json", {**edit, "title": "</script><script>alert(1)</script>"})
    assert b"<script>alert(1)" not in request_("GET", "/edits/demo/")[2]
    assert b"<script>alert(1)" not in request_("GET", "/")[2]
