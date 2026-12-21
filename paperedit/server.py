"""The paper edit pages, on this computer only.

Only the pages, previews and saves are served, never other files (so not .env, for example). Requests must be addressed
to localhost, which stops other websites open in the browser from reaching it.
"""
import html
import json
import re
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import edits, media, settings

SAVING = threading.Lock()
SHAPE = {"order": list, "drop": list, "zoom": list, "segs": dict, "notes": dict, "broll": dict, "vo": dict, "memes": dict, "inserts": dict}


def page_data(folder):
    edit, clips = edits.load_clips(folder)
    for r in edits.ready(folder, edit):
        words = [w for s in media.read_json(folder / str(r["n"]) / "transcript.json")["segments"] for w in s["words"]]
        levels = media.read_json(folder / str(r["n"]) / "levels.json")
        step = levels["step"]
        for c in (c for c in clips if c["rec"] == r["n"]):
            first = int(c["in"] / step)
            c["segs"] = [[c["in"], c["out"]]]
            c["words"] = [[w["text"], round(w["start"], 2), round(w["end"], 2)] for w in words if c["in"] <= w["start"] < c["out"]]
            c["mix"] = {"t0": first * step, "step": step, "db": [round(x) for x in levels["mix"][first:int(c["out"] / step) + 1]]}
    saved = media.read_json(folder / "state.json", {})
    return {"name": folder.name, "title": edit["title"], "rev": saved.get("rev", 0), "state": saved.get("state"),
            "recordings": [{"n": r["n"], "title": r["title"]} for r in edit["recordings"]],
            "clips": clips, "events": edits.load_events(folder, edit)}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def local(self):
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if host in ("localhost", "127.0.0.1"):
            return True
        self.send_error(403)
        return False

    def reply(self, body, kind="application/json"):
        body = (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local():
            return
        path = urlparse(self.path).path
        if path == "/":
            return self.index()
        m = re.fullmatch(r"/edits/([A-Za-z0-9_-]+)/(?:(\d+)/preview\.mp4)?", path)
        folder = m and edits.folder_of(m.group(1))
        if not folder:
            return self.send_error(404)
        if not m.group(2):
            page = (settings.PACKAGE / "page.html").read_text(encoding="utf-8")
            data = json.dumps(page_data(folder)).replace("<", "\\u003c")
            return self.reply(page.replace("/*DATA*/null", data), "text/html")
        video = folder / m.group(2) / "preview.mp4"
        return self.video(video) if video.is_file() else self.send_error(404)

    def video(self, path):
        size = path.stat().st_size
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(asked.group(1)) if asked else 0
        end = min(int(asked.group(2)), size - 1) if asked and asked.group(2) else size - 1
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if asked:
            end = min(end, start + 4 * 1024 * 1024 - 1)          # in pieces, so jumping about doesn't read it all
        self.send_response(206 if asked else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if asked:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                if asked:
                    self.wfile.write(f.read(end - start + 1))
                else:
                    shutil.copyfileobj(f, self.wfile)
        except ConnectionError:
            self.close_connection = True

    def do_POST(self):
        if not self.local():
            return
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if not self.headers.get("Content-Type", "").startswith("application/json") or length > 10_000_000:
            self.close_connection = True
            return self.send_error(400)
        try:
            data = json.loads(self.rfile.read(length))
        except ValueError:
            return self.send_error(400, "bad json")
        folder = edits.folder_of(parse_qs(url.query).get("edit", [""])[0])
        if url.path != "/api/state" or not folder:
            return self.send_error(404)
        state = data.get("state") if isinstance(data, dict) else None
        if not isinstance(state, dict) or not all(isinstance(state.get(k), t) for k, t in SHAPE.items()):
            return self.send_error(400, "bad state")
        with SAVING:
            rev = media.read_json(folder / "state.json", {}).get("rev", 0)
            if data.get("rev") != rev:                           # another tab has saved since this one loaded
                return self.send_error(409, "out of date")
            media.write_json(folder / "state.json", {"rev": rev + 1, "state": state})
        self.reply({"ok": True, "rev": rev + 1})

    def index(self):
        rows = []
        for name in edits.every():
            edit, clips = edits.load_clips(settings.DATA / name)
            state = (media.read_json(settings.DATA / name / "state.json", {}).get("state") or {})
            drop = set(state.get("drop", [])) if state else {c["label"] for c in clips if c["off"]}
            rows.append(f'<a href="/edits/{name}/"><b>{html.escape(edit["title"])}</b>'
                        f'<span>{len(edit["recordings"])} recording(s) · {sum(c["label"] not in drop for c in clips)} of {len(clips)} clips in</span></a>')
        empty = "<p>No paper edits yet. Start one with <code>python -m paperedit add &lt;name&gt; &lt;recording&gt;</code></p>"
        self.reply(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Paper Edit</title><style>
:root {{ color-scheme:light dark; }} body {{ font:14px/1.5 "Segoe UI",system-ui,sans-serif; max-width:720px; margin:48px auto; padding:0 16px;
background:light-dark(#e9ebee,#111214); color:light-dark(#18191c,#e4e4e7); }} h1 {{ font-size:18px; }}
a {{ display:flex; justify-content:space-between; gap:12px; padding:10px 12px; margin:6px 0; text-decoration:none; color:inherit;
background:light-dark(#f5f6f8,#18191c); border:1px solid light-dark(#d6d9de,#27292e); border-radius:4px; }}
a:hover {{ border-color:#ff8a2a; }} span {{ opacity:.65; white-space:nowrap; }}</style>
<h1>Paper Edit</h1>{"".join(rows) or empty}</html>""", "text/html")


def serve():
    settings.DATA.mkdir(parents=True, exist_ok=True)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", settings.PORT), Handler)
    except OSError as e:
        raise SystemExit(f"Can't use port {settings.PORT} ({e}). Is it already running? PAPEREDIT_PORT picks another.")
    print(f"Paper Edit is on http://localhost:{settings.PORT}/ (Ctrl+C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
