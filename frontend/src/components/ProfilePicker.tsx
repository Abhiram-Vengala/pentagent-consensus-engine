import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api";
import type { ProfileInfo } from "../types";

const DEV_TOOLS = import.meta.env.VITE_DEV_TOOLS === "1";

/** The models chosen when a page opens. A hosted copy should never start on made-up scores. */
export const DEFAULT_PROFILE = "mesh-basic";

/** The models menu. The list comes from the server (one entry per profile file), so a new provider
 *  needs a YAML file and no frontend change. The old multi-vendor free profile is shown only with dev tools. */
export function useProfiles() {
  return useQuery({
    queryKey: ["profiles"],
    queryFn: () => get<ProfileInfo[]>("/profiles"),
    staleTime: 0,
    // the fake rehearsal models and the old free profile are shown only when the build has dev tools on
    select: (rows) => rows.filter((p) => DEV_TOOLS || (p.name !== "dev-free" && p.name !== "fake")),
  });
}

export function needsConfirm(info: ProfileInfo | undefined, name: string): boolean {
  return info ? info.live && info.development : name !== "fake" && name !== "replay";
}

export default function ProfilePicker({ value, onChange, extra }: {
  value: string;
  onChange: (name: string) => void;
  extra?: React.ReactNode;
}) {
  const profiles = useProfiles();
  const rows = profiles.data ?? [{ name: DEFAULT_PROFILE, label: "Mesh API models", live: true } as ProfileInfo];
  const current = rows.find((p) => p.name === value);
  // if the chosen models are not on the list (for example the Mesh profile file is missing), take the first one
  useEffect(() => {
    if (profiles.data && profiles.data.length > 0 && !profiles.data.some((p) => p.name === value) && value !== "replay") {
      onChange(profiles.data[0].name);
    }
  }, [profiles.data, value, onChange]);
  return (
    <>
      <label>Models
        <select value={value} onChange={(e) => onChange(e.target.value)}>
          {rows.map((p) => (
            <option key={p.name} value={p.name}>
              {p.name === "fake" ? "Fake (rehearsal: scores are made up, nothing leaves this computer)" : p.label}
            </option>
          ))}
          {extra}
        </select>
      </label>
      {current?.live && current.models && (
        <p className="hint">{current.models.map((m) => m.model).join(", ")}</p>
      )}
      {current?.live && current.missing_keys && current.missing_keys.length > 0 && (
        <p className="panel caution">Not ready: set {current.missing_keys.join(", ")} in the .env file and restart the server.</p>
      )}
    </>
  );
}
