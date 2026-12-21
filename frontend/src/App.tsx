import { Link, Route, Routes, useLocation } from "react-router-dom";
import { DEV_TOOLS } from "./devtools";
import CompareScreen from "./screens/CompareScreen";
import ConfirmScreen from "./screens/ConfirmScreen";
import EvaluationsScreen from "./screens/EvaluationsScreen";
import FrameworkScreen from "./screens/FrameworkScreen";
import HelpScreen from "./screens/HelpScreen";
import ImproveScreen from "./screens/ImproveScreen";
import NewProposalScreen from "./screens/NewProposalScreen";
import OpportunityScreen from "./screens/OpportunityScreen";
import ProposalScreen from "./screens/ProposalScreen";
import RunScreen from "./screens/RunScreen";
import SectionViewer from "./screens/SectionViewer";
import SelectScreen from "./screens/SelectScreen";
import WorkspaceScreen from "./screens/WorkspaceScreen";

const STEPS = ["Select opportunity", "Add proposal", "Evaluate", "Improve"];

/** Which of the four steps the current page belongs to; 0 for pages outside the flow. */
function stepOf(path: string): number {
  if (path === "/" || path.startsWith("/opportunity")) return 1;
  if (path.startsWith("/p/") && !path.endsWith("/sections")) return 2;
  if (/^\/run\/[^/]+\/improve\/?$/.test(path)) return 4;
  if (path.startsWith("/run/")) return 3;
  return 0;
}

export default function App() {
  const path = useLocation().pathname;
  const step = stepOf(path);
  const runId = /^\/run\/([^/]+)/.exec(path)?.[1];
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand"><span className="logo" aria-hidden="true">C</span> CASI</Link>
        <span className="tagline">Grant Proposal Evaluation</span>
        <nav>
          {DEV_TOOLS && <Link to="/dev">Developer tools</Link>}
          <Link to="/evaluations">My evaluations</Link>
          <Link to="/help">Help</Link>
        </nav>
      </header>
      {step > 0 && (
        <ol className="flow" aria-label="Progress">
          {STEPS.map((name, i) => (
            <li key={name} className={i + 1 === step ? "now" : i + 1 < step ? "done" : ""}
              aria-current={i + 1 === step ? "step" : undefined}>
              <span>{i + 1 < step ? "✓" : i + 1}</span>
              {name === "Improve" && runId && step !== 4 ? <Link to={`/run/${runId}/improve`}>{name}</Link> : name}
            </li>
          ))}
        </ol>
      )}
      <main>
        <Routes>
          <Route path="/" element={<OpportunityScreen />} />
          <Route path="/opportunity/:topicId" element={<ConfirmScreen />} />
          <Route path="/framework/:id" element={<FrameworkScreen />} />
          <Route path="/p/:id" element={<ProposalScreen />} />
          <Route path="/p/:id/sections" element={<SectionViewer />} />
          <Route path="/evaluations" element={<EvaluationsScreen />} />
          <Route path="/help" element={<HelpScreen />} />
          {DEV_TOOLS && <Route path="/dev" element={<SelectScreen />} />}
          {DEV_TOOLS && <Route path="/proposal/new" element={<NewProposalScreen />} />}
          <Route path="/proposal/:id" element={<WorkspaceScreen />} />
          <Route path="/run/:runId" element={<RunScreen />} />
          <Route path="/run/:runId/improve" element={<ImproveScreen />} />
          <Route path="/compare" element={<CompareScreen />} />
          <Route path="*" element={<p className="empty">Page not found. <Link to="/">Go to the start</Link>.</p>} />
        </Routes>
      </main>
    </div>
  );
}
