import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { post } from "../api";
import { text } from "../format";
import ProfilePicker, { DEFAULT_PROFILE, needsConfirm, useProfiles } from "../components/ProfilePicker";
import Stages, { AnalysingHead, HowItWorks } from "../components/Stages";
import { ErrorBox } from "../components/States";
import { verdict } from "../components/TemplateSummary";
import type { CompatReport } from "../types";

interface Handover { go?: boolean; profile?: string; scenario?: string; confirmPublic?: boolean }

/** Checks the uploaded draft and starts the run. It stops and asks when the check found something. */
export default function AnalyseScreen() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const location = useLocation();
  // The go-ahead and the confirmation are taken once and removed from history: Back or reload must ask again.
  const [state] = useState(() => (location.state ?? {}) as Handover);
  useEffect(() => {
    if (location.state) navigate(location.pathname, { replace: true, state: null });
  }, [location, navigate]);
  const [profile, setProfile] = useState(state.profile ?? DEFAULT_PROFILE);
  const [confirmPublic, setConfirmPublic] = useState(state.confirmPublic ?? false);
  const profiles = useProfiles();
  const confirmNeeded = needsConfirm(profiles.data?.find((p) => p.name === profile), profile);

  const check = useQuery({
    queryKey: ["check", id], queryFn: () => post<CompatReport>(`/proposals/${id}/check`),
    retry: false, staleTime: Infinity, gcTime: 0, refetchOnReconnect: false,
  });
  const report = check.data;
  const injected = report?.package.injection_hits ?? [];
  const problems = !!report && (report.counts.action_required > 0 || report.counts.needs_review > 0);
  const findings = problems || injected.length > 0;
  const waiting = confirmNeeded && !confirmPublic;

  const start = useMutation({
    mutationFn: () => post<{ run_id: string }>(`/proposals/${id}/evaluate`, {
      profile, scenario: state.scenario ?? "agree", confirm_public: confirmPublic,
      // true only after the user pressed "Evaluate anyway"; without findings there is nothing to accept
      acknowledge: (report?.counts.needs_review ?? 0) > 0, proceed_anyway: (report?.counts.action_required ?? 0) > 0,
    }),
    onSuccess: (data) => {
      client.invalidateQueries({ queryKey: ["proposals"] });
      navigate(`/run/${data.run_id}`, { replace: true });
    },
  });

  const begun = useRef(false);
  const automatic = !!state.go && !!report && !findings && !waiting && !profiles.isPending;
  useEffect(() => {
    if (automatic && !begun.current) {
      begun.current = true;
      start.mutate();
    }
  }, [automatic, start]);

  const needsUser = !!report && (!automatic || start.isError) && !start.isPending && !start.isSuccess;
  const [tone, mark, sentence] = report ? verdict(report) : ["", "", ""];

  return (
    <div className="narrow" aria-live="polite">
      {needsUser ? (
        <>
          <h1 className="analysing">{findings ? "Check this before we evaluate" : "Ready to evaluate"}</h1>
          <p className="lead">Nothing is being evaluated yet.</p>
        </>
      ) : (
        <>
          <AnalysingHead />
          <p className="lead">This usually takes a few minutes.</p>
        </>
      )}
      <section className="card"><Stages current={report ? 2 : 0} paused={needsUser || !!check.error} /></section>

      <ErrorBox error={check.error} onRetry={() => check.refetch()} />
      {check.error && <p><Link to={`/p/${id}`}>Open the application to fix it</Link></p>}

      {needsUser && (
        <section className="card lift">
          {injected.length > 0 &&
            <p className="panel caution">Text that looks like instructions to a model: {text(injected)}</p>}
          {problems && (
            <>
              <p className={`finding ${tone}`}><span aria-hidden="true">{mark}</span> {sentence}</p>
              <p className="muted">You can continue. The result will record what was not resolved.</p>
            </>
          )}
          {confirmNeeded && (
            <label className="check">
              <input type="checkbox" checked={confirmPublic} onChange={(e) => setConfirmPublic(e.target.checked)} />
              This proposal is synthetic or already public. Development model services may keep what is sent to them.
            </label>
          )}
          <details className="more"><summary>Test settings (for developers)</summary>
            <ProfilePicker value={profile} onChange={setProfile} /></details>
          <div className="actions">
            <button type="button" disabled={waiting} onClick={() => start.mutate()}>
              {findings ? "Evaluate anyway" : "Evaluate my proposal"}
            </button>
            <Link className="button quiet" to={`/p/${id}`}>Check the document</Link>
          </div>
        </section>
      )}
      <ErrorBox error={start.error} />
      {start.error && <p><Link to={`/p/${id}`}>Open the application</Link></p>}
      <HowItWorks />
    </div>
  );
}
