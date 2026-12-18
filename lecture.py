"""Reopen completed Studia sessions and join a continuation without writing into live files."""
import ctypes
from ctypes import wintypes as wt
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

import av
import imageio_ffmpeg

from engine import RATE, stamp
import materials
from sentences import records, grouped
from screen_video import FPS
from layout import (AUDIO, DOC, LEGACY, LOCK, MARKS, META, OUTPUTS, PARTS, SLIDES,
                    TEXT, VIDEO, WORKING, existing, is_legacy)


def ensure_closed(path):
    # Reject writers, including the original recorder which predates the lock file.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    open_file.restype = wt.HANDLE
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ValueError(f"Plik {path.name} jest zajęty. Zakończ nagranie i poczekaj na zapis wykładu.")
    kernel.CloseHandle(handle)


def audio_frames(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE,1,2):
            raise ValueError("Obsługiwane są nagrania WAV z aplikacji Studia.")
        if wav.getnframes() == 0:
            raise ValueError("Nagranie jest puste.")
        return wav.getnframes()


def fingerprint(root):
    return tuple((f.relative_to(root), f.stat().st_size, f.stat().st_mtime_ns)
                 for name in OUTPUTS if (f := existing(root, name)).is_file())


@dataclass
class History:
    root: Path
    frames: int
    subject: str
    title: str
    events: list
    signature: tuple
    issues: list
    lock: object = None

    def start_part(self):
        import msvcrt
        (self.root / WORKING).mkdir(exist_ok=True)
        lock = (self.root / LOCK).open("a+b")
        try:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("Ten wykład jest już kontynuowany w innym oknie.") from exc
            self.check()
            if is_legacy(self.root) and (self.root / LEGACY[LOCK]).exists():
                ensure_closed(self.root / LEGACY[LOCK])
            parts = self.root / PARTS
            parts.mkdir(exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y-%m-%d_%H-%M-%S_"), dir=parts))
            part = directory / "Continuation"
            (part / WORKING).mkdir(parents=True)
            self.lock = lock
            return part
        except Exception:
            lock.close()
            raise

    def check(self):
        if self.signature != fingerprint(self.root):
            raise ValueError("Pliki wykładu zmieniły się. Wybierz folder ponownie.")

    def unlock(self):
        if self.lock:
            self.lock.close()
            self.lock = None


def read_history(root):
    root = Path(root)
    audio, text, video, doc, meta_file, marks, slides = (
        existing(root, name) for name in (AUDIO, TEXT, VIDEO, DOC, META, MARKS, SLIDES))
    if not audio.is_file() or not text.is_file():
        raise ValueError("Wybierz folder wykładu z transkrypcją i nagraniem.")
    for path in (audio, text, video):
        if path.exists():
            ensure_closed(path)
    if not doc.is_file():
        raise ValueError("Brak końcowego dokumentu Word. Zaczekaj na zakończenie zapisu.")
    signature = fingerprint(root)
    frames = audio_frames(audio)
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
    lines = list(records(text))
    if not meta.get("sentences"):
        lines = list(grouped(lines))
    events = [(t, "line", text) for t, text in lines]
    slide_path = re.escape(slides.relative_to(root).as_posix()) + r"/\d+_\d+-\d+-\d+\.jpg"
    for t, item in records(marks):
        if re.fullmatch(slide_path, item) and (root / item).is_file():
            events.append((t, "slide", root / item))
        else:
            events.append((t, "mark", item))
    events.sort(key=lambda event: event[0])
    return History(root, frames, meta.get("subject", root.parent.name), meta.get("title", root.name),
                   events, signature, meta.get("issues", []))


def join_audio(files, output):
    with wave.open(str(output), "wb") as target:
        target.setparams((1, 2, RATE, 0, "NONE", "NONE"))
        for path in files:
            count = audio_frames(path)
            with wave.open(str(path), "rb") as src:
                while count:
                    block = src.readframes(min(count, RATE*20))
                    if not block:
                        raise ValueError("Niepełne dane audio. Zachowano obie części osobno.")
                    target.writeframesraw(block)
                    count -= len(block)//2


def ffmpeg(*args):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", *map(str,args)],
                   check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def join_video(folders, result):
    clips = [existing(folder, VIDEO) for folder in folders]
    shapes = []
    for path in clips:
        if path.is_file():
            with av.open(str(path)) as clip:
                track = clip.streams.video[0].codec_context
                shapes.append((track.width, track.height))
        else:
            shapes.append(None)
    if not any(shapes):
        return
    (result / VIDEO).parent.mkdir()
    width, height = next(item for item in shapes if item)
    manifest = []
    for i, (path, shape) in enumerate(zip(clips, shapes)):
        seconds = audio_frames(existing(folders[i], AUDIO)) / RATE
        # Concat needs equal time bases and stream layouts. Removing AAC before
        # concatenation also avoids its encoder delay shifting the video clock.
        normalized = result / f"part{i}.mp4"
        if shape == (width, height):
            ffmpeg("-i", path, "-an", "-c:v", "copy", "-video_track_timescale", 16000, normalized)
        else:
            if shape is None:
                inputs = ["-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={FPS}"]
            else:
                inputs = ["-i", path, "-vf",
                          f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"]
            ffmpeg(*inputs, "-t", seconds, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                   "-preset", "veryfast", "-tune", "zerolatency", "-crf", "18",
                   "-video_track_timescale", 16000, normalized)
        manifest.extend([f"file '{normalized.name}'", f"duration {seconds:.6f}"])
    listing = result / "video.txt"
    listing.write_text("\n".join(manifest)+"\n", encoding="utf-8")
    ffmpeg("-f", "concat", "-i", listing, "-i", result / AUDIO,
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
           "-b:a", "80k", "-movflags", "+faststart", result / VIDEO)


def publish(root, result, backup, slides):
    """Publish completed outputs together, restoring the previous layout on failure."""
    backup.mkdir()
    legacy = is_legacy(root)
    files = [Path(name) for name in OUTPUTS if (result / name).is_file()]
    for rel in files:
        (root / rel).parent.mkdir(exist_ok=True)
        if (root / rel).exists():
            if legacy:
                raise FileExistsError(root / rel)
            (backup / rel).parent.mkdir(exist_ok=True)
            shutil.copy2(root / rel, backup / rel)
    installed = []
    archived = []
    try:
        for slide in slides:
            target = root / SLIDES / slide.name
            target.parent.mkdir(exist_ok=True)
            with slide.open("rb") as src, target.open("xb") as dst:
                installed.append(target.relative_to(root))
                shutil.copyfileobj(src, dst)
        for rel in files:
            os.replace(result / rel, root / rel)
            installed.append(rel)
        if legacy:
            # Keep the entire old set, including its original slide references.
            for name in LEGACY.values():
                if (root / name).exists():
                    (root / name).rename(backup / name)
                    archived.append(name)
    except Exception:
        for name in reversed(archived):
            (backup / name).rename(root / name)
        for rel in reversed(installed):
            if (backup / rel).is_file():
                shutil.copy2(backup / rel, root / rel)
            else:
                (root / rel).unlink(missing_ok=True)
        raise


def merge(history, part, events, issues):
    history.check()
    root = history.root
    slides = []
    with tempfile.TemporaryDirectory(dir=part.parent) as temp:
        result = Path(temp)
        (result / WORKING).mkdir()
        join_audio([existing(root, AUDIO), part / AUDIO], result / AUDIO)
        join_video([root, part], result)
        lines, marks = [], []
        for t, kind, value in sorted(events,key=lambda item:item[0]):
            if kind == "slide":
                if value.parent != root / SLIDES:
                    slides.append(value)
                value = f"{SLIDES}/{value.name}"
            (lines if kind == "line" else marks).append(f"[{stamp(t)}] {value}\n")
        (result / TEXT).write_text("".join(lines), encoding="utf-8-sig")
        (result / MARKS).write_text("".join(marks), encoding="utf-8")
        duration = audio_frames(result / AUDIO) / RATE
        materials.export(result, history.subject, history.title, events, duration, issues,
                         date=datetime.fromtimestamp(root.stat().st_ctime).date())
        history.check()
        publish(root, result, part.parent / "Before", slides)
