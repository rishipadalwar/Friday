// Connects the page to Python. Python calls friday.*; the page calls app.* back.
(() => {
  const $ = (id) => document.getElementById(id);
  let app = null, hotkey = "Ctrl + Space", mode = "idle";
  const label = () => ({ listening: "Listening", thinking: "Thinking", speaking: "", idle: `Hold ${hotkey} to talk`, loading: "Waking up" }[mode] ?? "");

  // Words fade once Friday goes quiet. A question that is waiting for an answer stays, for as long as she remembers it.
  let waiting = false, timer = 0;
  function rest() {
    clearTimeout(timer); $("hud").classList.remove("fading");
    if (mode !== "idle") return;
    timer = setTimeout(() => {
      $("hud").classList.add("fading");
      timer = setTimeout(() => { $("heard").textContent = $("said").textContent = ""; friday.card([]); }, 600);
    }, waiting ? 300000 : Math.max($("card").hidden ? 8000 : 20000, 70 * $("said").textContent.length));
  }

  window.friday = {
    waiting(on) { waiting = on; rest(); },
    mode(next) { mode = next; orb.set(next === "loading" ? "thinking" : next); $("status").textContent = label(); if (next === "listening") $("heard").textContent = ""; rest(); },
    level(v) { orb.level(v); },
    hotkey(name) { hotkey = name; $("status").textContent = label(); },
    heard(text) { $("heard").textContent = text; },
    said(text) { $("said").textContent = text; rest(); },
    card(rows) {
      const card = $("card"); card.replaceChildren(); card.hidden = !rows || !rows.length; orb.lift(!card.hidden);
      for (const [name, value] of rows || []) {
        const dt = document.createElement("dt"), dd = document.createElement("dd"); dt.textContent = name; dd.textContent = value; card.append(dt, dd);
      }
      rest();
    },
    corner(on) { document.documentElement.classList.toggle("corner", on); orb.wake(); if (on) $("text").blur(); },
  };
  friday.mode("loading");

  $("type").addEventListener("submit", (e) => {
    e.preventDefault(); const text = $("text").value.trim(); $("text").value = "";
    if (text && app) app.typed(text);
  });
  new ResizeObserver(() => { const r = $("said").getBoundingClientRect(); if (app) app.caption(r.x, r.y, r.width, r.height); }).observe($("said"));
  const inCorner = () => document.documentElement.classList.contains("corner");
  let held = false;
  $("orb").addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !app) return;
    if (inCorner()) { app.expand(); return; }
    held = true; $("orb").setPointerCapture(e.pointerId); app.press();
  });
  for (const name of ["pointerup", "pointercancel"]) $("orb").addEventListener(name, () => { if (held) { held = false; app.release(); } });
  $("shrink").addEventListener("click", () => app && app.shrink());
  $("quit").addEventListener("click", () => app && app.quit());
  addEventListener("keydown", (e) => { if (e.key === "Escape" && app && !inCorner()) app.shrink(); });

  if (window.QWebChannel && window.qt) new QWebChannel(qt.webChannelTransport, (c) => { app = c.objects.app; app.ready(); });
})();
