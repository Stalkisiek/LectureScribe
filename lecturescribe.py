import html
import json
import threading
import math
import teams_exit
import ui_text
from ui_text import tr
import window_source
import os
import sys
import time
import traceback
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, QTimer, Signal, QObject, QSize, QSettings
from PySide6.QtGui import QIcon, QPixmap, QColor, QImage, QTextCursor, QPalette
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QProgressBar, QMessageBox, QTextBrowser,
    QFileDialog, QCheckBox, QWidget, QStackedWidget, QInputDialog, QSizePolicy, QDialog
)
import engine as e
import materials
import lecture
import layout
from screen_video import ScreenVideo, FPS

ALIGN = Qt.AlignmentFlag
ROOT = e.ROOT


def label(text, name="muted"):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(name)
    return w


def button(text, fn, name=""):
    w = QPushButton(text)
    w.setObjectName(name)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(fn)
    return w


def row(*items):
    lay = QHBoxLayout()
    lay.setSpacing(9)
    for w in items:
        if w is None:
            lay.addStretch()
        else:
            lay.addWidget(w)
    return lay


def panel(layout, name="card", pad=20, horizontal=False, stretch=0):
    frame = QFrame()
    frame.setObjectName(name)
    layout.addWidget(frame, stretch)
    inside = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    inside.setContentsMargins(pad, pad, pad, pad)
    inside.setSpacing(10)
    return inside


def combo():
    w = QComboBox()
    w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    return w


class WindowPicker(QComboBox):
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.addItem(tr("Audio only"), None)

    def showPopup(self):
        selected = self.currentData()
        self.blockSignals(True)
        while self.count() > 1:
            self.removeItem(1)
        for target in window_source.windows():
            self.addItem(target.title, target)
            self.setItemData(self.count()-1, target.title, Qt.ItemDataRole.ToolTipRole)
            if selected and (selected.hwnd, selected.pid) == (target.hwnd, target.pid):
                self.setCurrentIndex(self.count()-1)
        if selected and not self.currentIndex():
            self.addItem(selected.title, selected)
            self.setCurrentIndex(self.count()-1)
        self.blockSignals(False)
        self.view().setMinimumWidth(max(self.width(), min(700, self.view().sizeHintForColumn(0)+45)))
        super().showPopup()


class Bus(QObject):
    event = Signal(str, object)


class Window(QMainWindow):
    def __init__(self, settings_path=ROOT / "LectureScribe.ini"):
        super().__init__()
        self.setWindowTitle(tr("LectureScribe • Lecture recorder"))
        self.setWindowIcon(QIcon(str(ROOT / "assets/lecturescribe.svg")))
        self.resize(1190, min(880, QApplication.primaryScreen().availableGeometry().height() - 55))
        self.bus = Bus()
        self.bus.event.connect(self.receive)
        self.recognizer = e.Recognizer()
        self.source = self.dest = self.window_source = self.video = self.latest = None
        self.preview_status = ""
        self.history = self.part = self.draft = None
        self.recent_recording = None
        self.waiting_for_preview = QTimer(self)
        self.waiting_for_preview.setSingleShot(True)
        self.waiting_for_preview.timeout.connect(self.cancel_pending_start)
        self.offset = 0
        self.closing = teams_exit.Closing()
        self.exit_cancel = threading.Event()
        self.leaving = False
        self.busy = self.recording = self.exporting = False
        self.asr_done = False
        self.done = self.words = self.slides = 0
        self.events = []
        self.issues = []
        self.settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
        ui_text.polish = self.settings.value("interface", "en") == "pl"
        self.dark = self.settings.value("dark", True, type=bool)
        self.links = json.loads(self.settings.value("subjectFolders", "{}"))
        e.LIBRARY.mkdir(exist_ok=True)
        # Keep previously discovered courses accessible without moving personal folders.
        old_library = e.LIBRARY.with_name("Wyklady")
        if old_library.is_dir():
            for course in old_library.iterdir():
                if course.is_dir() and not (e.LIBRARY / course.name).exists():
                    self.links.setdefault(course.name, str(course))
        self.build()
        self.apply_theme()
        self.refresh()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        self.clock.start(160)
        self.slide_timer = QTimer(self)
        self.slide_timer.timeout.connect(self.preview_frame)
        self.set_idle()

    def build(self):
        base = QWidget()
        base.setObjectName("background")
        self.setCentralWidget(base)
        layout = QVBoxLayout(base)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        top = panel(layout, "header", 14, True)
        top.setContentsMargins(24, 13, 24, 13)
        icon = label("")
        icon.setPixmap(self.windowIcon().pixmap(QSize(36, 36)))
        top.addWidget(icon)
        top.addWidget(label("LectureScribe", "brand"))
        top.addWidget(label(tr("   /   Lecture recorder")))
        top.addStretch()
        self.resume_btn = button(tr("Continue lecture"), self.choose_history)
        top.addWidget(self.resume_btn)
        self.lang_btn = button("EN" if ui_text.polish else "PL", self.change_language, "link")
        top.addWidget(self.lang_btn)
        self.theme = button("", self.toggle_theme)
        self.theme.setToolTip(tr("Switch theme"))
        top.addWidget(self.theme)
        self.import_btn = button(tr("Import recording"), self.choose_file, "link")
        top.addWidget(self.import_btn)
        top.addWidget(button(tr("Course folder"), self.open_subject))
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        body.setContentsMargins(22, 20, 22, 20)
        body.setSpacing(18)
        left = panel(body)
        left.parentWidget().setFixedWidth(340)
        left.setSpacing(7)
        left.addWidget(label(tr("Lecture settings"), "heading"))
        left.addSpacing(6)
        self.subject = combo()
        self.subject.setEditable(True)
        self.subject.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.subject.addItems(sorted({p.name for p in e.LIBRARY.iterdir() if p.is_dir()} | set(self.links)))
        self.subject.setCurrentText("")
        self.subject.lineEdit().setPlaceholderText(tr("e.g. Physics"))
        self.subject.lineEdit().setMaxLength(60)
        left.addWidget(label(tr("Course"), "field"))
        left.addWidget(self.subject)
        self.location = QLineEdit()
        self.location.setPlaceholderText(tr("Paste a path or select a folder"))
        self.location.setClearButtonEnabled(True)
        self.location.textChanged.connect(self.location.setToolTip)
        self.browse = button(tr("Browse…"), self.browse_subject, "link")
        left.addLayout(row(label(tr("Course folder"), "field"), None, self.browse))
        left.addWidget(self.location)
        self.remember = button(tr("Save folder"), self.remember_subject, "link")
        left.addWidget(self.remember)
        self.subject.currentTextChanged.connect(self.subject_changed)
        self.location.textChanged.connect(self.update_destination)
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(60)
        self.title_edit.setPlaceholderText(tr("e.g. Lecture 04 – Dynamics"))
        self.title_edit.textChanged.connect(self.update_destination)
        left.addWidget(label(tr("Lecture subfolder"), "field"))
        left.addWidget(self.title_edit)
        self.destination = label("")
        self.destination.setFixedHeight(39)
        self.destination.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        left.addWidget(self.destination)
        self.subject_changed()
        left.addSpacing(6)
        self.device = combo()
        self.device.currentTextChanged.connect(self.device.setToolTip)
        self.reload = button(tr("Refresh"), self.refresh, "link")
        left.addLayout(row(label(tr("System audio"), "field"), None, self.reload))
        left.addWidget(self.device)
        self.volume = QProgressBar()
        self.volume.setObjectName("volume")
        self.volume.setTextVisible(False)
        self.volume.setValue(0)
        left.addWidget(self.volume)
        self.sound_label = label(tr("All apps on this audio output"))
        left.addWidget(self.sound_label)
        self.language = combo()
        for name, code in [(tr("Polish"), "pl"), (tr("English"), "en"), (tr("Detect automatically"), None)]:
            self.language.addItem(name, code)
        left.addWidget(label(tr("Spoken language"), "field"))
        left.addWidget(self.language)
        self.auto_leave = QCheckBox(tr("Teams • Auto-leave"))
        self.auto_leave.setToolTip(tr("Select the Teams meeting window. Requires a clear sign-off followed by silence. Speaker identity is not verified."))
        self.auto_leave.setEnabled(False)
        self.auto_leave.toggled.connect(self.reset_exit)
        self.delay = QComboBox()
        self.delay.addItem("20 s", 20)
        for minutes in (1, 2, 3, 5, 10):
            self.delay.addItem(str(minutes) + " min", minutes * 60)
        self.delay.setCurrentIndex(self.delay.findData(120))
        self.delay.setFixedWidth(92)
        self.delay.setEnabled(False)
        left.addLayout(row(self.auto_leave, None, self.delay))
        self.exit_status = label(tr("Select the Teams meeting window"))
        self.exit_status.setWordWrap(True)
        left.addWidget(self.exit_status)
        left.addStretch()
        self.start = button(tr("●   Start recording"), self.toggle, "primary")
        self.quick_resume = button(tr("Resume lecture"), self.resume_recent, "quickResume")
        self.quick_resume.setCheckable(True)
        self.quick_resume.hide()
        actions = row(self.start, self.quick_resume)
        actions.setStretch(0, 1)
        actions.setStretch(1, 1)
        left.addLayout(actions)
        info = label(tr("Local recording  •  Microphone off"))
        info.setAlignment(ALIGN.AlignCenter)
        left.addWidget(info)
        right = QVBoxLayout()
        right.setSpacing(15)
        body.addLayout(right, 1)
        hero = panel(right, "hero", 20)
        hero.setSpacing(8)
        self.state = label(tr("Ready to record"), "status")
        self.mode = label(tr("Whisper  •  Local"), "hint")
        hero.addLayout(row(self.state, None, self.mode))
        self.elapsed = label("00:00:00", "time")
        self.percent = label("0%", "bright")
        hero.addLayout(row(self.elapsed, None, label(tr("Transcript"), "hint"), self.percent))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        hero.addWidget(self.bar)
        self.written = label(ui_text.message("Przetworzono 00:00:00"), "hint")
        self.lag = label(ui_text.message("Pozostało 00:00:00"), "hint")
        hero.addLayout(row(self.written, None, self.lag))
        self.warning = label("", "alert")
        self.warning.setWordWrap(True)
        self.warning.hide()
        right.addWidget(self.warning)
        image_panel = panel(right, pad=15, horizontal=True)
        self.preview = label(tr("Select a window to preview it here"), "preview")
        self.preview.setAlignment(ALIGN.AlignCenter)
        self.preview.setWordWrap(True)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.preview.setMinimumHeight(138)
        image_panel.addWidget(self.preview, 11)
        self.viewer = QDialog(self)
        self.viewer.setWindowTitle(tr("LectureScribe • Window preview"))
        self.viewer.resize(940, 560)
        self.large_preview = label("", "preview")
        self.large_preview.setAlignment(ALIGN.AlignCenter)
        self.large_preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        QVBoxLayout(self.viewer).addWidget(self.large_preview)
        self.expand = button(tr("Enlarge"), self.viewer.show, "link")
        self.expand.setEnabled(False)
        options = QVBoxLayout()
        options.setSpacing(6)
        image_panel.addLayout(options, 10)
        self.picker = WindowPicker()
        self.picker.activated.connect(self.select_window)
        self.retry = button(tr("Resume"), self.select_window, "link")
        options.addLayout(row(label(tr("App window"), "field"), None, self.expand, self.retry))
        options.addWidget(self.picker)
        self.mode_picker = combo()
        self.mode_picker.addItem(tr("Video with audio and snapshots"), "video")
        self.mode_picker.addItem(tr("Slides and audio only"), "slides")
        options.addWidget(self.mode_picker)
        self.status_label = label(tr("Video off"))
        self.status_label.setWordWrap(True)
        options.addWidget(self.status_label)
        main = panel(right, stretch=1)
        self.mark = button(tr("☆  Bookmark"), self.bookmark)
        main.addLayout(row(label(tr("Transcript"), "heading"), None, self.mark))
        self.stack = QStackedWidget()
        self.empty = label(tr("Your transcript will appear here\nafter a few seconds of speech."), "empty")
        self.empty.setAlignment(ALIGN.AlignCenter)
        self.empty.setWordWrap(True)
        self.stack.addWidget(self.empty)
        self.browser = QTextBrowser()
        self.stack.addWidget(self.browser)
        main.addWidget(self.stack, 1)
        self.draft_label = label("")
        self.draft_label.setWordWrap(True)
        self.draft_label.setMaximumHeight(65)
        self.draft_label.hide()
        main.addWidget(self.draft_label)
        self.count = label(ui_text.message("Słowa  0    •    Kadry  0"))
        self.follow = QCheckBox(tr("Auto-scroll"))
        self.follow.setChecked(True)
        main.addLayout(row(self.count, None, self.follow))
        self.folder = button(tr("Lecture folder"), lambda: os.startfile(self.dest))
        self.word = button(tr("Open Word"), self.open_word)
        self.notes = button(tr("Copy notes prompt"), self.copy_request, "link")
        self.notes.setToolTip(tr("Copy the prompt with the local path and paste it into T3 Code."))
        self.notes.hide()
        self.copy = button(tr("Copy text"), self.copy_text, "link")
        main.addLayout(row(self.copy, self.notes, None, self.folder, self.word))
        self.controls = [self.device, self.reload, self.language, self.picker,
                         self.subject, self.title_edit, self.import_btn, self.location,
                         self.browse, self.remember, self.retry, self.mode_picker, self.resume_btn]

    def apply_theme(self):
        app = QApplication.instance()
        palette = app.style().standardPalette()
        role = QPalette.ColorRole
        if self.dark:
            for key, color in [(role.Window, "#16212b"), (role.Base, "#101a23"),
                               (role.Button, "#1d2c37"), (role.WindowText, "#e6edf2"),
                               (role.Text, "#e6edf2"), (role.ButtonText, "#e6edf2"),
                               (role.PlaceholderText, "#93a8b6"), (role.Highlight, "#21695e"),
                               (role.HighlightedText, "#ffffff")]:
                palette.setColor(key, QColor(color))
        else:
            palette.setColor(role.Highlight, QColor("#007b69"))
        app.setPalette(palette)
        css = (ROOT / "style.qss").read_text(encoding="utf-8")
        if self.dark:
            css += "\n" + (ROOT / "dark.qss").read_text(encoding="utf-8")
        app.setStyleSheet(css)
        self.theme.setText(tr("☀  Light mode") if self.dark else tr("☾  Dark mode"))
        if self.events:
            scroll = self.browser.verticalScrollBar()
            old = scroll.value()
            self.browser.clear()
            for t, kind, value in self.events:
                if kind in ("mark", "line"):
                    self.add_line(t, ("★  " if kind == "mark" else "") + value, kind == "mark")
            if not self.follow.isChecked():
                scroll.setValue(old)
        self.update_destination()

    def change_language(self):
        ui_text.polish = not ui_text.polish
        self.settings.setValue("interface", "pl" if ui_text.polish else "en")
        self.settings.sync()
        self.lang_btn.setText("EN" if ui_text.polish else "PL")
        for w in self.findChildren(QWidget):
            if isinstance(w, (QLabel, QPushButton, QCheckBox)) and w.text() and w not in (self.draft_label,self.destination):
                w.setText(ui_text.message(w.text()))
            if isinstance(w, QLineEdit):
                w.setPlaceholderText(tr(w.placeholderText()))
            if w.toolTip() and w not in (self.device,self.picker,self.destination,self.location):
                w.setToolTip(tr(w.toolTip()))
        for box in (self.language, self.mode_picker, self.picker):
            for i in range(1 if box is self.picker else box.count()):
                box.setItemText(i, tr(box.itemText(i)))
        self.setWindowTitle(tr(self.windowTitle()))
        self.viewer.setWindowTitle(tr(self.viewer.windowTitle()))
        self.update_destination()

    def toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self.settings.sync()
        self.apply_theme()

    def refresh(self):
        self.device.clear()
        try:
            for d in e.outputs():
                name = d["name"].replace(" [Loopback]", "")
                self.device.addItem(name, d)
                self.device.setItemData(self.device.count()-1, name, Qt.ItemDataRole.ToolTipRole)
        except Exception as exc:
            self.warn(str(exc))
        if not self.device.count():
            self.device.addItem(tr("No audio output"), None)
        self.device.setToolTip(self.device.currentText())
        self.start.setEnabled(bool(self.device.currentData()))
        self.quick_resume.setEnabled(self.start.isEnabled())

    def subject_changed(self):
        key = self.subject.currentText().strip()
        self.location.setText(self.links.get(key, ""))
        self.update_destination()

    def update_destination(self):
        subject = self.subject.currentText().strip() or "General"
        path = self.location.text().strip().strip('"') or str(e.LIBRARY / e.safe_name(subject))
        title = self.title_edit.text().strip() or tr("[date and time] - Lecture")
        dest = str(Path(path) / title)
        self.destination.setToolTip(dest)
        self.destination.setText(tr("Save to\n") + self.destination.fontMetrics().elidedText(
            dest, Qt.TextElideMode.ElideMiddle, 275))
        self.remember.setText(tr("Save folder"))

    def browse_subject(self):
        current = self.location.text().strip()
        folder = QFileDialog.getExistingDirectory(self, tr("Choose a course folder"), current or str(e.LIBRARY))
        if folder:
            self.location.setText(str(Path(folder)))
            self.remember_subject()

    def remember_subject(self):
        try:
            self.store_subject()
        except (ValueError, OSError) as exc:
            self.warn(str(exc))
            return
        self.remember.setText(tr("Saved ✓"))
        self.warning.hide()

    def store_subject(self):
        name = self.subject.currentText().strip()
        value = self.location.text().strip()
        folder = e.subject_folder(name or "General", value)
        if not name:
            name = (folder.name if value else "") or "General"
        if value:
            self.links[name] = str(folder)
        else:
            self.links.pop(name, None)
        self.settings.setValue("subjectFolders", json.dumps(self.links, ensure_ascii=False))
        self.settings.sync()
        if self.subject.findText(name) == -1:
            self.subject.addItem(name)
        self.subject.setCurrentText(name)
        self.location.setText(self.links.get(name, ""))
        return name

    def open_subject(self):
        try:
            folder = e.subject_folder(self.subject.currentText().strip() or "General", self.location.text())
            os.startfile(folder if folder.is_dir() else e.LIBRARY)
        except (ValueError, OSError) as exc:
            self.warn(str(exc))

    def select_window(self):
        self.release_window()
        target = self.picker.currentData()
        self.auto_leave.setChecked(False)
        self.auto_leave.setEnabled(teams_exit.is_teams(target))
        self.reset_exit()
        self.picker.setToolTip(target.title if target else "")
        self.retry.setEnabled(bool(target))
        self.mode_picker.setEnabled(bool(target))
        if target is None:
            self.preview.setText(tr("Select a window to preview it here"))
            self.status_label.setText(tr("Video off"))
            return
        try:
            self.window_source = window_source.WindowSource(target)
            self.slide_timer.start(1000 // FPS)
            self.preview_frame()
        except Exception as exc:
            self.image_failed(exc)

    def release_window(self):
        if self.waiting_for_preview.isActive():
            self.cancel_pending_start()
        self.slide_timer.stop()
        capture, self.window_source = self.window_source, None
        self.latest = None
        self.preview.clear()
        self.expand.setEnabled(False)
        self.viewer.hide()
        self.large_preview.clear()
        if capture:
            try:
                capture.close()
            except Exception:
                traceback.print_exc()

    def image_failed(self, error):
        self.release_window()
        self.preview.setText(tr("Video unavailable"))
        self.status_label.setText(ui_text.message(str(error))[:110])
        if self.recording:
            self.issues.append(tr("Video stopped. ") + str(error))
            self.warn(tr("Window lost. Audio recording continues."))

    def preview_frame(self):
        if not self.window_source:
            return
        try:
            frame, message = self.window_source.read()
            self.latest = frame
            if frame is None:
                self.preview.setText(tr(message))
                self.large_preview.setText(tr(message))
                self.expand.setEnabled(False)
                self.status_label.setText(tr("No video") if not self.recording else tr("Recording audio"))
                if self.recording and not self.preview_status:
                    self.issues.append(f"{e.stamp(self.source.frames / e.RATE)} — przerwa w obrazie.")
                self.preview_status = message
                return
            self.preview_status = ""
            self.expand.setEnabled(True)
            self.status_label.setText(ui_text.message(f"●  Podgląd na żywo   ·   {frame.width()} × {frame.height()}"))
            for preview in (self.preview, self.large_preview):
                if preview is self.large_preview and not self.viewer.isVisible():
                    continue
                scaled = frame.scaled(preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
                preview.setPixmap(QPixmap.fromImage(scaled))
            if self.recording:
                self.capture_slide(frame)
            elif self.waiting_for_preview.isActive():
                self.restore_start_controls()
                self.start_selected()
        except Exception as exc:
            self.image_failed(exc)

    def change_button(self, active):
        self.start.setObjectName("stop" if active else "primary")
        self.start.setText(tr("■   Stop recording") if active else tr("●   Start recording"))
        if self.history and not active:
            self.start.setText(tr("●   Resume recording"))
        self.start.style().unpolish(self.start)
        self.start.style().polish(self.start)

    def show_recording_choices(self):
        self.start.setText(tr("New recording"))
        self.quick_resume.setToolTip(str(self.dest))
        self.quick_resume.setText(tr("Resume lecture"))
        self.quick_resume.setChecked(False)
        self.quick_resume.setEnabled(bool(self.device.currentData()))
        self.quick_resume.show()

    def resume_recent(self, checked):
        if self.busy:
            # A second click cancels the request while the previous files are being written.
            self.quick_resume.setText(tr("Cancel resume") if checked else tr("Resume lecture"))
            return
        self.quick_resume.setChecked(False)
        if self.recent_recording and self.recent_recording == self.dest:
            self.request_start(resume=True)

    def request_start(self, resume=False):
        self.quick_resume.setChecked(resume)
        if self.picker.currentData() and self.latest is None:
            if not self.window_source:
                auto_leave = self.auto_leave.isChecked()
                self.select_window()
                self.auto_leave.setChecked(auto_leave and self.auto_leave.isEnabled())
            if not self.window_source:
                self.quick_resume.setChecked(False)
                self.warn(tr("Check the window preview before recording."))
                return
            if self.latest is None:
                self.pending_controls = [w for w in self.controls + [self.start, self.quick_resume]
                                         if w.isEnabled()]
                for w in self.pending_controls:
                    w.setEnabled(False)
                self.state.setText(tr("Connecting to window…"))
                self.waiting_for_preview.start(6000)
                return
        self.start_selected()

    def restore_start_controls(self):
        self.waiting_for_preview.stop()
        for w in self.pending_controls:
            w.setEnabled(True)
        self.state.setText(tr("Ready to resume") if self.history else tr("Ready to record"))

    def cancel_pending_start(self):
        self.restore_start_controls()
        self.quick_resume.setChecked(False)
        self.warn(tr("Check the window preview before recording."))

    def start_selected(self):
        if self.quick_resume.isChecked():
            self.quick_resume.setChecked(False)
            try:
                self.prepare_history(lecture.read_history(self.recent_recording), start_now=True)
            except Exception as exc:
                self.set_idle()
                self.warn(str(exc))
                return
        self.begin()

    def set_idle(self):
        if self.history:
            self.history.unlock()
            self.history = None
        self.resume_btn.setText(tr("Continue lecture"))
        self.busy = self.recording = self.exporting = False
        self.auto_leave.setChecked(False)
        self.auto_leave.setEnabled(teams_exit.is_teams(self.picker.currentData()))
        self.reset_exit()
        for w in self.controls:
            w.setEnabled(True)
        self.change_button(False)
        self.quick_resume.hide()
        self.quick_resume.setChecked(False)
        if self.recent_recording and self.dest == self.recent_recording:
            self.show_recording_choices()
        self.start.setEnabled(bool(self.device.currentData()))
        self.retry.setEnabled(bool(self.picker.currentData()))
        self.mode_picker.setEnabled(bool(self.picker.currentData()))
        self.mark.setEnabled(False)
        self.folder.setEnabled(bool(self.dest))
        self.word.setEnabled(bool(self.dest and layout.existing(self.dest, layout.DOC).is_file()))
        self.notes.setVisible(bool(self.dest and layout.existing(self.dest, layout.PROMPT).is_file()))
        self.copy.setEnabled(bool(self.words))
        self.volume.setValue(0)
        self.sound_label.setText(tr("All apps on this audio output"))
        self.tick()

    def warn(self, text):
        self.warning.setText(ui_text.message(text)[:320])
        self.warning.show()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Select a recording"), str(e.LIBRARY),
                  ui_text.message("Audio i wideo (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.mp4 *.mkv *.webm);;Wszystkie (*)"))
        if path:
            self.begin(Path(path))

    def choose_history(self):
        if self.history:
            self.set_idle()
            self.state.setText(tr("Ready to record"))
            return
        previous = self.settings.value("lastLecture", "")
        initial = self.location.text() or previous or next(iter(self.links.values()), str(e.LIBRARY))
        folder = QFileDialog.getExistingDirectory(self, tr("Choose a completed lecture folder"), initial)
        if not folder:
            return
        try:
            self.prepare_history(lecture.read_history(Path(folder)))
        except Exception as exc:
            self.warn(str(exc))

    def prepare_history(self, history, start_now=False):
        self.quick_resume.hide()
        self.history = history
        self.dest = history.root
        self.subject.setCurrentText(history.subject)
        self.location.setText(str(history.root.parent))
        self.title_edit.setText(history.root.name)
        self.destination.setToolTip(str(history.root))
        for w in (self.subject, self.location, self.title_edit, self.browse, self.remember, self.import_btn):
            w.setEnabled(False)
        self.resume_btn.setText(tr("Cancel continuation"))
        self.change_button(False)
        self.source = None
        self.warning.hide()
        if start_now:
            return  # begin() loads the transcript when starting immediately.
        self.load_previous()
        self.state.setText(tr("Ready to resume"))
        self.elapsed.setText(e.stamp(self.offset))
        self.written.setText(tr("Processed ") + e.stamp(self.offset))
        self.lag.setText(ui_text.message("Pozostało 00:00:00"))
        self.percent.setText("100%")
        self.bar.setValue(100)
        self.folder.setEnabled(True)
        self.word.setEnabled(False)
        self.notes.hide()
        self.copy.setEnabled(bool(self.words))

    def load_previous(self):
        self.draft = None
        self.draft_label.hide()
        self.offset = self.history.frames / e.RATE if self.history else 0
        self.events = self.history.events.copy() if self.history else []
        self.slides = self.words = self.done = 0
        self.browser.clear()
        self.stack.setCurrentIndex(0)
        for t, kind, value in self.events:
            if kind == "slide":
                self.slides += 1
            elif kind == "reset":
                self.add_line(t, value, True)
            elif kind == "mark":
                self.add_line(t, "★  " + value, True)
            else:
                self.words += len(value.split())
                self.add_line(t, value)
        self.count.setText(ui_text.message(f"Słowa  {self.words}    •    Kadry  {self.slides}"))

    def toggle(self):
        if self.recording:
            self.stop()
        elif not self.busy:
            self.request_start()

    def begin(self, path=None):
        title = self.title_edit.text().strip()
        self.topic = title or (path.stem if path else "Lecture")
        try:
            if self.history:
                self.part = self.history.start_part()
                self.subject_name = self.history.subject
                self.topic = self.history.title
            else:
                self.subject_name = self.store_subject()
                self.dest = self.part = e.folder_for(self.subject_name, title, self.location.text())
        except (OSError, ValueError) as exc:
            self.warn(f"Nie można utworzyć folderu. {exc}")
            return
        self.recent_recording = None
        self.quick_resume.hide()
        if path and self.picker.currentData():
            self.release_window()
            self.preview.setText(tr("Importing audio from file"))
            self.status_label.setText(tr("Preview off"))
        self.warning.hide()
        self.notes.hide()
        self.issues = self.history.issues.copy() if self.history else []
        self.busy = True
        self.asr_done = self.exporting = self.recording = False
        self.importing = bool(path)
        if path:
            self.auto_leave.setChecked(False)
            self.auto_leave.setEnabled(False)
        self.reset_exit()
        self.load_previous()
        self.empty.setText(tr("Preparing transcript…"))
        self.state.setText(tr("Loading file…") if path else tr("Starting recording…"))
        self.mode.setText(tr("Whisper  •  Local"))
        self.detector = materials.SlideDetector()
        self.video = None
        self.last_check = self.last_slide = -100
        self.last_sound = time.monotonic()
        for w in self.controls + [self.word, self.start, self.copy]:
            w.setEnabled(False)
        self.folder.setEnabled(True)
        self.source = e.Capture(self.part / layout.AUDIO, self.device.currentData(), self.bus.event.emit)
        self.tick()
        if path:
            e.launch(e.load_audio, path, self.source.path, self.bus.event.emit)
        else:
            e.launch(self.source.record)

    def stop(self):
        self.exit_cancel.set()
        self.auto_leave.setEnabled(False)
        self.delay.setEnabled(False)
        self.exit_status.clear()
        self.recording = False
        self.source.end.set()
        if self.picker.currentData():
            self.release_window()
            self.preview.setText(tr("Preview stopped"))
            self.status_label.setText(tr("Preview will restart with recording"))
        self.change_button(False)
        self.show_recording_choices()
        self.start.setEnabled(False)
        self.mark.setEnabled(False)
        self.state.setText(tr("Finishing transcript…"))

    def receive(self, name, value):
        if name == "speech":
            if self.recording and self.auto_leave.isChecked():
                self.closing.heard(value, time.monotonic())
        elif name == "teams":
            ticket, outcome = value
            if not self.recording or ticket is not self.exit_cancel or ticket.is_set():
                return
            self.leaving = False
            if outcome in ("left", "closed"):
                self.stop()
                self.exit_status.setText(tr("Meeting ended. Saving lecture."))
            elif outcome == "missing":
                self.auto_leave.setChecked(False)
                self.warn(tr("Could not confirm leaving Teams. Check the meeting. Recording continues."))
            else:
                self.reset_exit()
        elif name in ("started", "imported"):
            if name == "started":
                if self.history:
                    reset = self.history.reset_event()
                    self.events.append(reset)
                    self.add_line(self.offset, reset[2], True)
                self.recording = True
                self.change_button(True)
                self.start.setEnabled(True)
                self.mark.setEnabled(True)
                if self.window_source:
                    if self.mode_picker.currentData() == "video":
                        self.video = ScreenVideo(self.part)
                    self.preview_frame()
                elif self.picker.currentData():
                    self.issues.append(tr("Could not start video recording."))
                    self.warn(self.issues[-1])
                self.state.setText(tr("●  Recording"))
            else:
                self.source.frames = value
                self.source.closed.set()
                self.state.setText(tr("Transcribing file"))
            self.mode.setText(tr("Loading model…"))
            e.launch(e.transcribe, self.source, self.part, self.recognizer,
                     self.language.currentData(), self.bus.event.emit)
        elif name == "ready":
            self.mode.setText(ui_text.message(f"Whisper turbo  •  {value}"))
            self.empty.setText(tr("Waiting for speech…\nText updates every 6–10 seconds."))
        elif name == "decoding":
            self.mode.setText(ui_text.message(f"Rozpoznawanie…  •  {self.recognizer.mode}"))
        elif name == "line":
            t, text = value
            t += self.offset
            self.events.append((t, "line", text))
            self.words += len(text.split())
            self.add_line(t, text)
            self.copy.setEnabled(True)
        elif name == "draft":
            self.draft = (value[0] + self.offset, value[1]) if value else None
            if self.draft:
                self.stack.setCurrentIndex(1)
                self.draft_label.setText(f"{e.stamp(self.draft[0])}    {self.draft[1]}")
                self.copy.setEnabled(True)
            self.draft_label.setVisible(bool(self.draft))
        elif name == "progress":
            self.done = value
            self.mode.setText(ui_text.message(f"Whisper turbo  •  {self.recognizer.mode}"))
        elif name == "finished":
            self.asr_done = True
        elif name.endswith("_error"):
            self.auto_leave.setChecked(False)
            msg = {"import_error": tr("Could not read the file."),
                   "capture_error": tr("Recording interrupted. Check the audio output."),
                   "asr_error": tr("Transcription interrupted. Reimport the WAV when finished."),
                   "export_error": tr("Could not create Word document.")}[name]
            self.issues.append(msg)
            self.warn(f"{msg} {value}")
            if name == "import_error" or (name == "capture_error" and self.source.started is None):
                self.state.setText(tr("Source error"))
                self.set_idle()
            elif name == "capture_error":
                self.stop()
            elif name == "asr_error":
                self.asr_done = True
                self.mode.setText(tr("Transcription error"))
                if self.recording:
                    self.state.setText(tr("●  Recording only"))
            else:
                self.state.setText(tr("Export error"))
                if self.history:
                    self.warn(f"Nie udało się połączyć części. {value} Nowe nagranie jest w {self.recovery_path}")
                self.set_idle()
        elif name == "saved":
            resume = self.quick_resume.isChecked()
            if not self.importing and self.source.frames:
                self.recent_recording = self.dest
            self.settings.setValue("lastLecture", str(self.dest))
            if self.issues:
                self.warn(" ".join(self.issues))
            self.state.setText(tr("Saved with warnings") if self.issues else tr("Lecture saved"))
            if not self.words:
                self.empty.setText(tr("No speech detected. Check Working/Recording.wav."))
            self.set_idle()
            if resume and self.recent_recording:
                self.request_start(resume=True)
        self.tick()

    def reset_exit(self):
        self.exit_cancel.set()
        self.exit_cancel = threading.Event()
        self.leaving = False
        self.closing = teams_exit.Closing()
        self.delay.setEnabled(self.auto_leave.isChecked())
        self.exit_status.setText(tr("After sign-off and silence") if self.auto_leave.isChecked() else
                                 (tr("Auto-leave off") if self.auto_leave.isEnabled()
                                  else tr("Select the Teams meeting window")))

    def check_exit(self):
        if not self.auto_leave.isChecked() or self.leaving or self.asr_done:
            return
        delay = self.delay.currentData()
        source = self.source
        now = time.monotonic()
        left = self.closing.remaining(now, source.last_activity, delay)
        if left is None:
            self.exit_status.setText(tr("Listening for a closing statement"))
            return
        self.exit_status.setText(ui_text.message(f"Wyjście za {math.ceil(left)} s • odznacz, aby anulować"))
        if source.drops:
            self.auto_leave.setChecked(False)
            return
        if left or source.frames - self.done > e.RATE * 10:
            return
        self.leaving = True
        self.exit_status.setText(tr("Leaving Teams…"))
        ticket = self.exit_cancel
        def quiet():
            return (self.recording and not source.drops and not source.closed.is_set() and not ticket.is_set() and
                    self.closing.remaining(time.monotonic(), source.last_activity, delay) == 0)
        e.launch(teams_exit.depart, self.picker.currentData(), ticket, quiet,
                 lambda outcome: self.bus.event.emit("teams", (ticket, outcome)))

    def tick(self):
        if not self.source:
            return
        total = self.source.frames
        self.elapsed.setText(e.stamp(self.offset + total / e.RATE))
        base = round(self.offset * e.RATE)
        pct = (base + self.done) * 100 // (base + total) if base + total else 0
        self.percent.setText(f"{pct}%")
        self.bar.setValue(pct)
        self.written.setText(tr("Processed ") + e.stamp(self.offset + self.done / e.RATE))
        self.lag.setText((tr("Lag ") if self.recording else tr("Remaining ")) +
                         e.stamp(max(0, total - self.done) / e.RATE))
        self.count.setText(ui_text.message(f"Słowa  {self.words}    •    Kadry  {self.slides}"))
        if self.recording:
            self.check_exit()
            level = self.source.level
            self.volume.setValue(min(100, int(100 * (level / 32768) ** .42)))
            if level > 32:
                self.last_sound = time.monotonic()
            self.sound_label.setText(tr("No signal • check the output") if time.monotonic()-self.last_sound > 7
                                     else tr("System audio  •  WASAPI"))
            if self.source.drops:
                self.warn(f"Przeciążenie wejścia audio. Liczba zdarzeń utraty danych: {self.source.drops}")
        if self.busy and self.asr_done and self.source.closed.is_set() and not self.exporting and not self.recording:
            self.exporting = True
            self.state.setText(tr("Saving video and document…") if self.video else tr("Saving Word document…"))
            if self.history:
                self.state.setText(tr("Merging lecture parts…"))
            if self.source.drops:
                self.issues.append(f"Możliwe przerwy w audio. Liczba zdarzeń: {self.source.drops}")
            e.launch(self.save)

    def save(self):
        if self.video:
            try:
                self.video.finish()
                if self.video.skipped:
                    self.issues.append(f"Pominięte klatki wideo: {self.video.skipped}.")
            except Exception:
                traceback.print_exc()
                self.issues.append(tr("MP4 export failed. Check Working/Screen.mkv and Working/Recording.wav."))
        try:
            if self.history:
                lecture.merge(self.history, self.part, self.events, self.issues)
            else:
                materials.export(self.dest, self.subject_name, self.topic, self.events,
                                 self.source.frames / e.RATE, self.issues)
            self.bus.event.emit("saved", None)
        except Exception as exc:
            traceback.print_exc()
            self.recovery_path = self.dest
            if self.history:
                try:
                    lecture.recover(self.history, self.part)
                except OSError:
                    traceback.print_exc()
                    self.recovery_path = self.part
            self.bus.event.emit("export_error", str(exc))

    def add_line(self, t, text, marked=False):
        self.stack.setCurrentIndex(1)
        scroll = self.browser.verticalScrollBar()
        old = scroll.value()
        cursor = QTextCursor(self.browser.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.browser.document().isEmpty():
            cursor.insertBlock()
        accent = "#68e1bf" if self.dark else "#087969"
        color = accent if marked else ("#e6edf2" if self.dark else "#203b46")
        cursor.insertHtml(f'<span style="font-size:10pt; font-weight:600; color:{accent};">'
                          f'{e.stamp(t)}&nbsp;&nbsp;&nbsp;</span>'
                          f'<span style="color:{color};">{html.escape(text)}</span>')
        cursor.insertBlock()
        scroll.setValue(scroll.maximum() if self.follow.isChecked() else old)

    def copy_text(self):
        lines = [(t, s) for t, k, s in self.events if k in ("line", "reset")]
        if self.draft:
            lines.append(self.draft)
        QApplication.clipboard().setText("\n".join(f"[{e.stamp(t)}] {s}" for t, s in lines))
        self.copy.setText(tr("Copied"))
        QTimer.singleShot(1400, lambda: self.copy.setText(tr("Copy text")))

    def open_word(self):
        try:
            os.startfile(layout.existing(self.dest, layout.DOC))
        except OSError:
            self.warn(tr("Open the lecture document with a Word-compatible app."))
            os.startfile(self.dest)

    def copy_request(self):
        task = layout.existing(self.dest, layout.PROMPT).read_text(encoding="utf-8")
        QApplication.clipboard().setText(f"Materiały znajdują się w folderze „{self.dest}”.\n\n{task}")
        self.notes.setText(tr("Paste in T3 Code"))
        QTimer.singleShot(2000, lambda: self.notes.setText(tr("Copy notes prompt")))

    def bookmark(self):
        t = self.offset + self.source.frames / e.RATE
        note, ok = QInputDialog.getText(self, tr("Bookmark • ") + e.stamp(t), tr("Short note (optional)"))
        if ok and self.recording:
            text = note.strip() or "Ważny moment"
            self.events.append((t, "mark", text))
            self.add_line(t, "★  " + text, True)
            try:
                materials.append_event(self.part, t - self.offset, text)
            except OSError as exc:
                self.warn(str(exc))

    def capture_slide(self, shot):
        t = time.monotonic() - self.source.started
        if not self.video:
            if t - self.last_check < 1:
                return
            self.last_check = t
        if self.video and (shot.width() > 1920 or shot.height() > 1080):
            shot = shot.scaled(1920, 1080, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        raw = shot.convertToFormat(QImage.Format.Format_RGBA8888)
        im = Image.frombytes("RGBA", (raw.width(), raw.height()), bytes(raw.bits())).convert("RGB")
        if self.video:
            self.video.push(t, im)
            if t - self.last_check < 1 or t - self.last_slide < 12:
                return
            self.last_check = t
        if self.detector.accept(im) or (self.video and t - self.last_slide > 40 and
                                         self.detector.changed(self.detector.last, self.detector.candidate)):
            self.last_slide = t
            self.detector.last = self.detector.candidate
            folder = self.part / layout.SLIDES
            folder.mkdir(exist_ok=True)
            name = folder / f"{self.slides+1:04}_{e.stamp(t + self.offset).replace(':','-')}.jpg"
            if not self.video:
                im.thumbnail((2400, 1600))
            im.save(name, quality=91)
            self.slides += 1
            self.events.append((t + self.offset, "slide", name))
            materials.append_event(self.part, t, name.relative_to(self.part).as_posix())

    def closeEvent(self, event):
        if not self.busy:
            self.release_window()
            event.accept()
            return
        event.ignore()
        if self.recording:
            if QMessageBox.question(self, tr("Recording in progress"), tr("Stop recording and save this lecture?")) == QMessageBox.StandardButton.Yes:
                self.stop()
        else:
            QMessageBox.information(self, tr("Processing"), tr("Please wait for transcription and document export to finish."))


def migrate_local_files(root):
    """Keep local settings and diagnostics when upgrading an existing installation."""
    for suffix in (".log", ".ini"):
        old = root / ("Studia" + suffix)
        new = root / ("LectureScribe" + suffix)
        if old.is_file() and not new.exists():
            try:
                old.rename(new)
            except PermissionError:
                # A running older version may still be using these files.
                if suffix == ".ini":
                    return old
    return root / "LectureScribe.ini"


def main():
    os.chdir(ROOT)
    settings_path = migrate_local_files(ROOT)
    if not sys.stderr:
        sys.stderr = open(ROOT / "LectureScribe.log", "a", encoding="utf-8", buffering=1)
    if not sys.stdout:
        sys.stdout = sys.stderr
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window(settings_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
