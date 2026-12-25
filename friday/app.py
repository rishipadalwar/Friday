"""The window, the tray icon, and the worker that listens, thinks and speaks."""
import gc
import json
import logging
import queue
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QRectF, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainterPath, QRegion
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import config
from .assistant import Assistant, Reply
from .brain import Brain, BrainError
from .contacts import Contacts
from .desktop import Desktop
from .gcal import Calendar, CalendarError

UI = Path(__file__).parent / "ui"
CORNER = (300, 340)
ORB = (30, 0, 240, 240)              # where the round orb sits in the small window
log = logging.getLogger("friday")


class Bridge(QObject):
    """What the page can ask for."""
    def __init__(self, window):
        super().__init__()
        self.window = window

    @Slot()
    def ready(self): self.window.page_ready()
    @Slot(str)
    def typed(self, text): self.window.worker.typed(text)
    @Slot()
    def press(self): self.window.worker.press()
    @Slot()
    def release(self): self.window.worker.release()
    @Slot()
    def shrink(self): self.window.place(True)
    @Slot()
    def expand(self): self.window.place(False)
    @Slot()
    def quit(self): QApplication.quit()
    @Slot(float, float, float, float)
    def caption(self, x, y, wide, high): self.window.caption = QRectF(x, y, wide, high); self.window.cut_out()


class Worker(QObject):
    """Does the slow things off the window's thread, one at a time and in order."""
    show = Signal(str, object)        # a friday.* function on the page, and its argument
    place = Signal(bool)              # True shrinks to the corner

    def __init__(self, settings: config.Config):
        super().__init__()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.settings, self.jobs = settings, queue.Queue()
        self.ears = self.voice = None
        self.recording = self.resting = False
        self._record = threading.Lock()
        data = config.data_dir()
        self.brain, self.calendar = Brain(settings.model), Calendar(data)
        self.assistant = Assistant(self.brain, Desktop(), self.calendar, Contacts(data / "contacts", settings.country_code), settings=settings, tune=self.tune, tell=self.tell)

    def wake(self):
        """Load whatever was let go while idle. Called as you start to speak or type, so it overlaps with you."""
        if not self.resting:
            return
        self.resting = False
        parts = [self.brain.warm_up]
        if self.ears:
            parts.append(self.ears.wake)
        if self.voice and self.settings.speak:
            parts.append(self.voice.wake)
        def load(part):
            try:
                part()
            except Exception:                          # the request that follows reports it
                log.exception("waking")
        for part in parts:
            threading.Thread(target=load, args=(part,), daemon=True).start()

    def rest(self):
        """Give back the memory of the speech and language models until they are needed."""
        self.resting = True
        for part in (self.ears, self.voice, self.brain):
            if part:
                part.rest()
        gc.collect()

    # Called from other threads.
    def press(self):
        self.wake()
        if self.voice:
            self.voice.hush()
        with self._record:
            if not self.ears or self.recording:
                return
            try:
                self.ears.start()
            except Exception:
                log.exception("microphone")
                self.jobs.put(("say", "I can't use the microphone. Check that Windows lets desktop apps use it."))
                return
            self.recording = True
        self.show.emit("mode", "listening")

    def release(self):
        with self._record:
            if not self.recording:
                return
            self.recording = False
            sound = self.ears.stop()
        self.show.emit("mode", "thinking")
        self.jobs.put(("sound", sound))

    def typed(self, text: str):
        self.wake()
        if self.voice:
            self.voice.hush()
        self.jobs.put(("text", text))

    def tell(self, text: str):
        """Say something while the work goes on."""
        self.show.emit("said", text)
        if self.voice and self.settings.speak and not self.recording:
            self.voice.say(text, lambda: self.show.emit("mode", "speaking"))
        if not self.recording:
            self.show.emit("mode", "thinking")

    def tune(self, name: str, value):
        """Change one of Friday's own settings now, and keep it for next time."""
        setattr(self.settings, name, value)
        config.save(name, value)
        if name == "corner":
            self.place.emit(True)
        elif self.voice:
            self.voice.tune(self.settings)

    def connect_calendar(self):
        self.jobs.put(("connect", None))

    def run(self):
        self._start_up()
        while True:
            try:
                kind, value = self.jobs.get(timeout=self.settings.rest_after * 60 or None)
            except queue.Empty:
                if not self.recording and not self.resting:
                    self.rest()
                continue
            try:
                self._do(kind, value)
            except Exception:
                log.exception("job %s", kind)
                self._say(Reply("Something went wrong, and I've written it in my log."))

    def _start_up(self):
        try:
            from .voice import Ears, Voice
            level = lambda v: self.show.emit("level", v)
            self.voice = Voice(self.settings.voice, self.settings.voice_speed, level, self.settings.volume)
            self.ears = Ears(level)
        except Exception:
            log.exception("speech")
            self.show.emit("said", "I can't hear or speak yet. Run setup again to get the speech models. You can still type.")
        problem = ""
        try:
            self._ensure_ollama()
            self.brain.warm_up()
        except BrainError as e:
            problem = str(e)
        if not self.recording:
            self._say(Reply(problem or "Hi Rishi. I'm ready."))

    def _ensure_ollama(self):
        try:
            self.brain.ping()
            return
        except BrainError:
            pass
        import shutil
        import time
        if exe := shutil.which("ollama") or next((str(p) for p in [Path.home() / "AppData/Local/Programs/Ollama/ollama.exe"] if p.exists()), None):
            subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for _ in range(40):
                time.sleep(.5)
                try:
                    return self.brain.ping()
                except BrainError:
                    pass
        self.brain.ping()

    def _do(self, kind: str, value):
        if kind == "connect":
            try:
                self.calendar.connect()
                self._say(Reply("Your Google Calendar is connected."))
            except CalendarError as e:
                self._say(Reply(str(e)))
            return
        if kind == "say":
            self._say(Reply(value))
            return
        self.show.emit("mode", "thinking")
        text = value if kind == "text" else self.ears.text(value)
        if not text:
            self.show.emit("mode", "idle")
            return
        self.show.emit("heard", text)
        self.show.emit("said", "")
        self._say(self.assistant.handle(text))

    def _say(self, reply: Reply):
        self.show.emit("said", reply.say)
        self.show.emit("card", reply.card)
        self.show.emit("waiting", self.assistant.waiting is not None)
        if reply.window:
            self.place.emit(reply.window == "corner")
        if self.voice and self.settings.speak and not self.recording:
            try:
                self.voice.say(reply.say, lambda: self.show.emit("mode", "speaking"))
            except Exception:
                log.exception("speaker")
        if not self.recording:
            self.show.emit("mode", "idle")


class Window(QWebEngineView):
    def __init__(self, settings: config.Config):
        super().__init__()
        self.settings, self.worker, self.corner = settings, Worker(settings), False
        self.loaded, self.caption = False, QRectF()
        self.setWindowTitle("Friday")
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.channel, self.bridge = QWebChannel(), Bridge(self)
        self.channel.registerObject("app", self.bridge)
        self.page().setWebChannel(self.channel)
        self.worker.show.connect(self.tell)
        self.worker.place.connect(self.place)
        self.place(False)
        self.load(QUrl.fromLocalFile(str(UI / "index.html")))

    def tell(self, function: str, value=None):
        if self.loaded:
            self.page().runJavaScript(f"friday.{function}({json.dumps(value)})")

    def page_ready(self):
        self.loaded = True
        self.tell("corner", self.corner)
        self.tell("hotkey", " + ".join(part.strip().capitalize() for part in self.settings.hotkey.split("+")))
        if not self.worker.thread.is_alive():
            self.worker.thread.start()
            self._listen_for_hotkey()

    def _listen_for_hotkey(self):
        if sys.platform != "win32":
            return
        from .keys import HoldKey
        name = self.settings.hotkey
        try:
            self.hold = HoldKey(name, self.worker.press, self.worker.release,
                                lambda: self.worker.jobs.put(("say", f"Another app is already using {name}. You can pick a different key in my settings.")))
            self.hold.start()
        except ValueError:
            self.worker.jobs.put(("say", "I don't understand the shortcut key in my settings. You can still hold the orb to talk."))

    def cut_out(self):
        """In the corner, cut the window to the orb and its caption, so nothing else covers your apps."""
        if not self.corner:
            self.clearMask()
            return
        shape = QRegion(*ORB, QRegion.Ellipse)
        if self.caption.height() > 4:
            pill = QPainterPath()
            pill.addRoundedRect(self.caption, 10, 10)
            shape += QRegion(pill.toFillPolygon().toPolygon())
        self.setMask(shape)

    def place(self, corner: bool):
        self.corner = corner
        # Black when full, see-through in the corner. Keep it out of the CSS: Chromium then stops clearing old frames.
        self.page().setBackgroundColor(QColor(0, 0, 0, 0 if corner else 255))
        screen = self.screen()
        if corner:
            area, (wide, high) = screen.availableGeometry(), CORNER
            x = area.left() + 8 if "left" in self.settings.corner else area.right() - wide - 8
            y = area.top() + 8 if "top" in self.settings.corner else area.bottom() - high - 8
            self.setGeometry(x, y, wide, high)
        else:
            self.setGeometry(screen.geometry())
        self.tell("corner", corner)
        self.cut_out()
        self.show()
        if sys.platform == "win32":
            from .keys import float_on_top
            float_on_top(int(self.winId()), corner)
        if not corner:
            self.raise_()
            self.activateWindow()


def main() -> int:
    data = config.data_dir()
    logging.basicConfig(handlers=[RotatingFileHandler(data / "friday.log", maxBytes=500_000, backupCount=1, encoding="utf-8")],
                        level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName("Friday")
    app.setQuitOnLastWindowClosed(False)
    icon = QIcon(str(UI / "friday.ico"))
    app.setWindowIcon(icon)
    lock = QLockFile(str(data / "friday.lock"))
    if not lock.tryLock(100):
        return 0                                    # already running
    window = Window(config.load())

    tray, menu = QSystemTrayIcon(icon, app), QMenu()
    menu.addAction("Show Friday", lambda: window.place(False))
    menu.addAction("Connect Google Calendar", window.worker.connect_calendar)
    menu.addAction("Open contacts and settings", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data))))
    menu.addSeparator()
    menu.addAction("Quit", app.quit)
    tray.setContextMenu(menu)
    tray.setToolTip("Friday")
    tray.activated.connect(lambda why: window.place(False) if why == QSystemTrayIcon.Trigger else None)
    tray.show()
    app.aboutToQuit.connect(window.worker.brain.rest)
    return app.exec()
