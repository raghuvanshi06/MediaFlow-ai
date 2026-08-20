"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Button, cx } from "./index";

/**
 * Copy is the most-used action in the workspace, so it gets first-class
 * treatment: every artifact block has one, and it confirms in place rather
 * than through a toast the user has to look for.
 */
export function CopyButton({
  value,
  label = "Copy",
  size = "sm",
  variant = "ghost",
  className,
}: {
  value: string | (() => string);
  label?: string;
  size?: "sm" | "md";
  variant?: "primary" | "secondary" | "ghost";
  className?: string;
}) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  const copy = useCallback(async () => {
    const text = typeof value === "function" ? value() : value;
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      // Clipboard access can be refused; say so rather than silently failing.
      setState("failed");
    }
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 1600);
  }, [value]);

  return (
    <Button
      onClick={copy}
      size={size}
      variant={variant}
      className={cx(state === "copied" && "text-success", className)}
      aria-live="polite"
    >
      {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label}
    </Button>
  );
}

/** A block of creator text with its own copy control. */
export function CopyBlock({
  label,
  text,
  hint,
  mono = false,
  rows,
}: {
  label: string;
  text: string;
  hint?: string;
  mono?: boolean;
  rows?: number;
}) {
  return (
    <div className="rounded-xl border border-border bg-surface-2">
      <div className="flex items-center justify-between gap-3 border-b border-border px-3 py-2">
        <div className="min-w-0">
          <p className="text-[11px] font-medium uppercase tracking-wider text-fg-subtle">
            {label}
          </p>
          {hint ? <p className="mt-0.5 text-[11px] text-fg-subtle">{hint}</p> : null}
        </div>
        <CopyButton value={text} />
      </div>
      <p
        className={cx(
          "whitespace-pre-wrap px-3 py-2.5 text-sm leading-relaxed text-fg",
          mono && "font-mono text-[13px]",
          rows !== undefined && "max-h-64 overflow-y-auto",
        )}
      >
        {text}
      </p>
    </div>
  );
}
