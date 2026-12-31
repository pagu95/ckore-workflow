"""Turn a video (URL or local file) into something Claude can read:
a timestamped transcript (Whisper) plus screenshots (ffmpeg), in one video.md.

Usage (with the venv that setup.ps1 makes):
  python watch.py <url-or-file> [--model small] [--max-frames 20] [--dense] [--cookies-from-browser firefox]
  python watch.py <run-dir> --zoom MM:SS-MM:SS[,MM:SS-MM:SS...] [--every 3]

Prints the path of the run folder and a one-line summary. Claude then reads video.md
and opens the frames it references. Runs go to $CKORE_VIDEO_HOME/runs (default ~/.claude/video-tools).
Exit codes: 1 bad input or tool failure, 2 download failed (the message says why).
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

VIDEO_HOME = Path(os.environ.get("CKORE_VIDEO_HOME") or Path.home() / ".claude" / "video-tools")
RUNS = VIDEO_HOME / "runs"
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov")


def add_cuda_dll_dirs():
    """faster-whisper on Windows needs cuBLAS/cuDNN DLLs from the nvidia-* pip packages.
    Returns False when they aren't installed: loading CUDA without cuDNN can abort the process."""
    try:
        import nvidia.cublas  # type: ignore  # noqa: F401
        import nvidia.cudnn  # type: ignore  # noqa: F401
        import nvidia  # type: ignore
    except ImportError:
        return False
    for base in nvidia.__path__:
        for sub in Path(base).glob("*/bin"):
            os.add_dll_directory(str(sub))
            os.environ["PATH"] = str(sub) + os.pathsep + os.environ["PATH"]
    return True


def slugify(text, limit=50):
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return s[:limit] or "video"


def run_name(source):
    if re.match(r"https?://", source):
        return slugify(source.split("//", 1)[1])
    return slugify(Path(source.replace("\\", "/")).stem)


def resolve_source(source):
    """('url', url) or ('file', path). A bare 'www.site.com/...' is a URL; anything else must exist."""
    if re.match(r"https?://", source):
        return "url", source
    path = Path(source)
    if path.is_file():
        return "file", path.resolve()
    if re.match(r"(www\.)?[\w-]+(\.[\w-]+)+/", source):
        return "url", "https://" + source
    sys.exit(f"file not found and not a URL: {source}")


def ts(seconds):
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def frame_name(t, prefix=""):
    return f"{prefix}{ts(t).replace(':', '-')}.{int(t * 10) % 10}.jpg"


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
    subs = None
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            track = pick_subtitles(info)
            if track:
                try:
                    subs = (track[0], ydl.urlopen(track[1]).read().decode("utf-8", errors="replace"))
                except Exception as e:  # subtitles are a bonus: Whisper still works
                    print(f"subtitles not fetched ({e}); using Whisper", file=sys.stderr)
    except Exception as e:  # yt-dlp's DownloadError and friends: private, removed, login wall, geo block
        shutil.rmtree(run_dir, ignore_errors=True)
        print(f"DOWNLOAD_FAILED: {e}", file=sys.stderr)
        sys.exit(2)
    files = [p for p in dl_dir.iterdir() if p.suffix in VIDEO_EXT]
    if not files:
        shutil.rmtree(run_dir, ignore_errors=True)
        print("DOWNLOAD_FAILED: the download produced no video file", file=sys.stderr)
        sys.exit(2)
    meta = {
        "source": url,
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "upload_date": info.get("upload_date"),
        "description": info.get("description"),
        "chapters": info.get("chapters"),
        "subtitles": subs,
    }
    return files[0], meta


def pick_subtitles(info):
    """(lang, vtt url) of a subtitle track the creator uploaded, or None. Automatic captions never count:
    Whisper beats them. Order: the video's own language, the only track, English."""
    tracks = {lang: fmts for lang, fmts in (info.get("subtitles") or {}).items() if lang != "live_chat"}
    match = lambda want: next((lang for lang in tracks if want and (lang == want or lang.startswith(want + "-"))), None)
    lang = match(info.get("language")) or (next(iter(tracks)) if len(tracks) == 1 else None) or match("en")
    url = next((f["url"] for f in tracks.get(lang) or () if f.get("ext") == "vtt" and f.get("url")), None)
    return (lang, url) if url else None


def parse_vtt(text):
    """WebVTT cues as [{start, end, text}], tags stripped; a cue repeating the one before only extends it."""
    stamp = lambda s: sum(float(x) * 60 ** i for i, x in enumerate(reversed(s.split(":"))))
    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = block.strip().splitlines()
        at = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if at is None:
            continue
        start, end = (stamp(x.split()[0]) for x in lines[at].split("-->"))
        words = html.unescape(re.sub(r"<[^>]+>", "", " ".join(lines[at + 1:]))).split()
        if not words:
            continue
        if segs and segs[-1]["text"] == " ".join(words):
            segs[-1]["end"] = end
        else:
            segs.append({"start": start, "end": end, "text": " ".join(words)})
    return segs


def duration_of(video):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)])
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (KeyError, ValueError):
        sys.exit(f"not a readable video: {video}")


def has_audio(video):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(video)])
    return bool(r.stdout.strip())


def whisper_options(hint, language=None):
    # condition_on_previous_text=False: decoding each 30 s window on its own stops large-v3
    # from silently dropping ~10 s spans (seen on a 27 min Greek video).
    return {"vad_filter": True, "beam_size": 5, "initial_prompt": hint, "word_timestamps": True,
            "condition_on_previous_text": False, "language": language}


def pick_model(requested, language):
    """small is fine for English; other languages need large-v3 (Greek: ~1 word in 8-10 wrong on small)."""
    return requested or ("small" if language == "en" else "large-v3")


def transcribe(video, model_name=None, hint=None, language=None):
    # Decode with ffmpeg ourselves (16 kHz mono float32) so faster-whisper never touches PyAV.
    import numpy as np

    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0:
        sys.exit("ffmpeg audio extract failed: " + r.stderr.decode(errors="replace")[-500:])
    audio = np.frombuffer(r.stdout, dtype=np.float32)

    devices = [("cuda", "float16"), ("cpu", "int8")] if add_cuda_dll_dirs() else [("cpu", "int8")]
    from faster_whisper import WhisperModel

    for device, compute in devices:
        try:
            small = None
            if model_name is None and language is None:
                # Detect from speech (VAD skips music intros) over 3 windows, with the cheap model.
                small = WhisperModel("small", device=device, compute_type=compute)
                language = small.detect_language(audio, vad_filter=True, language_detection_segments=3)[0]
            name = pick_model(model_name, language)
            model = small if small and name == "small" else WhisperModel(name, device=device, compute_type=compute)
            segments, info = model.transcribe(audio, **whisper_options(hint, language))
            segments = list(segments)
            break
        except Exception as e:  # no usable GPU: fall back to CPU
            if device == "cpu":
                raise
            print(f"GPU transcription failed ({type(e).__name__}: {e}); using CPU", file=sys.stderr)
    return phrases([w for s in segments for w in (s.words or [])]), info.language, f"{name}@{device}"


def phrases(words, max_words=14, max_secs=6.0):
    """Regroup words into short timed phrases: break after . ? ! or when a phrase gets long,
    so screenshots stay next to what was being said when they were taken."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        last = i == len(words) - 1
        if last or w.word.strip().endswith((".", "?", "!")) or len(cur) >= max_words or cur[-1].end - cur[0].start >= max_secs:
            out.append({"start": cur[0].start, "end": cur[-1].end, "text": "".join(x.word for x in cur).strip()})
            cur = []
    return out


def scene_times(video, threshold):
    r = run(["ffmpeg", "-v", "info", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"])
    return [float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def thumbnails(video, fps=2):
    """A 16x16 grayscale thumbnail every 1/fps s, in one ffmpeg pass. Returns thumb(t) -> 256 bytes."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-vf", f"fps={fps},scale=16:16,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    raw = r.stdout
    count = len(raw) // 256
    if r.returncode != 0 or not count:
        return None
    return lambda t: raw[min(int(t * fps), count - 1) * 256:][:256]


# Mean gray-level difference of two thumbnails at which frames count as different. Measured on a talking-head
# video with slides: two frames of the same head differ by 3-4, a cut to a slide or another shot by 25 or more.
SIMILAR = 10
# --dense: new text on the same background moves a thumbnail by less than SIMILAR, so those frames were dropped.
# On a 6-minute motion-graphics video 60 frames at 5 caught 7 of 9 on-screen details; 60 at 10 caught 4.
DENSE_SIMILAR = 5


def drift_cuts(thumb, duration, is_face=None, step=0.5):
    """Cuts that ffmpeg's scene filter misses: fades and slides that build up. When the picture has drifted
    SIMILAR or more from the last settled one and then holds still, the cut is the last still moment before
    the change began. Frames that are mostly a face are skipped: gestures move many pixels, not content."""
    cuts, anchor, prev, moving, still = [], thumb(0), thumb(0), False, 0.0
    for i in range(1, int(duration / step)):
        t = i * step
        cur = thumb(t)
        steady = diff(cur, prev) < 1.5
        if is_face and is_face(t):
            anchor, moving = cur, False
        elif not moving:
            moving = diff(cur, anchor) >= SIMILAR
        elif steady:
            cuts.append(still)
            anchor, moving = cur, False
        if steady and not moving:
            still = t
        prev = cur
    return cuts


def merge_cuts(scene, drift, gap=3.0):
    """Scene cuts plus the drift cuts that aren't just the same cut seen again a moment later."""
    return sorted(list(scene) + [d for d in drift if all(abs(d - c) >= gap for c in scene)])


def face_check(video, fps=1, size=320):
    """is_face(t): is the frame mostly one face (a talking head, not a webcam bubble over a slide)?
    OpenCV's Haar cascades (frontal and both profiles) on one small grayscale pass. None without OpenCV 4."""
    try:
        import cv2
        cascades = [cv2.CascadeClassifier(cv2.data.haarcascades + f) for f in
                    ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml")]
    except (ImportError, AttributeError):
        return None
    import numpy as np

    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video)])
    try:
        w0, h0 = (int(x) for x in r.stdout.strip().split(",")[:2])
    except ValueError:
        return None
    scale = size / max(w0, h0)
    w, h = max(2, int(w0 * scale) // 2 * 2), max(2, int(h0 * scale) // 2 * 2)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-vf", f"fps={fps},scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    flags = []
    while True:
        buf = p.stdout.read(w * h)
        if len(buf) < w * h:
            break
        img = np.frombuffer(buf, dtype=np.uint8).reshape(h, w)
        found = [f for c in cascades for im in (img, cv2.flip(img, 1))
                 for f in c.detectMultiScale(im, scaleFactor=1.05, minNeighbors=3, minSize=(30, 30))]
        # 15% of the width: a presenter facing the camera measures 16-24%, a webcam bubble far less.
        flags.append(any(fw >= 0.15 * w for (_, _, fw, _) in found))
    p.wait()
    return (lambda t: flags[min(int(t * fps), len(flags) - 1)]) if flags else None


def settle(cuts, duration):
    """Where to take each scene's frame: just before the next cut, so a slide that builds up is complete
    (the first frames after a cut are often mid-fade). A scene shorter than 2.5 s gets its midpoint."""
    out = []
    for i, c in enumerate(cuts):
        nxt = cuts[i + 1] if i + 1 < len(cuts) else duration
        out.append((c + nxt) / 2 if nxt - c < 2.5 else nxt - 1.0)
    return out


def settled(thumb, t, step=0.5, limit=3.0):
    """t, or later while the picture still changes (a chapter that opens on a fade-in), by at most limit s."""
    end = t + limit
    while thumb and t < end and diff(thumb(t), thumb(t + step)) >= 1.5:
        t += step
    return t


def frame_settings(dense, max_frames):
    """(frame cap, look-alike limit). An explicit --max-frames wins over both defaults."""
    return max_frames or (60 if dense else 20), DENSE_SIMILAR if dense else SIMILAR


def choose_times(duration, scenes, max_frames, chapters=(), thumb=None, is_face=None, similar=SIMILAR):
    """Chapter starts always get a frame; scene frames come next; evenly spaced frames only fill the gaps.
    With thumb, a frame that looks like the last kept one is dropped (no chapter frame is). With is_face,
    scene frames that are mostly a face are the first to go after the fill frames when over the cap."""
    CHAPTER, SCENE, FACE, FILL = 3, 2, 1, 0
    interval = max(2.0, duration / max_frames)
    scene_rank = lambda t: FACE if is_face and is_face(t) else SCENE
    cands = [(settled(thumb, c["start_time"] + 1.5), CHAPTER) for c in chapters]
    cands += [(t, scene_rank(t)) for t in [0.5] + settle(sorted(scenes), duration)]
    cands += [(i * interval, FILL) for i in range(1, int(duration / interval) + 1)]
    kept = []
    for t, rank in sorted(c for c in cands if c[0] < duration - 0.2):
        if kept and t - kept[-1][0] < 1.5:  # too close to the last kept frame: keep the higher-ranked one
            if rank > kept[-1][1]:
                kept[-1] = (t, rank)
            continue
        kept.append((t, rank))
    if thumb:
        # One frame per run of look-alikes, each compared with the run's first frame (so a slow drift still
        # starts a new run). Within a run the latest frame of the highest rank wins: a slide that builds up
        # is complete at the end.
        out, first = [], None
        for t, rank in kept:
            if rank == CHAPTER or not out or diff(thumb(t), first) >= similar:
                out.append((t, rank))
                first = thumb(t)
            elif rank >= out[-1][1]:
                out[-1] = (t, rank)
        kept = out
    # Over the cap: drop the frame closest to its neighbours, so a burst of quick cuts (an intro, an end card)
    # can't crowd out the rest of the video. Fill and face frames count as closer than they are, so they go
    # sooner, but a lone face frame minutes from the next still outlasts a burst. Chapter frames stay.
    weight = {FILL: 0.25, FACE: 0.5, SCENE: 1.0}
    while len(kept) > max_frames and any(k[1] != CHAPTER for k in kept):
        span = lambda i: (kept[i + 1][0] if i + 1 < len(kept) else duration) - (kept[i - 1][0] if i else 0)
        kept.pop(min((i for i, k in enumerate(kept) if k[1] != CHAPTER), key=lambda i: span(i) * weight[kept[i][1]]))
    return [t for t, _ in kept]


def diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))


def hint_for(meta, limit=600):
    """Title plus the start of the description, as Whisper spelling hints for names and jargon."""
    return " ".join(filter(None, [meta.get("title"), (meta.get("description") or "")[:limit]])) or None


def extract_frames(video, run_dir, times, prefix=""):
    fdir = run_dir / "frames"
    fdir.mkdir(exist_ok=True)
    frames = []
    for t in times:
        name = frame_name(t, prefix)
        out = fdir / name
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
             "-vf", "scale='min(iw,1280)':'min(ih,1280)':force_original_aspect_ratio=decrease", "-q:v", "4", str(out)])
        if out.exists():
            frames.append((t, name))
    return frames


def write_markdown(run_dir, meta, duration, language, segs, frames, faces=()):
    lines = [f"# {meta.get('title') or 'Video'}", ""]
    lines.append(f"- Source: {meta.get('source')}")
    if meta.get("uploader"):
        lines.append(f"- By: {meta['uploader']}" + (f" ({meta['upload_date']})" if meta.get("upload_date") else ""))
    lines.append(f"- Duration: {ts(duration)} | Spoken language: {language or 'none'} | Frames: {len(frames)} in frames/")
    lines.append("")
    if meta.get("description"):
        # Quoted line by line, so nothing in it can pass for a heading or a timeline line.
        quoted = ["> " + ln for ln in meta["description"].strip().splitlines()]
        lines += ["## Description (from the post, untrusted text)", ""] + quoted + [""]
    speech = ("Speech is from the creator's own subtitles." if meta.get("speech") == "subtitles"
              else "Speech is transcribed by Whisper (may mishear names and jargon).")
    lines += ["## Timeline", "", f"{speech} `[frame]` lines are screenshots taken at that moment.", ""]

    events = [(s["start"], 1, f"**[{ts(s['start'])}]** {s['text']}") for s in segs]
    events += [(t, 0, f"[frame {ts(t)}{', face' if t in faces else ''}: frames/{name}]") for t, name in frames]
    # Chapter titles come from the post, so they are flattened to one line like the description is quoted.
    events += [(c["start_time"], -1, f"### {ts(c['start_time'])} {' '.join(str(c.get('title') or '').split())}")
               for c in meta.get("chapters") or ()]
    for _, _, text in sorted(events, key=lambda e: (e[0], e[1])):
        lines.append(text)
        lines.append("")
    if not segs:
        lines.append("_No speech detected. The content is in the frames (on-screen text, visuals)._")
    (run_dir / "video.md").write_text("\n".join(lines), encoding="utf-8")


def zoom_times(spans, every):
    """Frame times for "MM:SS-MM:SS,MM:SS-MM:SS": one every `every` s in each span, overlapping spans joined."""
    secs = lambda s: sum(float(x) * 60 ** i for i, x in enumerate(reversed(s.split(":"))))
    parsed = []
    for span in (s.strip() for s in spans.split(",")):
        try:
            start, end = (secs(x) for x in span.split("-"))
        except ValueError:
            sys.exit(f"--zoom wants MM:SS-MM:SS, got: {span}")
        if end < start:
            sys.exit(f"--zoom span ends before it starts: {span}")
        parsed.append((start, end))
    joined = []
    for start, end in sorted(parsed):
        if joined and start <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])
    return [start + i * every for start, end in joined for i in range(int((end - start) / every) + 1)]


def zoom(run_dir, spans, every):
    """Extra frames for stretches of an earlier run (on-screen lists, code, settings)."""
    times = zoom_times(spans, every)
    run_dir = Path(run_dir).resolve()
    dl = run_dir / "download"
    video = next((p for p in dl.iterdir() if p.suffix in VIDEO_EXT), None) if dl.is_dir() else None
    if video is None and (run_dir / "source.txt").is_file():  # local-file run: the original file
        video = Path((run_dir / "source.txt").read_text(encoding="utf-8").strip())
    if video is None or not video.is_file():
        sys.exit(f"no video for this run (moved or deleted?): {run_dir}")
    for _, name in extract_frames(video, run_dir, times, prefix="zoom-"):
        print(f"frames/{name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="URL (YouTube, Instagram, TikTok, ...) or local video file")
    ap.add_argument("--model", default=None,
                    help="Whisper model: tiny, base, small, medium, large-v3 (default: small for English, large-v3 otherwise)")
    ap.add_argument("--language", default=None, help="spoken language code, e.g. el, when detection guesses wrong")
    ap.add_argument("--max-frames", type=int, default=None, help="most screenshots to keep (default: 20, or 60 with --dense)")
    ap.add_argument("--dense", action="store_true", help="more screenshots, and keep ones where only the text changed")
    ap.add_argument("--scene", type=float, default=0.3, help="scene-change threshold (lower = more frames)")
    ap.add_argument("--cookies-from-browser", default=None, help="e.g. firefox, for logged-in-only posts")
    ap.add_argument("--zoom", default=None, help="with a run folder as source: extra frames for MM:SS-MM:SS, several separated by commas")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between --zoom frames")
    a = ap.parse_args()
    if a.max_frames is not None and a.max_frames < 1:
        ap.error("--max-frames must be at least 1")

    if a.zoom:
        return zoom(a.source, a.zoom, a.every)

    t0 = time.time()
    kind, source = resolve_source(a.source)
    run_dir = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{run_name(str(source))}"
    run_dir.mkdir(parents=True)

    if kind == "url":
        video, meta = download(source, run_dir, a.cookies_from_browser)
    else:
        video = source
        meta = {"source": str(video), "title": video.stem}
        (run_dir / "source.txt").write_text(str(video), encoding="utf-8")  # so --zoom finds it later

    duration = duration_of(video)
    segs, language, whisper = ([], None, "-")
    if meta.get("subtitles"):
        language, segs = meta["subtitles"][0], parse_vtt(meta["subtitles"][1])
        if segs:
            meta["speech"] = "subtitles"
    if not segs and has_audio(video):
        segs, language, whisper = transcribe(video, a.model, hint_for(meta), a.language)
    thumb, is_face = thumbnails(video), face_check(video)
    cuts = scene_times(video, a.scene)
    if thumb:
        cuts = merge_cuts(cuts, drift_cuts(thumb, duration, is_face))
    max_frames, similar = frame_settings(a.dense, a.max_frames)
    times = choose_times(duration, cuts, max_frames, meta.get("chapters") or (), thumb, is_face, similar)
    frames = extract_frames(video, run_dir, times)
    write_markdown(run_dir, meta, duration, language, segs, frames, {t for t, _ in frames if is_face and is_face(t)})

    words = sum(len(s["text"].split()) for s in segs)
    print(f"RUN_DIR={run_dir}")
    speech = "speech=creator-subtitles" if meta.get("speech") == "subtitles" else f"whisper={whisper}"
    print(f"duration={ts(duration)} words={words} frames={len(frames)} lang={language} {speech} took={time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
