(() => {
  "use strict";
  const script = document.currentScript;
  const bot = script?.dataset.bot;
  if (!script || !bot || !/^[a-f0-9-]{36}$/i.test(bot)) return;
  const origin = new URL(script.src).origin;
  const fragment = new URLSearchParams(location.hash.slice(1));
  let invite = fragment.get("bm-invite");
  if (invite !== null) {
    fragment.delete("bm-invite");
    const rest = fragment.toString();
    history.replaceState(
      history.state,
      "",
      location.pathname + location.search + (rest ? "#" + rest : ""),
    );
  }
  const root = document.createElement("div");
  const shadow = root.attachShadow({ mode: "open" });
  const stylesheet = document.createElement("style");
  stylesheet.textContent = `
    :host { all: initial; position: fixed; inset: auto 18px 18px auto; z-index: 9998; font-family: system-ui,sans-serif; }
    .panel { width:min(378px,calc(100vw - 36px)); height:min(530px,calc(100dvh - 104px)); background:white; border:1px solid #d9dfda; border-radius:16px; overflow:hidden; box-shadow:0 8px 46px #173e3430; margin-bottom:10px; }
    iframe { width:100%; height:100%; border:0 }
    button { display:block; margin-left:auto; border:0; border-radius:24px; background:#173e34; color:#fff; padding:12px 20px; font:600 16px system-ui,sans-serif; cursor:pointer; box-shadow:0 3px 12px #173e3430; }
    button:focus-visible { outline:3px solid #428a70; outline-offset:2px; }
    [hidden] { display:none !important; }`;
  const panel = document.createElement("div");
  panel.className = "panel";
  panel.id = "botmerge-panel";
  panel.hidden = true;
  const launch = document.createElement("button");
  launch.type = "button";
  launch.textContent = "Open chat";
  launch.setAttribute("aria-controls", panel.id);
  launch.setAttribute("aria-expanded", "false");
  launch.addEventListener("click", () => {
    if (!panel.firstChild) {
      const frame = document.createElement("iframe");
      frame.title = "Customer chat";
      frame.referrerPolicy = "origin";
      const frameUrl = new URL("/widget/" + encodeURIComponent(bot), origin);
      if (invite) {
        frameUrl.hash = new URLSearchParams({ "bm-invite": invite }).toString();
        invite = null;
      }
      frame.src = frameUrl.href;
      panel.append(frame);
    }
    panel.hidden = !panel.hidden;
    launch.textContent = panel.hidden ? "Open chat" : "Close chat";
    launch.setAttribute("aria-expanded", String(!panel.hidden));
  });
  shadow.append(stylesheet, panel, launch);
  function mount() {
    document.body.append(root);
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount, { once: true });
})();
