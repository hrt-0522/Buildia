(() => {
  "use strict";
  if (window !== top) return;
  const send = (event) => window.ReactNativeWebView.postMessage(JSON.stringify(event));
  const fail = () => send({ type: "failure" });
  addEventListener("error", fail);
  addEventListener("unhandledrejection", fail);
  for (const key of [
    "open",
    "indexedDB",
    "caches",
    "localStorage",
    "sessionStorage",
    "RTCPeerConnection",
    "webkitRTCPeerConnection",
    "Notification",
    "WebSocket",
    "XMLHttpRequest",
    "fetch",
  ])
    Object.defineProperty(window, key, { value: undefined });
  for (const key of [
    "mediaDevices",
    "getUserMedia",
    "webkitGetUserMedia",
    "geolocation",
    "clipboard",
    "share",
    "bluetooth",
    "usb",
  ])
    Object.defineProperty(navigator, key, { value: undefined });

  const main = document.querySelector("main");
  let state,
    step = "boot",
    pick;
  function island(i, answer) {
    const selectable = step === "final";
    const tag = selectable ? "button" : "div";
    const active = i.id === pick;
    const label = i.id + "島、" + names[i.animal] + "と" + names[i.plant];
    return `<${tag} id="isle-${i.id}" class="isle ${active ? "selected" : ""} ${i.id === answer ? "treasure" : ""}" ${selectable ? 'aria-pressed="' + active + '"' : 'role="img"'} aria-label="${label}">${coast}<span class="pair">${icon(i.animal)}${icon(i.plant)}</span><b>${i.id}</b></${tag}>`;
  }
  function proofs() {
    return (
      '<div class="proofs" aria-label="集めた証拠">' +
      [1, 2, 3, 4]
        .map((n) => {
          const clue = state.clues[n - 1];
          return clue
            ? `<span class="proof" role="img" aria-label="${n}人目、${names[clue.mark]}の島に宝はない">${icon(clue.mark)}<small>${n}</small></span>`
            : `<span class="slot ${state.turn === n ? "current" : ""}">${n}</span>`;
        })
        .join("") +
      "</div>"
    );
  }
  function action(id, text) {
    return `<button id="${id}">${text}</button>`;
  }
  function panel(answer) {
    const { turn, clues, correct } = state;
    switch (step) {
      case "intro":
        return (
          "<h1>5つの島と宝の地図</h1><p>1人ずつ宝のない印を調べよう。<br>4つの証拠で残る島はどこ？</p>" +
          action("start", "1人目から始める")
        );
      case "search":
        return (
          proofs() +
          `<h1>${turn}人目　どっちで調べる？</h1><div class="options">${action("animal", icon("rabbit") + "動物")}${action("plant", icon("sunflower") + "植物")}</div>`
        );
      case "clue":
        return (
          proofs() +
          `<h1>${names[clues.at(-1).mark]}の島に宝はない！</h1>` +
          action("next", turn === 5 ? "みんなで答える" : turn + "人目に渡す")
        );
      case "pass":
        return (
          `<div class="handoff"><b>${turn}</b> / 4</div><h1 tabindex="-1">${turn}人目の番です</h1>` +
          action("receive", "受け取った")
        );
      case "final":
        return (
          proofs() +
          "<h1>宝のない印を見比べよう</h1>" +
          (pick ? action("decide", pick + "島に決定") : '<p class="hint">みんなで地図の島をタップ</p>')
        );
      case "result":
        return (
          proofs() +
          `<h1>${correct ? "正解！" : "おしい！"} 宝は${answer}島</h1><p>${correct ? "4つの印がどれもない島だよ。" : pick + "島には証拠の印があるよ。"}</p>` +
          action("close", "閉じる")
        );
    }
  }
  function focusHandoff() {
    main.querySelector("h1").focus({ preventScroll: true });
  }
  function draw(next) {
    step = next;
    const answer =
      step === "result"
        ? state.islands.find((i) => state.clues.every((c) => i[c.kind] !== c.mark)).id
        : undefined;
    main.className = step;
    main.innerHTML = `<section class="map" aria-label="5つの島"><div class="sea">${sea}</div>${state.islands.map((i) => island(i, answer)).join("")}</section><section class="panel" aria-live="polite">${panel(answer)}</section>`;
    main.inert = false;
    if (step === "pass") focusHandoff();
  }
  main.addEventListener("click", (event) => {
    if (main.inert) return;
    const button = event.target.closest("button");
    if (!button) {
      // 交代直後の連打が余白に当たっても、次の Tab の起点を見出しに戻す。
      if (step === "pass") focusHandoff();
      return;
    }
    const id = button.id;
    if (id === "start" || id === "receive") draw("search");
    else if (id === "next") draw(state.turn === 5 ? "final" : "pass");
    else if (id.startsWith("isle-")) {
      pick = id.slice(5);
      draw("final");
    } else if (id === "close") {
      main.inert = true;
      send({ type: "close" });
    } else if (["animal", "plant", "decide"].includes(id)) {
      step = "waiting";
      main.inert = true;
      send({ type: "choose", turn: state.turn, choice: id === "decide" ? pick : id });
    }
  });
  function receive({ data }) {
    if (step !== "boot" && step !== "waiting") return;
    const opening = step === "boot";
    if (typeof data !== "string" || data.length > 2048) return fail();
    const view = JSON.parse(data);
    if (view.version !== 1 || view.turn !== (opening ? 1 : Math.min(5, state.turn + 1))) return fail();
    state = view;
    draw(opening ? "intro" : typeof view.correct === "boolean" ? "result" : "clue");
    main.inert = true;
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        main.inert = false;
        const b = main.querySelector("button"),
          r = b.getBoundingClientRect();
        if (!b.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))) return fail();
        // 最後の証拠と判定はどちらも手番5なので通知を区別する。
        const type = opening ? "ready" : step === "result" ? "resultApplied" : "applied";
        send({ type, turn: view.turn });
      }),
    );
  }
  window.addEventListener("message", receive);
  document.addEventListener("message", receive);
  send({ type: "boot" });
})();
