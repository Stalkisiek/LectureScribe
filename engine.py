"""Local WASAPI capture and disk-backed transcription. No Qt in worker threads."""
import os
import queue
import re
import sys
import threading
import time
import traceback
import wave
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import numpy as np
import pyaudiowpatch as pa
import soxr
import layout
from sentences import Sentences

ROOT = Path(__file__).resolve().parent
LIBRARY = ROOT / "Lectures"
MODEL = ROOT / "models" / "turbo"
RATE = 16000
DLLS = []
for dll in (Path(sys.prefix) / "Lib/site-packages/nvidia").glob("*/bin"):
    DLLS.append(os.add_dll_directory(str(dll)))
    os.environ["PATH"] = str(dll) + os.pathsep + os.environ["PATH"]
os.environ["HF_HUB_OFFLINE"] = "1"


def stamp(seconds):
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h:02}:{m:02}:{s:02}"


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(" .")[:60].rstrip(' .')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?', name):
        name = "_" + name
    return name or "General"


def subject_folder(subject, location=""):
    raw = location.strip().strip('"')
    if not raw:
        return LIBRARY / safe_name(subject)
    if raw.lower().startswith("file:"):
        url = urlparse(raw)
        raw = url2pathname(("//" + url.netloc if url.netloc else "") + url.path)
    folder = Path(os.path.expandvars(raw)).expanduser()
    if not folder.is_absolute():
        raise ValueError("Wklej pełną ścieżkę folderu z Eksploratora lub wybierz go z dysku.")
    if not folder.is_dir():
        raise ValueError("Folder przedmiotu jest niedostępny. Sprawdź ścieżkę lub połączenie z dyskiem.")
    return folder


def folder_for(subject, title, location=""):
    parent = subject_folder(subject, location)
    name = title.strip() or datetime.now().strftime("%Y-%m-%d %H.%M.%S") + " - Lecture"
    if name != safe_name(name):
        raise ValueError("Wpisz poprawną nazwę jednego podfolderu bez znaków specjalnych ani ścieżki.")
    for i in range(1000):
        dest = parent / (name if not i else f"{name} ({i})")
        try:
            dest.mkdir(parents=not location.strip())
        except FileExistsError:
            continue
        (dest / layout.WORKING).mkdir()
        return dest
    raise FileExistsError(name)


def outputs():
    with pa.PyAudio() as p:
        devices = list(p.get_loopback_device_info_generator())
        try:
            default = p.get_default_wasapi_loopback()["index"]
            devices.sort(key=lambda d: d["index"] != default)
        except (OSError, LookupError, AttributeError):
            pass
        return devices


class Capture:
    """One persistent stream. Commit every block to WAV before ASR can read it."""
    def __init__(self, path, device, notify):
        self.path, self.device, self.notify = path, device, notify
        self.end = threading.Event()
        self.closed = threading.Event()
        self.frames = 0
        self.level = 0
        self.last_activity = time.monotonic()
        self.started = None
        self.drops = 0
        self.blocks = queue.Queue(maxsize=600)

    def callback(self, data, count, timing, flags):
        if flags & pa.paInputOverflow:
            self.drops += 1
        try:
            self.blocks.put_nowait((time.monotonic(), data))
        except queue.Full:
            self.drops += 1
        return None, pa.paContinue

    def commit(self, file, samples):
        if not len(samples):
            return
        file.writeframes(samples.astype("<i2", copy=False).tobytes())
        self.frames += len(samples)
        self.level = int(np.max(np.abs(samples.astype(np.int32))))
        if self.level > 180:
            self.last_activity = time.monotonic()

    def record(self):
        try:
            d = self.device
            channels = int(d['maxInputChannels'])
            rate = int(d['defaultSampleRate'])
            resample = soxr.ResampleStream(rate, RATE, 1, dtype="float32")
            with pa.PyAudio() as p:
                now = p.get_device_info_by_index(d["index"])
                if now["name"] != d["name"] or not now.get("isLoopbackDevice"):
                    raise RuntimeError("Urządzenie zmieniło się. Odśwież listę wyjść.")
                stream = p.open(format=pa.paFloat32, channels=channels, rate=rate,
                                input=True, input_device_index=d["index"], start=False,
                                frames_per_buffer=rate // 10, stream_callback=self.callback)
                try:
                    with wave.open(str(self.path), "wb") as file:
                        file.setparams((1, 2, RATE, 0, "NONE", "NONE"))
                        stream.start_stream()
                        self.started = time.monotonic()
                        self.notify("started", None)
                        while not self.end.is_set():
                            try:
                                block = self.blocks.get(timeout=.18)
                            except queue.Empty:
                                if not stream.is_active():
                                    raise RuntimeError("Przerwano połączenie z wyjściem audio.")
                                # Some WASAPI drivers send nothing when playback is idle.
                                self.pad(file, time.monotonic() - .25)
                                self.level = 0
                            else:
                                self.consume(file, resample, channels, rate, block)
                        stopped = time.monotonic()
                        stream.stop_stream()
                        while not self.blocks.empty():
                            self.consume(file, resample, channels, rate, self.blocks.get_nowait())
                        self.pcm(file, resample.resample_chunk(np.empty(0, np.float32), last=True))
                        self.pad(file, stopped, threshold=0)
                finally:
                    stream.close()
        except Exception as exc:
            self.notify("capture_error", str(exc))
            traceback.print_exc()
        finally:
            self.closed.set()

    def pad(self, file, until, threshold=.18):
        gap = int((until - self.started) * RATE) - self.frames
        if gap > RATE * threshold:
            while gap > 0:
                self.commit(file, np.zeros(min(gap, RATE), dtype=np.int16))
                gap -= RATE

    def pcm(self, file, samples):
        self.commit(file, (np.clip(samples, -1, 1) * 32767).astype("<i2"))

    def consume(self, file, resample, channels, rate, block):
        arrival, data = block
        mono = np.frombuffer(data, np.float32).reshape(-1, channels).mean(axis=1)
        self.pad(file, arrival - len(mono) / rate)
        self.pcm(file, resample.resample_chunk(mono))


class Recognizer:
    def __init__(self):
        self.model = None
        self.mode = ""

    def load(self, cpu=False):
        from faster_whisper import WhisperModel
        mode = "CPU" if cpu else "GPU"
        if self.model is None or self.mode != mode:
            self.model = WhisperModel(str(MODEL), device="cpu" if cpu else "cuda",
                                      compute_type="int8" if cpu else "float16",
                                      cpu_threads=8, local_files_only=True)
            self.mode = mode

    def decode(self, audio, language):
        if not len(audio) or np.max(np.abs(audio)) < .001:
            return []
        parts, _ = self.model.transcribe(
            audio, language=language, beam_size=4, condition_on_previous_text=False,
            vad_filter=True, vad_parameters=dict(min_silence_duration_ms=400,
                                                min_speech_duration_ms=120,
                                                speech_pad_ms=220),
            word_timestamps=True, temperature=0.0)
        return list(parts)


def boundary(audio):
    """Prefer a pause after six seconds, with a hard upper bound at ten."""
    if len(audio) < RATE * 6:
        return None
    size = RATE // 50
    blocks = audio[:len(audio) // size * size].reshape(-1, size)
    power = np.sqrt(np.mean(blocks ** 2, axis=1))
    silent = power < max(.002, min(.01, np.percentile(power, 80) * .075))
    runs = np.flatnonzero(np.convolve(silent.astype(int), np.ones(14), 'valid') == 14)
    valid = runs[runs >= 5.5 * 50]
    if len(valid):
        return (int(valid[0]) + 7) * size, True
    if len(audio) >= RATE * 10:
        return (400 + int(np.argmin(power[400:500]))) * size, False
    return None


def transcribe(source, dest, recognizer, language, notify):
    done = 0
    after_pause = True
    try:
        try:
            recognizer.load(cpu=recognizer.mode == "CPU")
        except Exception:
            traceback.print_exc()
            recognizer.load(cpu=True)
        notify("ready", recognizer.mode)
        sentences = Sentences()
        with (dest / layout.TEXT).open("wb") as out:
            out.write(b"\xef\xbb\xbf")
            def publish(lines):
                for t, text in lines:
                    out.write(f"[{stamp(t)}] {text}\n".encode())
                    notify("line", (t, text))
                position = out.tell()
                if sentences.text:
                    out.write(f"[{stamp(sentences.start)}] {sentences.text}\n".encode())
                out.truncate()
                out.flush()
                out.seek(position)
                notify("draft", sentences.draft())

            while True:
                closed = source.closed.is_set()
                available = source.frames - done
                if closed and available <= 0:
                    break
                if available < RATE * 6 and not closed:
                    time.sleep(.16)
                    continue
                context = 0 if after_pause else min(done, int(1.5 * RATE))
                with open(source.path, "rb") as wav:
                    wav.seek(44 + 2 * (done - context))
                    data = wav.read(2 * (context + min(available, RATE * 10)))
                audio = np.frombuffer(data, "<i2").astype(np.float32) / 32768
                tail = closed and available <= RATE * 10
                split = (available, True) if tail else boundary(audio[context:])
                if not split:
                    time.sleep(.16)
                    continue
                cut, after_pause = split
                notify("decoding", True)
                try:
                    parts = recognizer.decode(audio[:context + cut], language)
                except RuntimeError:
                    if recognizer.mode != "GPU":
                        raise
                    traceback.print_exc()
                    recognizer.load(cpu=True)
                    notify("ready", recognizer.mode)
                    parts = recognizer.decode(audio[:context + cut], language)
                complete = []
                heard = []
                for part in parts:
                    words = [w for w in part.words or () if (w.start + w.end) * RATE / 2 >= context]
                    if part.words and not words:
                        continue
                    tokens = [(w.start, w.word) for w in words] if words else [(part.start, part.text)]
                    for start, piece in tokens:
                        heard.append(piece.strip())
                        t = max(done, done - context + start * RATE) / RATE
                        complete.extend(sentences.append(float(t), piece))
                publish(complete)
                if heard:
                    notify("speech", " ".join(heard))
                done += cut
                notify("progress", done)
            if sentences.text:
                publish([sentences.finish()])
        notify("finished", None)
    except Exception as exc:
        traceback.print_exc()
        notify("asr_error", str(exc))


def load_audio(path, dest, notify):
    """Import an existing file into the same normalized PCM format as live capture."""
    try:
        import av
        with av.open(str(path)) as container, wave.open(str(dest), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                for block in resampler.resample(frame):
                    wav.writeframesraw(block.to_ndarray().tobytes())
            for block in resampler.resample(None):
                wav.writeframesraw(block.to_ndarray().tobytes())
            count = wav.tell()
            if not count:
                raise ValueError("Brak ścieżki audio.")
        notify("imported", count)
    except Exception as exc:
        traceback.print_exc()
        notify("import_error", str(exc))


def launch(fn, *args):
    thread = threading.Thread(target=fn, args=args, daemon=True)
    thread.start()
    return thread
