import React from "react";
export const Platform = { OS: "android" };
export function WebView({ ref, ...props }) {
  const sent = React.useRef([]);
  React.useImperativeHandle(ref, () => ({ postMessage: (data) => sent.current.push(data) }));
  return React.createElement("mock-webview", { ...props, sent: sent.current });
}
