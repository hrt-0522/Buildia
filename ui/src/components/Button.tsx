import type { ComponentProps, ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

// ボタン：主（1 画面に 1 つまで）・副・危ない・文字だけ（docs/screens.md#principles の部品）
export type Variant = "primary" | "secondary" | "danger" | "ghost";

const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-accent-fg hover:bg-accent-hover border-transparent",
  secondary: "bg-surface text-fg border-border-strong hover:bg-surface-hover",
  danger: "bg-bad text-accent-fg border-transparent hover:opacity-90",
  ghost: "bg-transparent text-muted border-transparent hover:bg-surface-hover hover:text-fg",
};

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  busy = false,
  children,
  className = "",
  disabled,
  type = "button",
  ...rest
}: ComponentProps<"button"> & {
  variant?: Variant;
  size?: "sm" | "md";
  icon?: IconName;
  busy?: boolean;
  children?: ReactNode;
}) {
  const pad = size === "sm" ? "h-7 px-2 text-xs gap-1" : "h-8 px-3 text-[13px] gap-1.5";
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-md border font-medium shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${pad} ${VARIANT[variant]} ${className}`}
      {...rest}
    >
      {busy ? <Spinner /> : icon ? <Icon name={icon} size={size === "sm" ? 14 : 15} /> : null}
      {children}
    </button>
  );
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-3.5 animate-spin rounded-full border-2 border-current border-r-transparent"
    />
  );
}
