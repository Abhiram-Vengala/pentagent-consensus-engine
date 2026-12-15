/** 3.5 stays 3.5, 4 stays 4 (never 4.0); a missing value is "n/a". */
export function num(value: unknown): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "n/a";
  return String(Math.round(value * 100) / 100);
}

export function signed(value: number | null): string {
  if (value === null) return "n/a";
  return value > 0 ? `+${num(value)}` : num(value);
}

/** Readable text for engine values whose exact shape may vary. */
export function text(value: unknown): string {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "number") return num(value);
  if (typeof value === "string" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return value.map(text).join(", ");
  return Object.entries(value as Record<string, unknown>)
    .map(([key, v]) => `${key.replace(/_/g, " ")}: ${text(v)}`)
    .join("; ");
}

export function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString(undefined, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

export const PROFILE_NAMES: Record<string, string> = {
  fake: "Fake", "dev-free": "Free live models", "mesh-basic": "Mesh basic (development)", replay: "Replay", recorded: "Recorded",
};

export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"];
