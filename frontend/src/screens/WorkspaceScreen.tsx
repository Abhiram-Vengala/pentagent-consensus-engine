import ProfilePicker, { DEFAULT_PROFILE, needsConfirm, useProfiles } from "../components/ProfilePicker";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { get, post } from "../api";
import PackageCheck from "../components/PackageCheck";
import SectionEditor from "../components/SectionEditor";
import { ErrorBox, Loading } from "../components/States";
import StatusChip from "../components/StatusChip";
import { PROFILE_NAMES, when } from "../format";
import type { ProposalDetail, ReplaySource, Section } from "../types";
import { useDraft } from "../useDraft";

function RunDialog({ versionId, version, blocked }: { versionId: string; version: number; blocked: boolean }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [profile, setProfile] = useState(DEFAULT_PROFILE);
  const [scenario, setScenario] = useState("agree");
  const [confirmPublic, setConfirmPublic] = useState(false);
  const sources = useQuery({
    queryKey: ["replay-sources", versionId],
    queryFn: () => get<ReplaySource[]>(`/versions/${versionId}/replay-sources`),
    staleTime: 0,
  });
  const canReplay = !!sources.data?.length;
  const chosen = profile === "replay" && !canReplay ? "fake" : profile;
  const profiles = useProfiles();
  const confirmNeeded = needsConfirm(profiles.data?.find((p) => p.name === chosen), chosen);
  const start = useMutation({
    mutationFn: () => post<{ run_id: string }>(`/versions/${versionId}/runs`,
      { profile: chosen, scenario: chosen === "fake" ? scenario : "agree", confirm_public: confirmPublic }),
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      navigate(`/run/${data.run_id}`);
    },
  });

  return (
    <section className="panel run-dialog">
      <h3>Evaluate version {version}</h3>
      <ProfilePicker value={chosen} onChange={setProfile} extra={
        <option value="replay" disabled={!canReplay}>
          Replay recorded run{canReplay ? "" : " (none for this text)"}
        </option>} />
      {chosen === "fake" && (
        <label>Scenario
          <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            <option value="agree">Agree</option>
            <option value="disagree">Disagree</option>
            <option value="omission">Omission</option>
          </select>
        </label>
      )}
      {confirmNeeded && (
        <label className="check">
          <input type="checkbox" checked={confirmPublic} onChange={(e) => setConfirmPublic(e.target.checked)} />
          This text is synthetic or already public.
        </label>
      )}
      <button type="button" onClick={() => start.mutate()}
        disabled={blocked || start.isPending || (confirmNeeded && !confirmPublic)}>Run evaluation</button>
      {blocked && <p className="hint">Save your edits as a new version before running.</p>}
      <ErrorBox error={start.error} />
      <ErrorBox error={sources.error} onRetry={() => sources.refetch()} />
    </section>
  );
}

export default function WorkspaceScreen() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const client = useQueryClient();
  const detail = useQuery({
    queryKey: ["proposal", id],
    queryFn: () => get<ProposalDetail>(`/proposals/${id}`),
    staleTime: 0,
    refetchInterval: (q) =>
      q.state.data?.runs.some((r) => r.status === "QUEUED" || r.status === "RUNNING") ? 2000 : false,
  });
  const latest = detail.data?.versions.at(-1);
  const version = detail.data?.versions.find((v) => v.version === Number(params.get("v"))) ?? latest;
  const [draft, setDraft] = useDraft<Section[]>(`casi-edit-${latest?.id ?? "none"}`);
  const save = useMutation({
    mutationFn: (sections: Section[]) => post<{ version: number }>(`/proposals/${id}/versions`, { sections }),
    onSuccess: async () => {
      setDraft(null);
      await client.invalidateQueries({ queryKey: ["proposal", id] });
      client.invalidateQueries({ queryKey: ["proposals"] });
      setParams({}, { replace: true });
    },
  });

  if (detail.isPending) return <Loading what="Loading proposal" />;
  if (detail.error) return <ErrorBox error={detail.error} onRetry={() => detail.refetch()} />;
  if (!version || !latest) return <p className="empty">This proposal has no versions.</p>;

  const { proposal, versions, runs } = detail.data;
  const isLatest = version.id === latest.id;
  const saved = version.sections ?? [];
  const sections = isLatest && draft ? draft : saved;
  const dirty = isLatest && !!draft && JSON.stringify(draft) !== JSON.stringify(saved);

  return (
    <>
      <h1>{proposal.title} <span className="chip info">Version {version.version}</span></h1>
      <p className="hint">{proposal.call_title} · {proposal.topic_title} · {proposal.destination_title} · {proposal.protocol_id}</p>
      <div className="tabs">
        {versions.map((v) => (
          <button key={v.id} type="button" aria-selected={v.id === version.id}
            onClick={() => setParams({ v: String(v.version) })}>Version {v.version}</button>
        ))}
      </div>
      <div className="columns editor">
        <div>
          {!isLatest && <p className="panel caution">Older versions are read only.</p>}
          <SectionEditor sections={sections}
            onChange={isLatest ? (next) => { save.reset(); setDraft(next); } : undefined} />
          {isLatest && (
            <div className="actions">
              <button type="button" onClick={() => save.mutate(sections)} disabled={save.isPending}>
                Save as version {latest.version + 1}
              </button>
              {dirty && <button type="button" className="quiet" onClick={() => setDraft(null)}>Discard edits</button>}
            </div>
          )}
          <ErrorBox error={save.error} />
        </div>
        <div>
          <RunDialog key={version.id} versionId={version.id} version={version.version} blocked={dirty} />
          <section className="panel">
            <h3>Runs</h3>
            {runs.length === 0 ? <p className="empty">No runs yet.</p> : (
              <ul className="runs">
                {runs.map((r) => (
                  <li key={r.id}>
                    <Link to={`/run/${r.id}`}>v{r.version} · {PROFILE_NAMES[r.profile] ?? r.profile} · {when(r.started_at)}</Link>
                    <StatusChip status={r.status} />
                  </li>
                ))}
              </ul>
            )}
            {versions.length > 1 && <Link to={`/compare?proposal=${proposal.id}`}>Compare versions</Link>}
          </section>
          {version.check && <PackageCheck report={version.check} />}
        </div>
      </div>
    </>
  );
}
