import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError, post, postForm } from "../api";
import { FilePicker } from "../components/common";
import FileDrop from "../components/FileDrop";
import { ErrorBox } from "../components/States";
import { flow, type IdCandidate } from "../flow";
import type { Opportunity, Resolved } from "../types";

const notFound = (error: unknown) => error instanceof ApiError && error.code === "not_found";

/** Ask the official sources about the likeliest IDs in turn; the first one they know wins. */
async function lookUp(candidates: IdCandidate[]): Promise<Resolved> {
  let last: unknown;
  for (const c of candidates.slice(0, 3)) {
    try {
      return await post<Resolved>("/resolve", { input: c.identifier });
    } catch (error) {
      if (!notFound(error)) throw error;
      last = error;
    }
  }
  throw last;
}

export default function UploadScreen() {
  const navigate = useNavigate();
  const asked = (useLocation().state as { manual?: boolean } | null)?.manual === true;
  const [file, setFile] = useState<File | null>(flow.file);
  const [manual, setManual] = useState(asked);
  const [typed, setTyped] = useState("");
  const [topics, setTopics] = useState<Opportunity[]>([]);

  const open = (found: Resolved) => {
    const list = found.opportunity ? [found.opportunity] : found.topics ?? [];
    if (list.length === 1) navigate(`/confirm/${list[0].topic_id}`);
    else setTopics(list);
  };
  const read = useMutation({
    mutationFn: async (chosen: File) => {
      const { candidates } = await postForm<{ candidates: IdCandidate[] }>("/detect-ids", { file: chosen });
      flow.candidates = candidates;
      return candidates.length ? lookUp(candidates) : null;
    },
  });
  const search = useMutation({
    mutationFn: (input: string) => post<Resolved>("/resolve", { input }),
  });
  // callbacks given to mutate() do not run once the screen is gone, so leaving does not pull the user back
  const evaluate = (chosen: File) => read.mutate(chosen, {
    onSuccess: (found) => (found ? open(found) : setManual(true)),
    onError: (error) => { if (notFound(error)) setManual(true); },
  });
  const find = (input: string) => search.mutate(input, {
    onSuccess: (found) => { flow.candidates = []; open(found); },
  });
  const programme = useMutation({
    mutationFn: (document: File) => postForm("/sources/upload",
      { kind: "work_programme", topic_id: typed || flow.candidates[0]?.identifier || "", file: document }),
    onSuccess: () => (typed ? find(typed) : file && evaluate(file)),
  });

  const change = (next: File | null) => {
    flow.file = next;
    flow.candidates = [];
    setFile(next);
    setTopics([]);
    setManual(false);
    read.reset();
    search.reset();
  };
  const detected = flow.candidates[0]?.identifier;
  const failed = search.error ?? read.error;
  const unreachable = failed instanceof ApiError && (failed.code === "unreachable" || notFound(failed))
    && !!(typed || detected);

  if (read.isPending) {
    return (
      <div className="narrow center" role="status">
        <h1>Finding your funding call…</h1>
        <p className="lead">Reading {file?.name} and looking up the official record.</p>
        <span className="spinner big" aria-hidden="true" />
      </div>
    );
  }

  return (
    <div className="narrow">
      <div className="intro">
        <h1>Evaluate your Horizon Europe proposal.</h1>
        <p>Upload your Horizon Europe Part B proposal. Pentagent will identify the funding opportunity, understand its
          requirements and evaluate your proposal.</p>
        <p className="first-pass">Note: this is a first-pass evaluation, assuming that other mandatory conditions are
          being met.</p>
      </div>
      <section className="card lift">
        <FileDrop file={file} onChange={change} />
        <ErrorBox error={read.error} onRetry={file ? () => evaluate(file) : undefined} />

        {topics.length > 1 && (
          <div className="choose-topic">
            <h2>This call has several topics. Which one is yours?</h2>
            {topics.map((t) => (
              <Link key={t.topic_id} className="topic-choice" to={`/confirm/${t.topic_id}`}>
                <strong>{t.topic_id}</strong><span>{t.title}</span>
              </Link>
            ))}
          </div>
        )}

        {manual && (
          <form className="manual" onSubmit={(e) => { e.preventDefault(); if (typed.trim()) find(typed.trim()); }}>
            <h2>{notFound(read.error) && detected ? `We couldn't match ${detected} to a call.`
              : read.data === null ? "We couldn't find a Call ID in your document." : "Which call is it?"}</h2>
            <label>Call ID, Topic ID or portal link
              <input value={typed} placeholder="For example, HORIZON-CL3-2026-02-CS-ECCC-01"
                onChange={(e) => { setTyped(e.target.value); search.reset(); }} />
            </label>
            <button type="submit" disabled={!typed.trim() || search.isPending}>
              {search.isPending ? "Looking it up…" : "Find this call"}
            </button>
          </form>
        )}
        <ErrorBox error={search.error} />
        {unreachable && (
          <div className="fallback">
            <p>{detected && !typed ? `We read ${detected} in your file. ` : ""}Nothing has been evaluated. If you have
              the official work programme that contains this topic, upload it and Pentagent will read it.</p>
            <FilePicker accept=".pdf" busy={programme.isPending} label="Upload the work programme (PDF)"
              onFile={(document) => programme.mutate(document)} />
            <ErrorBox error={programme.error} />
          </div>
        )}

        <p className="disclaimer"><b>Confidentiality and disclaimer:</b> your proposal is processed by third-party AI
          services to produce this evaluation, and they may keep what they receive. Upload only material you are
          allowed to share. The result is an AI assessment, not an official EU evaluation, and does not guarantee
          eligibility or funding.</p>

        {!manual && topics.length === 0 && (
          <div className="go">
            <button type="button" disabled={!file} onClick={() => file && evaluate(file)}>Evaluate my proposal</button>
          </div>
        )}
        <div className="tip">
          <div className="page" aria-hidden="true"><i /><mark>Topic ID: HORIZON-…</mark><i /><i /><i /></div>
          <p>Make sure your Call ID or Topic ID is included near the beginning of your Part B proposal so Pentagent can
            identify the correct funding opportunity.</p>
        </div>
      </section>
      <p className="alt">
        {!manual && <button type="button" className="link" onClick={() => setManual(true)}>Enter the ID myself</button>}
        <Link to="/browse">Browse funding calls</Link>
      </p>
    </div>
  );
}
