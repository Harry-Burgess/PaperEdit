"""Transcript with a time for every word (faster-whisper).

Whisper runs in a process of its own: a missing NVIDIA library kills the whole process rather than raising an error,
and this way Paper Edit can carry on with the CPU.
"""
import os
import site
import subprocess
import sys
import time
from pathlib import Path

from . import media, settings


def transcribe(recording, out, audio):
    wav = out.with_name("mic.part.wav")
    media.ffmpeg("-i", recording, "-map", f"0:a:{audio}", "-ac", "1", "-ar", "16000", wav)
    try:
        for device in ["cuda", "cpu"] if settings.DEVICE == "auto" else [settings.DEVICE]:
            if device == "cuda" and settings.DEVICE == "auto" and not _has_cuda():
                continue
            r = subprocess.run([sys.executable, "-m", "paperedit.transcribe", str(wav), str(out), device],
                               cwd=settings.ROOT, env=_with_gpu_libraries() if device == "cuda" else None)
            if r.returncode == 0 and out.exists():
                return
            if device == "cuda" and settings.DEVICE == "auto":
                print("  the GPU couldn't be used (see README.md, NVIDIA GPU), using the CPU instead", flush=True)
        raise RuntimeError("the transcript failed: see the message above")
    finally:
        wav.unlink(missing_ok=True)


def _with_gpu_libraries():
    """The environment, plus NVIDIA's libraries when they were installed with pip (requirements-gpu.txt, or PyTorch)."""
    found = []
    for base in map(Path, site.getsitepackages()):
        found += [*base.glob("nvidia/*/bin"), *base.glob("nvidia/*/lib"), *base.glob("torch/lib")]
    name = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
    return {**os.environ, name: os.pathsep.join([*map(str, found), os.environ.get(name, "")])}


def tidy(words, gap=1.5, longest=1.5):
    """Whisper sometimes stretches a word across a silence, so its start is far too early (or its end too late): cut those
    down, on the side next to the silence. Then a new segment starts wherever nobody spoke for `gap` seconds."""
    segments = []
    for k, w in enumerate(words):
        if w["end"] - w["start"] > longest:
            after = words[k + 1]["start"] - w["end"] if k + 1 < len(words) else gap
            if after < gap:                                    # speech carries on straight after it: the end is right
                w["start"] = round(w["end"] - 0.5, 3)
            else:
                w["end"] = round(w["start"] + 0.5, 3)
        if not segments or w["start"] - segments[-1][-1]["end"] >= gap or segments[-1][-1]["text"][-1] in ".?!":
            segments.append([])
        segments[-1].append(w)
    return [{"start": s[0]["start"], "end": s[-1]["end"], "text": " ".join(w["text"] for w in s), "words": s} for s in segments]


def _has_cuda():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _run(wav, out, device):
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    name = settings.MODEL or ("large-v3" if device == "cuda" else "small")
    print(f"  Whisper {name} on {device} (the first run downloads the model)", flush=True)
    model = WhisperModel(name, device=device, compute_type="float16" if device == "cuda" else "int8")
    options = dict(language=None if settings.LANGUAGE == "auto" else settings.LANGUAGE, word_timestamps=True,
                   vad_filter=True, hotwords=settings.NAMES or None)
    if device == "cuda":
        segments, info = BatchedInferencePipeline(model=model).transcribe(wav, batch_size=8, **options)
    else:
        segments, info = model.transcribe(wav, condition_on_previous_text=False, **options)
    done, said = [], time.time()
    for s in segments:
        done += [{"text": w.word.strip(), "start": round(float(w.start), 3), "end": round(float(w.end), 3)}
                 for w in s.words or [] if w.word.strip()]
        if time.time() - said > 20:
            said = time.time()
            print(f"  {s.end / 60:.0f} of {info.duration / 60:.0f} minutes transcribed", flush=True)
    media.write_json(out, {"engine": f"faster-whisper {name}", "language": info.language, "segments": tidy(done)})


if __name__ == "__main__":
    try:
        _run(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
    except Exception as e:
        sys.exit(f"  {type(e).__name__}: {e}")
