/**
 * Temporary scaffold marker for routes that exist structurally but are
 * implemented in a later phase. Removed as each page is built out.
 */
export function PhasePlaceholder({
  title,
  phase,
  summary,
}: {
  title: string;
  phase: string;
  summary: string;
}) {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-3 px-8">
      <p className="tabular text-xs uppercase tracking-widest text-[var(--color-text-tertiary)]">
        {phase}
      </p>
      <h1 className="text-3xl font-semibold">{title}</h1>
      <p className="text-[var(--color-text-secondary)]">{summary}</p>
    </main>
  );
}
