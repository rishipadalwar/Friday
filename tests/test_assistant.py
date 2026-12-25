from datetime import date, datetime, timedelta

import pytest

from friday.assistant import Assistant
from friday.contacts import Contacts
from friday.desktop import DesktopError
from friday.gcal import Calendar, Event

NOW = datetime(2026, 12, 24, 10, 0)     # a Thursday


class Brain:
    """Returns whatever the test queued."""
    def __init__(self): self.next, self.notes = [], []
    def think(self, text, history, waiting=""):
        self.notes.append(waiting)
        return self.next[:]


class Desktop:
    def __init__(self): self.log, self.fail = [], False
    def __getattr__(self, name):
        def call(*args, **kwargs):
            if self.fail and name == "whatsapp_send":
                raise DesktopError("not sent")
            self.log.append((name, *args, *kwargs.values()))
            return "linked_list.cpp" if name == "save_code" else "A video" if name == "youtube_play" else None
        return call


class FakeCalendar(Calendar):
    def __init__(self, events=()): self.events, self.log = list(events), []
    def between(self, first, last): return [e for e in self.events if first <= e.day <= last]
    def add(self, *a): self.log.append(("add", *a))
    def change(self, *a): self.log.append(("change", *a))
    def delete(self, *a): self.log.append(("delete", *a))


@pytest.fixture
def f(tmp_path):
    (tmp_path / "c.csv").write_text("name,phone,email\nRahul Sharma,9876543210,rahul@example.com\nPriya Nair,9876543211,\nAman Khan,9876543212,\nAman Gill,9876543213,\n")
    dentist = Event("1", "Dentist", datetime(2026, 12, 29, 17), datetime(2026, 12, 29, 18))
    a = Assistant(Brain(), Desktop(), FakeCalendar([dentist]), Contacts(tmp_path, "91"), lambda: a.clock)
    a.clock = NOW
    return a


def msg(to, message): return {"action": "whatsapp_message", "to": to, "message": message}
def add(title="Dentist", day="", start_time="", minutes=60, repeat="never"):
    return {"action": "calendar_add", "title": title, "day": day, "start_time": start_time, "minutes": minutes, "repeat": repeat}
def change(event, day="", new_day="", new_time="", new_minutes=0, new_title=""):
    return {"action": "calendar_change", "event": event, "day": day, "new_day": new_day, "new_time": new_time, "new_minutes": new_minutes, "new_title": new_title}


def ask(f, text, *actions):
    f.brain.next = list(actions)
    return f.handle(text)


def sent(f): return [e for e in f.desktop.log if e[0] == "whatsapp_send"]


# ---- WhatsApp ----

def test_message_is_read_back_and_sent_only_on_send(f):
    r = ask(f, "tell Rahul I'm late", msg("Rahul", "I'm late"))
    assert r.say == "To Rahul Sharma: I'm late. Say send when you're ready." and r.window == "corner"
    assert f.desktop.log == [("whatsapp_draft", "919876543210", "I'm late", "")]
    assert ask(f, "Yes.").say.startswith("Say send") and not sent(f)
    assert ask(f, "Okay, send it.").say == "Sent to Rahul Sharma."
    assert sent(f) == [("whatsapp_send", "I'm late")]
    assert "no message" in ask(f, "Send.").say and len(sent(f)) == 1


@pytest.mark.parametrize("words", ["Don't send it.", "No, don't send.", "Do not send", "Cancel that.", "No.", "Never mind"])
def test_refusals_never_send(f, words):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    assert ask(f, words).say == "Okay, I didn't send it."
    assert not sent(f) and f.waiting is None


@pytest.mark.parametrize("words", ["Send a message to Priya", "sand castle", "should I send it", "send it tomorrow", "when will you send it", "don't you dare send it"])
def test_sentences_with_send_in_them_are_not_the_go_ahead(f, words):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    ask(f, words, {"action": "reply", "text": "Hm."})
    assert not sent(f)


def test_draft_can_be_changed(f):
    ask(f, "tell Rahul I'll be 10 minutes late", msg("Rahul", "I'll be 10 minutes late"))
    r = ask(f, "make it 20", msg("Rahul Sharma", "I'll be 20 minutes late"))
    assert "20 minutes" in r.say and "I'll be 10 minutes late" in f.brain.notes[-1]
    assert f.desktop.log[-1] == ("whatsapp_draft", "919876543210", "I'll be 20 minutes late", "I'll be 10 minutes late")


def test_new_message_goes_to_the_new_person(f):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    ask(f, "tell Priya hello", msg("Priya", "hello"))
    assert f.desktop.log[-1][1] == "919876543211"
    r = ask(f, "tell mummy hello", msg("mom", "hello"))
    assert "can't find mom" in r.say


def test_two_people_with_one_name(f):
    r = ask(f, "tell Aman hi", msg("Aman", "hi"))
    assert "Aman Khan or Aman Gill" in r.say and not f.desktop.log
    assert "To Aman Gill" in ask(f, "Gill").say
    ask(f, "no")
    ask(f, "tell Aman hi", msg("Aman", "hi"))
    assert "To Aman Khan" in ask(f, "the first one").say


def test_missing_message_is_asked_for(f):
    assert ask(f, "message Priya", msg("Priya", "")).say == "What should I say to Priya Nair?"
    assert "To Priya Nair: On my way." in ask(f, "on my way", msg("Priya Nair", "On my way")).say


def test_failed_send_keeps_the_draft(f):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    f.desktop.fail = True
    r = ask(f, "send")
    assert r.say == "not sent" and r.card
    f.desktop.fail = False
    assert ask(f, "send").say == "Sent to Rahul Sharma."


def test_misheard_send(f):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    assert ask(f, "Sand it.").say == "Sent to Rahul Sharma."


def test_old_draft_expires(f):
    ask(f, "tell Rahul hi", msg("Rahul", "hi"))
    f.clock = NOW + timedelta(minutes=6)
    assert "no message" in ask(f, "send").say and not sent(f)


# ---- calendar ----

def test_event_is_added_only_after_yes(f):
    r = ask(f, "schedule a haircut tomorrow at 5", add("haircut", "tomorrow", "17:00"))
    assert r.say == "Haircut, tomorrow, Friday, 25 December, 5 PM to 6 PM. Shall I add it?" and not f.calendar.log
    assert "Done" in ask(f, "Yes, please.").say
    assert f.calendar.log == [("add", "Haircut", datetime(2026, 12, 25, 17), 60, "never")]


def test_no_and_edits_before_saving(f):
    ask(f, "haircut tomorrow at 5", add("Haircut", "tomorrow", "17:00"))
    r = ask(f, "no, at 4 PM", change("Haircut", "Thursday", "", "16:00"))       # the model's wrong day is ignored
    assert "tomorrow, Friday, 25 December, 4 PM" in r.say and not f.calendar.log
    ask(f, "no")
    assert not f.calendar.log and f.waiting is None


def test_made_up_details_are_dropped(f):
    r = ask(f, "add a dentist appointment tomorrow", add("Dentist", "tomorrow", "09:00", 60, "weekly"))
    assert r.say == "What time is Dentist on tomorrow, Friday, 25 December?"
    r = ask(f, "3 pm", add("Dentist", "today", "15:00"))
    assert "tomorrow" in r.say and "3 PM" in r.say and "repeating" not in r.say


def test_clash_and_repeat(f):
    r = ask(f, "gym every Tuesday at 5:30", add("Gym", "Tuesday", "17:30", 60, "weekly"))
    assert "repeating weekly" in r.say and "You already have Dentist then." in r.say


def test_her_name_is_not_a_day(f):
    r = ask(f, "Hey Friday, what do I have?", {"action": "calendar_list", "days": "Friday"})
    assert "today" in r.say
    assert ask(f, "Hey Friday.").say == "Yes?"
    r = ask(f, "What do I have on Tuesday?", {"action": "calendar_list", "days": "Tuesday"})
    assert r.say == "You have one thing on Tuesday: Dentist, at 5 PM."


def test_move_and_delete_ask_first(f):
    r = ask(f, "move my dentist appointment to 6.30 on Wednesday", change("dentist", "Thursday", "Wednesday", "18:30", 630, "dentist"))
    assert r.say == "Move Dentist to Wednesday, 30 December, 6:30 PM to 7:30 PM?" and not f.calendar.log
    ask(f, "yes")
    assert f.calendar.log[0][0] == "change" and f.calendar.log[0][3:] == (datetime(2026, 12, 30, 18, 30), 60)
    f.calendar.log.clear()
    assert "Delete Dentist" in ask(f, "cancel the dentist", {"action": "calendar_delete", "event": "dentist", "day": ""}).say
    assert not f.calendar.log
    ask(f, "yes, delete it")
    assert f.calendar.log[0][0] == "delete"


def test_time_comes_from_your_words_not_the_model(f):
    r = ask(f, "move the dentist to Monday at 11", change("dentist", "", "Monday", "11:05"))
    assert "Monday, 28 December, 11 AM to noon" in r.say
    f.calendar.events[0].title = "Gym"
    assert "Delete Gym" in ask(f, "cancel Jim", {"action": "calendar_delete", "event": "Jim", "day": ""}).say
    assert f.handle("What's the time?").say == "It's 10 AM."


def test_moving_to_midnight_works(f):
    r = ask(f, "move dentist to midnight", change("dentist", "", "", "00:00"))
    assert "midnight" in r.say


# ---- the rest ----

def test_apps_open_without_the_model(f):
    for words, app in (("Open WhatsApp.", "whatsapp"), ("Friday, open VS Code please", "vscode"), ("Can you open the file manager for me?", "files"), ("launch Brave", "brave")):
        assert f.handle(words).window == "corner"
        assert f.desktop.log[-1] == ("open_app", app)


def test_email(f):
    ask(f, "email Rahul", {"action": "write_email", "to": "Rahul", "subject": "Hi", "body": "Hello"})
    assert f.desktop.log == [("gmail", "rahul@example.com", "Hi", "Hello")]
    assert "don't have an email address" in ask(f, "email my boss", {"action": "write_email", "to": "boss", "subject": "Hi", "body": "Hello"}).say


@pytest.mark.parametrize("answer, name", [("The second one", "Aman Gill"), ("the first one", "Aman Khan"), ("two", "Aman Gill"), ("one", "Aman Khan")])
def test_picks_the_person_you_chose(f, answer, name):
    ask(f, "message Aman hi", msg("Aman", "hi"))
    assert ask(f, answer).say.startswith(f"To {name}:")


@pytest.fixture
def s(f, tmp_path, monkeypatch):
    """Friday with real settings, kept in a temporary folder."""
    monkeypatch.setenv("FRIDAY_DATA", str(tmp_path / "data"))
    from friday import config
    f.settings = config.load()
    def tune(name, value):
        setattr(f.settings, name, value)
        config.save(name, value)
    f.tune = tune
    return f


def volume(change, percent=0): return {"action": "set_volume", "change": change, "percent": percent}


@pytest.mark.parametrize("text, action, level", [
    ("reduce your volume", volume("down"), 80), ("reduce the volume to 30%", volume("down", 30), 30), ("turn it down by 50", volume("down", 50), 50),
    ("set your volume to 40", volume("set", 70), 40), ("half volume", volume("set", 50), 50), ("make it louder", volume("up"), 100),
])
def test_volume(s, text, action, level):
    from friday import config
    ask(s, text, action)
    assert s.settings.volume == config.load().volume == level


@pytest.mark.parametrize("text", ["don't speak just text", "Don't speak, just text.", "mute yourself", "Text only please", "stop talking"])
def test_text_only_and_back(s, text):
    from friday import config
    ask(s, text)
    assert config.load().speak is False
    ask(s, "Speak again.")
    assert config.load().speak is True


def test_settings_keep_a_waiting_message_and_the_file(s, tmp_path):
    from friday import config
    path = tmp_path / "data" / "settings.toml"
    path.write_text('# mine\nvoice = "emma"  \nvoice_speed = 1.05\n', encoding="utf-8")       # from before volume existed
    ask(s, "message Priya hi", msg("Priya", "hi"))
    ask(s, "use another voice", {"action": "set_voice", "voice": "another"})
    ask(s, "slower", {"action": "set_speed", "change": "slower"})
    ask(s, "quieter", volume("down"))
    now = config.load()
    assert (now.voice, now.voice_speed, now.volume) == ("isabella", .9, 80) and path.read_text(encoding="utf-8").startswith("# mine\n")
    assert ask(s, "send").say == "Sent to Priya Nair."


def did(f): return [e[0] for e in f.desktop.log]


def test_two_steps_and_no_invented_ones(s):
    yt, vs = {"action": "open_app", "app": "youtube"}, {"action": "open_app", "app": "vscode"}
    assert ask(s, "open youtube and also my editor", yt, vs).say == "Opening YouTube. Opening VS Code." and did(s) == ["open_app", "open_app"]
    s.desktop.log.clear()
    ask(s, "launch my editor now", vs, yt)
    assert did(s) == ["open_app"]


def test_steps_stop_at_a_question(s):
    r = ask(s, "message Priya hi and open brave", msg("Priya", "hi"), {"action": "open_app", "app": "brave"})
    assert did(s) == ["whatsapp_draft"] and r.say.endswith("Then ask me for the rest.")


@pytest.mark.parametrize("text, number, opens", [("play the first video", 1, False), ("Open YouTube and play the second video.", 2, True), ("open youtube and play a video", 1, True), ("click the third one", 3, False)])
def test_plays_from_the_page(s, text, number, opens):
    ask(s, text)
    assert s.desktop.log == [("open_app", "youtube")] * opens + [("youtube_pick", number)]


@pytest.mark.parametrize("text, language, ending", [("write a linked list", "C++", ".cpp"), ("write a linked list in Python", "Python", ".py"), ("write a C program for a stack", "C", ".c"),
                                                     ("write it in c plus plus", "C++", ".cpp"), ("make a web page about cats", "HTML", ".html"), ("write a stack in JavaScript", "JavaScript", ".js"), ("write a stack in C++.", "C++", ".cpp")])
def test_code_language(s, text, language, ending):
    asked = []
    s.brain.write_code = lambda task, lang: asked.append(lang) or "code\n"
    ask(s, text, {"action": "write_code", "task": "x", "file_name": "Linked list!"})
    assert asked == [language] and s.desktop.log == [("save_code", "linked_list", ending, "code\n")]


def test_code_never_overwrites(tmp_path, monkeypatch):
    from friday.desktop import Desktop as Real
    d, opened = Real(), []
    monkeypatch.setattr(d, "_documents", lambda: tmp_path)
    monkeypatch.setattr(d, "_vscode", lambda: "code")
    monkeypatch.setattr(d, "_start", lambda *a: opened.append(a[-1]))
    assert [d.save_code("a", ".cpp", "1"), d.save_code("a", ".cpp", "2")] == ["a.cpp", "a_2.cpp"]
    assert (tmp_path / "Friday code" / "a.cpp").read_text() == "1" and len(opened) == 2


def test_youtube_reading():
    from friday import youtube
    y = "https://www.youtube.com/"
    links = [y, y + "shorts/abcdefghijk", y + "watch?v=aaaaaaaaaaa&t=30s", y + "watch?v=bbbbbbbbbbb", y + "watch?v=bbbbbbbbbbb&pp=x", y + "watch?v=ccccccccccc&list=RD"]
    assert [youtube.pick(links, n) for n in (1, 2, 3)] == [3, 5, None]
    page = r'"promotedVideoRenderer":{"videoId":"adadadadada"} "videoRenderer":{"videoId":"realrealrea","thumbnail":{},"title":{"runs":[{"text":"A \"good\" song"}]'
    assert youtube.top_result(page) == (y + "watch?v=realrealrea", 'A "good" song') and youtube.top_result("") is None


def test_opening_the_app_is_part_of_the_job(s):
    s.brain.write_code = lambda task, lang: "code\n"
    ask(s, "open vs code and write a linked list", {"action": "open_app", "app": "vscode"}, {"action": "write_code", "task": "x", "file_name": "x"})
    ask(s, "open youtube and play jazz", {"action": "open_app", "app": "youtube"}, {"action": "youtube_play", "query": "jazz"})
    assert did(s) == ["save_code", "youtube_play"]
