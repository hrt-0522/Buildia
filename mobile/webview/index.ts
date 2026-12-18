import { registerRootComponent } from "expo";
import { fetch } from "expo/fetch";
import { Platform } from "react-native";
import React from "react";
import { App } from "./App";
import type { Measurement } from "./portal";

// 検証用。直近の計測だけを端末のメモリーに残す。
export const measurements: (Measurement & { os: string })[] = [];
function record(event: Measurement) {
  if (measurements.length >= 200) measurements.shift();
  measurements.push({ ...event, os: Platform.OS });
}

function Root() {
  return React.createElement(App, {
    origin: process.env.EXPO_PUBLIC_PORTAL_ORIGIN,
    dev: __DEV__,
    transport: fetch,
    record,
  });
}
registerRootComponent(Root);
