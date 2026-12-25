"""The conversation: takes what you said, decides what happens, and asks before anything final.

Two rules live here and not in the model. A WhatsApp message goes out only after you say
"send", and the calendar changes only after you say yes. Both are plain word checks.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Callable

from . import when
from .brain import VOICES, BrainError
from .contacts import Contact
from .desktop import DesktopError
from .gcal import CalendarError, Event

FORGET_AFTER = timedelta(minutes=5)

POLITE = r"(?:(?:ok|okay|yes|yeah|yep|please|friday|hey|alright|and|now|just|sure|go ahead) )*"
# "Sand it" and "sent it" are how speech recognition sometimes hears "send it".
SEND = re.compile(POLITE + r"(?:(?:send|sent|sand)(?: (?:it|this|that|the message|message|now))*|hit send|press send)(?: (?:please|friday|now|to (?:him|her|them)))*")
YES = r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|correct|right|perfect|please|please do|do it|go ahead|that's right|that is right|sounds good|friday{extra})(?: |$))+"
YES_TO = {"calendar_add": "|add it|book it|save it", "calendar_change": "|move it|change it", "calendar_delete": "|delete it|remove it"}
NO = re.compile(POLITE + r"(?:no|nope|nah|cancel|cancel that|stop|don't|do not|don't send(?: it)?|do not send(?: it)?|never mind|nevermind|forget it|leave it|discard(?: it)?|delete it|scrap it)(?: (?:please|thanks|thank you|friday|don't|cancel(?: it| that)?|send(?: it)?))*")
APP_NAMES = {
    "whatsapp": "whatsapp", "whats app": "whatsapp", "vs code": "vscode", "vscode": "vscode", "visual studio code": "vscode", "v s code": "vscode",
    "brave": "brave", "brave browser": "brave", "browser": "brave", "file manager": "files", "file explorer": "files", "files": "files", "explorer": "files",
    "youtube": "youtube", "you tube": "youtube", "gmail": "gmail", "g mail": "gmail", "calendar": "calendar", "google calendar": "calendar",
}
APP_TITLES = {"whatsapp": "WhatsApp", "vscode": "VS Code", "brave": "Brave", "files": "your files", "youtube": "YouTube", "gmail": "Gmail", "calendar": "your calendar"}
OPEN = re.compile(r"(?:(?:hey |ok |okay )?friday )?(?:please |can you |could you )?(?:open|launch|start)(?: up)?(?: my| the)? (.+?)(?: for me)?(?: please)?")
CALLED = re.compile(r"\s*(?:(?:hey|hi|hello|ok|okay)[, ]+friday\b[,.!?]*|friday[,.!?]+|friday(?= (?:open|launch|send|tell|ask|message|text|schedule|add|set|what|play|search|find|write|cancel|move|remind|put|book|can|could|please|show|start|delete)\b))\s*", re.I)
SEVERAL = re.compile(r"\b(and|then|also|after|plus)\b|[,;]", re.I)
# Opening the app is already part of these.
REPEATED = {("vscode", "write_code"), ("youtube", "youtube_play"), ("youtube", "youtube_search")}
PLACES = {w: n for n, pair in enumerate([("first", "1st"), ("second", "2nd"), ("third", "3rd"), ("fourth", "4th"), ("fifth", "5th")], 1) for w in pair}
PICK = re.compile(POLITE + r"(?:(open|launch|start|go to)(?: up)? (?:youtube|you tube) (?:and |then |and then ))?(?:play|open|click|click on|start) (?:the )?(" + "|".join(PLACES) + r"|top|a|any|some|random)(?: random)? (?:video|one|result)s?(?: (?:on|from) (?:youtube|you tube|it|there|the page|the screen))?(?: please)?")
# What you might call a language, its name for the model, and its file ending. The first match wins.
LANGUAGES = [(r"c\+\+|cpp|c plus plus", "C++", ".cpp"), (r"c#|c sharp", "C#", ".cs"), (r"javascript|java script|js", "JavaScript", ".js"), (r"typescript|type script", "TypeScript", ".ts"),
             (r"java", "Java", ".java"), (r"python", "Python", ".py"), (r"in c|c program|c code|c language", "C", ".c"), (r"html|css|web ?page|web ?site", "HTML", ".html"), (r"sql", "SQL", ".sql"),
             (r"golang|in go", "Go", ".go"), (r"rust", "Rust", ".rs"), (r"php", "PHP", ".php"), (r"kotlin", "Kotlin", ".kt"), (r"power ?shell", "PowerShell", ".ps1")]
GROW = re.compile(r"(?:(?:hey )?friday )?(?:come back|full screen|fullscreen|get bigger|go (?:big|full screen))")
MUTE = re.compile(POLITE + r"(?:(?:don't|do not|stop) (?:speak|speaking|talk|talking)(?: (?:to me|out loud|aloud|anymore|any more))?|mute(?: yourself)?|be quiet|be silent|(?:just |only )?text only|(?:just|only) text)(?: (?:and )?(?:just|only) (?:text|write|type))?(?: (?:me|please|friday|now|from now on))*")
UNMUTE = re.compile(POLITE + r"(?:unmute(?: yourself)?|(?:speak|talk)(?: to me)? again|start (?:speaking|talking)(?: again)?|you can (?:speak|talk)(?: again| now)?)(?: (?:please|friday|now))*")
SHRINK = re.compile(r"(?:(?:hey )?friday )?(?:minimi[sz]e|get smaller|go (?:small|away|to the corner)|shrink)")


@dataclass
class Reply:
    say: str
    card: list = field(default_factory=list)     # rows of [name, value] to show
    window: str = ""                             # "corner", "full" or "" to leave it


@dataclass
class Waiting:
    """Something held until you answer."""
    kind: str                                    # whatsapp | confirm | choose | message | details
    since: datetime
    note: str                                    # told to the model, so "make it 5" makes sense
    card: list = field(default_factory=list)
    action: dict = field(default_factory=dict)
    contact: Contact | None = None
    run: Callable | None = None                  # confirm: do it and return what to say. choose: takes the option.
    options: list = field(default_factory=list)  # choose: (label, value)


def words(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower().replace("’", "'")).split())


def listed(items: list[str], last: str = "and") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {last} " + items[-1]


class Assistant:
    def __init__(self, brain, desktop, calendar, contacts, now: Callable[[], datetime] = datetime.now, settings=None, tune: Callable = lambda name, value: None,
                 tell: Callable = lambda text: None):
        self.settings, self.tune, self.tell = settings, tune, tell
        self.brain, self.desktop, self.calendar, self.contacts, self.now = brain, desktop, calendar, contacts, now
        self.waiting: Waiting | None = None
        self.history: list[dict] = []

    # ---- the way in -------------------------------------------------------

    def handle(self, text: str) -> Reply:
        if self.waiting and self.now() - self.waiting.since > FORGET_AFTER:
            self.waiting = None
        text = CALLED.sub("", text, count=1) if CALLED.match(text) else text      # her name is also a weekday
        if not text.strip():
            return Reply("Yes?")
        try:
            return self._answer_waiting(text) or self._shortcut(text) or self._think(text)
        except (BrainError, DesktopError, CalendarError) as problem:
            return Reply(str(problem), self.waiting.card if self.waiting else [])

    def _answer_waiting(self, text: str) -> Reply | None:
        w, said = self.waiting, words(text)
        if not w:
            if SEND.fullmatch(said):
                return Reply("There's no message waiting to be sent.")
            return None
        agreed = re.fullmatch(YES.replace("{extra}", YES_TO.get(w.action.get("action"), "")), said)
        if w.kind == "confirm" and agreed:         # before NO: "delete it" agrees to a deletion
            say = w.run()
            self.waiting = None
            return Reply(say)
        if NO.fullmatch(said):
            self.waiting = None
            if w.kind == "whatsapp":
                self.desktop.whatsapp_clear(w.action["message"])
                return Reply("Okay, I didn't send it.")
            return Reply("Okay, I've left it.")
        if w.kind == "whatsapp":
            if SEND.fullmatch(said):
                self.desktop.whatsapp_send(w.action["message"])      # raises, and keeps waiting, if it can't be sure
                self.waiting = None
                return Reply(f"Sent to {w.contact.name}.")
            if agreed:
                return Reply("Say send, and I'll send it.", w.card)
        if w.kind == "choose" and (choice := self._pick(said, w.options)) is not None:
            self.waiting = None
            return w.run(choice)
        return None

    @staticmethod
    def _pick(said: str, options: list):
        said = re.sub(r"\b(first|second|third|fourth|fifth) one\b", r"\1", said)      # "the second one" isn't number one
        for n, pattern in enumerate((r"\b(first|one|1)\b", r"\b(second|two|2)\b", r"\b(third|three|3)\b", r"\b(fourth|four|4)\b", r"\b(fifth|five|5)\b")[:len(options)]):
            if len(said.split()) <= 4 and re.search(pattern, said):
                return options[n][1]
        spoken = set(said.split()) - {"the", "with", "at", "on"}
        hits = [len(spoken & set(words(label).split())) for label, _ in options]
        best = max(hits)
        return options[hits.index(best)][1] if best and hits.count(best) == 1 else None

    def _shortcut(self, text: str) -> Reply | None:
        """Plain requests that don't need the model, so they are instant."""
        said = words(text)
        if m := OPEN.fullmatch(said):
            if app := APP_NAMES.get(m[1]):
                return self.do_open_app(app=app)
        if re.fullmatch(r"(?:what's|what is|tell me|what) (?:the )?time(?: is it)?(?: now| right now)?(?: please)?", said):
            return Reply(f"It's {when.say_time(self.now())}.")
        if re.fullmatch(r"(?:what's|what is|tell me|what) (?:(?:the|today's) )?(?:date|day)(?: is it)?(?: today)?(?: please)?", said):
            return Reply(f"It's {when.say_day(self.now().date(), self.now().date()).removeprefix('today, ')}.")
        if m := PICK.fullmatch(said):
            if m[1]:
                self.desktop.open_app("youtube")
            return self.do_youtube_pick(PLACES.get(m[2], 1))
        if MUTE.fullmatch(said):
            return self.do_set_speaking(False)
        if UNMUTE.fullmatch(said):
            return self.do_set_speaking(True)
        if GROW.fullmatch(said):
            return Reply("I'm here.", window="full")
        if SHRINK.fullmatch(said):
            return Reply("Okay.", window="corner")
        return None

    def _think(self, text: str) -> Reply:
        steps = self.brain.think(text, self.history[-8:], self.waiting.note if self.waiting else "")
        if not SEVERAL.search(text):                   # one request is one step, whatever the model adds
            steps = steps[:1]
        steps = [step for step, after in zip(steps, [*steps[1:], {}]) if (step.get("app"), after.get("action")) not in REPEATED]
        self._text, before, replies, done = text, self.waiting, [], []
        for action in steps:
            if replies and self.waiting and self.waiting is not before:
                replies.append(Reply("Then ask me for the rest."))
                break
            try:
                replies.append(self._step(action))
            except (DesktopError, CalendarError, BrainError) as problem:
                if not replies:
                    raise
                replies.append(Reply(str(problem)))
                break
            done.append(action)
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": json.dumps({"steps": done})}]
        return Reply(" ".join(r.say for r in replies), next((r.card for r in reversed(replies) if r.card), []), next((r.window for r in reversed(replies) if r.window), ""))

    def _step(self, action: dict) -> Reply:
        name = action["action"]
        # Small models sometimes call a correction to an unsaved event a change to a saved one.
        if self.waiting and self.waiting.action.get("action") == "calendar_add" and name == "calendar_change":
            old = self.waiting.action
            action = {"action": name, "repeat": old["repeat"], "day": action["new_day"] or action["day"], "start_time": action["new_time"] or old["start_time"],
                      "minutes": action["new_minutes"] or old["minutes"], "title": action["new_title"] or old["title"]}
            name = action["action"] = "calendar_add"
        return getattr(self, "do_" + name)(**{k: v for k, v in action.items() if k != "action"})

    def _said(self, phrase: str) -> bool:
        """Whether a phrase the model reports really came from you."""
        heard = set(words(self._text).split())
        return bool(phrase) and set(words(phrase).split()) <= heard

    def _choose(self, question: str, options: list, then: Callable) -> Reply:
        labels = [label for label, _ in options]
        self.waiting = Waiting("choose", self.now(), f"Rishi was asked: {question} Options: {'; '.join(labels)}.", run=then, options=options,
                               card=[[str(n), label] for n, label in enumerate(labels, 1)])
        return Reply(f"{question} {listed(labels, 'or')}?", self.waiting.card)

    # ---- apps and searches ------------------------------------------------

    def do_open_app(self, app: str) -> Reply:
        self.desktop.open_app(app)
        return Reply(f"Opening {APP_TITLES[app]}.", window="corner")

    def do_open_folder(self, folder: str) -> Reply:
        self.desktop.open_folder(folder)
        return Reply(f"Opening your {folder} folder.", window="corner")

    def do_youtube_search(self, query: str) -> Reply:
        self.desktop.youtube(query)
        return Reply(f"Here's {query} on YouTube.", window="corner")

    def do_youtube_play(self, query: str) -> Reply:
        found = self.desktop.youtube_play(query)
        return Reply(f"Playing {query}." if found else f"Here's {query} on YouTube.", window="corner")

    def do_youtube_pick(self, number: int) -> Reply:
        number = max(1, min(20, number))
        self.desktop.youtube_pick(number)
        return Reply("Playing it now.", window="corner")

    def do_write_code(self, task: str, file_name: str) -> Reply:
        language, ending = self._language(self._text) or self._language(self.settings.code_language) or ("C++", ".cpp")
        self.tell(f"Writing it in {'C plus plus' if language == 'C++' else language}.")
        code = self.brain.write_code(task, language)
        name = re.sub(r"\W+", "_", file_name.lower()).strip("_")[:40] or "code"
        if language == "Java" and (public := re.search(r"public (?:final )?class (\w+)", code)):
            name = public[1]                           # Java insists on this
        file = self.desktop.save_code(name, ending, code)
        return Reply("Done, it's open in VS Code. I haven't run it.", [["File", file], ["Folder", "Documents, Friday code"]], "corner")

    @staticmethod
    def _language(text: str) -> tuple[str, str] | None:
        return next(((name, ending) for pattern, name, ending in LANGUAGES if re.search(rf"(?<!\w)(?:{pattern})(?![\w+#])", text.lower())), None)

    def do_web_search(self, query: str) -> Reply:
        self.desktop.web_search(query)
        return Reply(f"Searching for {query}.", window="corner")

    def do_ask(self, question: str) -> Reply:
        return Reply(question, self.waiting.card if self.waiting else [])

    def do_reply(self, text: str) -> Reply:
        return Reply(text, self.waiting.card if self.waiting else [])

    # ---- her own settings -------------------------------------------------

    def _tuned(self, say: str) -> Reply:
        return Reply(say, self.waiting.card if self.waiting else [])

    def do_set_volume(self, change: str, percent: int) -> Reply:
        now, heard = self.settings.volume, self._text.lower()
        number = re.search(r"\b(\d{1,3})\b", heard)
        if number and not re.search(r"\bby\b", heard):
            level = int(number[1])
        elif re.search(r"\b(full|max|maximum|loudest)\b", heard):
            level = 100
        elif re.search(r"\bhalf\b", heard):
            level = 50
        else:
            step = int(number[1]) if number else 20
            level = now + step if change == "up" else now - step
        if number and level == 0:
            return self.do_set_speaking(False)
        level = max(5, min(100, level))
        if level == now:
            return self._tuned("I'm already as loud as I can go. You can turn up your PC's volume." if level == 100 else f"My volume is already {level} percent.")
        self.tune("volume", level)
        return self._tuned(f"My volume is now {level} percent." + ("" if self.settings.speak else " I'm still only writing, so say speak again to hear me."))

    def do_set_speaking(self, speak: bool) -> Reply:
        self.tune("speak", speak)
        return self._tuned("Okay, I'll speak again." if speak else "Okay, just text from now on. Say speak again when you want my voice back.")

    def do_set_voice(self, voice: str) -> Reply:
        if voice == "another":
            voice = VOICES[(VOICES.index(self.settings.voice) + 1) % len(VOICES)] if self.settings.voice in VOICES else VOICES[0]
        self.tune("voice", voice)
        return self._tuned(f"This is {voice.capitalize()}'s voice.")

    def do_set_speed(self, change: str) -> Reply:
        speed = 1.05 if change == "normal" else round(max(.7, min(1.6, self.settings.voice_speed + (.15 if change == "faster" else -.15))), 2)
        if speed == self.settings.voice_speed:
            return self._tuned("I'm already speaking at that speed.")
        self.tune("voice_speed", speed)
        return self._tuned({"faster": "I'll speak a bit faster.", "slower": "I'll speak a bit slower.", "normal": "Back to my normal speed."}[change])

    def do_set_corner(self, corner: str) -> Reply:
        self.tune("corner", corner)
        return self._tuned(f"I've moved to the {corner.replace('-', ' ')}.")

    # ---- WhatsApp and email -----------------------------------------------

    def do_whatsapp_message(self, to: str, message: str) -> Reply:
        old = self.waiting
        # The model repeats the same name when you are changing the draft that is already open.
        if old and old.kind in ("whatsapp", "message") and set(words(to).split()) <= set(words(old.contact.name).split()):
            return self._draft(old.contact, message)
        if not to.strip():
            return Reply("Who should I message?")
        if re.fullmatch(r"\+?[\d\s-]{10,}", to.strip()):
            from .contacts import phone_number
            return self._draft(Contact(to.strip(), phone_number(to, self.contacts.code)), message)
        found = self.contacts.find(to)
        if not found:
            return Reply(f"I can't find {to} with a phone number in your contacts.")
        if len(found) > 1:
            label = lambda c: c.name if sum(o.name == c.name for o in found) == 1 else f"{c.name} ending {c.phone[-3:]}"
            return self._choose("Which one?", [(label(c), c) for c in found], lambda c: self._draft(c, message))
        return self._draft(found[0], message)

    def _draft(self, contact: Contact, message: str) -> Reply:
        message = message.strip()
        if not message:
            self.waiting = Waiting("message", self.now(), f'Rishi was asked what to say to {contact.name} on WhatsApp. His answer is the message: use whatsapp_message with to "{contact.name}".', contact=contact)
            return Reply(f"What should I say to {contact.name}?")
        if not contact.phone:
            return Reply(f"That doesn't look like a full phone number for {contact.name}.")
        previous = self.waiting.action["message"] if self.waiting and self.waiting.kind == "whatsapp" else ""
        self.desktop.whatsapp_draft(contact.phone, message, replacing=previous)
        card = [["WhatsApp", contact.name], ["Message", message]]
        self.waiting = Waiting("whatsapp", self.now(), f'This WhatsApp message to {contact.name} is written but not sent: "{message}"', card,
                               {"action": "whatsapp_message", "to": contact.name, "message": message}, contact)
        stop = "" if message[-1] in ".!?" else "."
        return Reply(f"To {contact.name}: {message}{stop} Say send when you're ready.", card, "corner")

    def do_write_email(self, to: str, subject: str, body: str) -> Reply:
        address = to.strip() if re.fullmatch(r"\S+@\S+\.\S+", to.strip()) else ""
        note = ""
        if to.strip() and not address:
            found = self.contacts.find(to, "email")
            if len(found) > 1:
                return self._choose("Which one?", [(c.name, c) for c in found], lambda c: self._email(c.email, subject, body))
            address = found[0].email if found else ""
            note = "" if found else f" I don't have an email address for {to}, so please add it."
        return self._email(address, subject, body, note)

    def _email(self, address: str, subject: str, body: str, note: str = "") -> Reply:
        self.desktop.gmail(address, subject, body)
        return Reply(f"Your email is ready in Gmail. Check it, then press Send.{note}", window="corner")

    # ---- calendar ---------------------------------------------------------

    def _confirm(self, question: str, action: dict, card: list, run: Callable) -> Reply:
        self.waiting = Waiting("confirm", self.now(), f"Rishi was asked to confirm this, and it isn't saved yet: {json.dumps(action)}", card, action, run=run)
        return Reply(question, card)

    def do_calendar_add(self, title: str, day: str, start_time: str, minutes: int, repeat: str) -> Reply:
        today, old = self.now().date(), self.waiting.action if self.waiting else {}
        editing = old.get("action") == "calendar_add"
        on = (when.day(day, today) if self._said(day) else None) or when.day(self._text, today)
        if not on and editing:
            on = date.fromisoformat(old["on"])
        heard_time = when.clock(self._text, self.now())
        if heard_time:
            start_time = f"{heard_time:%H:%M}"
        elif not self._time_said(start_time):
            start_time = old["start_time"] if editing else ""
        if not on:
            if not start_time:
                return self._need_day(title, "What day and time")
            now = self.now()                       # "at 6" with no day means the next time it is 6
            on = today if time.fromisoformat(start_time) > now.time() else today + timedelta(1)
        if not re.search(r"\b(every|each|daily|weekly|monthly|yearly|weekdays|birthday|anniversary|repeat\w*)\b", self._text.lower()):
            repeat = old.get("repeat", "never") if editing else "never"
        if not start_time and not re.search(r"\b(all day|whole day|birthday|anniversary|holiday)\b", self._text.lower()) and not (editing and not old["start_time"]):
            return self._need_day(title, "What time", on)
        minutes = minutes if 5 <= minutes <= 1440 else 60
        title = title.strip()[:1].upper() + title.strip()[1:] or "Event"
        start = datetime.combine(on, time.fromisoformat(start_time)) if start_time else on
        action = {"action": "calendar_add", "title": title, "day": when.say_day(on, today), "on": on.isoformat(), "start_time": start_time, "minutes": minutes, "repeat": repeat}

        spoken = self._describe(start, minutes, today) + (f", repeating {repeat}" if repeat != "never" else "")
        extra = ""
        if start_time:
            if start < self.now():
                extra = " That time has already passed."
            clash = [e.title for e in self.calendar.between(on, on) if not e.all_day and e.start < start + timedelta(minutes=minutes) and e.end > start]
            if clash:
                extra += f" You already have {listed(clash)} then."
        card = [["New event", title], ["When", spoken]]
        def save():
            self.calendar.add(title, start, minutes, repeat)
            return f"Done. {title} is in your calendar."
        return self._confirm(f"{title}, {spoken}.{extra} Shall I add it?", action, card, save)

    def _time_said(self, start_time: str) -> bool:
        """Guards against a made-up time: there has to be a number or time word in what you said."""
        return bool(start_time) and bool(re.search(
            r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight|midday|morning|afternoon|evening|night|tonight|half|quarter)\b",
            re.sub(r"\b\d{1,2}(st|nd|rd|th)\b", "", self._text.lower())))

    def _need_day(self, title: str, question: str, on: date | None = None) -> Reply:
        today = self.now().date()
        known = {"action": "calendar_add", "title": title, "on": (on or today).isoformat(), "day": when.say_day(on, today) if on else "", "start_time": "", "minutes": 60, "repeat": "never"}
        self.waiting = Waiting("details", self.now(), f"Rishi was asked: {question} is it? His answer completes this event, so use calendar_add: {json.dumps(known)}", action=known)
        return Reply(f"{question} is {title}{' on ' + when.say_day(on, today) if on else ''}?")

    @staticmethod
    def _describe(start, minutes: int, today: date) -> str:
        if not isinstance(start, datetime):
            return f"{when.say_day(start, today)}, all day"
        return f"{when.say_day(start.date(), today)}, {when.say_time(start)} to {when.say_time(start + timedelta(minutes=minutes))}"

    def do_calendar_list(self, days: str) -> Reply:
        today = self.now().date()
        first, last = when.span(days if self._said(days) else self._text, today)
        events = self.calendar.between(first, last)
        if first == today:                          # what is already over isn't worth reading out
            events = [e for e in events if e.all_day or e.end > self.now()]
        label = when.say_day(first, today).split(",")[0] if first == last else "then"
        if not events:
            return Reply(f"You have nothing {'on ' if label not in ('today', 'tomorrow', 'then') else ''}{label}.")
        at = lambda e: "all day" if e.all_day else f"at {when.say_time(e.start)}"
        on = lambda e: "" if first == last else f"{when.say_day(e.day, today).split(',')[0]} "
        card = [[f"{e.day:%a} {e.day.day}" + ("" if e.all_day else f", {when.say_time(e.start)}"), e.title] for e in events[:12]]
        spoken = listed([f"{e.title}, {on(e)}{at(e)}" for e in events[:4]])
        more = f", and {len(events) - 4} more on screen" if len(events) > 4 else ""
        count = "one thing" if len(events) == 1 else f"{len(events)} things"
        return Reply(f"You have {count} {'on ' if label not in ('today', 'tomorrow', 'then') else ''}{label}: {spoken}{more}.", card, "full" if more else "")

    def _find_event(self, event: str, day: str, then: Callable) -> Reply:
        today = self.now().date()
        on = when.day(day, today) if self._said(day) else None
        found = self.calendar.search(event, on, on) if on else []
        if not found:
            found = [e for e in self.calendar.search(event, today, today + timedelta(60)) if e.all_day or e.end > self.now()]
        if not found:
            return Reply(f"I can't find {event} in the next two months of your calendar.")
        if len(found) == 1:
            return then(found[0])
        label = lambda e: f"{e.title} on {e.day:%A} {e.day.day} {e.day:%B}" + ("" if e.all_day else f" at {when.say_time(e.start)}")
        return self._choose("Which one?", [(label(e), e) for e in found[:4]], then)

    def do_calendar_change(self, event: str, day: str, new_day: str, new_time: str, new_minutes: int, new_title: str) -> Reply:
        heard, said_new_day, time_said = self._text.lower(), self._said(new_day), self._time_said(new_time)
        if heard_time := when.clock(self._text, self.now()):
            new_time, time_said = f"{heard_time:%H:%M}", True
        if not re.search(r"\b(rename|call|title|name)\b", heard):
            new_title = ""
        if not re.search(r"\b(minutes?|hours?|long|longer|shorter)\b", heard):
            new_minutes = 0
        def then(e: Event) -> Reply:
            today = self.now().date()
            on = (when.day(new_day, today) if said_new_day else None) or e.day
            minutes = new_minutes if 5 <= new_minutes <= 1440 else 60 if e.all_day else int((e.end - e.start).total_seconds() // 60)
            at = time.fromisoformat(new_time) if time_said else None if e.all_day else e.start.time()
            start = datetime.combine(on, at) if at else on
            title = new_title.strip() or e.title
            if (start, title) == (e.start, e.title) and (e.all_day or e.start + timedelta(minutes=minutes) == e.end):
                return Reply(f"What should I change about {e.title}?")
            spoken = self._describe(start, minutes, today)
            card = [["Change", e.title], ["To", (title + ", " if title != e.title else "") + spoken]]
            def save():
                self.calendar.change(e, title, start, minutes)
                return f"Done. {title} is now {spoken}."
            action = {"action": "calendar_change", "event": e.title, "day": when.say_day(e.day, today), "new_day": when.say_day(on, today), "new_time": f"{at:%H:%M}" if at else "", "new_minutes": minutes, "new_title": ""}
            return self._confirm(f"Move {e.title} to {spoken}?" if title == e.title else f"Rename {e.title} to {title}, {spoken}?", action, card, save)
        return self._find_event(event, day, then)

    def do_calendar_delete(self, event: str, day: str) -> Reply:
        def then(e: Event) -> Reply:
            today = self.now().date()
            minutes = 0 if e.all_day else int((e.end - e.start).total_seconds() // 60)
            spoken = self._describe(e.start, minutes, today)
            def remove():
                self.calendar.delete(e)
                return f"Done. {e.title} is off your calendar."
            return self._confirm(f"Delete {e.title}, {spoken}?", {"action": "calendar_delete", "event": e.title, "day": when.say_day(e.day, today)}, [["Delete", e.title], ["When", spoken]], remove)
        return self._find_event(event, day, then)
