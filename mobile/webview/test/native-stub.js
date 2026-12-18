import React from "react";
export const Platform = { OS: "android" };
export function WebView({ ref, ...props }) {
  const sent = React.useRef([]);
  React.useImperativeHandle(ref, () => ({ postMessage: (data) => sent.current.push(data) }));
  return React.createElement("mock-webview", { ...props, sent: sent.current });
}

export const View = "View",
  Text = "Text",
  TextInput = "TextInput",
  Pressable = "Pressable",
  StatusBar = "StatusBar",
  SafeAreaProvider = "Provider",
  SafeAreaView = "SafeArea",
  ScrollView = "ScrollView",
  KeyboardAvoidingView = "KeyboardAvoidingView";
export const StyleSheet = { create: (s) => s };
export const Keyboard = { dismiss() {} };
export const BackHandler = {
  addEventListener(_, handler) {
    this.back = handler;
    return { remove() {} };
  },
};

export const screen = { width: 390, height: 844 };
export const useWindowDimensions = () => screen;
