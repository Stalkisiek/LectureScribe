"""Paths relative to a lecture folder, including standalone continuation clips."""

WORKING = "Working"
TEXT = "Transcript.txt"
VIDEO = "Video/Lecture.mp4"
AUDIO = f"{WORKING}/Recording.wav"
SCREEN = f"{WORKING}/Screen.mkv"
DOC = f"{WORKING}/Lecture.docx"
META = f"{WORKING}/Lecture.json"
MARKS = f"{WORKING}/Markers.txt"
PROMPT = f"{WORKING}/Notes.md"
SLIDES = "Slides"
OLD_SLIDES = f"{WORKING}/Slides"
OLD_PARTS = f"{WORKING}/Parts"
LOCK = f"{WORKING}/.lecturescribe.lock"
OLD_LOCK = f"{WORKING}/.studia.lock"

OUTPUTS = (DOC, TEXT, AUDIO, VIDEO, MARKS, META, PROMPT)
LEGACY = {
    TEXT: "Transkrypcja.txt", AUDIO: "Nagranie.wav", VIDEO: "Pokaz.mp4",
    DOC: "Wyklad.docx", META: "Wyklad.json", MARKS: "Znaczniki.txt",
    PROMPT: "Do notatek.md", SLIDES: "Slajdy", SCREEN: "Ekran.mkv",
    OLD_PARTS: "Czesci", LOCK: ".studia.lock",
}


def is_legacy(root):
    return not (root / AUDIO).exists() and (root / LEGACY[AUDIO]).is_file()


def existing(root, name):
    """Resolve all inputs using the same layout, even when optional files are absent."""
    if is_legacy(root):
        return root / LEGACY[name]
    if name == SLIDES and not (root / SLIDES).exists() and (root / OLD_SLIDES).is_dir():
        return root / OLD_SLIDES
    return root / name
