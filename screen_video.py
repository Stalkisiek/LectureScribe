"""Encode only the window selected by the user. Use capture times, not frame counts."""
from fractions import Fraction
import queue
import subprocess
import traceback

import av
import imageio_ffmpeg
from PIL import ImageOps

from engine import launch
import layout

FPS = 8


class ScreenVideo:
    def __init__(self, dest):
        self.temp = dest / layout.SCREEN
        self.audio = dest / layout.AUDIO
        self.output = dest / layout.VIDEO
        self.temp.parent.mkdir(exist_ok=True)
        self.frames = queue.Queue(maxsize=6)
        self.error = None
        self.skipped = 0
        self.thread = launch(self.encode)

    def push(self, seconds, image):
        if self.error:
            raise RuntimeError(self.error)
        try:
            self.frames.put_nowait((seconds, image))
        except queue.Full:
            self.skipped += 1

    def encode(self):
        try:
            with av.open(str(self.temp), "w") as out:
                stream = out.add_stream("libx264", rate=FPS)
                codec = stream.cctx
                codec.pix_fmt = "yuv420p"
                codec.options = {"preset": "veryfast", "crf": "18", "tune": "zerolatency"}
                codec.time_base = Fraction(1, 1000)
                last = -1
                while True:
                    item = self.frames.get()
                    if item is None:
                        break
                    seconds, image = item
                    if last < 0:
                        codec.width = image.width // 2 * 2
                        codec.height = image.height // 2 * 2
                    if image.size != (codec.width, codec.height):
                        # Preserve proportions when the window changes shape.
                        image = ImageOps.pad(image, (codec.width, codec.height), color="black")
                    frame = av.VideoFrame.from_image(image)
                    frame = frame.reformat(codec.width, codec.height, format="yuv420p")
                    last = max(last + 1, round(1000 * seconds)) if last >= 0 else 0
                    frame.pts = last
                    frame.time_base = Fraction(1, 1000)
                    for packet in stream.encode(frame):
                        out.mux(packet)
                if last < 0:
                    raise RuntimeError("Brak klatek obrazu.")
                for packet in stream.encode():
                    out.mux(packet)
        except Exception as exc:
            self.error = str(exc)
            traceback.print_exc()

    def finish(self):
        while self.thread.is_alive():
            try:
                self.frames.put(None, timeout=.2)
                break
            except queue.Full:
                continue
        self.thread.join()
        if self.error:
            raise RuntimeError(self.error)
        self.output.parent.mkdir(exist_ok=True)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error",
                        "-i", str(self.temp), "-i", str(self.audio),
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "80k", "-movflags", "+faststart", str(self.output)],
                       check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.temp.unlink()
