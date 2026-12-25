"""Opens apps and drives WhatsApp on Windows. Nothing outside these methods can be started."""
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote, urlencode

WINDOWS = sys.platform == "win32"


class DesktopError(Exception):
    """Something couldn't be opened or sent. The text is safe to say aloud."""


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


class Desktop:
    _opened = float("-inf")              # when a page was last opened
    WEB = {"youtube": "https://www.youtube.com/", "gmail": "https://mail.google.com/", "calendar": "https://calendar.google.com/"}

    # ---- finding and starting programs ------------------------------------

    def _program(self, exe: str, *guesses: str) -> str | None:
        for guess in guesses:
            if (path := Path(os.path.expandvars(guess))).is_file():
                return str(path)
        if WINDOWS:
            import winreg
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    value = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
                    if Path(value).is_file():
                        return value
                except OSError:
                    pass
        return shutil.which(exe)

    def _brave(self):
        tail = r"BraveSoftware\Brave-Browser\Application\brave.exe"
        return self._program("brave.exe", rf"%ProgramFiles%\{tail}", rf"%ProgramFiles(x86)%\{tail}", rf"%LocalAppData%\{tail}")

    def _vscode(self):
        return self._program("Code.exe", r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe", r"%ProgramFiles%\Microsoft VS Code\Code.exe")

    def _start(self, *command: str):
        try:
            subprocess.Popen(command, close_fds=True)
        except OSError:
            raise DesktopError("Windows wouldn't start that app.")

    def _link(self, link: str):
        try:
            os.startfile(link)
        except OSError:
            raise DesktopError("Windows doesn't have an app for that.")

    def browse(self, url: str):
        """Open a page in Brave, or in the default browser if Brave isn't installed."""
        self._opened = time.monotonic()
        brave = self._brave()
        self._start(brave, url) if brave else webbrowser.open(url)

    def open_app(self, app: str):
        if app in self.WEB:
            self.browse(self.WEB[app])
        elif app == "files":
            self._start("explorer.exe")
        elif app == "whatsapp":
            self._link("whatsapp://") if self._has_whatsapp() else self.browse("https://web.whatsapp.com/")
        else:
            path = {"brave": self._brave, "vscode": self._vscode}[app]()
            if not path:
                raise DesktopError(f"I can't find {'Brave' if app == 'brave' else 'VS Code'} on this PC.")
            self._start(path)

    def open_folder(self, folder: str):
        # shell: names follow folders that OneDrive or you have moved.
        names = {"home": "Profile", "desktop": "Desktop", "documents": "Personal", "downloads": "Downloads", "pictures": "My Pictures", "music": "My Music", "videos": "My Video"}
        self._start("explorer.exe", f"shell:{names[folder]}")

    def youtube(self, query: str):
        self.browse("https://www.youtube.com/results?" + urlencode({"search_query": query}))

    def youtube_play(self, query: str) -> str:
        """Play the top result and return its title. Shows the results instead, and returns "", if YouTube can't be read."""
        from . import youtube
        found = youtube.search(query)
        if not found:
            self.youtube(query)
            return ""
        self.browse(found[0])
        return found[1]

    def youtube_pick(self, number: int):
        """Play the nth video on the YouTube page that is open, opening YouTube first if it isn't."""
        from . import youtube
        if time.monotonic() - self._opened > 20 and not youtube.window():
            self.browse(self.WEB["youtube"])
        time.sleep(max(0, 2.5 - (time.monotonic() - self._opened)))        # let a page that was just opened replace the old one
        if not youtube.play_from_page(number):
            raise DesktopError("I can't see that video on the page. Tell me its name and I'll play it.")

    def save_code(self, name: str, ending: str, code: str) -> str:
        """Put code in a new file in Documents\\Friday code, open it in VS Code, and return the file's name. Never overwrites, never runs it."""
        folder = self._documents() / "Friday code"
        folder.mkdir(parents=True, exist_ok=True)
        path, n = folder / f"{name}{ending}", 2
        while path.exists():
            path, n = folder / f"{name}_{n}{ending}", n + 1
        path.write_text(code, encoding="utf-8")
        editor = self._vscode()
        if not editor:
            raise DesktopError(f"I wrote {path.name} in your Friday code folder, but I can't find VS Code to open it.")
        self._start(editor, str(path))
        return path.name

    def _documents(self) -> Path:
        if WINDOWS:
            import winreg
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                    return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
            except OSError:
                pass
        return Path.home() / "Documents"

    def web_search(self, query: str):
        self.browse("https://search.brave.com/search?" + urlencode({"q": query}))

    def gmail(self, to: str, subject: str, body: str):
        """A filled-in compose window. You press Send."""
        self.browse("https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": "1", "to": to, "su": subject, "body": body}, quote_via=quote))

    # ---- WhatsApp ----------------------------------------------------------

    def _has_whatsapp(self) -> bool:
        if not WINDOWS:
            return False
        import winreg
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "whatsapp"))
            return True
        except OSError:
            return False

    def whatsapp_draft(self, phone: str, message: str, replacing: str = ""):
        """Open the chat with the message typed in. WhatsApp's own link does the typing."""
        if replacing:
            self.whatsapp_clear(replacing)
        if self._has_whatsapp():
            self._link(f"whatsapp://send?phone={phone}&text={quote(message, safe='')}")
        else:
            self.browse(f"https://web.whatsapp.com/send?phone={phone}&text={quote(message, safe='')}")

    def whatsapp_send(self, message: str):
        """Press Enter, but only after reading the box back and finding exactly this message in it."""
        if not self._box_holds(message):
            raise DesktopError("I can't see that message in WhatsApp, so I haven't sent it. Open the chat and say send again, or press Enter there yourself.")
        from . import keys
        if not self._is_whatsapp(keys.foreground()):
            raise DesktopError("WhatsApp lost focus, so I haven't sent it. Say send to try again.")
        keys.tap(keys.ENTER)

    def whatsapp_clear(self, message: str):
        """Remove an unsent draft. If it can't be found, leave everything alone."""
        if WINDOWS and self._box_holds(message, wait=1.5):
            from . import keys
            if self._is_whatsapp(keys.foreground()):
                keys.tap(keys.BACKSPACE)                   # the text is still selected from reading it

    @staticmethod
    def _is_whatsapp(window) -> bool:
        from . import keys
        title, exe = keys.describe(window)
        if not exe.startswith(("whatsapp", "applicationframehost")):
            return exe in ("brave.exe", "chrome.exe", "msedge.exe", "firefox.exe") and "WhatsApp" in title
        return "WhatsApp" in title or exe.startswith("whatsapp")

    def _box_holds(self, message: str, wait: float = 8) -> bool:
        """Select and copy the message box, and compare. The clipboard text is put back."""
        from . import keys
        before = keys.clipboard()
        end = time.monotonic() + wait
        try:
            while time.monotonic() < end:
                window = next((w for w in keys.windows() if self._is_whatsapp(w)), None)
                if window and keys.focus(window):
                    keys.wait_released()
                    keys.set_clipboard("")
                    keys.tap(ord("A"), keys.CTRL)
                    keys.tap(ord("C"), keys.CTRL)
                    time.sleep(.25)
                    if _same(keys.clipboard(), message):
                        return True
                time.sleep(.5)
            return False
        finally:
            keys.set_clipboard(before)
