import React, { useEffect, useReducer, useRef, useState } from "react";
import {
  BackHandler,
  Keyboard,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { getRandomValues } from "expo-crypto";
import { IslandWebView } from "./IslandWebView";
import { isGroup, islandExample } from "./islands.ts";
import { ChestWebView, type ChestHandle } from "./ChestWebView";
import { Portal, examples, type Measurement } from "./portal";
import type { Transport } from "./api";

declare const performance: { now(): number };

const messages = {
  config: "接続先が未設定か、正しくありません。アプリの接続設定を確認してください。",
  timeout: "時間切れです。間に合いませんでした。",
  budget: "最初の送信から5分が経ちました。今回はここまでです。",
  generation: "問題を作成・検査できませんでした。",
  network: "通信が途切れました。接続を確認してください。",
  busy: "ただいま混み合っています。少し待ってお試しください。",
  invalid: "返答の形式を確認できませんでした。",
  display: "作品の画面を開けませんでした。",
  unsupported: "この希望にはまだ対応していません。安全な依頼例に変更できます。",
  expired: "問題の有効期限が切れました。",
  conflict: "別の回答がすでに確定しています。",
};
const navy = "#113b50",
  sand = "#fff2cf",
  sea = "#11628a";
function Button({
  label,
  action,
  hint,
  primary,
  disabled,
}: {
  label: string;
  action: () => void;
  hint?: string;
  primary?: boolean;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityHint={hint}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={action}
      style={({ pressed }) => [
        s.button,
        primary && s.primary,
        { opacity: disabled ? 0.5 : pressed ? 0.7 : 1 },
      ]}
    >
      <Text style={[s.label, primary && s.white]}>{label}</Text>
    </Pressable>
  );
}

function Estimate({ portal: p }: { portal: Portal }) {
  return (
    <View style={s.notice}>
      <Text accessibilityLiveRegion="polite" style={s.label}>
        依頼を送り、生成・検査の返答を待っています
      </Text>
      <Text style={s.copy}>
        遊べるまでの目安（仮）　{p.elapsed < 30 ? "送信から1〜30秒" : "予想より長引いています"}
        {"\n"}遊ぶ時間（仮）　{p.group ? "4人で約3〜4分" : "約30〜60秒"}
      </Text>
      <Text style={s.small}>送信から {p.elapsed} 秒経過　／　最長60秒</Text>
    </View>
  );
}

export function App({
  origin,
  dev,
  transport,
  record,
}: {
  origin?: string;
  dev: boolean;
  transport: Transport;
  record: (event: Measurement) => void;
}) {
  const ref = useRef<ChestHandle>(null);
  const page = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const panelTop = useRef(0);
  const [draft, setDraft] = useState("");
  const [, refresh] = useReducer((n) => n + 1, 0);
  const [p] = useState(
    () =>
      new Portal(
        origin,
        dev,
        transport,
        () => performance.now(),
        refresh,
        (result) => ref.current?.result(result) ?? false,
        record,
        () => getRandomValues(new Uint8Array(32)),
      ),
  );
  useEffect(() => {
    const back = BackHandler.addEventListener("hardwareBackPress", () => {
      if (p.phase === "input" && p.remaining === undefined) return false;
      p.end();
      return true;
    });
    return () => {
      back.remove();
      p.end();
    };
  }, [p]);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const update = () => {
      p.tick();
      const delay = p.nextUpdate();
      if (delay !== undefined) timer = setTimeout(update, delay);
    };
    update();
    return () => clearTimeout(timer);
  }, [p, p.phase]);
  const { width, height } = useWindowDimensions();
  const compact = !!(p.game || p.island) && width > height;
  const group = isGroup(draft);
  const name = group ? "5つの島と宝の地図" : "海賊の宝探し";
  const end = <Button label="終了して戻る" action={() => p.end()} />;
  const edit = <Button label="中断して編集" action={() => p.edit()} />;
  const failed = p.phase === "failed";
  const changeDraft = (value: string) => {
    if (failed && p.error !== "budget") p.edit();
    setDraft(value);
  };
  const error = p.error && (
    <Text accessibilityRole="alert" accessibilityLiveRegion="assertive" style={s.error}>
      {p.cannotResume && p.error !== "budget"
        ? "この地図は再開できません。終了して入力に戻ってください。"
        : group && p.error === "unsupported"
          ? "4人でスマホ1台を回す無音の謎解きに対応しています。希望を確認してください。"
          : messages[p.error]}
    </Text>
  );
  const remaining = p.remaining;
  const budget = remaining !== undefined && p.phase !== "done" && (
    <Text
      style={compact ? s.clock : s.budget}
      accessibilityLabel={`持ち時間 残り${Math.floor(remaining / 60)}分${remaining % 60}秒`}
    >
      {compact
        ? `持ち時間\n${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`
        : `持ち時間　残り ${Math.floor(remaining / 60)} 分 ${remaining % 60} 秒`}
    </Text>
  );
  const status: Partial<Record<Portal["phase"], string>> = {
    loading: group
      ? "検査合格・読み込み中\n遊ぶ時間 約3〜4分（仮）"
      : compact
        ? "検査合格・あと1〜10秒（仮）\n遊ぶ時間30〜60秒（仮）"
        : "検査合格・読み込み中",
    answering: p.island && p.island.view.turn < 5 ? "手掛かりを確認中" : "判定を待っています",
    done: "冒険の結果",
  };
  return (
    <SafeAreaProvider>
      <SafeAreaView style={s.safe}>
        <StatusBar barStyle="light-content" />
        {!compact && budget}
        {p.game || p.island ? (
          <View style={s.fill}>
            <View style={[s.bar, compact && s.compactBar]}>
              <Text style={[s.barTitle, compact && s.compactTitle]} accessibilityLiveRegion="polite">
                {status[p.phase] ?? name}
              </Text>
              {compact && budget}
              {(p.phase === "loading" || (p.island && p.canEdit)) && (
                <Button label="編集" action={() => p.edit()} />
              )}
              {end}
            </View>
            {!group && !compact && p.phase === "loading" && (
              <Text numberOfLines={2} style={s.budget}>
                遊べるまであと1〜10秒・遊ぶ時間30〜60秒（仮）
              </Text>
            )}
            {p.island ? (
              <IslandWebView key={p.island.keyId} game={p.island} />
            ) : (
              p.game && <ChestWebView ref={ref} {...p.game} />
            )}
            {p.phase === "resend" && (
              <ScrollView style={{ maxHeight: "45%", backgroundColor: sand }} contentContainerStyle={s.panel}>
                {error}
                {!p.island && <Text style={s.copy}>{p.prompt}</Text>}
                <Button
                  primary
                  label={p.island ? "同じ選択を再送" : "同じ回答を再送"}
                  action={() => void p.retry()}
                />
              </ScrollView>
            )}
          </View>
        ) : (
          <KeyboardAvoidingView style={s.fill} behavior={Platform.OS === "ios" ? "padding" : undefined}>
            <ScrollView
              ref={page}
              keyboardShouldPersistTaps="handled"
              key={p.phase === "preparing" ? "waiting" : "draft"}
              contentContainerStyle={s.page}
            >
              <View style={s.hero}>
                <View style={s.chest} accessible={false}>
                  <View style={s.lock} />
                </View>
                <Text style={s.eyebrow}>BUILDIA　／　{group ? "4人で遊ぶ" : "1人・4人で遊ぶ"}</Text>
                <Text accessibilityRole="header" style={s.title}>
                  {name}
                </Text>
                <Text style={s.white}>
                  {group ? "4つの手掛かりで宝の島を見つけよう" : "月と星、宝の隠れた箱はどっち？"}
                </Text>
              </View>
              <View
                style={s.panel}
                onLayout={(event) => {
                  panelTop.current = event.nativeEvent.layout.y;
                }}
              >
                {p.phase === "input" || failed ? (
                  <>
                    {error}
                    <Text style={s.heading}>どんなふうに遊びたい？</Text>
                    <Text style={s.copy}>
                      {group
                        ? "4人用・無音・スマホ1台。初回送信から5分です。"
                        : "1人用・無音・1問の宝探し、または4人で1台を回す謎解き。"}
                    </Text>
                    <TextInput
                      editable={!p.cannotResume}
                      multiline
                      maxLength={200}
                      value={draft}
                      onChangeText={changeDraft}
                      accessibilityLabel="遊びたい内容"
                      placeholder={group ? "例　4人で謎解きがしたい" : "例　月の箱を探したい"}
                      placeholderTextColor="#586f78"
                      style={s.input}
                      textAlignVertical="top"
                    />
                    {p.error !== "budget" && !p.cannotResume && (
                      <>
                        {failed && p.error !== "unsupported" && (
                          <Button primary label="もう一度頼む" action={() => void p.retry()} />
                        )}
                        <Text style={s.small}>
                          {failed
                            ? "希望を書き直すか、安全な例に変更してください。"
                            : "例を選ぶと下書きに入ります。まだ送信されません。"}
                        </Text>
                        {[islandExample, ...examples].map((example) => (
                          <Button
                            key={example}
                            label={failed ? "例に変更　" + example : example}
                            hint="下書きをこの例に置き換えます。送信はしません。"
                            action={() => {
                              changeDraft(example);
                              Keyboard.dismiss();
                              page.current?.scrollTo({ y: panelTop.current, animated: false });
                            }}
                          />
                        ))}
                      </>
                    )}
                    {(failed || p.remaining !== undefined) && end}
                  </>
                ) : (
                  <>
                    <Estimate portal={p} />
                    {edit}
                    {end}
                  </>
                )}
              </View>
            </ScrollView>
            {p.phase === "input" && (
              <View style={s.footer}>
                <Button
                  primary
                  label="希望を送る"
                  disabled={!draft.trim() || !!p.error}
                  action={() => {
                    void p.send(draft);
                    Keyboard.dismiss();
                  }}
                />
              </View>
            )}
          </KeyboardAvoidingView>
        )}
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: navy },
  fill: { flex: 1 },
  page: { flexGrow: 1, backgroundColor: sand },
  hero: { backgroundColor: sea, padding: 24, gap: 7, borderBottomLeftRadius: 36 },
  chest: {
    position: "absolute",
    right: 26,
    top: 22,
    width: 48,
    height: 36,
    borderWidth: 4,
    borderColor: "#ffd575",
    backgroundColor: "#a84922",
    borderTopLeftRadius: 15,
    borderTopRightRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    transform: [{ rotate: "9deg" }],
  },
  lock: { width: 12, height: 14, borderRadius: 3, backgroundColor: "#ffd575" },
  eyebrow: { color: "#ffdf88", fontSize: 13, fontWeight: "800", letterSpacing: 1.5, paddingRight: 54 },
  title: { fontSize: 30, fontWeight: "900", color: "#fff8da" },
  panel: { padding: 21, gap: 13, width: "100%", maxWidth: 600, alignSelf: "center" },
  footer: { backgroundColor: sand, paddingHorizontal: 21, paddingBottom: 10 },
  heading: { color: navy, fontSize: 22, fontWeight: "800" },
  copy: { color: navy, fontSize: 16, lineHeight: 24 },
  small: { color: "#405968", fontSize: 14, fontWeight: "600" },
  label: { color: navy, fontSize: 17, fontWeight: "700" },
  input: {
    minHeight: 102,
    borderRadius: 16,
    borderWidth: 2,
    borderColor: sea,
    padding: 14,
    backgroundColor: "white",
    fontSize: 18,
    color: navy,
  },
  button: {
    minHeight: 50,
    borderRadius: 16,
    paddingHorizontal: 15,
    paddingVertical: 12,
    justifyContent: "center",
    alignItems: "center",
    backgroundColor: "#fffaf0",
    borderColor: "#b69a66",
    borderWidth: 1,
  },
  primary: { minHeight: 58, backgroundColor: "#962f1b", borderColor: "#792515", marginTop: 5 },
  white: { color: "white", fontSize: 17 },
  notice: { padding: 14, gap: 6, backgroundColor: "#e1f3f3" },
  error: { fontSize: 17, color: "#902811", fontWeight: "700" },
  budget: { color: sand, textAlign: "center", padding: 6, fontWeight: "700" },
  bar: { flexDirection: "row", alignItems: "center", padding: 8, gap: 8 },
  compactBar: { paddingVertical: 3 },
  compactTitle: { fontSize: 14, paddingLeft: 0 },
  clock: { color: sand, fontWeight: "700", textAlign: "center", fontVariant: ["tabular-nums"] },
  barTitle: { flex: 1, color: sand, fontWeight: "700", fontSize: 17, paddingLeft: 8 },
});
