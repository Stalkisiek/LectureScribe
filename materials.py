from datetime import datetime
import json
import numpy as np
from engine import RATE, stamp
import layout


class SlideDetector:
    """Compare small grayscale frames; reject brief changes and transitions."""
    def __init__(self):
        self.last = self.candidate = None

    @staticmethod
    def changed(a, b):
        return a is None or np.mean(np.abs(a - b) > 24) > .018

    def accept(self, frame):
        sample = np.asarray(frame.convert("L").resize((192, 108)), dtype=np.int16)
        previous, self.candidate = self.candidate, sample
        if self.changed(previous, sample) or not self.changed(self.last, sample):
            return False
        self.last = sample
        return True


def append_event(dest, seconds, label):
    (dest / layout.WORKING).mkdir(exist_ok=True)
    with (dest / layout.MARKS).open("a", encoding="utf-8") as file:
        file.write(f"[{stamp(seconds)}] {label}\n")


def export(dest, subject, title, events, duration, issues, date=None, history=None):
    from docx import Document
    from docx.shared import Cm, Pt, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from PIL import Image

    teal = RGBColor.from_string("057867")
    ink = RGBColor.from_string("142E39")

    def label(p, text):
        r = p.add_run(text)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = teal
        return r

    date = date or datetime.fromtimestamp(dest.stat().st_ctime).date()
    metadata = history.metadata.copy() if history else {}
    # Current documents already contain the previous timeline. Append so that
    # annotations and formatting added in Word survive a continuation.
    append = "resets" in metadata
    if append:
        doc = Document(history.root / layout.DOC)
        old_duration = stamp(history.frames / RATE)
        for paragraph in doc.paragraphs[:3]:
            if " • " in paragraph.text and old_duration in paragraph.text:
                for run in paragraph.runs:
                    run.text = run.text.replace(old_duration, stamp(duration), 1)
                break
        for issue in issues[len(history.issues):]:
            doc.add_paragraph(issue)
        ordered = sorted(events[len(history.events):], key=lambda e: e[0])
    else:
        ordered = sorted(events, key=lambda e: e[0])
        doc = Document()
        section = doc.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.3)
        normal = doc.styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(11.5)
        normal.font.color.rgb = ink
        normal.paragraph_format.line_spacing = 1.16
        normal.paragraph_format.space_after = Pt(6)

        label(section.header.paragraphs[0], "LECTURESCRIBE     /     " + subject.upper())
        footer = section.footer.paragraphs[0]
        footer.alignment = 2
        label(footer, "Transkrypcja automatyczna     /     ")
        page = OxmlElement("w:fldSimple")
        page.set(qn("w:instr"), "PAGE")
        footer._p.append(page)
        heading = doc.add_paragraph()
        run = heading.add_run(title)
        run.bold, run.font.size = True, Pt(24)
        label(doc.add_paragraph(), f"{date}     •     {stamp(duration)}     •     {subject}")
        if (dest / layout.VIDEO).exists():
            doc.add_paragraph(f"Film {layout.VIDEO} zawiera przebieg demonstracji z dźwiękiem. "
                              "Czasy obok wypowiedzi i kadrów wskazują momenty w filmie.")
        for issue in issues:
            doc.add_paragraph(issue)
        markers = [e for e in ordered if e[1] == "mark"]
        if markers:
            doc.add_heading("Ważne momenty", 1)
            for t, _, value in markers:
                p = doc.add_paragraph()
                label(p, stamp(t) + "     ")
                p.add_run(value)
        doc.add_heading("Przebieg wykładu", 1)
        if not any(k == "line" for _, k, _ in ordered):
            doc.add_paragraph("Brak rozpoznanej wypowiedzi. Sprawdź nagranie audio.")
    previous = -100
    for t, kind, value in ordered:
        if kind == "slide":
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            label(p, stamp(t) + "     •     Kadr z wykładu")
            with Image.open(value) as im:
                width = min(16.5, 15 * im.width / im.height)
            doc.add_picture(str(value), width=Cm(width))
            previous = -100
        elif kind == "reset":
            p = doc.add_paragraph()
            label(p, f"{stamp(t)}     {value}")
            previous = -100
        elif kind == "mark":
            label(doc.add_paragraph(), f"{stamp(t)}     •     {value}")
            previous = -100
        elif t - previous >= 28:
            p = doc.add_paragraph()
            label(p, stamp(t) + "     ")
            p.add_run(value)
            previous = t
        else:
            p.add_run(" " + value)
    (dest / layout.WORKING).mkdir(exist_ok=True)
    doc.save(str(dest / layout.DOC))
    metadata.update(subject=subject, title=title, issues=issues, sentences=True)
    metadata["resets"] = metadata.get("resets", []) + [t for t, kind, _ in ordered if kind == "reset"]
    (dest / layout.META).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    if append and (history.root / layout.PROMPT).is_file():
        prompt = (history.root / layout.PROMPT).read_text(encoding="utf-8")
        for issue in issues[len(history.issues):]:
            prompt += "\n" + issue
        (dest / layout.PROMPT).write_text(prompt, encoding="utf-8")
        return
    (dest / layout.PROMPT).write_text(
        f"# {subject} — {title}\n\n"
        f"Na podstawie {layout.TEXT}, dostępnych znaczników z {layout.MARKS} i obrazów z folderu {layout.SLIDES} "
        "opracuj szczegółowe notatki akademickie po polsku w nowym pliku Word. "
        "Zachowaj definicje, wzory wraz z oznaczeniami, przykłady, tok rozumowania i uwagi "
        "prowadzącego o egzaminie. Połącz treść slajdów z komentarzem wykładowcy. "
        f"Jeżeli istnieje {layout.VIDEO}, przeanalizuj również demonstracje, także w trakcie ciszy, "
        "i opisz widoczne czynności krok po kroku, podając czasy w filmie. "
        "Wskaż niepewne fragmenty ze znacznikiem czasu. Nie dopowiadaj brakującej treści. "
        "Na końcu dodaj pytania powtórkowe z odpowiedziami.\n\n"
        + "\n".join(issues), encoding="utf-8")
