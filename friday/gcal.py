"""Your Google Calendar. Signing in happens once, in your browser; the token stays on this PC."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from .contacts import sound

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
RULES = {"daily": "FREQ=DAILY", "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "weekly": "FREQ=WEEKLY", "monthly": "FREQ=MONTHLY", "yearly": "FREQ=YEARLY"}


class CalendarError(Exception):
    """Something went wrong with the calendar. The text is safe to say aloud."""


@dataclass
class Event:
    id: str
    title: str
    start: datetime | date      # a plain date means all day
    end: datetime | date

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)

    @property
    def day(self) -> date:
        return self.start if self.all_day else self.start.date()


def _read(item: dict) -> Event:
    def moment(part):
        if "date" in part:
            return date.fromisoformat(part["date"])
        return datetime.fromisoformat(part["dateTime"]).astimezone().replace(tzinfo=None)
    return Event(item["id"], item.get("summary", "Untitled"), moment(item["start"]), moment(item["end"]))


class Calendar:
    def __init__(self, folder: Path):
        self.client, self.token = folder / "google-client.json", folder / "google-token.json"
        self._session = None

    def connect(self):
        """Open the browser for the one-time sign-in."""
        from google_auth_oauthlib.flow import InstalledAppFlow
        if not self.client.exists():
            raise CalendarError(f"Put your Google client file here first: {self.client}")
        creds = InstalledAppFlow.from_client_secrets_file(str(self.client), SCOPES).run_local_server(port=0, open_browser=True)
        self.token.write_text(creds.to_json(), encoding="utf-8")
        self._session = None

    def _call(self, method: str, path: str = "", **kwargs) -> dict:
        import requests
        from google.auth.exceptions import RefreshError, TransportError
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.credentials import Credentials
        if self._session is None:
            if not self.token.exists():
                raise CalendarError("Your Google Calendar isn't connected yet. Right-click my tray icon and choose Connect Google Calendar.")
            self._session = AuthorizedSession(Credentials.from_authorized_user_file(str(self.token), SCOPES))
        try:
            answer = self._session.request(method, URL + path, timeout=20, **kwargs)
        except RefreshError:
            self._session = None
            raise CalendarError("Google signed me out of your calendar. Please connect it again from my tray icon.")
        except (TransportError, requests.RequestException):
            raise CalendarError("I can't reach Google Calendar right now. Check your internet connection.")
        if not answer.ok:
            raise CalendarError(f"Google Calendar refused that, with error {answer.status_code}.")
        return answer.json() if answer.content else {}

    def between(self, first: date, last: date) -> list[Event]:
        start = datetime(first.year, first.month, first.day).astimezone()
        after = last + timedelta(1)
        end = datetime(after.year, after.month, after.day).astimezone()
        params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "orderBy": "startTime", "maxResults": 250}
        return [_read(i) for i in self._call("GET", params=params).get("items", []) if i.get("status") != "cancelled" and "start" in i]

    def search(self, words: str, first: date, last: date) -> list[Event]:
        """Events whose name resembles some words."""
        skip = {"my", "the", "a", "an", "with", "appointment", "meeting", "event", "session"}
        split = lambda t: [w for w in re.findall(r"\w+", t.lower())]
        wanted = [w for w in split(words) if w not in skip] or split(words)
        def match(e):
            have = split(e.title)
            return all(any(w == h or SequenceMatcher(None, w, h).ratio() >= .8 or sound(w) == sound(h) for h in have) for w in wanted)
        return [e for e in self.between(first, last) if wanted and match(e)]

    @staticmethod
    def _times(start, minutes: int, zone: str | None = None) -> dict:
        if not isinstance(start, datetime):
            return {"start": {"date": start.isoformat()}, "end": {"date": (start + timedelta(1)).isoformat()}}
        part = lambda t: {"dateTime": t.astimezone().isoformat(), **({"timeZone": zone} if zone else {})}
        return {"start": part(start), "end": part(start + timedelta(minutes=minutes))}

    def add(self, title: str, start: datetime | date, minutes: int, repeat: str = "never"):
        body = {"summary": title}
        zone = None
        if repeat in RULES:
            body["recurrence"] = ["RRULE:" + RULES[repeat]]
            zone = self._call("GET", params={"maxResults": 1}).get("timeZone")     # repeating events need a named zone
        self._call("POST", json=body | self._times(start, minutes, zone))

    def change(self, event: Event, title: str, start: datetime | date, minutes: int):
        # PATCH merges, so clear the field that no longer applies when switching to or from all day.
        times = self._times(start, minutes)
        for part in times.values():
            part.setdefault("date", None), part.setdefault("dateTime", None)
        self._call("PATCH", "/" + event.id, json={"summary": title} | times)

    def delete(self, event: Event):
        self._call("DELETE", "/" + event.id)
