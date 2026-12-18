(() => {
  "use strict";
  const find = selector => document.querySelector(selector);
  const main = find("main");
  const boxes = find("#boxes");
  const status = find('[role="status"]');
  const confirm = find("#confirm");
  const prev = find("#prev");
  const next = find("#next");
  let phase = "idle";
  let attempt = null;
  let pending;
  let current = 0;

  // ホストで JSON を復号した値だけを受け取る。未知の項目も拒む。
  function exact(value, keys) {
    return value !== null && typeof value === "object" &&
      Object.getPrototypeOf(value) === Object.prototype &&
      Object.keys(value).length === keys.length &&
      keys.every(key => Object.prototype.hasOwnProperty.call(value, key));
  }

  function valid(p) {
    return exact(p, ["version", "attempt", "component", "clue", "choices"]) &&
      p.version === 1 && p.component === "chestChoice" &&
      typeof p.attempt === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(p.attempt) &&
      typeof p.clue === "string" && /^海賊の宝は[星月]の印の箱にある。どちらかな？$/.test(p.clue) &&
      Array.isArray(p.choices) && p.choices.length === 2 &&
      ["left", "right"].every((id, i) => {
        const item = p.choices[i];
        return exact(item, ["id", "icon"]) && item.id === id &&
          ["moon", "star"].includes(item.icon);
      }) && p.choices[0].icon !== p.choices[1].icon;
  }

  function emit(detail) {
    window.dispatchEvent(new CustomEvent("chest", {detail}));
  }

  function choose(index) {
    if (phase !== "playing") return;
    phase = "waiting";
    const operation = Array.from(crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, "0")).join("");
    pending = {attempt, operation, choice: index === 0 ? "left" : "right"};
    boxes.children[index].classList.add("picked");
    main.querySelectorAll("button").forEach(button => button.disabled = true);
    status.textContent = "箱を開けています…";
    find("#close").focus({preventScroll: true});
    emit({type: "choose", ...pending});
  }

  function result(reply) {
    if (phase !== "waiting" || !exact(reply, ["attempt", "operation", "choice", "correct"]) ||
        typeof reply.correct !== "boolean" || reply.attempt !== attempt ||
        reply.operation !== pending.operation || reply.choice !== pending.choice) return false;
    phase = "done";
    main.classList.add(reply.correct ? "win" : "miss");
    status.textContent = reply.correct ? "正解！ 宝を見つけた！" : "不正解… 空っぽだ！";
    return true;
  }

  function turn(index) {
    if (phase !== "playing") return;
    current = index;
    boxes.children[0].hidden = current !== 0;
    boxes.children[1].hidden = current !== 1;
    prev.disabled = current === 0;
    next.disabled = current === 1;
  }

  function enableFlip() {
    turn(0);
    prev.onclick = () => turn(0);
    next.onclick = () => turn(1);
    confirm.onclick = () => choose(current);
    let start;
    boxes.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      boxes.setPointerCapture(e.pointerId);
      start = e;
    };
    boxes.onpointercancel = () => { start = null; };
    boxes.onpointerup = e => {
      if (start?.pointerId !== e.pointerId) return;
      const dx = e.clientX - start.clientX;
      const dy = e.clientY - start.clientY;
      start = null;
      if (Math.abs(dx) > Math.max(32, Math.abs(dy))) turn(dx < 0 ? 1 : 0);
    };
  }

  function open(p, mode) {
    if (phase !== "idle" || !["pair", "flip"].includes(mode) || !valid(p)) return false;
    phase = "playing";
    attempt = p.attempt;
    main.className = mode;
    const [hint, question] = p.clue.split("。");
    const prompt = document.createElement("bdi");
    prompt.textContent = question;
    find("#clue").append(hint + "。", prompt);
    p.choices.forEach(({icon}, index) => {
      const card = document.createElement(mode === "pair" ? "button" : "div");
      card.append(find("template").content.cloneNode(true));
      card.querySelector(".mark").setAttribute("href", "#" + icon);
      card.querySelector("span").textContent = icon === "moon" ? "月の箱" : "星の箱";
      if (mode === "pair") card.onclick = () => choose(index);
      boxes.append(card);
    });
    if (mode === "flip") enableFlip();
    main.hidden = false;
    return true;
  }

  find("#close").onclick = () => {
    if (phase === "closed") return;
    phase = "closed";
    main.hidden = true;
    find("#close").disabled = true;
    emit({type: "close", attempt});
  };
  window.Chest = Object.freeze({open, result});
})();
