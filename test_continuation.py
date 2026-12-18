from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
import wave
import os

import av
from PIL import Image
from docx import Document

import engine
import lecture
import materials
import sentences
import teams_exit
from screen_video import ScreenVideo


def make_clip(root, text, video=None):
    (root / "Working").mkdir(parents=True, exist_ok=True)
    with wave.open(str(root/lecture.AUDIO), 'wb') as file:
        file.setparams((1,2,16000,0,'NONE','NONE'))
        file.writeframes(bytes(64000))
    (root/lecture.TEXT).write_text(text,encoding="utf-8-sig")
    if video:
        encoder = ScreenVideo(root)
        for t in (0, .5, 1, 1.875):
            encoder.push(t,Image.new("RGB",video,"teal"))
        encoder.finish()


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"Wykład 6"

    def test_sentences(self):
        rows = [(0,"Chciałbym"),(1,"dojść do wniosku,"),(3,"że np. sprint..."),
                (4,"trwa dwa tygodnie. Dlaczego?"),(7,"ostatnie słowo")]
        self.assertEqual(list(sentences.grouped(rows)),[
            (0,"Chciałbym dojść do wniosku, że np. sprint trwa dwa tygodnie."),
            (4,"Dlaczego?"),(7,"Ostatnie słowo")])

    def test_quick_resume_after_stop(self):
        import studia as s
        app = s.QApplication.instance() or s.QApplication([])
        settings = s.QSettings(str(self.root.parent/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(s, "QSettings", return_value=settings), \
                patch.object(engine, "outputs", return_value=[{"name":"Test"}]), \
                patch.object(engine, "LIBRARY", self.root.parent), patch.object(engine, "launch"), \
                patch.object(s.QFileDialog, "getExistingDirectory") as dialog:
            w = s.Window()
            w.subject.setCurrentText("Fizyka")
            w.location.setText(str(self.root.parent))
            w.title_edit.setText(self.root.name)
            self.assertTrue(w.quick_resume.isHidden())

            def finish_part(text):
                w.receive("started", None)
                make_clip(w.part, f"[00:00:00] {text}\n")
                w.source.frames = 2 * engine.RATE
                w.receive("line", (0, text))
                w.start.click()
                w.source.closed.set()
                w.receive("finished", None)
                self.assertFalse(w.quick_resume.isHidden())
                self.assertTrue(w.quick_resume.isEnabled())
                self.assertFalse(w.start.isEnabled())

            w.start.click()
            finish_part("First.")
            w.quick_resume.click()
            self.assertEqual(w.quick_resume.text(), "Cancel resume")
            w.quick_resume.click()
            w.save()
            self.assertFalse(w.busy)
            self.assertEqual(w.start.text(), "New recording")
            self.assertEqual(w.quick_resume.text(), "Resume lecture")
            w.lang_btn.click()
            self.assertEqual(w.quick_resume.text(), "Wznów wykład")
            w.lang_btn.click()
            w.quick_resume.click()
            self.assertTrue(w.busy)
            self.assertEqual(w.offset, 2)
            self.assertEqual(w.dest, self.root)
            self.assertEqual(w.events, [(0, "line", "First.")])
            self.assertTrue(w.quick_resume.isHidden())
            finish_part("Second.")
            w.quick_resume.click()
            w.save()  # A queued resume starts only after the combined files are ready.
            self.assertTrue(w.busy)
            self.assertEqual(w.offset, 4)
            self.assertEqual(w.events[-1], (2, "line", "Second."))
            finish_part("Third.")
            w.save()
            self.assertEqual(lecture.read_history(self.root).frames, 6 * engine.RATE)
            self.assertEqual({p.name for p in self.root.iterdir()}, {"Transcript.txt", "Working"})
            self.assertEqual(len(list(self.root.glob("Working/Parts/*/Continuation"))), 2)
            w.start.click()
            self.assertNotEqual(w.dest, self.root)
            self.assertEqual(w.offset, 0)
            self.assertEqual(w.events, [])
            dialog.assert_not_called()
            w.receive("capture_error", "Test ended")
            w.close()

    def test_quick_resume_reconnects_only_after_first_frame(self):
        import studia as s
        app = s.QApplication.instance() or s.QApplication([])
        settings = s.QSettings(str(self.root.parent/"prefs.ini"),s.QSettings.Format.IniFormat)
        make_clip(self.root, "[00:00:00] Test.")
        Document().save(self.root / lecture.DOC)
        with patch.object(s, "QSettings", return_value=settings), \
                patch.object(engine, "outputs", return_value=[{"name":"Test"}]), \
                patch.object(s.window_source, "WindowSource") as capture, patch.object(engine, "launch"):
            w = s.Window()
            w.dest = w.recent_recording = self.root
            w.picker.addItem("Window", s.window_source.Target(111,222,"Window"))
            w.picker.setCurrentIndex(1)
            w.set_idle()
            capture.return_value.read.return_value = (None, "Connecting to window…")
            w.quick_resume.click()
            self.assertFalse(w.busy)
            self.assertTrue(w.waiting_for_preview.isActive())
            w.cancel_pending_start()
            self.assertTrue(w.quick_resume.isEnabled())
            self.assertFalse(w.quick_resume.isChecked())
            w.quick_resume.click()
            frame = s.QImage(320,180,s.QImage.Format.Format_RGB32)
            frame.fill(s.QColor("blue"))
            capture.return_value.read.return_value = (frame, "")
            w.preview_frame()
            self.assertTrue(w.busy)
            self.assertEqual(w.offset, 2)
            self.assertFalse(w.waiting_for_preview.isActive())
            w.receive("capture_error","Test ended")
            w.close()

    def test_readonly_and_locked(self):
        make_clip(self.root, "[00:00:00] Test.")
        with (self.root/lecture.AUDIO).open("ab"), self.assertRaisesRegex(ValueError,"zajęty"):
            lecture.read_history(self.root)
        with self.assertRaisesRegex(ValueError,"Word"):
            lecture.read_history(self.root)
        Document().save(self.root / lecture.DOC)
        first = lecture.read_history(self.root)
        first.start_part()
        try:
            with self.assertRaisesRegex(ValueError,"innym oknie"):
                lecture.read_history(self.root).start_part()
        finally:
            first.unlock()

    def test_resume_and_merge(self):
        make_clip(self.root,"[00:00:00] Pierwsze\n[00:00:01] zdanie.\n",(320,180))
        Document().save(self.root / lecture.DOC)
        (self.root / lecture.MARKS).write_text("[00:00:01] Uwaga\n",encoding="utf-8")
        history = lecture.read_history(self.root)
        self.assertEqual(history.events,[(0,"line","Pierwsze zdanie."),(1,"mark","Uwaga")])
        part = history.start_part()
        try:
            make_clip(part,"[00:00:00] Druga część.",(400,200))
            slides = part / "Working/Slides"
            slides.mkdir()
            image = slides/"0001_00-00-03.jpg"
            Image.new("RGB",(200,100),"green").save(image)
            events = history.events + [(2,"line","Druga część."),(3,"slide",image)]
            lecture.merge(history,part,events,[])
        finally:
            history.unlock()
        merged = lecture.read_history(self.root)
        self.assertEqual(merged.frames,4*engine.RATE)
        self.assertEqual(merged.events[-2],(2,"line","Druga część."))
        self.assertTrue(merged.events[-1][2].is_file())
        self.assertEqual(len(Document(self.root/lecture.DOC).inline_shapes),1)
        self.assertEqual(lecture.audio_frames(part.parent/"Before"/lecture.AUDIO),2*engine.RATE)
        with av.open(str(self.root/lecture.VIDEO)) as container:
            self.assertAlmostEqual(container.duration/1e6,4,delta=.1)
            self.assertGreater(max(f.time for f in container.decode(video=0)),3.7)
        part2 = merged.start_part()
        try:
            make_clip(part2,"[00:00:00] Koniec.")
            lecture.merge(merged,part2,merged.events+[(4,"line","Koniec.")],[])
        finally:
            merged.unlock()
        self.assertEqual(lecture.read_history(self.root).frames,6*engine.RATE)
        with av.open(str(self.root/lecture.VIDEO)) as movie:
            self.assertAlmostEqual(movie.duration/1e6,6,delta=.1)

    def make_legacy(self):
        make_clip(self.root, "[00:00:00] Start.", (320,180))
        (self.root / lecture.AUDIO).rename(self.root / "Nagranie.wav")
        (self.root / lecture.TEXT).rename(self.root / "Transkrypcja.txt")
        (self.root / lecture.VIDEO).rename(self.root / "Pokaz.mp4")
        (self.root / "Video").rmdir()
        (self.root / "Working").rmdir()
        Document().save(self.root / "Wyklad.docx")
        (self.root / "Slajdy").mkdir()
        slide = "Slajdy/0001_00-00-01.jpg"
        Image.new("RGB",(200,100),"green").save(self.root / slide)
        (self.root / "Znaczniki.txt").write_text(f"[00:00:01] {slide}\n", encoding="utf-8")
        (self.root / "personal.txt").write_text("keep")

    def test_legacy_layout_upgraded_only_on_save(self):
        self.make_legacy()
        history = lecture.read_history(self.root)
        self.assertEqual(history.events[-1][1], "slide")
        self.assertFalse((self.root / "Working").exists())
        part = history.start_part()
        self.addCleanup(history.unlock)
        self.assertTrue((self.root / "Nagranie.wav").is_file())
        make_clip(part, "[00:00:00] Next.")
        lecture.merge(history, part, history.events + [(2, "line", "Next.")], [])
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {"Transcript.txt", "Working", "Video", "personal.txt"})
        self.assertEqual((self.root / "personal.txt").read_text(), "keep")
        merged = lecture.read_history(self.root)
        self.assertEqual(merged.frames, 4 * engine.RATE)
        self.assertEqual(merged.events[1][2], self.root / "Working/Slides/0001_00-00-01.jpg")
        self.assertTrue((self.root / "Video/Lecture.mp4").is_file())
        self.assertEqual(lecture.read_history(part.parent / "Before").events[1][1], "slide")

    def test_legacy_archive_failure_restores_original(self):
        self.make_legacy()
        history = lecture.read_history(self.root)
        self.addCleanup(history.unlock)
        part = history.start_part()
        make_clip(part, "[00:00:00] Next.")
        with (self.root / "Wyklad.docx").open("rb"), self.assertRaises(PermissionError):
            lecture.merge(history, part, history.events, [])
        self.assertEqual(lecture.read_history(self.root).events, history.events)
        self.assertFalse((self.root / "Transcript.txt").exists())
        self.assertFalse((self.root / "Working/Recording.wav").exists())
        self.assertTrue((self.root / "Pokaz.mp4").is_file())

    def test_rollback(self):
        self.root.mkdir()
        result = self.root / "stage"
        (result / "Working").mkdir(parents=True)
        (self.root / "Working").mkdir()
        for f in (lecture.TEXT,lecture.DOC):
            (self.root/f).write_text("original")
            (result/f).write_text("new")
        original = os.replace
        def fail_on_second(a,b):
            if a.name == lecture.TEXT:
                raise PermissionError()
            original(a,b)
        with patch("lecture.os.replace",side_effect=fail_on_second),self.assertRaises(PermissionError):
            lecture.publish(self.root,result,self.root/"backup",[])
        self.assertEqual((self.root/lecture.DOC).read_text(),"original")

    def test_endings(self):
        for phrase in ("Zaraz wrócę.", "Na koniec spotkania omówimy zadanie.",
                       "Na tym kończymy przykład.", "Za 5 minut kończymy zajęcia.",
                       "Na tym kończymy?","Nie kończymy zajęć.","Nie jest to koniec spotkania.",
                       "Przerwa, do zobaczenia za chwilę. Dziękuję.",
                       "To tyle na dzisiaj, ale jeszcze zaraz wrócę.",
                       "Thank you for watching.", "Dziękuję za uwagę.", "Dajcie mi chwilę na zastanowienie."):
            closing = teams_exit.Closing()
            closing.heard(phrase,0)
            self.assertIsNone(closing.remaining(500,0,120),phrase)
        for phrase in ("Na tym zakończymy dzisiejszy wykład.", "To wszystko na dziś.",
                       "Kończymy zajęcia, dziękuję za uwagę.",
                       "Dziękuję bardzo, do widzenia.", "That's all for today."):
            closing = teams_exit.Closing()
            closing.heard(phrase,0)
            self.assertEqual(closing.remaining(30,0,120),90,phrase)
            self.assertEqual(closing.remaining(130,20,120),10)
            self.assertEqual(closing.remaining(140,20,120),0)
            closing.heard("Jeszcze wrócimy do zadania.",7)
            self.assertIsNone(closing.remaining(500,0,120))

    def test_ui_language_and_auto_leave(self):
        import studia as s
        app = s.QApplication.instance() or s.QApplication([])
        settings = s.QSettings(str(self.root.parent/"prefs.ini"),s.QSettings.Format.IniFormat)
        with patch.object(s,"QSettings",return_value=settings), patch.object(engine,"outputs",return_value=[]):
            w = s.Window()
            self.assertEqual(w.resume_btn.text(),"Continue lecture")
            w.lang_btn.click()
            self.assertEqual(w.resume_btn.text(),"Kontynuuj wykład")
            w.lang_btn.click()
            self.assertEqual(w.language.currentData(),"pl")
            self.assertFalse(w.auto_leave.isChecked())
            self.assertEqual(w.delay.currentData(),120)
            w.source = engine.Capture(self.root / lecture.AUDIO, None, None)
            w.recording = True
            w.auto_leave.setEnabled(True)
            w.auto_leave.setChecked(True)
            w.last_sound = w.source.last_activity = 0
            with patch.object(engine,"launch") as launch,patch.object(s.time,"monotonic",return_value=200):
                w.receive("speech","Zaraz wrócę po przerwie.")
                w.check_exit()
                launch.assert_not_called()
                w.closing.heard("Na dziś kończymy.",100)
                w.check_exit()
                launch.assert_not_called()
                w.closing.armed = 79
                w.check_exit()
                launch.assert_called_once()
                ticket = w.exit_cancel
                w.auto_leave.click()
                self.assertTrue(ticket.is_set())
                w.receive("teams",(ticket,"left"))
                self.assertTrue(w.recording)
            w.recording = False
            w.close()

    def test_leave_is_targeted_and_cancellable(self):
        target, button = Mock(), Mock()
        result = []
        with patch.object(teams_exit,"is_teams",return_value=True), patch.object(
                teams_exit,"leave_button",return_value=button) as find:
            teams_exit.depart(target,threading.Event(),lambda:False,result.append)
            button.Invoke.assert_not_called()
            self.assertEqual(result,["cancelled"])
            find.side_effect=[button,None]
            teams_exit.depart(target,threading.Event(),lambda:True,result.append)
            button.Invoke.assert_called_once()
            self.assertEqual(result[-1],"left")


if __name__ == "__main__":
    unittest.main()
