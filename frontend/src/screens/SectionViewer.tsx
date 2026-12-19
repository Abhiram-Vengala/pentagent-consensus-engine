import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { get } from "../api";
import { ErrorBox, Loading } from "../components/States";
import type { ProposalDetail } from "../types";

/** Read-only view of the text that was evaluated; evidence locators link here. */
export default function SectionViewer() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const { hash } = useLocation();
  const detail = useQuery({ queryKey: ["proposal", id], queryFn: () => get<ProposalDetail>(`/proposals/${id}`) });
  const version = detail.data?.versions.find((v) => v.id === params.get("v")) ?? detail.data?.versions.at(-1);
  const target = decodeURIComponent(hash.slice(1));

  useEffect(() => {
    if (version && target) document.getElementById(target)?.scrollIntoView();
  }, [version, target]);

  if (detail.isPending) return <Loading />;
  if (detail.error) return <ErrorBox error={detail.error} onRetry={() => detail.refetch()} />;
  return (
    <>
      <p className="eyebrow">Your proposal</p>
      <h1>Text as evaluated</h1>
      <p><Link to={`/p/${id}`}>Back to the application</Link></p>
      {!version && <p className="empty">Nothing has been evaluated yet. The text is fixed when an evaluation starts.</p>}
      {version?.sections?.map((s) => (
        <section key={s.id} id={s.id} className={`panel ${s.id === target ? "target" : ""}`}>
          <h3>{s.id} · {s.title}</h3>
          <p className="prewrap">{s.text}</p>
        </section>
      ))}
    </>
  );
}
