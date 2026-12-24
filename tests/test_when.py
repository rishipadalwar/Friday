from datetime import date, datetime, time

import pytest

from friday import when

THURSDAY = date(2026, 12, 24)


@pytest.mark.parametrize("words, expected", [
    ("today", "2026-12-24"), ("tonight", "2026-12-24"), ("tomorrow", "2026-12-25"), ("day after tomorrow", "2026-12-26"),
    ("Saturday", "2026-12-26"), ("Thursday", "2026-12-31"), ("this Thursday", "2026-12-24"),
    ("next Tuesday", "2026-12-29"), ("next Friday", "2027-01-01"), ("Friday next week", "2027-01-01"),
    ("in three days", "2026-12-27"), ("two weeks from today", "2027-01-07"), ("in a week", "2026-12-31"),
    ("the 28th", "2026-12-28"), ("the 3rd", "2027-01-03"), ("the first", "2027-01-01"),
    ("28th of December", "2026-12-28"), ("January 5", "2027-01-05"), ("5 January", "2027-01-05"), ("March 3rd, 2028", "2028-03-03"),
    ("2026-12-30", "2026-12-30"),
])
def test_day(words, expected):
    assert when.day(words, THURSDAY).isoformat() == expected


@pytest.mark.parametrize("words", ["", "at 5", "soon", "30th of February"])
def test_no_day(words):
    assert when.day(words, THURSDAY) is None


@pytest.mark.parametrize("words, first, last", [
    ("this week", "2026-12-24", "2026-12-27"), ("next week", "2026-12-28", "2027-01-03"), ("this weekend", "2026-12-26", "2026-12-27"),
    ("tomorrow", "2026-12-25", "2026-12-25"), ("next month", "2027-01-01", "2027-01-31"), ("", "2026-12-24", "2026-12-24"),
])
def test_span(words, first, last):
    assert [d.isoformat() for d in when.span(words, THURSDAY)] == [first, last]


def test_speech():
    assert when.say_day(date(2026, 12, 25), THURSDAY) == "tomorrow, Friday, 25 December"
    assert [when.say_time(t) for t in (time(17), time(9, 5), time(12), time(0, 30))] == ["5 PM", "9:05 AM", "noon", "12:30 AM"]


@pytest.mark.parametrize("words, expected", [
    ("at 5", "17:00"), ("tomorrow at 11", "11:00"), ("at 5.30", "17:30"), ("6:30 on Wednesday", "18:30"), ("no, at four thirty", "16:30"), ("9 am", "09:00"),
    ("at 7 in the morning", "07:00"), ("7 p.m.", "19:00"), ("half past six", "18:30"), ("quarter to nine", "08:45"), ("three o'clock", "15:00"), ("noon", "12:00"),
    ("midnight", "00:00"), ("at 12", "12:00"), ("at 9 tonight", "21:00"), ("in two hours", "12:00"), ("in 30 minutes", "10:30"), ("3 pm", "15:00"), ("at 14:30", "14:30"),
    ("on the 28th at 4", "16:00"), ("on December 28 at 4 for 30 minutes", "16:00"), ("at 6 in the evening", "18:00"), ("tomorrow morning at 6", "06:00"),
    ("to 630.", "18:30"), ("at 1045", "10:45"), ("at 730 am", "07:30"), ("make it 90 minutes", None), ("on 28 December", None), ("from 5 pm to 6 pm", None), ("tomorrow", None), ("one more thing", None),
])
def test_clock(words, expected):
    found = when.clock(words, datetime(2026, 12, 24, 10, 0))
    assert (f"{found:%H:%M}" if found else None) == expected
