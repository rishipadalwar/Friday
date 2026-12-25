"""Turns a sentence into exactly one action from a fixed list, using a local model."""
import json
import re

import requests

OLLAMA = "http://127.0.0.1:11434"

APPS = ["whatsapp", "vscode", "brave", "files", "youtube", "gmail", "calendar"]
FOLDERS = ["home", "desktop", "documents", "downloads", "pictures", "music", "videos"]
VOICES = ["emma", "isabella", "bella", "nicole", "sarah", "sky"]
CORNERS = ["bottom-right", "bottom-left", "top-right", "top-left"]
REPEATS = ["never", "daily", "weekdays", "weekly", "monthly", "yearly"]

TEXT = {"type": "string"}
TIME = {"type": "string", "pattern": "^([0-9]{2}:[0-9]{2})?$"}

# Everything Friday can do. The model's answer is forced to match one of these.
ACTIONS = {
    "open_app": {"app": {"enum": APPS}},
    "open_folder": {"folder": {"enum": FOLDERS}},
    "youtube_search": {"query": TEXT},
    "youtube_play": {"query": TEXT},
    "youtube_pick": {"number": {"type": "integer"}},
    "write_code": {"task": TEXT, "file_name": TEXT},
    "web_search": {"query": TEXT},
    "whatsapp_message": {"to": TEXT, "message": TEXT},
    "write_email": {"to": TEXT, "subject": TEXT, "body": TEXT},
    "calendar_add": {"title": TEXT, "day": TEXT, "start_time": TIME, "minutes": {"type": "integer"}, "repeat": {"enum": REPEATS}},
    "calendar_list": {"days": TEXT},
    "calendar_change": {"event": TEXT, "day": TEXT, "new_day": TEXT, "new_time": TIME, "new_minutes": {"type": "integer"}, "new_title": TEXT},
    "calendar_delete": {"event": TEXT, "day": TEXT},
    "set_volume": {"change": {"enum": ["up", "down", "set"]}, "percent": {"type": "integer"}},
    "set_speaking": {"speak": {"type": "boolean"}},
    "set_voice": {"voice": {"enum": [*VOICES, "another"]}},
    "set_speed": {"change": {"enum": ["faster", "slower", "normal"]}},
    "set_corner": {"corner": {"enum": CORNERS}},
    "ask": {"question": TEXT},
    "reply": {"text": TEXT},
}
STEP = {"anyOf": [
    {"type": "object", "properties": {"action": {"const": name}, **args}, "required": ["action", *args], "additionalProperties": False}
    for name, args in ACTIONS.items()
]}
SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "items": STEP, "minItems": 1, "maxItems": 3}}, "required": ["steps"], "additionalProperties": False}

PROMPT = """You are Friday, a calm, friendly voice assistant on Rishi's Windows PC. Rishi's words come from speech recognition, so expect small mistakes. Answer with JSON: the steps that do what he asked, in order. Almost everything is one step. Use two or three only when he asks for separate things, and never add a step he didn't ask for.

Actions:
- open_app: open one of the listed apps. "files" is the file manager.
- open_folder: open a folder.
- youtube_play: play a video, song or anything else he names on YouTube.
- youtube_search: only show YouTube results, when he says search or find and not play.
- youtube_pick: play a video from the page that is already open, by its place: "the first video" is 1.
- write_code: write a program, function, script or web page. It is saved in a file and opened in VS Code by itself, so don't add open_app. "task" is all he said about what the code should do. "file_name" is one to three words joined by _, with no ending.
- web_search: look something up on the web. Use it for news, weather, prices, scores, and anything recent.
- whatsapp_message: write a WhatsApp message. "Message", "text" or "tell" someone means WhatsApp. "to" is the name exactly as spoken. "message" is what that person will read, written from Rishi in first person: "tell Asha I'm late" gives "I'm late", and "ask Asha if she's free" gives "Are you free?". Keep Rishi's own wording and add nothing. "message" is "" if he hasn't said what to write.
- write_email: write a short, complete, natural email signed Rishi. Never make up reasons or facts he didn't give. "to" is the name or address as spoken, or "" if none was given.
- calendar_add: add an appointment, meeting, reminder or event. "title" is short. "day" is the day in Rishi's own words, or "" if he gave none. "minutes" is 60 unless Rishi says otherwise. "start_time" is 24-hour, or "" if he gave no time.
- calendar_list: say what is on the calendar. "days" is the day or days in Rishi's own words.
- calendar_change: move, rename or resize an existing event. "event" is a word or two from its name. "day" is the day it is on now, in his words, or "" if he didn't say. "new_day" is the day it moves to, in his words. Leave every new_ field "" (or 0) unless it changes.
- calendar_delete: cancel an existing event. "day" is the day it is on, in his words, or "" if he didn't say.
- set_volume: how loud you speak. "change" is "set" when he gives a level, otherwise "up" or "down". "percent" is the number he says, or 0.
- set_speaking: false when he wants you quiet, muted or answering in text only. true when he wants to hear you again.
- set_voice: change your voice. emma and isabella are British; bella, nicole, sarah and sky are American. "another" if he doesn't say which.
- set_speed: how fast you speak.
- set_corner: which corner of the screen you sit in.
- ask: ask one short question when you can't tell what Rishi wants.
- reply: chat, or answer a question from general knowledge, in one or two short spoken sentences with no lists or symbols.

Rules:
- You cannot do anything outside these actions. If asked to, use reply to say so. Never use reply to claim that something was done.
- Never work out a date. Copy the words: "next Tuesday", "the 28th". A time without am or pm means the sensible one: meetings are between 8 in the morning and 9 at night.
- When a draft or event is waiting and Rishi asks to change it, answer with the same action again, with everything in it and the change made."""


class BrainError(Exception):
    """The local model can't be reached or didn't answer properly. The text is safe to say aloud."""


EXAMPLES = [
    ("ask mummy if she needs anything from the shop", {"action": "whatsapp_message", "to": "mummy", "message": "Do you need anything from the shop?"}),
    ("send a message to Karan", {"action": "whatsapp_message", "to": "Karan", "message": ""}),
    ("put a call with the bank on Monday at 4.30", {"action": "calendar_add", "title": "Call with the bank", "day": "Monday", "start_time": "16:30", "minutes": 60, "repeat": "never"}),
    ("push the bank call to 6 on Thursday", {"action": "calendar_change", "event": "bank", "day": "", "new_day": "Thursday", "new_time": "18:00", "new_minutes": 0, "new_title": ""}),
    ("play some old Hindi songs", {"action": "youtube_play", "query": "old Hindi songs"}),
    ("open VS Code and make a program that sorts numbers", {"action": "write_code", "task": "a program that sorts numbers", "file_name": "sort_numbers"}),
    ("open youtube and play the second video", {"action": "open_app", "app": "youtube"}, {"action": "youtube_pick", "number": 2}),
    ("open WhatsApp", {"action": "open_app", "app": "whatsapp"}),
    ("how many legs does a spider have", {"action": "reply", "text": "A spider has eight legs."}),
    ("you're too loud", {"action": "set_volume", "change": "down", "percent": 0}),
    ("I can barely hear you", {"action": "set_volume", "change": "up", "percent": 0}),
    ("don't talk, just write", {"action": "set_speaking", "speak": False}),
    ("shut down my computer", {"action": "reply", "text": "I can't do that. I can open apps, play videos, write code, messages and emails, look after your calendar, and change my own settings."}),
]
START = [{"role": "system", "content": PROMPT}]
for _said, *_steps in EXAMPLES:
    START += [{"role": "user", "content": _said}, {"role": "assistant", "content": json.dumps({"steps": _steps})}]


class Brain:
    def __init__(self, model: str, url: str = OLLAMA):
        self.model, self.url = model, url

    def _chat(self, messages, timeout, form=SCHEMA, **options):
        body = {"model": self.model, "messages": messages, "stream": False, "think": False, "keep_alive": "10m",
                **({"format": form} if form else {}), "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 700, **options}}
        try:
            answer = requests.post(f"{self.url}/api/chat", json=body, timeout=timeout)
        except requests.ConnectionError:
            raise BrainError("I can't reach Ollama. Please start it and try again.")
        except requests.Timeout:
            raise BrainError("That took too long to think about. Please try again.")
        if answer.status_code == 404:
            raise BrainError(f"The model {self.model} isn't installed in Ollama yet.")
        if not answer.ok:
            raise BrainError("Ollama had a problem. Please try again.")
        return answer.json()["message"]["content"]

    def ping(self):
        try:
            requests.get(f"{self.url}/api/version", timeout=3)
        except requests.RequestException:
            raise BrainError("I can't reach Ollama. Please start it and try again.")

    def warm_up(self):
        """Load the model and read the prompt, so the first real request is quick."""
        self._chat([*START, {"role": "user", "content": "Hello"}], 300, num_predict=1)

    def rest(self):
        """Take the model out of memory."""
        try:
            requests.post(f"{self.url}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=3)
        except requests.RequestException:
            pass

    def think(self, text: str, history: list, waiting: str = "") -> list[dict]:
        """The steps to take, in order."""
        note = f"[{waiting}]\n" if waiting else ""
        messages = [*START, *history, {"role": "user", "content": note + text}]
        try:
            steps = json.loads(self._chat(messages, 120))["steps"]
            return [{"action": step["action"], **{name: step[name] for name in ACTIONS[step["action"]]}} for step in steps]
        except (ValueError, KeyError, TypeError):
            raise BrainError("Sorry, I didn't follow that. Could you say it again?")

    def write_code(self, task: str, language: str) -> str:
        messages = [{"role": "system", "content": f"You are an expert programmer. Reply with one complete, correct {language} file in a single code block and nothing else. "
                     "Include every import or header it needs, short comments, and a small example that shows it working. Free any memory you allocate."},
                    {"role": "user", "content": f"Write this in {language}: {task}"}]
        answer = self._chat(messages, 240, form=None, num_predict=3000)
        block = re.search(r"```[^\n]*\n(.*?)(?:```|\Z)", answer, re.S)
        code = (block[1] if block else answer).strip()
        if not code:
            raise BrainError("I couldn't write that. Try describing it another way.")
        return code + "\n"
