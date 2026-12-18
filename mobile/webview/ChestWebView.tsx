import React, { Component, createRef } from "react";
import { Platform } from "react-native";
import { WebView } from "react-native-webview";
import { html } from "./bundle";
import { allowNavigation, opening, Session } from "./session";
import type { Mode, Move, Problem, Result } from "./session";

export type { Mode, Move, Problem, Result };
export type ChestHandle = { result(reply: Result): boolean };
type Failure = "invalid" | "timeout" | "bridge" | "webview";
type Callbacks = {
  onApplied?(): void;
  onReady(attempt: string): void;
  onChoose(move: Move): void;
  onClose(attempt: string): void;
  onFailure(reason: Failure): void;
};
type Props = Callbacks & { problem: Problem; mode: Mode; ref?: React.Ref<ChestHandle> };
const source = { html, baseUrl: "about:blank" };

export function ChestWebView({ problem, mode, ref, onApplied, onReady, onChoose, onClose, onFailure }: Props) {
  const input = opening(problem, mode);
  const current = React.useRef<Attempt>(null);
  React.useImperativeHandle(ref, () => ({ result: (reply) => current.current?.result(reply) ?? false }), []);
  return (
    <Attempt
      key={input?.start ?? "invalid"}
      input={input}
      ref={current}
      onReady={onReady}
      onApplied={onApplied}
      onChoose={onChoose}
      onClose={onClose}
      onFailure={onFailure}
    />
  );
}

class Attempt extends Component<Callbacks & { input: ReturnType<typeof opening> }> {
  private view = createRef<WebView<unknown>>();
  private session?: Session;
  private timer?: ReturnType<typeof setTimeout>;
  state = { ended: false };

  componentDidMount() {
    if (!this.props.input) {
      this.props.onFailure("invalid");
      return;
    }
    this.session = new Session(this.props.input);
    this.watch();
  }

  componentWillUnmount() {
    clearTimeout(this.timer);
    this.session?.stop();
    this.session = undefined;
  }

  private watch() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.fail("timeout"), 10000);
  }

  private fail = (reason: Failure) => {
    if (!this.session?.stop()) return;
    clearTimeout(this.timer);
    this.setState({ ended: true });
    this.props.onFailure(reason);
  };

  private stopped = () => this.fail("webview");

  private post(data: string) {
    try {
      if (this.view.current) {
        this.view.current.postMessage(data);
        return true;
      }
    } catch {
      // ネイティブ例外の詳細は境界の外に出さない。
    }
    this.fail("bridge");
    return false;
  }

  result = (reply: Result) => {
    const data = this.session?.result(reply);
    if (!data) return false;
    this.watch();
    return this.post(data);
  };

  private message(url: string, raw: string) {
    const session = this.session;
    if (!session) return;
    const event = session.receive(url, raw, Platform.OS === "android");
    if (!event) return;
    switch (event.type) {
      case "boot":
        this.post(session.start);
        break;
      case "ready":
        clearTimeout(this.timer);
        this.props.onReady(event.attempt);
        break;
      case "choose":
        this.props.onChoose({ attempt: event.attempt, operation: event.operation, choice: event.choice });
        break;
      case "applied":
        this.props.onApplied?.();
        clearTimeout(this.timer);
        break;
      case "close":
        clearTimeout(this.timer);
        this.setState({ ended: true });
        this.props.onClose(event.attempt);
        break;
      case "failure":
        this.fail("bridge");
    }
  }

  render() {
    if (!this.props.input || this.state.ended) return null;
    return (
      <WebView<unknown>
        ref={this.view}
        source={source}
        onMessage={({ nativeEvent }) => this.message(nativeEvent.url, nativeEvent.data)}
        onError={this.stopped}
        onHttpError={this.stopped}
        onContentProcessDidTerminate={this.stopped}
        onRenderProcessGone={this.stopped}
        onFileDownload={this.stopped}
        // リスト外を Linking.openURL に渡す既定処理を避け、全 URL をここで判定する。
        originWhitelist={["*"]}
        onShouldStartLoadWithRequest={({ url }) => allowNavigation(url)}
        onLoadStart={({ nativeEvent }) => {
          if (!allowNavigation(nativeEvent.url)) this.stopped();
        }}
        javaScriptCanOpenWindowsAutomatically={false}
        setSupportMultipleWindows
        onOpenWindow={this.stopped}
        allowsLinkPreview={false}
        allowsBackForwardNavigationGestures={false}
        dataDetectorTypes="none"
        mixedContentMode="never"
        allowFileAccess={false}
        allowFileAccessFromFileURLs={false}
        allowUniversalAccessFromFileURLs={false}
        geolocationEnabled={false}
        mediaCapturePermissionGrantType="deny"
        allowsProtectedMedia={false}
        paymentRequestEnabled={false}
        webviewDebuggingEnabled={false}
        incognito={Platform.OS === "ios"}
        sharedCookiesEnabled={false}
        thirdPartyCookiesEnabled={false}
        domStorageEnabled={false}
        cacheEnabled={false}
        cacheMode="LOAD_NO_CACHE"
      />
    );
  }
}
