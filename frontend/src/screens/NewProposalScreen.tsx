import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { get, post } from "../api";
import PackageCheck from "../components/PackageCheck";
import SectionEditor from "../components/SectionEditor";
import { ErrorBox, Loading } from "../components/States";
import type { Catalogue, CheckReport, Sample } from "../types";
import { useDraft } from "../useDraft";

interface Draft { title: string }

export default function NewProposalScreen() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params] = useSearchParams();
  const catalogue = useQuery({ queryKey: ["catalogue"], queryFn: () => get<Catalogue>("/catalogue") });
  const call = catalogue.data?.calls.find((c) => c.call_id === params.get("call"));
  const sampleId = call?.default_sample_id;
  const sample = useQuery({
    queryKey: ["sample", sampleId], queryFn: () => get<Sample>(`/samples/${sampleId}`), enabled: !!sampleId,
  });
  const [stored, setDraft] = useDraft<Draft>(`casi-new-${params.get("call")}`);
  const title = stored?.title || sample.data?.title || "";

  const content = { sample_id: sampleId };
  const check = useMutation({ mutationFn: () => post<CheckReport>("/packages/check", content) });
  const save = useMutation({
    mutationFn: () => post<{ proposal_id: string }>("/proposals", {
      title, call_id: params.get("call"), topic_id: params.get("topic"),
      destination_id: params.get("destination"), ...content,
    }),
    onSuccess: (data) => {
      setDraft(null);
      client.invalidateQueries({ queryKey: ["proposals"] });
      navigate(`/proposal/${data.proposal_id}`);
    },
  });
  const change = (patch: Draft) => {
    check.reset();
    save.reset();
    setDraft(patch);
  };

  if (catalogue.isPending) return <Loading />;
  if (catalogue.error) return <ErrorBox error={catalogue.error} onRetry={() => catalogue.refetch()} />;
  if (!call || call.status !== "available") {
    return <p className="empty">No call selected. <Link to="/">Choose a framework first</Link>.</p>;
  }

  return (
    <>
      <h1>Proposal</h1>
      <p className="hint">{call.title}. Use synthetic or public text only.</p>
      <label className="field">Title
        <input value={title} onChange={(e) => change({ title: e.target.value })} placeholder="Proposal title" />
      </label>
      {sample.isPending ? <Loading what="Loading sample" />
        : sample.error ? <ErrorBox error={sample.error} onRetry={() => sample.refetch()} />
          : <SectionEditor sections={sample.data.sections} />}
      <div className="actions">
        <button type="button" className="quiet" onClick={() => check.mutate()} disabled={check.isPending}>Check</button>
        <button type="button" onClick={() => save.mutate()} disabled={save.isPending || !title.trim()}>Save</button>
      </div>
      <ErrorBox error={check.error ?? save.error} />
      {check.data && <PackageCheck report={check.data} />}
    </>
  );
}
