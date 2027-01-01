"""Every test runs on default settings and temporary folders, whatever is in your .env."""
import os
import re
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Settings are read on import, so this has to happen first. An empty variable beats .env and means "use the default".
_source = (ROOT / "paperedit" / "settings.py").read_text(encoding="utf-8")
for _name in re.findall(r'\b(?:text|number|flag|path|crop)\("([A-Z_]+)"', _source):
    if _name != "FFMPEG":
        os.environ["PAPEREDIT_" + _name] = ""
_scratch = tempfile.TemporaryDirectory(prefix="paperedit_tests_", ignore_cleanup_errors=True)
os.environ["PAPEREDIT_DATA"] = str(Path(_scratch.name) / "data")

from paperedit import server, settings  # noqa: E402


@pytest.fixture
def address():
    """The real server on a free port."""
    s = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address
    s.shutdown()
    s.server_close()


@pytest.fixture
def request_(address):
    """request_(method, path, body, **headers) -> (status, headers, body)"""
    import http.client

    def send(method, path, body=None, **headers):
        c = http.client.HTTPConnection(*address, timeout=10)
        try:
            c.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()
    return send


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA", tmp_path)
    return tmp_path


@pytest.fixture
def make_edit(data):
    """make_edit([(in, out), ...], state={...}) -> the folder of a finished paper edit with one recording."""
    from paperedit import media

    def make(spans, state=None, fps=60.0, kinds=None, off=(), tracks=1, name="demo", file="/videos/rec.mp4"):
        folder = data / name
        (folder / "1").mkdir(parents=True)
        media.write_json(folder / "edit.json", {"title": "Demo", "recordings": [
            {"n": 1, "file": file, "title": "rec", "seconds": 100.0, "width": 1920, "height": 1080, "fps": fps,
             "audio_tracks": tracks, "channels": [2] * tracks, "timecode": ""}]})
        media.write_json(folder / "1" / "clips.json", [
            {"in": a, "out": b, "title": f"clip {k}", "why": "", "kind": (kinds or {}).get(k, "talk"), "off": k in off}
            for k, (a, b) in enumerate(spans, 1)])
        media.write_json(folder / "1" / "transcript.json", {"segments": []})
        media.write_json(folder / "1" / "levels.json", {"step": 0.1, "mix": [-30.0] * 1000})
        (folder / "1" / "preview.mp4").write_bytes(bytes(range(256)) * 4)
        if state is not None:
            media.write_json(folder / "state.json", {"rev": 1, "state": state})
        return folder
    return make
