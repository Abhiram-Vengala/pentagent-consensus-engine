import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { post } from "../api";
import { DEFAULT_PROFILE } from "../components/ProfilePicker";
import Stages, { AnalysingHead, HowItWorks } from "../components/Stages";
import { ErrorBox } from "../components/States";
import { RUN_SETTINGS } from "../flow";
import type { CompatReport } from "../types";

/** Checks the uploaded draft and starts the run straight away. It stops only when something fails. */
export default function AnalyseScreen() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const location = useLocation();
  // The go-ahead is taken once and removed from history, so Back or reload cannot start a second run.
  const [go] = useState(() => (location.state as { go?: boolean } | null)?.go === true);
  useEffect(() => {
    if (location.state) navigate(location.pathname, { replace: true, state: null });
  }, [location, navigate]);

  const start = useMutation({
    mutationFn: async () => {
      await post<CompatReport>(`/proposals/${id}/check`);  // the run records what the check found
      return post<{ run_id: string }>(`/proposals/${id}/evaluate`, { profile: DEFAULT_PROFILE, ...RUN_SETTINGS });
    },
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      navigate(`/run/${data.run_id}`, { replace: true });
    },
  });
  const begun = useRef(false);
  useEffect(() => {
    if (go && !begun.current) {
      begun.current = true;
      start.mutate();
    }
  }, [go, start]);

  const stopped = start.isError || (!go && start.isIdle);
  return (
    <div className="narrow" aria-live="polite">
      {stopped ? (
        <section className="card lift center">
          <h1>{start.isError ? "We couldn't start the evaluation." : "Your evaluation has not started."}</h1>
          <ErrorBox error={start.error} />
          <div className="actions middle">
            <button type="button" onClick={() => start.mutate()}>{start.isError ? "Try again" : "Start evaluation"}</button>
            <Link className="button quiet" to="/">Start over</Link>
          </div>
        </section>
      ) : (
        <>
          <AnalysingHead />
          <p className="lead">This usually takes a few minutes.</p>
          <section className="card"><Stages current={0} /></section>
          <HowItWorks />
        </>
      )}
    </div>
  );
}
