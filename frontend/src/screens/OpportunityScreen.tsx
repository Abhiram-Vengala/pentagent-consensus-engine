import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, get, post, postForm } from "../api";
import { FilePicker } from "../components/common";
import { ErrorBox, Loading } from "../components/States";
import type { Facets, OpportunityRow, Resolved } from "../types";

const unique = (values: string[]) => [...new Set(values)].filter(Boolean).sort();

function Browse() {
  const client = useQueryClient();
  const facets = useQuery({ queryKey: ["facets"], queryFn: () => get<Facets>("/opportunities/facets") });
  const [pick, setPick] = useState({ period: "", cluster: "", call: "", destination: "", topic: "" });
  const programme = facets.data?.work_programmes.find((w) => w.id === pick.cluster && w.period === pick.period);
  const topics = useQuery({
    queryKey: ["opportunities", programme?.label],
    queryFn: () => get<{ items: OpportunityRow[] }>(`/opportunities?size=500&cluster=${encodeURIComponent(programme!.label)}`),
    enabled: !!programme,
  });
  const load = useMutation({
    mutationFn: () => post<{ topics: number }>("/opportunities/refresh",
      { work_programme: pick.cluster, period: pick.period }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["opportunities"] }),
  });

  if (facets.isPending) return <Loading />;
  if (facets.error) return <ErrorBox error={facets.error} onRetry={() => facets.refetch()} />;
  const data = facets.data;
  const inPeriod = (id: string) => pick.period.split("-").some((year) => id.includes(`-${year}-`));
  const items = (topics.data?.items ?? []).filter((t) => inPeriod(t.topic_id));
  const inCall = items.filter((t) => !pick.call || t.call_id === pick.call);
  const shown = inCall.filter((t) => !pick.destination || t.destination === pick.destination);
  const choose = (patch: Partial<typeof pick>) => { load.reset(); setPick({ ...pick, ...patch }); };

  return (
    <section className="card">
      <h2>Or browse the Horizon Europe programme</h2>
      <p className="sub">Pick a work programme, then a call and a topic.</p>
      <div className="grid2">
      <label>Programme<select value="he" disabled><option value="he">Horizon Europe</option></select></label>
      <label>Work programme
        <select value={pick.period}
          onChange={(e) => choose({ period: e.target.value, cluster: "", call: "", destination: "", topic: "" })}>
          <option value="">Select year / work programme</option>
          {unique(data.work_programmes.map((w) => w.period)).map((p) => <option key={p}>{p}</option>)}
        </select>
      </label>
      <label>Pillar / cluster
        <select value={pick.cluster} disabled={!pick.period}
          onChange={(e) => choose({ cluster: e.target.value, call: "", destination: "", topic: "" })}>
          <option value="">Select pillar or cluster</option>
          {data.work_programmes.filter((w) => w.period === pick.period)
            .map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
        </select>
      </label>
      </div>
      {programme && (
        <div className="inline-note">
          {topics.isPending ? "Looking for stored topics…" : `${items.length} topic(s) stored.`}{" "}
          <button type="button" className="quiet" onClick={() => load.mutate()} disabled={load.isPending || data.offline}>
            {load.isPending ? "Reading the work programme…" : "Load topics from the work programme"}
          </button>
          {data.offline && <span> Offline mode: only stored topics are listed.</span>}
          {load.data && <span> Read {load.data.topics} topic(s).</span>}
        </div>
      )}
      <ErrorBox error={load.error ?? topics.error} />
      <div className="grid2">
      <label>Call
        <select value={pick.call} disabled={!items.length}
          onChange={(e) => choose({ call: e.target.value, destination: "", topic: "" })}>
          <option value="">All calls</option>
          {unique(items.map((t) => t.call_id)).map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      <label>Destination <small>(where applicable)</small>
        <select value={pick.destination} disabled={!inCall.some((t) => t.destination)}
          onChange={(e) => choose({ destination: e.target.value, topic: "" })}>
          <option value="">All destinations</option>
          {unique(inCall.map((t) => t.destination)).map((d) => <option key={d}>{d}</option>)}
        </select>
      </label>
      </div>
      <label>Topic
        <select value={pick.topic} disabled={!shown.length} onChange={(e) => choose({ topic: e.target.value })}>
          <option value="">Select topic</option>
          {shown.map((t) => <option key={t.topic_id} value={t.topic_id}>{t.topic_id}: {t.title}</option>)}
        </select>
      </label>
      {pick.topic && <Link className="button" to={`/opportunity/${pick.topic}`}>Continue to overview</Link>}
    </section>
  );
}

function Preview({ result }: { result: Resolved }) {
  const found = result.opportunity ? [result.opportunity] : result.topics ?? [];
  return (
    <section className="card">
      <h2>Search result</h2>
      {result.kind === "call" && <p>Call {result.identifier}: {found.length} topic(s). Choose one.</p>}
      {found.map((o) => (
        <article key={o.topic_id} className="result-card">
          <h3>{o.title || "Title not found"}</h3>
          <p>{[o.call_title, o.call_id || "call ID not found", o.topic_id].filter(Boolean).join(" · ")}</p>
          <p>{[o.programme, o.cluster, o.destination || o.destination_note].filter(Boolean).join(" · ")}</p>
          <p>
            <strong>Status:</strong> {o.status || "not found"}{o.status_note && ` (${o.status_note})`}{" "}
            <strong>Deadline:</strong> {o.deadlines.join(", ") || "not found"}
          </p>
          <Link className="button" to={`/opportunity/${o.topic_id}`}>Continue to overview</Link>
        </article>
      ))}
      <p className="hint">Source: {result.source}. Retrieved {result.fetched_at.slice(0, 10)}.</p>
      {result.notes.map((n) => <p key={n} className="hint">{n}</p>)}
    </section>
  );
}

export default function OpportunityScreen() {
  const [input, setInput] = useState("");
  const search = useMutation({ mutationFn: () => post<Resolved>("/resolve", { input }) });
  const upload = useMutation({
    mutationFn: (file: File) => postForm("/sources/upload", { kind: "work_programme", topic_id: input, file }),
    onSuccess: () => search.mutate(),
  });
  const canUpload = search.error instanceof ApiError && ["unreachable", "not_found"].includes(search.error.code);

  return (
    <>
      <div className="narrow">
      <section className="card hero">
        <p><Link to="/">Back to upload</Link></p>
        <h1>Which funding call are you applying to?</h1>
        <p className="sub">Paste a Topic ID, a Call ID or a Funding &amp; Tenders Portal link. Pentagent shows what it found before anything is evaluated.</p>
        <div>
            <h2 className="visually-hidden">Search by Call ID or Topic ID</h2>
            <form className="search" onSubmit={(e) => { e.preventDefault(); search.mutate(); }}>
              <input aria-label="Call ID, Topic ID or portal link" placeholder="Identifier or Funding & Tenders Portal link"
                value={input} onChange={(e) => { setInput(e.target.value); search.reset(); }} />
              <button type="submit" disabled={!input.trim() || search.isPending}>
                {search.isPending ? "Searching…" : "Search"}
              </button>
            </form>
            <p className="foot">A Call ID lists its topics. A Topic ID finds the exact topic.</p>
            <ErrorBox error={search.error} />
            {canUpload && (
              <>
                <p>If you have the official work programme that contains this topic, upload it and Pentagent will read it.</p>
                <FilePicker accept=".pdf" busy={upload.isPending} label="Upload the work programme (PDF)"
                  onFile={(file) => upload.mutate(file)} />
                <ErrorBox error={upload.error} />
              </>
            )}
        </div>
      </section>
      {search.data && <Preview result={search.data} />}
      <Browse />
      </div>
    </>
  );
}
