"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "@/components/ui";

const NAV = [
  { href: "/", label: "Dashboard", icon: GridIcon },
  { href: "/news", label: "News", icon: FeedIcon },
  { href: "/opportunities", label: "Opportunities", icon: TargetIcon },
  { href: "/history", label: "History", icon: ArchiveIcon },
  { href: "/settings", label: "Settings", icon: GearIcon },
] as const;

export function Sidebar() {
  const pathname = usePathname();

  return (
    <nav className="flex w-56 shrink-0 flex-col border-r border-border bg-surface">
      <Link
        href="/"
        className="flex h-14 items-center gap-2.5 border-b border-border px-5"
      >
        <span className="grid size-6 place-items-center rounded-lg bg-accent text-[11px] font-bold text-white">
          M
        </span>
        <span className="text-sm font-semibold tracking-tight">MediaFlow AI</span>
      </Link>

      <ul className="flex-1 space-y-0.5 p-3">
        {NAV.map(({ href, label, icon: Icon }) => {
          // "/" must not light up for every route beneath it.
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition-colors",
                  active
                    ? "bg-surface-3 font-medium text-fg"
                    : "text-fg-muted hover:bg-surface-2 hover:text-fg",
                )}
              >
                <Icon className={active ? "text-accent" : "text-fg-subtle"} />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>

      <p className="border-t border-border px-5 py-3 text-[11px] leading-relaxed text-fg-subtle">
        Private workspace.
        <br />
        Single user, no accounts.
      </p>
    </nav>
  );
}

// --- icons: inline so the app pulls in no icon dependency --------------------

type IconProps = { className?: string };

function base(className?: string) {
  return cx("size-4 shrink-0", className);
}

function GridIcon({ className }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={base(className)}>
      <rect x="1" y="1" width="6" height="6" rx="1.5" />
      <rect x="9" y="1" width="6" height="6" rx="1.5" />
      <rect x="1" y="9" width="6" height="6" rx="1.5" />
      <rect x="9" y="9" width="6" height="6" rx="1.5" />
    </svg>
  );
}

function FeedIcon({ className }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={base(className)}>
      <rect x="1" y="2" width="14" height="3" rx="1.5" />
      <rect x="1" y="7" width="9" height="2" rx="1" />
      <rect x="1" y="11" width="12" height="2" rx="1" />
    </svg>
  );
}

function TargetIcon({ className }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" className={base(className)}>
      <circle cx="8" cy="8" r="6.2" strokeWidth="1.6" />
      <circle cx="8" cy="8" r="2.6" strokeWidth="1.6" />
    </svg>
  );
}

function ArchiveIcon({ className }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" className={base(className)}>
      <rect x="1" y="2" width="14" height="4" rx="1.5" />
      <path d="M2.5 7h11v6a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 13V7Zm3.5 2a.75.75 0 0 0 0 1.5h4a.75.75 0 0 0 0-1.5H6Z" />
    </svg>
  );
}

function GearIcon({ className }: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" className={base(className)}>
      <circle cx="8" cy="8" r="2.4" strokeWidth="1.6" />
      <path
        strokeWidth="1.6"
        strokeLinecap="round"
        d="M8 1.5v1.8M8 12.7v1.8M14.5 8h-1.8M3.3 8H1.5M12.6 3.4l-1.3 1.3M4.7 11.3l-1.3 1.3M12.6 12.6l-1.3-1.3M4.7 4.7 3.4 3.4"
      />
    </svg>
  );
}
