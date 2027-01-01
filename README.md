# Paper Edit

Cut a long video on paper, in your browser, before you open your editor. Then send it over as a timeline.

1. **Add your recordings.** Each one is transcribed and split into clips you can read. If you want, an AI reads the
   transcript first and picks the clips that tell the story.
2. **Edit on the page.** Drop, reorder and trim clips. Add slots for voiceover, cards, B-roll and memes, and leave notes.
   Everything saves as you go.
3. **Send it to your editor.** It becomes a new timeline in DaVinci Resolve, or a file that Premiere Pro and Resolve can
   import. It's cut from your original recordings, with labelled placeholders where things are still to be made.

![The paper edit page: clips to trim on the left, the player and coverage on the right](docs/page.png)

*The game, footage and artwork in these screenshots were made up for this README.*

It runs on your own computer. Nothing is uploaded unless you turn on the AI step, which sends the transcript (not the
video) to the AI you choose.

## Install

Made on Windows 11. macOS and Linux haven't been tested yet.

You need [Python](https://www.python.org/downloads/) 3.10 or newer and ffmpeg:

- Windows: `winget install Gyan.FFmpeg`
- macOS: `brew install ffmpeg`
- Linux: `sudo apt install ffmpeg`

Then, in this folder:

```
python -m venv .venv
.venv\Scripts\activate            (macOS and Linux: source .venv/bin/activate)
pip install -r requirements.txt
python -m paperedit check
```

`check` tells you what's missing. The first transcript downloads the speech model (about 3 GB on an NVIDIA GPU, 500 MB on
a CPU).

## Use

```
python -m paperedit add my-video "D:\Recordings\part 1.mp4" "D:\Recordings\part 2.mp4"
python -m paperedit serve
```

Open http://localhost:8766 and edit. Then stop the server or open a second terminal:

```
python -m paperedit resolve my-video
```

| Command | What it does |
| --- | --- |
| `add <name> <recordings>` | Starts a paper edit, or adds more recordings to one without touching your work. If it's stopped halfway, run it again and it carries on. `--title "..."` names the video, `--clips list.json` starts from your own list of clips. |
| `serve` | Runs the pages. |
| `resolve <name>` | Builds a new timeline in the project that's open in DaVinci Resolve Studio. |
| `xml <name>` | Writes the timeline as a file in the edit's folder, for Premiere Pro (File > Import) or Resolve (File > Import > Timeline). |
| `check` | Shows what's set up. |

`resolve` and `xml` always make something new. They never change a timeline or file that's already there.

## The page

- **Clips** are labelled by recording and number: 2-07 is the seventh clip of the second recording. Labels never change,
  and they're on the markers in your timeline too.
- **Trim** by dragging across the bar under a clip. Drag a cut's edge to move it, or click the cut to undo it. Scroll to
  zoom in. Words that are cut out are struck through.
- **Quiet stretches** (5 seconds or more with nobody speaking) are listed but start dropped. Restore one to use it. If an
  AI or your own list picked the clips, everything else that's said starts dropped too.
- **Insert** adds a slot before, during or after a clip: a card, voiceover, another clip or a sound. **Meme** goes over a
  clip. A box on the player shows where it will sit.
- **Punch-in** zooms in a little. **B-roll** puts a labelled placeholder over the clip. **VO** does the same and switches
  the clip's sound off, so you can talk over it.
- **Space** pauses. Hover over anything for help.

## The timeline

From the bottom: your recordings, cards and voiceover, B-roll, voiceover over clips, memes. Where two overlays overlap,
the second goes on a track of its own. Placeholders are real video files, so you can drop the finished thing over them.
Your notes are on the clips' markers.

`resolve` needs DaVinci Resolve **Studio**, with Preferences > System > General > External scripting using set to Local.
The free version doesn't allow it, so use `xml` there. If the open project has no timelines yet, `resolve` sets its frame
rate to match your first recording.

Both routes have been tested in Resolve Studio 21 and give the same timeline. The `xml` file hasn't been tested in Premiere
Pro yet, so check the sound and the overlays' sizes and positions after importing. If your recordings aren't all the same
size, you may need Premiere's "Scale to Frame Size" on the odd ones.

## Settings

Copy `.env.example` to `.env` and change what you need, or set environment variables with the same names. Everything is
optional. The ones worth setting first:

- **`PAPEREDIT_MIC_TRACK`**: if you record your microphone on its own audio track, give its number. Game sound and music
  confuse the transcript.
- **`PAPEREDIT_AI_COMMAND`**: a command that reads a prompt on standard input and prints the answer, such as
  `claude -p --tools ""` or `ollama run llama3.1`. Say what the video is about in `PAPEREDIT_ABOUT`.
- **`PAPEREDIT_NAMES`**: names and words the transcript keeps getting wrong.

These are used when a recording is added, so set them first.

### Your own list of clips

`--clips list.json` takes times in seconds or as `h:mm:ss`. Only `start` and `end` are needed:

```json
[
  {"start": "0:12:05", "end": "0:12:40", "title": "The jump", "why": "sets up the bet"},
  {"start": 1310, "end": 1342.5, "title": "Lost it all"}
]
```

### Moments you mustn't miss

Put an `events.json` in the edit's folder (`edits/<name>/`) and the page shows each stretch as a strip, with the parts
your clips cover. Any moment without a kept clip within 5 seconds of it turns red.

```json
[
  {"recording": 1, "title": "Match 1", "result": "Lost", "start": "0:10:00", "end": "0:24:30",
   "events": {"First boss": "0:14:20", "Death": "0:19:02", "Result": "0:24:30"}}
]
```

## NVIDIA GPU

A GPU makes transcripts many times faster. Install NVIDIA's libraries with:

```
pip install -r requirements-gpu.txt
```

If the GPU can't be used, Paper Edit says why and uses the CPU.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

They use temporary folders and ignore your `.env`.

## Good to know

- Keep the original recordings where they are: the timeline is cut from them, not from the preview.
- Only have one tab open for each paper edit. If another tab has saved since, the page says so instead of overwriting it.
- If your recordings have several audio tracks, each one gets its own track on the timeline. Only `PAPEREDIT_MIX_TRACK` is
  switched on; the others are there if you want them.
- The pages only answer on your own computer.

The bundled font is Big Shoulders Display, under the SIL Open Font License (`paperedit/fonts/OFL.txt`).
