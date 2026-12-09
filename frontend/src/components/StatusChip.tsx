const TONES: Record<string, [string, string]> = {
  meets: ["good", "✓"], valid: ["good", "✓"], intact: ["good", "✓"],
  below: ["bad", "✕"], invalid: ["bad", "✕"], failed: ["bad", "✕"],
  split: ["warn", "◐"], queued: ["idle", "…"], running: ["info", "▶"],
};

export default function StatusChip({ status }: { status: string | null }) {
  if (!status) return <span className="chip idle">n/a</span>;
  const [tone, icon] = TONES[status.toLowerCase()] ?? ["idle", "•"];
  return <span className={`chip ${tone}`}><span aria-hidden="true">{icon}</span> {status}</span>;
}
