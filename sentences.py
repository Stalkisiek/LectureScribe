"""Incremental, punctuation-based sentence boundaries for timestamped Whisper text."""
import re

ABBREVIATIONS = set("np. tzn. tj. m.in. ok. tzw. dr. prof. inż. mgr. ul. itd. itp. godz. min. nr. r. zł. ang. pol. zob. e.g. i.e. mr. ms.".split())
CLOSING = '”’»"\')]}'
STAMP = re.compile(r"^\[(\d+):(\d{2}):(\d{2})\]\s*(.+)$")


def records(path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = STAMP.match(line)
        if match:
            h, m, s, text = match.groups()
            yield int(h)*3600 + int(m)*60 + int(s), text.strip()


class Sentences:
    def __init__(self):
        self.text = ""
        self.start = 0
        self.last = 0

    def append(self, timestamp, piece):
        """Return finalized sentences. Leave an unfinished phrase visible as draft."""
        result = []
        for word in piece.split():
            if self.text:
                prev = self.text.rstrip(CLOSING)
                last = prev.split()[-1].lower() if prev.split() else ""
                abbreviation = last in ABBREVIATIONS or re.fullmatch(r"(?:[a-ząćęłńóśźż]\.)+",last)
                split = (prev.endswith(("?", "!")) or
                         (prev.endswith((".", "…")) and not abbreviation))
                if prev.endswith(("...", "…")) and word[0].islower():
                    split = False
                    self.text = self.text.rstrip(".…")
                if timestamp - self.last > 12 or timestamp - self.start > 65:
                    split = True
                if split:
                    result.append(self.finish())
            if not self.text:
                self.start = timestamp
                if word[0].islower() and (len(word) < 2 or not word[1].isupper()):
                    word = word[0].upper() + word[1:]
            elif word[0] not in ",.!?…;:%)]}":
                self.text += " "
            self.text += word
            self.last = timestamp
        return result

    def finish(self):
        item = self.start, self.text
        self.text = ""
        return item

    def draft(self):
        return (self.start, self.text) if self.text else None


def grouped(chunks):
    buffer = Sentences()
    for t, text in chunks:
        yield from buffer.append(t, text)
    if buffer.text:
        yield buffer.finish()
