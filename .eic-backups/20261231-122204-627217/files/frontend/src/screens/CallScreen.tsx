import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { get, post, postForm } from "../api";
import FileDrop from "../components/FileDrop";
import RequiredFiles, { NO_EXTRAS, organisationCount } from "../components/RequiredFiles";
import { ErrorBox, Loading } from "../components/States";
import { flow } from "../flow";
import type { DocumentInfo, FrameworkRecord, Job, Opportunity } from "../types";

/** Screen 2: the user confirms what CASI found before anything is evaluated. */
export default function CallScreen() {
  const { topicId = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [file, setFile] = useState<File | null>(flow.file);
  const [askForFile] = useState(!flow.file);
  const [stage, setStage] = useState("");
  const [extras, setExtras] = useState(NO_EXTRAS);
  // EIC calls need more than the proposal. The server enforces every one of these again.
  const eic = /^HORIZON-EIC-/i.test(topicId);
  const notPdf = eic && !!file && !/\.pdf$/i.test(file.name);
  // what the PDF already says is not asked again
  const facts = useQuery({
    queryKey: ["eic-read", file?.name, file?.size, file?.lastModified],
    queryFn: () => postForm<{ organisations: number | null; budget_in_pdf: boolean }>("/eic/read", { file: file! }),
    enabled: eic && !!file && !notPdf, staleTime: Infinity, retry: false,
  });
  const found = facts.data?.organisations ?? null;
  const organisations = found ?? organisationCount(extras.organisations);
  const ready = !eic || (organisations !== null && !facts.isFetching && !notPdf);
  const created = useRef<{ key: string; id: string } | null>(null);

  const topic = useQuery({
    queryKey: ["opportunity", topicId], queryFn: () => get<Opportunity>(`/opportunities/${topicId}`),
  });
  const started = useQuery({
    queryKey: ["rules-job-start", topicId, stage],
    queryFn: () => post<Job>("/rules-jobs", { topic_id: topicId, stage: stage || null }),
    enabled: !!topic.data, staleTime: Infinity, retry: false,
  });
  const polled = useQuery({
    queryKey: ["rules-job", started.data?.id],
    queryFn: () => get<Job>(`/rules-jobs/${started.data!.id}`),
    enabled: started.data?.state === "RUNNING",
    refetchInterval: (q) => (q.state.data?.state === "READY" || q.state.data?.state === "FAILED" ? false : 1000),
  });
  const job = polled.data ?? started.data;
  const framework = useQuery({
    queryKey: ["framework", job?.framework_id],
    queryFn: () => get<FrameworkRecord>(`/frameworks/${job!.framework_id}`),
    enabled: !!job?.framework_id, staleTime: 0,
  });
  const chosen = framework.data;
  const needs = chosen?.needs ?? { letters: true, budget_table: false };

  const proceed = useMutation({
    mutationFn: async () => {
      const key = `${topicId}/${chosen!.id}`;  // a retry must not create a second application
      if (created.current?.key !== key) {
        const made = await post<{ proposal_id: string }>("/applications",
          { topic_id: topicId, title: "", stage: chosen!.stage, framework_id: chosen!.id });
        created.current = { key, id: made.proposal_id };
      }
      const id = created.current.id;
      const document = await postForm<DocumentInfo>(`/proposals/${id}/documents`, { role: "draft", file: file! });
      if (eic && document.status === "READY") {
        const letterIds: string[] = [];
        for (const letter of needs.letters ? extras.letters : []) {
          const sent = await postForm<DocumentInfo>(`/proposals/${id}/documents`,
            { role: "commitment_letter", file: letter });
          letterIds.push(sent.id);
        }
        if (needs.budget_table && !facts.data?.budget_in_pdf && extras.budget) {
          await postForm<DocumentInfo>(`/proposals/${id}/documents`,
            { role: "budget_table", file: extras.budget });
        }
        await post(`/proposals/${id}/eic`,
          { organisations, letter_ids: letterIds });
      }
      return { id, document };
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["proposals"] }),
  });
  // callbacks given to mutate() do not run once the screen is gone, so leaving cancels the next step
  const confirm = () => proceed.mutate(undefined, {
    onSuccess: ({ id, document }) => {
      if (document.status !== "READY") return;
      flow.file = null;
      flow.candidates = [];
      navigate(`/p/${id}/evaluate`, { state: { go: true } });
    },
  });

  if (topic.isPending) return <Loading what="Loading the call" />;
  if (topic.error) {
    return (
      <div className="narrow center">
        <ErrorBox error={topic.error} onRetry={() => topic.refetch()} />
        <Link className="button quiet" to="/">Start over</Link>
      </div>
    );
  }
  const o = topic.data;
  const unreadable = proceed.data && proceed.data.document.status !== "READY" ? proceed.data.document : null;
  const preparing = started.isFetching || job?.state === "RUNNING" || (!!job?.framework_id && framework.isPending);
  const deadline = o.deadlines.join(", ");

  return (
    <div className="narrow center">
      <h1>Is this your funding call?</h1>
      <section className="card lift">
        <p className="idline">{o.topic_id}</p>
        <h2 className="call-title">{o.title || "Title not found"}</h2>
        {deadline && <p className="muted">Deadline: {deadline}</p>}

        {o.two_stage && !eic && (
          <label className="field">Which stage is this proposal for?
            <select value={stage || job?.stage || ""} onChange={(e) => setStage(e.target.value)}>
              <option value="stage1">First stage</option>
              <option value="full">Full application</option>
            </select>
          </label>
        )}

        {/* only when the file was lost (page reload, or coming from Browse) or could not be read */}
        {(askForFile || unreadable || notPdf) && (
          <div className="your-file">
            <FileDrop file={file} busy={proceed.isPending}
              onChange={(next) => { flow.file = next; setFile(next); proceed.reset(); }} />
          </div>
        )}
        {unreadable && <p className="panel danger" role="alert">We couldn't read your file. Please choose another one.</p>}
        {notPdf && <p className="panel danger" role="alert">For this call, upload your Part B as a PDF.</p>}
        {eic && chosen && !facts.isFetching && (
          <RequiredFiles value={extras} busy={proceed.isPending} onChange={setExtras}
            needs={{ letters: needs.letters, budget_table: needs.budget_table && !facts.data?.budget_in_pdf }}
            askOrganisations={!!file && found === null} />
        )}
        <ErrorBox error={started.error ?? polled.error ?? framework.error} onRetry={() => started.refetch()} />
        {(job?.state === "FAILED" || chosen?.status === "rejected") && (
          <p className="panel danger" role="alert">We couldn't prepare the scoring rules for this call.{" "}
            <Link to={`/opportunity/${topicId}`}>Fix this</Link></p>
        )}
        <ErrorBox error={proceed.error} />

        <div className="actions middle">
          <button type="button" onClick={confirm}
            disabled={!file || !chosen || !ready || chosen.status === "rejected" || proceed.isPending}>
            {proceed.isPending ? "Uploading your file…" : "Yes, this is my call — continue"}
          </button>
          <button type="button" className="quiet" disabled={proceed.isPending}
            onClick={() => navigate("/", { state: { manual: true } })}>
            This is not correct
          </button>
        </div>
        {preparing && <p className="muted small" role="status">Getting things ready…</p>}
      </section>
    </div>
  );
}
