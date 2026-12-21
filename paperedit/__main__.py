"""python -m paperedit <command>"""
import argparse
import importlib.util
import shutil
import sys

from . import settings


def check():
    """What's set up and what isn't."""
    ok = True

    def line(good, name, note):
        print(f"[{'ok' if good else '--'}] {name}: {note}")
        return good
    try:
        from . import media
        ok &= line(True, "ffmpeg", media.tool("ffmpeg"))
        ok &= line(True, "ffprobe", media.tool("ffprobe"))
        line(media.has_nvenc(), "NVIDIA video encoding", "yes" if media.has_nvenc() else "no, the CPU will be used (slower, same result)")
    except (SystemExit, ImportError) as e:
        ok = line(False, "ffmpeg", e)
    for module, package in (("numpy", "numpy"), ("faster_whisper", "faster-whisper"), ("PIL", "pillow")):
        found = importlib.util.find_spec(module) is not None
        ok &= line(found, package, "installed" if found else "missing: pip install -r requirements.txt")
    ok &= line(settings.FONT.is_file(), "font", settings.FONT)
    if settings.AI_COMMAND:
        exe = settings.AI_COMMAND.split()[0].strip('"')
        ok &= line(bool(shutil.which(exe)), "AI command", settings.AI_COMMAND)
    else:
        line(False, "AI command", "not set, so everything said starts in the edit (optional)")
    print(f"     paper edits: {settings.DATA}")
    print("Ready." if ok else "Something is missing: see the lines marked [--] above.")
    return 0 if ok else 1


def main():
    for stream in (sys.stdout, sys.stderr):              # titles can hold any character; an old console can't show them all
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="python -m paperedit", description="Cut a long video on paper, then send it to your editor.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="see whether everything is set up")
    p = sub.add_parser("add", help="start a paper edit, or add recordings to one")
    p.add_argument("name", help="the paper edit's name")
    p.add_argument("recordings", nargs="+")
    p.add_argument("--title", help="title on the page and the timeline (default: the name)")
    p.add_argument("--clips", metavar="FILE", help="your own list of clips to start from (JSON, see README.md)")
    sub.add_parser("serve", help="run the paper edit pages")
    p = sub.add_parser("resolve", help="build the timeline in the project open in DaVinci Resolve Studio")
    p.add_argument("name")
    p = sub.add_parser("xml", help="write the timeline as a file for Premiere Pro or DaVinci Resolve")
    p.add_argument("name")
    args = ap.parse_args()
    if args.command == "check":
        return check()
    from . import edits
    if args.command == "add":
        edits.add(args.name, args.recordings, args.title, args.clips)
    elif args.command == "serve":
        from . import server
        server.serve()
    else:
        folder = edits.folder_of(edits.slug(args.name))
        if not folder:
            raise SystemExit(f"No paper edit called {args.name}. There's: {', '.join(edits.every()) or 'none yet'}")
        if args.command == "resolve":
            from . import resolve
            resolve.build(folder)
        else:
            from . import xml
            xml.write(folder)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        sys.exit(f"Stopped: {e}")
