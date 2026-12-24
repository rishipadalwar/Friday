"""Finds people in your contacts files. The files stay in Friday's private folder."""
import csv
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path


@dataclass(frozen=True)
class Contact:
    name: str
    phone: str = ""
    email: str = ""
    aliases: tuple = ()


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return " ".join(re.sub(r"[^\w\s]", " ", "".join(c for c in text if not unicodedata.combining(c))).split())


def sound(text: str) -> str:
    """A rough spelling by sound, so "Preeya" and "Priya" come out the same."""
    for a, b in (("ph", "f"), ("ee", "i"), ("oo", "u"), ("ou", "u"), ("w", "v"), ("y", "i"), ("z", "s"), ("j", "g"), ("ck", "k"), ("c", "k"), ("h", "")):
        text = text.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", text)


def phone_number(raw: str, country_code: str) -> str:
    """Digits with the country code, as WhatsApp wants them. Empty if it isn't a full number."""
    raw = raw.split(":::")[0].strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    else:
        digits = digits.lstrip("0")
        if len(digits) <= 10:
            digits = country_code + digits
    return digits if 10 <= len(digits) <= 15 else ""


def _from_csv(path: Path, code: str):
    with path.open(encoding="utf-8-sig", newline="", errors="replace") as f:
        for row in csv.DictReader(f):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)}
            # Our own columns (name, phone, email, aliases), or a Google or Outlook export.
            name = row.get("name") or " ".join(filter(None, (row.get(k) for k in ("first name", "middle name", "last name"))))
            first = lambda *keys: next((v for k, v in row.items() if v and any(re.fullmatch(p, k) for p in keys)), "")
            phone = first("phone", "phone number", "number", "mobile", "mobile phone", r"phone \d+ - value")
            email = first("email", "e-mail", "e-mail address", r"e-?mail \d+ - value")
            aliases = tuple(a.strip() for a in re.split(r"[;|/]", row.get("aliases") or row.get("nickname") or "") if a.strip())
            if name:
                yield Contact(name, phone_number(phone, code), email.split(":::")[0].strip(), aliases)


def _from_vcf(path: Path, code: str):
    text = re.sub(r"\r?\n[ \t]", "", path.read_text(encoding="utf-8", errors="replace"))
    for card in re.findall(r"BEGIN:VCARD(.*?)END:VCARD", text, re.S | re.I):
        fields = {}
        for line in card.splitlines():
            key, _, value = line.partition(":")
            head = key.split(";")[0].split(".")[-1].upper()
            if "QUOTED-PRINTABLE" in key.upper():
                import quopri
                value = quopri.decodestring(value.encode()).decode("utf-8", "replace")
            fields.setdefault(head, value.strip())
        if name := fields.get("FN") or " ".join(reversed(fields.get("N", "").split(";")[:2])).strip():
            nick = tuple(a.strip() for a in fields.get("NICKNAME", "").split(",") if a.strip())
            yield Contact(name.replace("\\,", ","), phone_number(fields.get("TEL", ""), code), fields.get("EMAIL", ""), nick)


class Contacts:
    def __init__(self, folder: Path, country_code: str):
        self.folder, self.code = folder, country_code
        folder.mkdir(parents=True, exist_ok=True)
        if not any(folder.iterdir()):
            (folder / "contacts.csv").write_text("name,phone,email,aliases\n", encoding="utf-8")
        self._stamp, self._people = None, []

    def people(self) -> list[Contact]:
        files = sorted(p for p in self.folder.iterdir() if p.suffix.lower() in (".csv", ".vcf"))
        stamp = [(p, p.stat().st_mtime) for p in files]
        if stamp != self._stamp:                    # pick up edits without a restart
            found = {}
            for path in files:
                for c in (_from_csv if path.suffix.lower() == ".csv" else _from_vcf)(path, self.code):
                    found.setdefault((plain(c.name), c.phone), c)
            self._people, self._stamp = list(found.values()), stamp
        return self._people

    def find(self, spoken: str, need: str = "phone") -> list[Contact]:
        """Best matches for a spoken name. More than one means Friday has to ask."""
        wanted = plain(re.sub(r"^(my|the)\s+", "", spoken.strip().lower()))
        if not wanted:
            return []
        scored = []
        for c in self.people():
            if not getattr(c, need):
                continue
            names = [plain(n) for n in (c.name, *c.aliases)]
            score = 0.0
            for n in names:
                words = n.split()
                if n == wanted:
                    score = max(score, 1.0)
                elif set(wanted.split()) <= set(words):
                    score = max(score, .95)
                else:
                    options = [n, *words] if " " not in wanted else [n]
                    score = max(score, max((max(SequenceMatcher(None, wanted, o).ratio(), SequenceMatcher(None, sound(wanted), sound(o)).ratio()) for o in options), default=0) * .94)
            scored.append((score, c))
        top = max((s for s, _ in scored), default=0)
        if top < .7:
            return []
        return [c for s, c in sorted(scored, key=lambda x: -x[0]) if s >= top - .04][:5]
