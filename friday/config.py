"""Where Friday keeps things, and the settings you can change."""
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = Path(os.environ.get("FRIDAY_MODELS", ROOT / "models"))


def data_dir() -> Path:
    """Private data (contacts, Google sign-in, settings). Never inside the repo."""
    if "FRIDAY_DATA" in os.environ:
        path = Path(os.environ["FRIDAY_DATA"])
    elif sys.platform == "win32":
        path = Path(os.environ["APPDATA"]) / "Friday"
    else:
        path = Path.home() / ".friday"
    path.mkdir(parents=True, exist_ok=True)
    return path


DEFAULTS = """\
# Friday's settings. Restart Friday after changing anything here.

# Hold this to talk. Modifiers: ctrl, alt, shift, win. Then one key: space, f1-f24, a-z, 0-9.
hotkey = "ctrl+space"

# The Ollama model that understands what you say.
model = "qwen3:8b"

# Friday's voice: emma, isabella (British) or bella, nicole, sarah, sky (American).
voice = "emma"
voice_speed = 1.05

# How loud Friday speaks, from 5 to 100. Your PC's own volume still applies.
volume = 100

# true to speak replies, false to only show them as text.
speak = true

# Free the memory Friday uses after this many quiet minutes. 0 keeps everything loaded.
rest_after = 3

# The programming language Friday writes when you don't name one.
code_language = "c++"

# Added to phone numbers in your contacts that have no country code.
country_code = "91"

# Where the small orb sits: bottom-right, bottom-left, top-right or top-left.
corner = "bottom-right"
"""


@dataclass
class Config:
    hotkey: str
    model: str
    voice: str
    voice_speed: float
    volume: int
    speak: bool
    rest_after: float
    code_language: str
    country_code: str
    corner: str


def load() -> Config:
    path = data_dir() / "settings.toml"
    if not path.exists():
        path.write_text(DEFAULTS, encoding="utf-8")
    values = tomllib.loads(DEFAULTS)
    values.update(tomllib.loads(path.read_text(encoding="utf-8-sig")))
    return Config(**{f.name: values[f.name] for f in fields(Config)})


def save(name: str, value):
    """Change one line of settings.toml and leave the rest, comments included, as it is."""
    path = data_dir() / "settings.toml"
    text = path.read_text(encoding="utf-8-sig") if path.exists() else DEFAULTS
    line = f"{name} = {json.dumps(value)}"
    text, found = re.subn(rf"(?m)^{name}[ \t]*=.*$", lambda _: line, text)
    path.write_text(text if found else f"{text.rstrip()}\n\n{line}\n", encoding="utf-8")
