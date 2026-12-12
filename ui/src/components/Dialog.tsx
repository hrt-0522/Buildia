import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button, type Variant } from "./Button";

// 確かめの対話（元に戻しにくい操作の前）。<dialog> の showModal で、Esc で閉じる・外は押せない・フォーカスは中だけ
export function ConfirmDialog({
  open,
  title,
  children,
  confirm,
  variant = "primary",
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirm: string;
  variant?: Variant;
  onConfirm: () => Promise<void> | void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      // 危ない操作は、既定のフォーカスを「やめる」に置く
      if (variant === "danger") cancel.current?.focus();
    }
    if (!open && d.open) d.close();
  }, [open, variant]);
  async function go() {
    setBusy(true);
    try {
      await onConfirm();
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      aria-labelledby="confirm-title"
      data-testid="confirm-dialog"
      className="m-auto w-[min(92vw,440px)] rounded-lg border border-border bg-surface p-0 text-fg shadow-lg"
    >
      {open && (
        <div className="p-5">
          <h2 id="confirm-title" className="text-base font-semibold">
            {title}
          </h2>
          <div className="mt-2 text-[13px] leading-relaxed text-muted">{children}</div>
          <div className="mt-5 flex justify-end gap-2">
            <Button ref={cancel} onClick={onClose}>
              やめる
            </Button>
            <Button variant={variant} busy={busy} onClick={() => void go()} autoFocus={variant !== "danger"}>
              {confirm}
            </Button>
          </div>
        </div>
      )}
    </dialog>
  );
}
