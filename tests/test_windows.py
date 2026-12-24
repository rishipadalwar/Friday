"""The parts that need real Windows: focus, keys, clipboard, the hold key, and the window itself."""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
ROOT = Path(__file__).parent.parent

# A stand-in for WhatsApp: a box holding a draft, which records what gets sent.
STAND_IN = """
import sys, tkinter as tk
root = tk.Tk(); root.title("WhatsApp"); root.geometry("500x200+50+50")
box = tk.Text(root); box.pack(); box.insert("1.0", sys.argv[1]); box.focus_force()
def everything(e): box.tag_add("sel", "1.0", "end-1c"); return "break"
def send(e): open(sys.argv[2], "a", encoding="utf-8").write(box.get("1.0", "end-1c") + "|"); box.delete("1.0", "end"); return "break"
box.bind("<Control-a>", everything); box.bind("<Return>", send)
root.mainloop()
"""


@pytest.fixture
def whatsapp(tmp_path):
    exe = Path(sys.base_prefix) / "WhatsApp.exe"
    shutil.copy(Path(sys.base_prefix) / "python.exe", exe)
    script, out, running = tmp_path / "w.py", tmp_path / "sent.txt", []
    script.write_text(STAND_IN, encoding="utf-8")
    out.write_text("")

    def start(draft):
        running.append(subprocess.Popen([str(exe), str(script), draft, str(out)], creationflags=subprocess.CREATE_NO_WINDOW))
        time.sleep(3)
        return lambda: out.read_text(encoding="utf-8")
    yield start
    for p in running:
        p.kill()
        p.wait()
    exe.unlink(missing_ok=True)


def test_sends_exactly_the_draft(whatsapp):
    from friday import keys
    from friday.desktop import Desktop
    message = "I'll be ten minutes late \u2764 \u0928\u092e\u0938\u094d\u0924\u0947"
    sent = whatsapp(message)
    keys.set_clipboard("my clipboard")
    Desktop().whatsapp_send(message)
    time.sleep(1)
    assert sent() == message + "|"
    assert keys.clipboard() == "my clipboard"


def test_will_not_send_a_different_text(whatsapp):
    from friday.desktop import Desktop, DesktopError
    sent = whatsapp("something else entirely")
    with pytest.raises(DesktopError):
        Desktop().whatsapp_send("I'll be ten minutes late")
    assert sent() == ""


def test_will_not_send_without_whatsapp():
    from friday.desktop import Desktop, DesktopError
    with pytest.raises(DesktopError):
        Desktop().whatsapp_send("hello")


def test_hold_key():
    from friday import keys
    seen = []
    hold = keys.HoldKey("ctrl+space", lambda: seen.append("press"), lambda: seen.append("release"), lambda: seen.append("failed"))
    hold.start()
    time.sleep(.5)
    keys.user32.keybd_event(keys.CTRL, 0, 0, 0)
    keys.user32.keybd_event(0x20, 0, 0, 0)
    time.sleep(.5)
    assert seen == ["press"]
    keys.user32.keybd_event(0x20, 0, 2, 0)
    keys.user32.keybd_event(keys.CTRL, 0, 2, 0)
    time.sleep(.3)
    assert seen == ["press", "release"]
    again = keys.HoldKey("ctrl+space", None, None, lambda: seen.append("taken"))
    again.start()
    again.join(2)
    assert seen[-1] == "taken"


def test_opens_a_folder():
    from friday import keys
    from friday.desktop import Desktop
    Desktop().open_folder("downloads")
    end = time.monotonic() + 15
    while time.monotonic() < end:
        if any("Downloads" in keys.describe(w)[0] and keys.describe(w)[1] == "explorer.exe" for w in keys.windows()):
            return
        time.sleep(.5)
    pytest.fail("no Downloads window")


def test_window_draws_and_answers(tmp_path):
    """Starts the real app with no language model, types to it, and takes pictures."""
    screens = ROOT / "screens"
    screens.mkdir(exist_ok=True)
    script = tmp_path / "drive.py"
    script.write_text(f"""
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import friday.app as app
from friday import config
class Quiet:
    def __getattr__(self, name): return lambda *a, **k: None
a = QApplication(sys.argv)
w = app.Window(config.load()); w.worker.assistant.desktop = Quiet()
log = []; w.worker.show.connect(lambda f, v: log.append((f, v)) if f != "level" else None)
shot = lambda n: a.primaryScreen().grabWindow(0).save(r"{screens}" + "/" + n + ".png")
QTimer.singleShot(25000, lambda: (shot("full"), w.worker.typed("open YouTube")))
QTimer.singleShot(33000, lambda: shot("corner"))
QTimer.singleShot(34000, lambda: (print(log), print("corner" if w.corner else "full"), a.quit()))
a.exec()
""", encoding="utf-8")
    env = {**os.environ, "FRIDAY_DATA": str(tmp_path / "data"), "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8",
           "QTWEBENGINE_CHROMIUM_FLAGS": "--enable-unsafe-swiftshader --ignore-gpu-blocklist"}
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    print(done.stdout, done.stderr)
    log = tmp_path / "data" / "friday.log"
    print(log.read_text(encoding="utf-8") if log.exists() else "")
    assert "Opening YouTube." in done.stdout and done.stdout.strip().endswith("corner")

    from PySide6.QtGui import QImage
    import base64
    for n in ("full", "corner"):
        i = QImage(str(screens / (n + ".png")))
        i.save(str(screens / "x.jpg"), "JPG", 80)
        d = base64.b64encode((screens / "x.jpg").read_bytes()).decode()
        print(*("IMG" + n + ":" + d[k:k+3000] for k in range(0, len(d), 3000)), sep="\n")
    full = QImage(str(screens / "full.png"))
    wide, high = full.width(), full.height()
    colours = [full.pixelColor(x, y) for x in range(0, wide, 4) for y in range(0, high, 4)]
    assert full.pixelColor(wide // 2, int(high * .46)).lightness() > 120, "the orb isn't in the middle"
    assert all(full.pixelColor(x, high - 6).lightness() < 12 for x in (5, wide - 5)), "the background isn't black"
    vivid = [c for c in colours if c.saturation() > 60 and c.lightness() > 25]
    corner = QImage(str(screens / "corner.png"))
    print("orb colours", min(c.hue() for c in vivid), max(c.hue() for c in vivid), "corner picture", corner.width(), corner.height())
    assert len(vivid) > 1000 and not [c for c in vivid if not 170 <= c.hue() <= 225], "a colour that isn't blue or cyan"
