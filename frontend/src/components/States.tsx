export function Loading({ what = "Loading" }: { what?: string }) {
  return <p className="empty" role="status">{what}…</p>;
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div className="panel danger" role="alert">
      <p>{error instanceof Error ? error.message : String(error)}</p>
      {onRetry && <button type="button" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export const Indicative = () => <p className="indicative">Indicative, not an official result</p>;
