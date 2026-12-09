import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { get, post } from "../api";
import CatalogueSelector from "../components/CatalogueSelector";
import FrameworkCard from "../components/FrameworkCard";
import { ErrorBox, Loading } from "../components/States";
import type { Catalogue } from "../types";

export default function SelectScreen() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const callId = params.get("call") ?? "";
  const topicId = params.get("topic") ?? "";
  const destinationId = params.get("destination") ?? "";
  const catalogue = useQuery({ queryKey: ["catalogue"], queryFn: () => get<Catalogue>("/catalogue") });
  const demo = useMutation({
    mutationFn: () => post<{ proposal_id: string }>("/demo/load"),
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      navigate(`/proposal/${data.proposal_id}`);
    },
  });

  if (catalogue.isPending) return <Loading what="Loading catalogue" />;
  if (catalogue.error) return <ErrorBox error={catalogue.error} onRetry={() => catalogue.refetch()} />;

  const calls = catalogue.data.calls;
  const call = calls.find((c) => c.call_id === callId && c.status === "available");
  const planned = calls.filter((c) => c.status === "planned");

  return (
    <>
      <h1>Select a framework</h1>
      <div className="columns">
        <div>
          <p><span className="chip idle">{catalogue.data.label}</span></p>
          <CatalogueSelector calls={calls} callId={callId} topicId={topicId} destinationId={destinationId}
            onChange={(next) => setParams(next, { replace: true })} />
          <button type="button" disabled={!call || !topicId || !destinationId}
            onClick={() => navigate(`/proposal/new?${params.toString()}`)}>Continue</button>
          {planned.length > 0 && (
            <ul className="planned">
              {planned.map((c) => <li key={c.call_id}><strong>{c.title}</strong> · planned. {c.note}</li>)}
            </ul>
          )}
          <div className="demo-pack">
            <button type="button" className="quiet" onClick={() => demo.mutate()} disabled={demo.isPending}>
              Load demo pack
            </button>
            <ErrorBox error={demo.error} />
          </div>
        </div>
        <div>
          {call ? <FrameworkCard call={call} label={catalogue.data.label} />
            : <p className="empty">Choose a call to see its criteria and thresholds.</p>}
        </div>
      </div>
    </>
  );
}
