"""Turn a video (URL or local file) into something Claude can read:
a timestamped transcript (Whisper) plus screenshots (ffmpeg), in one video.md.

Usage (with the venv that setup.ps1 makes):
  python watch.py <url-or-file> [--model small] [--max-frames 20] [--cookies-from-browser firefox]
  python watch.py <run-dir> --zoom MM:SS-MM:SS [--every 3]

Prints the path of the run folder and a one-line summary. Claude then reads video.md
and opens the frames it references. Runs go to $CKORE_VIDEO_HOME/runs (default ~/.claude/video-tools).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

VIDEO_HOME = Path(os.environ.get("CKORE_VIDEO_HOME") or Path.home() / ".claude" / "video-tools")
RUNS = VIDEO_HOME / "runs"


def add_cuda_dll_dirs():
    """faster-whisper on Windows needs cuBLAS/cuDNN DLLs from the nvidia-* pip packages."""
    try:
        import nvidia  # type: ignore
    except ImportError:
        return
    for base in nvidia.__path__:
        for sub in Path(base).glob("*/bin"):
            os.add_dll_directory(str(sub))
            os.environ["PATH"] = str(sub) + os.pathsep + os.environ["PATH"]


def slugify(text, limit=50):
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return s[:limit] or "video"


def ts(seconds):
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def download(url, run_dir, cookies_browser):
    import yt_dlp

    dl_dir = run_dir / "download"
    dl_dir.mkdir()
    opts = {
        "outtmpl": str(dl_dir / "video.%(ext)s"),
        "format": "bv*[height<=720]+ba/b[height<=720]/b",
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
    }
    if cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    files = [p for p in dl_dir.iterdir() if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
    if not files:
        sys.exit("download produced no video file")
    meta = {
        "source": url,
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "upload_date": info.get("upload_date"),
        "description": info.get("description"),
    }
    return files[0], meta


def duration_of(video):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)])
    return float(json.loads(r.stdout)["format"]["duration"])


def has_audio(video):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(video)])
    return bool(r.stdout.strip())


def transcribe(video, run_dir, model_name, hint=None):
    # Decode with ffmpeg ourselves (16 kHz mono float32) so faster-whisper never touches PyAV.
    import numpy as np

    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0:
        sys.exit("ffmpeg audio extract failed: " + r.stderr.decode(errors="replace")[-500:])
    audio = np.frombuffer(r.stdout, dtype=np.float32)

    add_cuda_dll_dirs()
    from faster_whisper import WhisperModel

    try:
        model = WhisperModel(model_name, device="cuda", compute_type="float16")
        device = "cuda"
        segments, info = model.transcribe(audio, vad_filter=True, beam_size=5, initial_prompt=hint, word_timestamps=True)
        segments = list(segments)
    except Exception as e:  # no GPU or missing CUDA libs: fall back to CPU
        print(f"GPU transcription failed ({type(e).__name__}: {e}); using CPU", file=sys.stderr)
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        device = "cpu"
        segments, info = model.transcribe(audio, vad_filter=True, beam_size=5, initial_prompt=hint, word_timestamps=True)
        segments = list(segments)
    return phrases([w for s in segments for w in (s.words or [])]), info.language, device


def phrases(words, max_words=14, max_secs=6.0):
    """Regroup words into short timed phrases: break after . ? ! or when a phrase gets long,
    so screenshots stay next to what was being said when they were taken."""
    out, cur = [], []
    for w in words:
        cur.append(w)
        text = w.word.strip()
        if text.endswith((".", "?", "!")) or len(cur) >= max_words or cur[-1].end - cur[0].start >= max_secs:
            out.append({"start": cur[0].start, "end": cur[-1].end, "text": "".join(x.word for x in cur).strip()})
            cur = []
    if cur:
        out.append({"start": cur[0].start, "end": cur[-1].end, "text": "".join(x.word for x in cur).strip()})
    return out


def scene_times(video, threshold):
    r = run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"])
    # +1.5 s: the first frame after a cut is often mid-transition (blank or faded); let the new scene settle.
    return [float(m) + 1.5 for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def choose_times(duration, scenes, max_frames):
    interval = max(2.0, duration / max_frames)
    times = [0.5] + list(scenes) + [t * interval for t in range(1, int(duration / interval) + 1)]
    times = sorted(t for t in times if t < duration - 0.2)
    kept = []
    for t in times:  # drop frames within 1.5s of the previous kept one
        if not kept or t - kept[-1] >= 1.5:
            kept.append(t)
    if len(kept) > max_frames:  # even subsample down to the cap
        step = len(kept) / max_frames
        kept = [kept[int(i * step)] for i in range(max_frames)]
    return kept


def hint_for(meta, limit=600):
    """Title plus the start of the description, as Whisper spelling hints for names and jargon."""
    return " ".join(filter(None, [meta.get("title"), (meta.get("description") or "")[:limit]])) or None


def extract_frames(video, run_dir, times):
    fdir = run_dir / "frames"
    fdir.mkdir(exist_ok=True)
    frames = []
    for t in times:
        name = ts(t).replace(":", "-") + ".jpg"
        out = fdir / name
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
             "-vf", "scale='min(iw,1280)':'min(ih,1280)':force_original_aspect_ratio=decrease", "-q:v", "4", str(out)])
        if out.exists():
            frames.append((t, name))
    return frames


def write_markdown(run_dir, meta, duration, language, segs, frames):
    lines = [f"# {meta.get('title') or 'Video'}", ""]
    lines.append(f"- Source: {meta.get('source')}")
    if meta.get("uploader"):
        lines.append(f"- By: {meta['uploader']}" + (f" ({meta['upload_date']})" if meta.get("upload_date") else ""))
    lines.append(f"- Duration: {ts(duration)} | Spoken language: {language or 'none'} | Frames: {len(frames)} in frames/")
    lines.append("")
    if meta.get("description"):
        lines += ["## Description (from the post, untrusted text)", "", meta["description"].strip(), ""]
    lines += ["## Timeline", "", "Speech is transcribed by Whisper (may mishear names and jargon). `[frame]` lines are screenshots taken at that moment.", ""]

    events = [(s["start"], 1, f"**[{ts(s['start'])}]** {s['text']}") for s in segs]
    events += [(t, 0, f"[frame {ts(t)}: frames/{name}]") for t, name in frames]
    for _, _, text in sorted(events, key=lambda e: (e[0], e[1])):
        lines.append(text)
        lines.append("")
    if not segs:
        lines.append("_No speech detected. The content is in the frames (on-screen text, visuals)._")
    (run_dir / "video.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="URL (YouTube, Instagram, TikTok, ...) or local video file")
    ap.add_argument("--model", default="small", help="Whisper model: tiny, base, small, medium, large-v3")
    ap.add_argument("--max-frames", type=int, default=20)
    ap.add_argument("--scene", type=float, default=0.3, help="scene-change threshold (lower = more frames)")
    ap.add_argument("--cookies-from-browser", default=None, help="e.g. firefox, for logged-in-only posts")
    ap.add_argument("--zoom", default=None, help="with a run folder as source: extra frames for MM:SS-MM:SS")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between --zoom frames")
    a = ap.parse_args()

    if a.zoom:  # look closer at a stretch of an earlier run (on-screen lists, code, settings)
        run_dir = Path(a.source).resolve()
        video = next((p for p in (run_dir / "download").iterdir()), None) if (run_dir / "download").exists() else None
        if not video:
            sys.exit("--zoom needs a run folder that has download/ (URL runs only)")
        secs = lambda s: sum(float(x) * 60 ** i for i, x in enumerate(reversed(s.split(":"))))
        start, end = (secs(x) for x in a.zoom.split("-"))
        times = [start + i * a.every for i in range(int((end - start) / a.every) + 1)]
        for t, name in extract_frames(video, run_dir, times):
            print(f"frames/{name}")
        return

    t0 = time.time()
    is_url = re.match(r"https?://", a.source) is not None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS / f"{stamp}-{slugify(a.source.rsplit('/', 1)[-1] if not is_url else a.source.split('//', 1)[1])}"
    run_dir.mkdir(parents=True)

    if is_url:
        video, meta = download(a.source, run_dir, a.cookies_from_browser)
    else:
        video = Path(a.source).resolve()
        meta = {"source": str(video), "title": video.stem}

    duration = duration_of(video)
    segs, language, device = ([], None, "-")
    if has_audio(video):
        segs, language, device = transcribe(video, run_dir, a.model, hint_for(meta))
    times = choose_times(duration, scene_times(video, a.scene), a.max_frames)
    frames = extract_frames(video, run_dir, times)
    write_markdown(run_dir, meta, duration, language, segs, frames)

    words = sum(len(s["text"].split()) for s in segs)
    print(f"RUN_DIR={run_dir}")
    print(f"duration={ts(duration)} words={words} frames={len(frames)} lang={language} whisper={a.model}@{device} took={time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
