(() => {
  "use strict";
  if (window !== top) return;
  const send = (value) => window.ReactNativeWebView.postMessage(JSON.stringify(value));
  const fail = () => send({ type: "failure" });
  addEventListener("error", fail);
  addEventListener("unhandledrejection", fail);
  // about:blank の不透明なオリジンと CSP に加え、不要な入口を閉じる。
  for (const name of [
    "open",
    "indexedDB",
    "caches",
    "localStorage",
    "sessionStorage",
    "RTCPeerConnection",
    "webkitRTCPeerConnection",
    "Notification",
  ]) {
    Object.defineProperty(window, name, { value: undefined });
  }
  for (const name of [
    "mediaDevices",
    "getUserMedia",
    "webkitGetUserMedia",
    "geolocation",
    "clipboard",
    "share",
    "bluetooth",
    "usb",
  ]) {
    Object.defineProperty(navigator, name, { value: undefined });
  }
  const close = document.querySelector("#close");
  const main = document.querySelector("main");
  close.disabled = true;
  let started = false;
  let active = false;
  let attempt;
  let pending;
  let chosen = false;
  function usable(button) {
    if (!button || button.disabled || !button.onclick) return false;
    const { x, y, width, height } = button.getBoundingClientRect();
    return (
      width > 0 && height > 0 && button.contains(document.elementFromPoint(x + width / 2, y + height / 2))
    );
  }
  function receive({ data }) {
    if (typeof data !== "string" || data.length > 1024) return;
    let msg;
    try {
      msg = JSON.parse(data);
    } catch {
      return;
    }
    if (!msg || JSON.stringify(msg) !== data) return;
    if (!started) {
      if (Object.keys(msg).length !== 2 || !Chest.open(msg.problem, msg.mode)) return fail();
      started = true;
      attempt = msg.problem.attempt;
      main.inert = true;
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          main.inert = false;
          close.disabled = false;
          const controls = msg.mode === "pair" ? "#boxes button" : "#next, #confirm";
          const buttons = [...document.querySelectorAll(controls)];
          if (
            document.visibilityState !== "visible" ||
            getComputedStyle(main).display !== "grid" ||
            !document.querySelector("#chest") ||
            buttons.length !== 2 ||
            !buttons.every(usable) ||
            !usable(close) ||
            !document.querySelector("#moon") ||
            !document.querySelector("#star")
          ) {
            main.inert = true;
            return fail();
          }
          active = true;
          send({ type: "ready", attempt });
        }),
      );
    } else if (active && pending && Chest.result(msg)) {
      send({ type: "applied", ...pending });
      pending = null;
    }
  }
  // Android は document、iOS は window に配信する。
  document.addEventListener("message", receive);
  window.addEventListener("message", (e) => {
    if (e.target === window) receive(e);
  });
  window.addEventListener("chest", ({ detail }) => {
    if (!active || detail?.attempt !== attempt) return;
    if (
      detail.type === "choose" &&
      !chosen &&
      Object.keys(detail).length === 4 &&
      typeof detail.operation === "string" &&
      /^[a-f0-9]{32}$/.test(detail.operation) &&
      ["left", "right"].includes(detail.choice)
    ) {
      chosen = true;
      pending = { attempt, operation: detail.operation, choice: detail.choice };
      send({ type: "choose", ...pending });
    } else if (detail.type === "close" && Object.keys(detail).length === 2) {
      active = false;
      send({ type: "close", attempt });
    }
  });
  send({ type: "boot" });
})();
