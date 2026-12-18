"""Opt-in Teams exit. Only an explicit sign-off followed by silence can arm it."""
import re

# Require a closing statement, not an announcement about a future ending.
BREAK = re.compile(
    r"\b(?:przerw\w*|wróc\w*|wrac\w*|powróc\w*|za chwilę|za moment|poczekaj\w*|"
    r"zastanow\w*|zanim|jeszcze|nie kończ\w*|nie zakończ\w*|nie jest to koniec|"
    r"jeżeli|jeśli|powiedzmy|na przykład|przykładowo|gdyby|zostań\w*|"
    r"wyobraź\w*|za \d+ minut\w*|za kilka minut|zaczniemy|kontynuuj\w*|"
    r"be back|break|pause|before we|not over|hang on|one moment|stay on|for example)\b")
END = re.compile(
    r"\b(?:(?:kończymy|zakończmy|kończę|zamykam|zakończymy|zakończę) "
    r"(?:(?:już|nasz|nasze|ten|to|dzisiejszy|dzisiejsze|na dziś|na dzisiaj|tym samym) )*"
    r"(?:wykład|zajęcia|spotkanie|ćwiczenia|laboratorium)|"
    r"(?:na dziś|na dzisiaj) (?:już )?(?:kończymy|skończymy|zakończymy|zakończmy|kończę)|"
    r"na tym (?:już )?(?:kończymy|skończymy|zakończymy|zakończmy|kończę)(?=$| dziękuj| do widzenia)|"
    r"(?:to )?(?:już )?(?:wszystko|tyle) na (?:dzisiaj|dziś)|"
    r"na (?:dzisiaj|dziś) (?:to )?(?:już )?(?:wszystko|tyle|koniec)|"
    r"(?:to|i to) (?:już )?koniec (?:dzisiejszego |naszego )?(?:wykładu|spotkania|zajęć)|"
    r"(?:that's|that is) (?:all|it) for today|this concludes (?:the |our |today's )?(?:lecture|class|meeting)|"
    r"(?:class|the meeting|the lecture) is (?:over|dismissed))\b")
BYE = re.compile(r"\b(?:do widzenia|do zobaczenia|do usłyszenia|goodbye|see you next (?:week|time))\b")
THANKS = re.compile(r"\b(?:dziękuj\w*|dzięki|miłego (?:dnia|wieczoru|weekendu)|thank you|thanks|have a nice)\b")
FAREWELL_ONLY = re.compile(r"(?:(?:dziękuj\w*|bardzo|dzięki|za uwagę|za udział|do widzenia|do zobaczenia|"
                           r"do usłyszenia|miłego (?:dnia|wieczoru|weekendu)|nawzajem|goodbye|thank you|bye) *)+")


class Closing:
    def __init__(self):
        self.recent = []
        self.armed = None

    def heard(self, text, now):
        clean = re.sub(r"[^\w']+", " ", text.lower()).strip()
        if not clean:
            return
        self.recent = [(t, s) for t, s in self.recent if now-t < 25]
        self.recent.append((now, clean))
        phrase = " ".join(s for _,s in self.recent)
        if BREAK.search(phrase) or "?" in text:
            self.armed = None
            return
        match = END.search(phrase)
        explicit = match and len(phrase[match.end():].split()) <= 12
        if explicit and re.search(r"\b(?:za (?!uwagę|udział|obecność)|po|kiedy|potem|ale|później|dopiero|in a|after)\b",phrase[match.end():]):
            explicit = False
        if explicit or (BYE.search(phrase) and THANKS.search(phrase)):
            self.armed = now
            self.recent.clear()
        elif self.armed is not None:
            self.armed = now if FAREWELL_ONLY.fullmatch(clean) else None

    def remaining(self, now, last_audio, seconds):
        if self.armed is None:
            return None
        return max(0, seconds - (now - max(last_audio, self.armed)))


def is_teams(target):
    import window_source
    return bool(target and target.valid() and window_source.app_name(target.pid).lower() in ("ms-teams","teams"))


def leave_button(target):
    """Match only the Teams hangup control on the selected HWND. Never send keys."""
    import comtypes.client as client
    uia = client.GetModule("UIAutomationCore.dll")
    api = client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
    if not is_teams(target):
        return None
    root = api.ElementFromHandle(target.hwnd)
    selector = api.CreatePropertyCondition(uia.UIA_AutomationIdPropertyId,"hangup-button")
    found = root.FindAll(uia.TreeScope_Descendants, selector)
    if found.Length != 1:
        return None
    button = found.GetElement(0)
    if (button.CurrentControlType != uia.UIA_ButtonControlTypeId or not button.CurrentIsEnabled or
            not re.fullmatch(r"(?:leave|opuść|rozłącz|hang up)(?:\s*\([^)]*\))?", button.CurrentName.strip(), re.I)):
        return None
    return button.GetCurrentPattern(uia.UIA_InvokePatternId).QueryInterface(uia.IUIAutomationInvokePattern)


def depart(target, cancelled, still_quiet, notify):
    import comtypes
    comtypes.CoInitialize()
    try:
        if cancelled.is_set():
            return
        if not target.valid():
            notify("closed")
            return
        button = leave_button(target)
        if button is None:
            notify("missing")
            return
        if cancelled.is_set() or not still_quiet() or not is_teams(target):
            notify("cancelled")
            return
        button.Invoke()
        for _ in range(10):
            if cancelled.wait(.6):
                return
            if not target.valid() or leave_button(target) is None:
                notify("left")
                return
        notify("missing")
    except Exception:
        notify("missing")
    finally:
        comtypes.CoUninitialize()
