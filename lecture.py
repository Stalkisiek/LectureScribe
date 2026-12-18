"""Reopen completed LectureScribe sessions and join a continuation without writing into live files."""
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
from zipfile import ZipFile

import av
import imageio_ffmpeg

from engine import RATE, stamp
import materials
from sentences import records, grouped
from screen_video import FPS
from layout import (AUDIO, DOC, LEGACY, LOCK, MARKS, META, OLD_LOCK, OLD_PARTS, OUTPUTS, PROMPT, SCREEN,
                    SLIDES, TEXT, VIDEO, WORKING, existing, is_legacy)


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
            raise ValueError("Obsługiwane są nagrania WAV z aplikacji LectureScribe.")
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
    metadata: dict
    lock: object = None
    pending: Path = None

    @property
    def next_reset(self):
        return 1 + sum(kind == "reset" for _, kind, _ in self.events)

    def reset_event(self):
        return self.frames / RATE, "reset", f"-after reset #{self.next_reset}-"

    def start_part(self):
        import msvcrt
        (self.root / WORKING).mkdir(exist_ok=True)
        # Older versions may be recording into the same lecture.
        path = self.root / OLD_LOCK
        lock = (path if path.exists() else self.root / LOCK).open("a+b")
        try:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("Ten wykład jest już kontynuowany w innym oknie.") from exc
            self.check()
            if is_legacy(self.root) and (self.root / LEGACY[LOCK]).exists():
                ensure_closed(self.root / LEGACY[LOCK])
            self.pending = Path(tempfile.mkdtemp(prefix=".resume-", dir=self.root / WORKING))
            (self.pending / WORKING).mkdir()
            self.lock = lock
            return self.pending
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
        if self.pending and not any(p.is_file() for p in self.pending.rglob("*")):
            shutil.rmtree(self.pending, ignore_errors=True)


def previous_resets(root, frames):
    """Only trust completed old merges whose WAV durations match the current timeline."""
    parts = existing(root, OLD_PARTS)
    offsets = []
    if parts.is_dir():
        for directory in sorted(parts.iterdir(), reverse=True):
            for before, after in (("Before", "Continuation"), ("Przed", "Dogrywka")):
                first = existing(directory / before, AUDIO)
                second = existing(directory / after, AUDIO)
                if first.is_file() and second.is_file():
                    try:
                        start, length = audio_frames(first), audio_frames(second)
                    except (OSError, EOFError, ValueError, wave.Error):
                        continue
                    if start + length == frames:
                        offsets.append(start / RATE)
                        frames = start
                        break
    return offsets[::-1]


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
    events = [(t, "reset" if re.fullmatch(r"-after reset #\d+-", text) else "line", text)
              for t, text in lines]
    if not any(kind == "reset" for _, kind, _ in events):
        for number, offset in enumerate(previous_resets(root, frames), 1):
            # Old files stored integer seconds, including the first word after a restart.
            index = next((i for i, row in enumerate(events) if row[0] >= int(offset)), len(events))
            events.insert(index, (int(offset), "reset", f"-after reset #{number}-"))
    slide_path = re.escape(slides.relative_to(root).as_posix()) + r"/\d+_\d+-\d+-\d+\.jpg"
    for t, item in records(marks):
        if re.fullmatch(r"-after reset #\d+-", item):
            continue  # The same boundary is already in the transcript.
        if re.fullmatch(slide_path, item) and (root / item).is_file():
            events.append((t, "slide", root / item))
        else:
            events.append((t, "mark", item))
    events.sort(key=lambda event: event[0])
    return History(root, frames, meta.get("subject", root.parent.name), meta.get("title", root.name),
                   events, signature, meta.get("issues", []), meta)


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


def numbered(root, relative, number):
    """Choose a free filename without overwriting an earlier recovery."""
    path = Path(relative)
    while True:
        candidate = path.with_name(f"{path.stem} #{number}{path.suffix}")
        if not (root / candidate).exists():
            return candidate
        number += 1


def publish(root, result, backup, slides, extras=(), upgrade=False):
    """Move staged files into place and reverse every move if the save fails."""
    backup.mkdir()
    legacy = is_legacy(root)
    old_slides = existing(root, SLIDES)
    files = [Path(name) for name in OUTPUTS if (result / name).is_file()]
    moves = []

    def move(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            raise FileExistsError(dst)
        src.rename(dst)
        moves.append((src, dst))

    try:
        if old_slides != root / SLIDES and old_slides.is_dir():
            move(old_slides, root / SLIDES)
        for slide in slides:
            move(slide, root / SLIDES / slide.name)
        for src, relative in extras:
            move(src, root / relative)
        for rel in files:
            dest = root / rel
            dest.parent.mkdir(exist_ok=True)
            if dest.exists():
                if legacy:
                    raise FileExistsError(dest)
                move(dest, backup / rel)
            os.replace(result / rel, dest)
            moves.append((result / rel, dest))
        if legacy:
            for name in (*OUTPUTS, LOCK):
                old = root / LEGACY[name]
                if old.is_file():
                    move(old, backup / old.name)
            if (root / LEGACY[SCREEN]).is_file():
                move(root / LEGACY[SCREEN], root / SCREEN)
        # Pre-upgrade snapshots may contain original edits and unmerged recordings.
        old_parts = root / (LEGACY[OLD_PARTS] if legacy else OLD_PARTS)
        if upgrade or old_parts.is_dir():
            archive = backup / "History.zip"
            with ZipFile(archive, "x") as output:
                for path in old_parts.rglob("*"):
                    if path.is_file():
                        output.write(path, path.relative_to(old_parts))
                for name in (TEXT, DOC, PROMPT, MARKS, META):
                    path = backup / (LEGACY[name] if legacy else name)
                    if path.is_file():
                        output.write(path, path.name)
            move(archive, root / numbered(root, "Working/History.zip", 1))
            if old_parts.is_dir():
                move(old_parts, backup / "history")
    except Exception:
        for src, dst in reversed(moves):
            dst.rename(src)
        raise


def write_timeline(result, events, history=None):
    lines, marks = [], []
    if history and "resets" in history.metadata:
        # Preserve free-form edits, including lines with no timestamp.
        for name, rows in ((TEXT, lines), (MARKS, marks)):
            path = history.root / name
            if path.exists():
                content = path.read_text(encoding="utf-8-sig")
                rows.append(content + ("\n" if content and not content.endswith("\n") else ""))
        events = events[len(history.events):]
    for t, kind, value in sorted(events, key=lambda item: item[0]):
        if kind == "slide":
            value = f"{SLIDES}/{value.name}"
        row = f"[{stamp(t)}] {value}\n"
        if kind in ("line", "reset"):
            lines.append(row)
        if kind != "line":
            marks.append(row)
    (result / TEXT).write_text("".join(lines), encoding="utf-8-sig")
    (result / MARKS).write_text("".join(marks), encoding="utf-8")


def recover(history, part):
    """Keep unmergeable files next to their peers, even if a document is locked."""
    root = history.root
    number = history.next_reset + 1
    for name in (AUDIO, TEXT, MARKS, VIDEO, SCREEN):
        source = part / name
        if source.is_file():
            target = Path({TEXT: "Working/Transcript.txt", SCREEN: "Video/Screen.mkv"}.get(name, name))
            destination = root / numbered(root, target, number)
            destination.parent.mkdir(exist_ok=True)
            source.rename(destination)
    for slide in (part / SLIDES).glob("*.jpg"):
        target = root / SLIDES / slide.name
        target.parent.mkdir(exist_ok=True)
        if target.exists():
            target = root / numbered(root, SLIDES + "/" + slide.name, number)
        slide.rename(target)


def merge(history, part, events, issues):
    history.check()
    root = history.root
    reset = history.reset_event()
    boundary = len(history.events)
    events = list(events)
    if events[boundary:boundary+1] != [reset]:
        events.insert(boundary, reset)
    number = history.next_reset + 1
    slides = [value for _, kind, value in events if kind == "slide" and value.parent == part / SLIDES]
    extras = []
    with tempfile.TemporaryDirectory(dir=part, ignore_cleanup_errors=True) as temp:
        result = Path(temp)
        (result / WORKING).mkdir()
        join_audio([existing(root, AUDIO), part / AUDIO], result / AUDIO)
        try:
            if any((root / "Video").glob("Lecture #*.mp4")):
                # The main video no longer spans the whole audio timeline.
                if (part / VIDEO).is_file():
                    raise ValueError("Video timeline already split")
            else:
                join_video([root, part], result)
        except (OSError, ValueError, IndexError, subprocess.CalledProcessError):
            (result / VIDEO).unlink(missing_ok=True)
            if (part / VIDEO).is_file():
                target = numbered(root, VIDEO, number)
                extras.append((part / VIDEO, target))
                issues.append(f"Video saved separately in {target.as_posix()}.")
            else:
                issues.append("The video does not cover the full recording.")
            if is_legacy(root) and existing(root, VIDEO).is_file():
                (result / VIDEO).parent.mkdir(exist_ok=True)
                shutil.copy2(existing(root, VIDEO), result / VIDEO)
        if (part / SCREEN).is_file():
            extras.append((part / SCREEN, numbered(root, "Video/Screen.mkv", number)))
        write_timeline(result, events, history)
        duration = audio_frames(result / AUDIO) / RATE
        materials.export(result, history.subject, history.title, events, duration, issues,
                         date=datetime.fromtimestamp(root.stat().st_ctime).date(), history=history)
        history.check()
        backup = part / ".rollback"
        publish(root, result, backup, slides, extras, upgrade="resets" not in history.metadata)
        shutil.rmtree(backup, ignore_errors=True)
    if part == history.pending:
        shutil.rmtree(part, ignore_errors=True)
