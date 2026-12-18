"""Synthetic signals and a test window. No system audio or desktop capture."""
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import av
import numpy as np
from PIL import Image
from docx import Document

import engine as e
import materials
from screen_video import ScreenVideo


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)

    def test_upgrade_local_files(self):
        import lecturescribe as s
        (self.dest / "Studia.ini").write_text("interface=pl")
        (self.dest / "Studia.log").write_text("older log")
        with (self.dest / "Studia.log").open("a"):
            with (self.dest / "Studia.ini").open("r"):
                self.assertEqual(s.migrate_local_files(self.dest), self.dest / "Studia.ini")
            self.assertEqual(s.migrate_local_files(self.dest), self.dest / "LectureScribe.ini")
        self.assertEqual((self.dest / "LectureScribe.ini").read_text(), "interface=pl")
        (self.dest / "Studia.ini").write_text("old settings")
        s.migrate_local_files(self.dest)
        self.assertEqual((self.dest / "LectureScribe.log").read_text(), "older log")
        self.assertEqual((self.dest / "LectureScribe.ini").read_text(), "interface=pl")

    def test_default_and_legacy_course_folders(self):
        import lecturescribe as s
        app = s.QApplication.instance() or s.QApplication([])
        old = self.dest / "Wyklady" / "Fizyka"
        old.mkdir(parents=True)
        settings = s.QSettings(str(self.dest/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(e, "LIBRARY", self.dest / "Lectures"), patch.object(e, "outputs", return_value=[]), \
                patch.object(s, "QSettings", return_value=settings):
            w = s.Window()
            w.subject.setCurrentText("Fizyka")
            self.assertEqual(Path(w.location.text()), old)
            folder = e.folder_for("", "")
            self.assertEqual(folder.parent, self.dest / "Lectures/General")
            self.assertTrue(folder.name.endswith(" - Lecture"))
            self.assertTrue((folder / "Working").is_dir())
            w.close()

    def test_subject_folders(self):
        import lecturescribe as s
        app = s.QApplication.instance() or s.QApplication([])
        source = self.dest / "OneDrive - Courses" / "Fizyka"
        source.mkdir(parents=True)
        settings = s.QSettings(str(self.dest/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(s,"QSettings",return_value=settings), patch.object(e,"outputs",return_value=[]):
            w = s.Window()
            w.subject.setCurrentText("Fizyka")
            w.location.setText(source.as_uri())
            w.remember_subject()
            w.close()
            w = s.Window()
            w.subject.setCurrentText("Fizyka")
            self.assertEqual(Path(w.location.text()),source)
            w.subject.setCurrentText("Inny")
            self.assertEqual(w.location.text(),"")
            w.subject.setCurrentText("Fizyka")
            title = "Wykład 04 – Dynamika"
            first = e.folder_for("Fizyka",title,w.location.text())
            self.assertEqual(first,source / title)
            self.assertEqual(e.folder_for("Fizyka",title,w.location.text()),source / (title+" (1)"))
            for name in ("..", "../outside", "A/B", "C:\\test", "CON"):
                with self.assertRaises(ValueError):
                    e.folder_for("Fizyka",name,w.location.text())
            with self.assertRaises(ValueError):
                e.folder_for("Fizyka",title,str(self.dest / "missing"))
            w.close()

    @unittest.skipUnless(os.getenv("LECTURESCRIBE_WINDOW_TEST"), "Requires interactive Windows desktop")
    def test_native_preview(self):
        import lecturescribe as s
        app = s.QApplication.instance() or s.QApplication([])
        w = s.Window()
        target = s.QWidget()
        cover = s.QWidget()
        for win, color in [(target, "#12bc97"), (cover, "#d0661a")]:
            win.setAttribute(s.Qt.WidgetAttribute.WA_ShowWithoutActivating)
            win.setWindowTitle("LectureScribe test window")
            win.setGeometry(60, 130, 400, 245)
            win.setStyleSheet("background:" + color)
            win.show()
            app.processEvents()
        try:
            handle = s.window_source.Target(int(target.winId()), os.getpid(), "Test")
            w.picker.addItem("Test", handle)
            w.picker.setCurrentIndex(1)
            w.picker.activated.emit(1)
            def wait_for(condition):
                start = time.monotonic()
                while time.monotonic() - start < 5:
                    app.processEvents()
                    if condition():
                        return
                    time.sleep(.025)
                self.fail(w.status_label.text())
            wait_for(lambda: w.latest is not None)
            self.assertFalse(w.preview.pixmap().isNull())
            self.assertEqual(w.latest.pixelColor(190,120).name(), "#12bc97")
            w.expand.click()
            wait_for(lambda: not w.large_preview.pixmap().isNull())
            self.assertTrue(w.viewer.isVisible())
            w.viewer.close()
            target.setWindowTitle("Nowy tytuł")
            target.setStyleSheet("background:#123498")
            wait_for(lambda: w.latest is not None and w.latest.pixelColor(190,120).name()=="#123498")
            target.showMinimized()
            wait_for(lambda: w.latest is None)
            target.showNormal()
            wait_for(lambda: w.latest is not None)
            target.destroy()
            wait_for(lambda: w.window_source is None)
            self.assertIsNone(w.latest)
        finally:
            w.close()
            cover.close()
            target.close()

    def test_theme_persistence(self):
        import lecturescribe as s
        app = s.QApplication.instance() or s.QApplication([])
        app.setStyle("Fusion")
        settings = s.QSettings(str(self.dest/"temp.ini"),s.QSettings.Format.IniFormat)
        with patch.object(s,"QSettings",return_value=settings), patch.object(e,"outputs",return_value=[]):
            w = s.Window()
            self.assertTrue(w.dark)
            w.events = [(12, "line", "Treść próby")]
            w.toggle_theme()
            self.assertIn("Treść próby", w.browser.toPlainText())
            other = s.Window()
            self.assertFalse(other.dark)
            other.toggle_theme()
            self.assertTrue(settings.value("dark", type=bool))
            w.close()
            other.close()

    def test_slide_change(self):
        detector = materials.SlideDetector()
        a = Image.new("RGB", (480, 300), "white")
        b = Image.new("RGB", (480, 300), "teal")
        self.assertEqual([detector.accept(i) for i in [a,a,b,a,a,b,b,b]],
                         [False,True,False,False,False,False,True,False])

    def test_wav_continuity(self):
        c = e.Capture(self.dest/"a.wav", None, None)
        c.started = 0
        converter = e.soxr.ResampleStream(48000, 16000, 1, dtype="float32")
        with wave.open(str(c.path), "wb") as w:
            w.setparams((1,2,16000,0,"NONE","NONE"))
            for k in range(100):
                t = np.arange(k*4800, (k+1)*4800)/48000
                pcm = np.sin(t*440*np.pi*2)*.5
                c.consume(w, converter, 2, 48000,
                          ((k+1)/10, np.repeat(pcm,2).astype("float32").tobytes()))
            c.pcm(w, converter.resample_chunk(np.empty(0,np.float32),last=True))
        self.assertEqual(c.frames, 160000)
        with wave.open(str(c.path), "rb") as f:
            data = np.frombuffer(f.readframes(c.frames),'<i2')
        expected = np.sin(np.arange(c.frames)/16000*440*np.pi*2)*16383
        self.assertLess(np.abs(expected[100:-100]-data[100:-100]).max(), 5)

    def test_video_audio_and_word(self):
        video = ScreenVideo(self.dest)
        f = Image.new("RGB", (641, 401), "navy")
        f.save(self.dest/"slide.jpg")
        for t in (0, .125, .250, .55, 1.0, 1.875):
            video.push(t, f if t < 1 else f.resize((360,480)))
        with wave.open(str(video.audio), "wb") as w:
            w.setparams((1,2,16000,0,"NONE","NONE"))
            w.writeframes(bytes(64000))
        video.finish()
        with av.open(str(video.output)) as file:
            self.assertEqual(len(file.streams.audio), 1)
            times = [frame.time for frame in file.decode(video=0)]
            self.assertEqual(len(times), 6)
            self.assertAlmostEqual(times[-1], 1.875, delta=.025)
        materials.export(self.dest,"Fizyka","Ruch",[(.1,"line","Prędkość"),(.2,"slide",self.dest/"slide.jpg"),
                         (.3,"mark","Wzór"),(.4,"line","Drugi tekst")],2,[])
        doc = Document(str(self.dest/"Working/Lecture.docx"))
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertIn("Drugi tekst", [p.text[-11:] for p in doc.paragraphs])

    @unittest.skipUnless(os.getenv("LECTURESCRIBE_SAMPLE"), "Provide LECTURESCRIBE_SAMPLE to test speech")
    def test_live_session(self):
        import lecturescribe as s
        from PySide6.QtGui import QPixmap
        from unittest.mock import MagicMock
        app = s.QApplication.instance() or s.QApplication([])
        with wave.open(os.environ["LECTURESCRIBE_SAMPLE"]) as data:
            samples = np.frombuffer(data.readframes(data.getnframes()), "<i2").astype("f")/32768
        stereo = np.repeat(e.soxr.resample(samples,16000,48000),2)
        device = dict(name="Test", index=1, maxInputChannels=2,
                      defaultSampleRate=48000, isLoopbackDevice=True)
        fake = MagicMock()
        fake.get_device_info_by_index.return_value = device
        pixmap = QPixmap(640, 360)
        pixmap.fill(s.QColor("blue"))
        settings = s.QSettings(str(self.dest/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(e, "LIBRARY", self.dest), patch.object(e,"outputs", return_value=[device]), \
                patch.object(s,"QSettings",return_value=settings), patch.object(e.pa, "PyAudio") as pa, \
                patch.object(s.window_source,"WindowSource") as capture:
            pa.return_value.__enter__.return_value = fake
            capture.return_value.read.return_value = (pixmap.toImage(),"")
            w = s.Window()
            w.picker.addItem("Test",s.window_source.Target(111,222,"Test"))
            w.picker.setCurrentIndex(1)
            w.select_window()
            w.subject.setCurrentText("Fizyka")
            w.location.setText(str(self.dest))
            w.title_edit.setText("Wykład 01")
            w.toggle()
            self.assertEqual(w.dest,self.dest/"Wykład 01")
            start = time.monotonic()
            chunk = 0
            saw_text = False
            while w.busy and time.monotonic() - start < 60:
                app.processEvents()
                if w.recording:
                    elapsed = time.monotonic() - w.source.started
                    if (chunk+1)/10 <= elapsed:
                        block = stereo[chunk*9600:(chunk+1)*9600]
                        if len(block):
                            fake.open.call_args.kwargs["stream_callback"](block.tobytes(),len(block)//2,None,0)
                        chunk += 1
                    if w.words and 0 < w.bar.value() < 100:
                        saw_text = True
                    if elapsed >= 15.5:
                        w.toggle()
                time.sleep(.01)
            print("Live", w.state.text(),w.warning.text(),w.mode.text(),w.events)
            self.assertTrue(saw_text)
            self.assertFalse(w.busy)
            self.assertEqual(w.bar.value(),100)
            self.assertTrue(w.word.isEnabled())
            self.assertEqual(w.slides,1)
            self.assertFalse(w.issues)
            self.assertEqual({p.name for p in w.dest.iterdir()}, {"Working", "Video", "Slides", "Transcript.txt"})
            self.assertTrue((w.dest / "Working/Markers.txt").is_file())
            self.assertEqual(len(list(w.dest.glob("Slides/*.jpg"))), 1)
            with patch.object(s.QApplication, "clipboard") as clipboard:
                w.copy_request()
                prompt = clipboard.return_value.setText.call_args.args[0]
            for item in ("Transcript.txt", "Slides", "Video/Lecture.mp4"):
                self.assertIn(item, prompt)
            with av.open(str(w.dest/'Video/Lecture.mp4')) as movie:
                self.assertAlmostEqual(movie.duration/1e6,15.5,delta=.5)
                self.assertEqual(len(movie.streams.audio),1)
            w.close()

    @unittest.skipUnless(os.getenv("LECTURESCRIBE_SAMPLE"), "Provide LECTURESCRIBE_SAMPLE to test speech")
    def test_end_to_end(self):
        import lecturescribe as s
        app = s.QApplication.instance() or s.QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet((e.ROOT/'style.qss').read_text(encoding="utf-8"))
        settings = s.QSettings(str(self.dest/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(e, "LIBRARY", self.dest),patch.object(s,"QSettings",return_value=settings):
            w = s.Window()
            w.title_edit.setText("Energia kinetyczna")
            w.subject.setCurrentText("Fizyka")
            w.begin(Path(os.environ["LECTURESCRIBE_SAMPLE"]))
            start = time.monotonic()
            while w.busy and time.monotonic()-start < 90:
                app.processEvents()
                time.sleep(.015)
            print(w.state.text(),w.warning.text(),w.mode.text(),w.events)
            self.assertFalse(w.busy)
            self.assertFalse(w.issues)
            self.assertTrue(w.word.isEnabled())
            self.assertEqual(w.bar.value(),100)
            self.assertEqual(w.done,w.source.frames)
            self.assertEqual({p.name for p in w.dest.iterdir()}, {"Working", "Transcript.txt"})
            with patch.object(s.os, "startfile") as open_file:
                w.open_word()
                open_file.assert_called_once_with(w.dest / "Working/Lecture.docx")
            self.assertIn("Proszę zapamiętać", (w.dest/"Transcript.txt").read_text(encoding="utf-8-sig"))
            if os.getenv("LECTURESCRIBE_RENDER"):
                w.grab().save(os.environ["LECTURESCRIBE_RENDER"])
            w.close()


if __name__ == "__main__":
    unittest.main()
