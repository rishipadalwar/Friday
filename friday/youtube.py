"""Finds videos on YouTube, and plays one from the page that is open in the browser."""
import json
import re
import time

import requests

BROWSERS = ("brave.exe", "chrome.exe", "msedge.exe")
LINK, INVOKE, URL = 50005, 10000, 30045          # UI Automation's numbers for a link, pressing it, and its address


def search(query: str) -> tuple[str, str] | None:
    """Address and title of the top result, leaving out adverts and shorts. None if YouTube can't be read."""
    try:
        page = requests.get("https://www.youtube.com/results", params={"search_query": query}, timeout=8,
                            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}).text
    except requests.RequestException:
        return None
    return top_result(page)


def top_result(page: str) -> tuple[str, str] | None:
    found = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":("(?:[^"\\]|\\.)*")', page, re.S)
    return (f"https://www.youtube.com/watch?v={found[1]}", json.loads(found[2])) if found else None


def pick(links: list[str], number: int) -> int | None:
    """Which link is the nth video. A video's picture and title are two links, so each video counts once."""
    seen = []
    for n, link in enumerate(links):
        video = re.search(r"youtube\.com/watch\?v=([\w-]{11})(?!.*[?&]t=)", link)       # &t= is a chapter of the video that is playing
        if video and video[1] not in seen:
            seen.append(video[1])
            if len(seen) == number:
                return n
    return None


def window():
    """The front browser window that is showing YouTube, if there is one."""
    from . import keys
    for w in keys.windows():
        title, exe = keys.describe(w)
        if exe in BROWSERS and "YouTube" in title and not keys.user32.IsIconic(w):
            return w
    return None


def play_from_page(number: int, wait: float = 12) -> bool:
    """Press the nth video on the page, through the same Windows interface that screen readers use."""
    import comtypes
    import comtypes.client
    from . import keys
    comtypes.CoInitialize()
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as ui
    auto = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=ui.IUIAutomation)
    links, want = auto.CreatePropertyCondition(30003, LINK), auto.CreateCacheRequest()
    want.AddProperty(URL)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if w := window():
            keys.ask_for_page(w)
            try:
                found = auto.ElementFromHandle(w).FindAllBuildCache(4, links, want)
                found = [found.GetElement(n) for n in range(found.Length)]
                n = pick([str(e.GetCachedPropertyValue(URL) or "") for e in found], number)
                if n is not None:
                    keys.focus(w)
                    found[n].GetCurrentPattern(INVOKE).QueryInterface(ui.IUIAutomationInvokePattern).Invoke()
                    return True
            except comtypes.COMError:
                pass                                  # the page changed while it was being read
        time.sleep(.7)
    return False
