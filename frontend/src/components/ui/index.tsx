/**
 * UI primitives.
 *
 * Small, unstyled-by-default building blocks so no page reinvents a card or a
 * badge. Tailwind only — no component library.
 */

import type { ReactNode } from "react";
import { TONE_BG, TONE_STROKE, TONE_TEXT, toneFor } from "@/lib/scores";

export function cx(...values: (string | false | null | undefined)[]): string {
  return values.filter(Boolean).join(" ");
}

// --- surfaces ---------------------------------------------------------------

export function Card({
  children,
  className,
  padded = true,
  id,
}: {
  children: ReactNode;
  className?: string;
  padded?: boolean;
  id?: string;
}) {
  return (
    <div
      id={id}
      className={cx(
        "rounded-2xl border border-border bg-surface",
        padded && "p-5",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function SectionHeading({
  title,
  hint,
  actions,
}: {
  title: string;
  hint?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-4">
      <div>
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
        {hint ? (
          <p className="mt-0.5 text-xs text-fg-subtle">{hint}</p>
        ) : null}
      </div>
      {actions ? <div className="flex shrink-0 gap-2">{actions}</div> : null}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle ? (
          <p className="mt-1 text-sm text-fg-muted">{subtitle}</p>
        ) : null}
      </div>
      {actions ? <div className="flex gap-2">{actions}</div> : null}
    </header>
  );
}

// --- badges -----------------------------------------------------------------

const BADGE_VARIANTS = {
  neutral: "bg-surface-3 text-fg-muted",
  accent: "bg-accent/12 text-accent",
  success: "bg-success/12 text-success",
  warning: "bg-warning/12 text-warning",
  danger: "bg-danger/12 text-danger",
} as const;

export type BadgeVariant = keyof typeof BADGE_VARIANTS;

export function Badge({
  children,
  variant = "neutral",
  className,
}: {
  children: ReactNode;
  variant?: BadgeVariant;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        BADGE_VARIANTS[variant],
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A badge coloured by the shared 0-100 scale. */
export function ScoreBadge({ value, label }: { value: number; label?: string }) {
  return (
    <span
      className={cx(
        "tabular inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold",
        TONE_BG[toneFor(value)],
      )}
    >
      {value.toFixed(0)}
      {label ? <span className="font-normal opacity-70">{label}</span> : null}
    </span>
  );
}

const STATUS_VARIANTS: Record<string, BadgeVariant> = {
  completed: "success",
  succeeded: "success",
  ready: "success",
  active: "success",
  partial: "warning",
  generating: "accent",
  running: "accent",
  queued: "neutral",
  pending: "neutral",
  failed: "danger",
  cancelled: "danger",
  archived: "neutral",
  dismissed: "neutral",
};

export function StatusBadge({ status }: { status: string }) {
  const label = status.replace(/_/g, " ");
  return <Badge variant={STATUS_VARIANTS[status] ?? "accent"}>{label}</Badge>;
}

export function StatusDot({
  ok,
  title,
}: {
  ok: boolean | null;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        "inline-block size-2 shrink-0 rounded-full",
        ok === null ? "bg-fg-subtle" : ok ? "bg-success" : "bg-danger",
      )}
    />
  );
}

// --- score ring -------------------------------------------------------------

/** A 0-100 dial. The colour is the shared scale, never a per-component choice. */
export function ScoreRing({
  value,
  size = 72,
  label,
}: {
  value: number;
  size?: number;
  label?: string;
}) {
  const radius = size / 2 - 6;
  const circumference = 2 * Math.PI * radius;
  const tone = toneFor(value);

  return (
    <div
      className="relative shrink-0"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`${label ?? "Score"}: ${value.toFixed(0)} out of 100`}
    >
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={5}
          className="stroke-surface-3"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={5}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - Math.min(100, value) / 100)}
          className={cx(TONE_STROKE[tone], "transition-[stroke-dashoffset] duration-500")}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className={cx("tabular text-lg font-semibold leading-none", TONE_TEXT[tone])}>
          {value.toFixed(0)}
        </span>
        {label ? (
          <span className="mt-0.5 text-[9px] uppercase tracking-wider text-fg-subtle">
            {label}
          </span>
        ) : null}
      </div>
    </div>
  );
}

/** A labelled 0-100 bar, for the dense metric stacks. */
export function ScoreBar({ label, value }: { label: string; value: number }) {
  const tone = toneFor(value);
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between gap-2">
        <span className="text-[11px] text-fg-subtle">{label}</span>
        <span className={cx("tabular text-xs font-semibold", TONE_TEXT[tone])}>
          {value.toFixed(0)}
        </span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-surface-3">
        <div
          className={cx("h-full rounded-full transition-[width] duration-500", {
            critical: "bg-danger",
            low: "bg-warning",
            mid: "bg-yellow-400",
            high: "bg-success",
            elite: "bg-cyan-400",
          }[tone])}
          style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
        />
      </div>
    </div>
  );
}

// --- data display -----------------------------------------------------------

export function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: string;
}) {
  return (
    <div className="rounded-2xl border border-border bg-surface p-4">
      <p className="text-[11px] uppercase tracking-wider text-fg-subtle">{label}</p>
      <p className={cx("tabular mt-1.5 text-2xl font-semibold leading-none", tone)}>
        {value}
      </p>
      {hint ? <p className="mt-1.5 text-xs text-fg-subtle">{hint}</p> : null}
    </div>
  );
}

export function Field({
  label,
  children,
  className,
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <p className="mb-1 text-[11px] uppercase tracking-wider text-fg-subtle">
        {label}
      </p>
      <div className="text-sm text-fg">{children}</div>
    </div>
  );
}

/** A low/expected/high estimate. Never renders a bare point value. */
export function BandDisplay({
  label,
  low,
  expected,
  high,
  format,
}: {
  label: string;
  low: number;
  expected: number;
  high: number;
  format: (value: number) => string;
}) {
  return (
    <div className="rounded-xl border border-border bg-surface-2 p-3">
      <p className="text-[11px] uppercase tracking-wider text-fg-subtle">{label}</p>
      <p className="tabular mt-1 text-lg font-semibold leading-none">
        {format(expected)}
      </p>
      <p className="tabular mt-1.5 text-[11px] text-fg-subtle">
        {format(low)} &ndash; {format(high)}
      </p>
    </div>
  );
}

// --- states -----------------------------------------------------------------

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton rounded-xl", className)} />;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-border bg-surface/50 px-6 py-14 text-center">
      <p className="text-sm font-medium">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-sm text-fg-muted">{description}</p>
      {action ? <div className="mt-5 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-2xl border border-danger/30 bg-danger/5 px-6 py-8 text-center">
      <p className="text-sm font-medium text-danger">{title}</p>
      <p className="mx-auto mt-1.5 max-w-lg text-sm text-fg-muted">{message}</p>
      {onRetry ? (
        <div className="mt-5 flex justify-center">
          <Button onClick={onRetry} variant="secondary">
            Try again
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cx(
        "inline-block size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent",
        className,
      )}
      aria-hidden
    />
  );
}

// --- controls ---------------------------------------------------------------

const BUTTON_VARIANTS = {
  primary: "bg-accent text-white hover:bg-accent/85",
  secondary: "border border-border bg-surface-2 text-fg hover:bg-surface-3",
  ghost: "text-fg-muted hover:bg-surface-2 hover:text-fg",
  danger: "border border-danger/30 text-danger hover:bg-danger/10",
} as const;

const BUTTON_SIZES = {
  sm: "h-7 px-2.5 text-xs gap-1.5",
  md: "h-9 px-3.5 text-sm gap-2",
} as const;

export function Button({
  children,
  variant = "secondary",
  size = "md",
  className,
  loading = false,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof BUTTON_VARIANTS;
  size?: keyof typeof BUTTON_SIZES;
  loading?: boolean;
}) {
  return (
    <button
      {...props}
      disabled={props.disabled || loading}
      className={cx(
        "inline-flex items-center justify-center rounded-xl font-medium transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent",
        BUTTON_VARIANTS[variant],
        BUTTON_SIZES[size],
        className,
      )}
    >
      {loading ? <Spinner /> : null}
      {children}
    </button>
  );
}

export const inputClass =
  "h-9 w-full rounded-xl border border-border bg-surface-2 px-3 text-sm text-fg " +
  "placeholder:text-fg-subtle transition-colors focus:border-border-strong " +
  "focus:outline-none";

export function SearchInput({
  value,
  onChange,
  placeholder = "Search",
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <input
      type="search"
      value={value}
      onChange={(event) => onChange(event.target.value)}
      placeholder={placeholder}
      className={cx(inputClass, className)}
    />
  );
}

export function Select<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  label?: string;
  className?: string;
}) {
  return (
    <label className={cx("inline-flex items-center gap-2", className)}>
      {label ? (
        <span className="text-[11px] uppercase tracking-wider text-fg-subtle">
          {label}
        </span>
      ) : null}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value as T)}
        className={cx(inputClass, "w-auto pr-8")}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}
