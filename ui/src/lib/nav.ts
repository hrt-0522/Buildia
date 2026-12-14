import type { IconName } from "../components/Icon";

// 画面の並び（「答える問い」で分ける。#114・docs/screens.md#screens）
export type NavItem = { href: string; label: string; icon: IconName; count?: "waiting" | "failures" };
export type NavGroup = { title: string; question: string; items: NavItem[] };

// 左の案内は、仕事の流れの順に並べる（ADR 0108。Evertome の Build・Review・Deliver にならう）。
// いちばん上は区切りなしの「概要」（アプリのハブ）
export const PRODUCT_NAV: NavGroup[] = [
  {
    title: "",
    question: "今どうなっていて、私の番はあるか",
    items: [{ href: "/", label: "概要", icon: "activity" }],
  },
  {
    title: "つくる",
    question: "何を作っていて、どこまで進んだか",
    items: [
      { href: "/interviews", label: "要求定義", icon: "chat" },
      { href: "/features", label: "機能", icon: "layers" },
      { href: "/tasks", label: "タスクの図", icon: "graph" },
      { href: "/runs", label: "実行の一覧", icon: "list" },
    ],
  },
  {
    title: "確かめる",
    question: "このタスクはなぜ落ちたか",
    items: [
      { href: "/waiting", label: "確認待ち", icon: "inbox", count: "waiting" },
      { href: "/failures", label: "失敗", icon: "alert", count: "failures" },
      { href: "/traces", label: "トレース", icon: "timeline" },
      { href: "/log", label: "ランナーのログ", icon: "terminal" },
    ],
  },
  {
    title: "良くする",
    question: "良くなっているか、どの設定が良いか",
    items: [
      { href: "/improvements", label: "改善項目", icon: "wrench" },
      { href: "/quality", label: "品質と費用", icon: "chart" },
      { href: "/metrics", label: "役ごとの数", icon: "bars" },
      { href: "/evaluation", label: "評価", icon: "scale" },
      { href: "/proposals", label: "設定の直しの案", icon: "sliders" },
    ],
  },
  {
    title: "設定",
    question: "どこまで自動に任せるか",
    items: [{ href: "/settings", label: "アプリの設定", icon: "gear" }],
  },
];

// 画面の名前（パンくずとコマンドパレット）。/runs/<ID> などは親の名前
export function pageLabel(inner: string): string {
  for (const g of PRODUCT_NAV)
    for (const i of g.items) if (i.href === "/" ? inner === "/" : inner === i.href || inner.startsWith(`${i.href}/`)) return i.label;
  return "";
}

export function isCurrent(href: string, inner: string | null): boolean {
  if (inner === null) return false;
  return href === "/" ? inner === "/" : inner === href || inner.startsWith(`${href}/`);
}

// 図と表の画面は広く、読み物と入力の画面は狭く
export function isNarrowPage(full: string, inner: string): boolean {
  return full === "/login" || inner === "/settings" || inner === "/interviews";
}
