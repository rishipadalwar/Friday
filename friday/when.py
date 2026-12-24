"""Spoken days ("next Tuesday", "the 28th", "in three days") to dates, and dates back to speech.

This is done here, not by the language model, because small models get date arithmetic wrong.
"""
import calendar
import re
from datetime import date, datetime, time, timedelta

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split())} | {"a": 1, "an": 1, "couple of": 2}
ORDINALS = {w: n for n, w in enumerate("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split())}

_day = "(" + "|".join(d[:3] + "(?:" + d[3:] + ")?" for d in DAYS) + r")\b"
_month = "(" + "|".join(m[:3] + "(?:" + m[3:] + ")?" for m in MONTHS) + r")\b"
_count = r"(\d+|" + "|".join(NUMBERS) + ")"
_nth = r"(\d{1,2})(?:st|nd|rd|th)?"


def _number(word: str) -> int:
    return int(word) if word.isdigit() else NUMBERS[word]


def _make(year: int, month: int, day: int):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def day(words: str, today: date) -> date | None:
    """The date meant by some words, or None if they name no day."""
    s = " ".join(re.sub(r"[,.]", " ", words.lower()).split())
    for word, n in ORDINALS.items():
        s = re.sub(rf"\bthe {word}\b", f"{n}th", s)
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s):
        return _make(*map(int, m.groups()))
    if re.search(r"\bday after tomorrow\b", s):
        return today + timedelta(2)
    if m := re.search(rf"\bin {_count} (day|week)s?\b", s) or re.search(rf"\b{_count} (day|week)s? from (?:now|today)\b", s):
        return today + timedelta(_number(m[1]) * (7 if m[2] == "week" else 1))
    if re.search(r"\btomorrow\b", s):
        return today + timedelta(1)
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening))\b", s):
        return today
    for pattern, d, mo in ((rf"\b{_nth}(?: of)? {_month}(?: (\d{{4}}))?", 1, 2), (rf"\b{_month} (?:the )?{_nth}\b(?: (\d{{4}}))?", 2, 1)):
        if m := re.search(pattern, s):
            month = next(i for i, name in enumerate(MONTHS, 1) if name.startswith(m[mo][:3]))
            found = _make(int(m[3]) if m[3] else today.year, month, int(m[d]))
            if found and not m[3] and found < today:
                found = _make(today.year + 1, month, int(m[d]))
            return found
    if m := re.search(rf"\b(next week |next |this |coming )?{_day}( next week)?", s):
        target = next(i for i, name in enumerate(DAYS) if name.startswith(m[2][:3]))
        ahead = (target - today.weekday()) % 7 or 7
        # "Next Friday" said on a Tuesday means the one in the following week.
        if (m[1] or "").startswith("next") or m[3]:
            ahead = 7 - today.weekday() + target
        elif (m[1] or "").startswith("this") and target == today.weekday():
            ahead = 0
        return today + timedelta(ahead)
    if m := re.search(r"\b(?:the )?(\d{1,2})(?:st|nd|rd|th)\b", s):
        n, year, month = int(m[1]), today.year, today.month
        for _ in range(12):
            found = _make(year, month, n)
            if found and found >= today:
                return found
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return None


def clock(words: str, now: datetime) -> time | None:
    """The time of day in some words, or None unless there is exactly one."""
    s = " ".join(words.lower().replace("a.m.", "am").replace("p.m.", "pm").replace("o'clock", "oclock").split())
    s = re.sub(r"\b(at|to|by|from) (\d|1[0-2])([0-5]\d)\b", r"\1 \2:\3", s)      # "6:30" is often heard as "630"
    if m := re.search(rf"\bin {_count} (hour|minute)s?\b", s) or re.search(r"\bin (half an) (hour)\b", s):
        ahead = timedelta(minutes=30) if m[1] == "half an" else timedelta(**{m[2] + "s": _number(m[1])})
        return (now + ahead).time().replace(second=0, microsecond=0)
    hour = r"(\d{1,2}|" + "|".join(list(NUMBERS)[1:13]) + ")"
    part = r"(?: ?(am|pm|oclock|in the morning|in the afternoon|in the evening|at night|tonight|this (?:morning|afternoon|evening)))?"
    found = set()
    for m in re.finditer(rf"\b(half past|quarter past|quarter to) {hour}\b{part}", s):
        base = _number(m[2]) * 60 + {"half past": 30, "quarter past": 15, "quarter to": -15}[m[1]]
        found.add((base // 60, base % 60, m[3] or ""))
    s = re.sub(rf"\b(half past|quarter past|quarter to) {hour}\b{part}", " ", s)
    minute = r"(?:[:. ](\d{2})\b| (fifteen|thirty|forty five|forty-five)\b)?"
    spoken = {"fifteen": 15, "thirty": 30, "forty five": 45, "forty-five": 45}
    for m in re.finditer(rf"(\bat |\bto |\bby |^)?\b{hour}\b{minute}{part}(?! ?(?:st|nd|rd|th|minutes?|hours?|days?|weeks?|people|{'|'.join(MONTHS)})\b)", s):
        if m[1] or m[3] or m[5]:
            found.add((_number(m[2]), int(m[3] or spoken.get(m[4], 0)), m[5] or ""))
        elif m[4]:
            found.add((_number(m[2]), spoken[m[4]], ""))
    if re.search(r"\b(noon|midday)\b", s):
        found.add((12, 0, "pm"))
    if re.search(r"\bmidnight\b", s):
        found.add((0, 0, "24"))
    if len(found) != 1:
        return None
    h, m, half = found.pop()
    if not half or half == "oclock":
        # Nobody said which half of the day, so look for it elsewhere, then assume 8 in the morning to 8 at night.
        half = "am" if "morning" in s else "pm" if re.search(r"\b(afternoon|evening|night|tonight)\b", s) or h < 8 else ""
    if h > 23 or m > 59:
        return None
    if half not in ("", "24") and h <= 12:
        h = h % 12 + (0 if half == "am" or "morning" in half else 12)
    return time(h, m)


def span(words: str, today: date) -> tuple[date, date]:
    """First and last day meant by some words. Today if they name none."""
    s = words.lower()
    monday = today - timedelta(today.weekday())
    if not re.search(_day, s):
        if "weekend" in s:
            start = monday + timedelta(5 + (7 if "next" in s else 0))
            return max(start, today), start + timedelta(1)
        if "next week" in s:
            return monday + timedelta(7), monday + timedelta(13)
        if "week" in s and not re.search(r"\bin\b|from", s):
            return today, monday + timedelta(6)
        if "month" in s:
            year, month = (today.year, today.month) if "next" not in s else (today.year + today.month // 12, today.month % 12 + 1)
            return max(today, date(year, month, 1)), date(year, month, calendar.monthrange(year, month)[1])
    found = day(words, today) or today
    return found, found


def say_day(d: date, today: date) -> str:
    text = f"{d:%A}, {d.day} {d:%B}" + (f" {d.year}" if d.year != today.year and (d - today).days > 60 else "")
    return {0: "today, ", 1: "tomorrow, "}.get((d - today).days, "") + text


def say_time(t: time | datetime) -> str:
    if (t.hour, t.minute) in ((12, 0), (0, 0)):
        return "noon" if t.hour else "midnight"
    return f"{t.hour % 12 or 12}{f':{t.minute:02}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"
