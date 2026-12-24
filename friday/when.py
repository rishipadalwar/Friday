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
