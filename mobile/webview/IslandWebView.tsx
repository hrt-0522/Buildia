import React, { Component, createRef } from "react";
import { Platform } from "react-native";
import { WebView } from "react-native-webview";
import { isolation } from "./ChestWebView";
import { html } from "./islandBundle.ts";
import { exact, allowNavigation } from "./session.ts";
import { checkView } from "./islands.ts";
import type { IslandGame } from "./portal";

const source = { html, baseUrl: "about:blank" };
export class IslandWebView extends Component<{ game: IslandGame }> {
  private frame = createRef<WebView<unknown>>();
  private stage: "boot" | "ready" | "play" | "wait" | "applied" | "resultApplied" | "done" | "closed" =
    "boot";
  private timer?: ReturnType<typeof setTimeout>;
  componentDidMount() {
    this.watch();
  }
  componentWillUnmount() {
    this.stop();
  }
  componentDidUpdate(previous: { game: IslandGame }) {
    if (previous.game.view !== this.props.game.view && this.stage === "wait")
      this.post(this.props.game.view.correct === undefined ? "applied" : "resultApplied");
  }
  private watch() {
    clearTimeout(this.timer);
    this.timer = setTimeout(this.fail, 10000);
  }
  private stop() {
    clearTimeout(this.timer);
    this.stage = "closed";
  }
  private fail = () => {
    if (this.stage === "closed") return;
    this.stop();
    this.props.game.fail();
  };
  private post(stage: "ready" | "applied" | "resultApplied") {
    try {
      if (!this.frame.current) return this.fail();
      this.stage = stage;
      this.watch();
      this.frame.current.postMessage(JSON.stringify(checkView(this.props.game.view)));
    } catch {
      this.fail();
    }
  }
  private receive(url: string, raw: string) {
    if (
      this.stage === "closed" ||
      (!allowNavigation(url) && !(Platform.OS === "android" && url === "null")) ||
      typeof raw !== "string" ||
      raw.length > 128
    )
      return;
    const game = this.props.game;
    let msg;
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }
    if (JSON.stringify(msg) !== raw) return;
    if (exact(msg, "type")) {
      if (msg.type === "boot" && this.stage === "boot") this.post("ready");
      else if (msg.type === "close") {
        this.stop();
        game.close();
      } else if (msg.type === "failure") this.fail();
    } else if (exact(msg, "type", "turn") && msg.turn === game.view.turn) {
      if (
        msg.type === this.stage &&
        (this.stage === "ready" || this.stage === "applied" || this.stage === "resultApplied")
      ) {
        clearTimeout(this.timer);
        this.stage = game.view.correct === undefined ? "play" : "done";
        if (msg.type === "ready") game.ready();
        else game.applied();
      }
    } else if (
      exact(msg, "type", "turn", "choice") &&
      this.stage === "play" &&
      msg.type === "choose" &&
      msg.turn === game.view.turn &&
      typeof msg.choice === "string" &&
      game.view.choices.includes(msg.choice)
    ) {
      this.stage = "wait";
      return game.choose(msg.choice);
    }
  }
  render() {
    return (
      <WebView<unknown>
        ref={this.frame}
        source={source}
        {...isolation(this.fail)}
        onMessage={({ nativeEvent }) => this.receive(nativeEvent.url, nativeEvent.data)}
      />
    );
  }
}
