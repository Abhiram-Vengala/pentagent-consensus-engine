import { useEffect } from "react";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import AnalyseScreen from "./screens/AnalyseScreen";
import CallScreen from "./screens/CallScreen";
import UploadScreen from "./screens/UploadScreen";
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

export default function App() {
  const { pathname: path, key } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [path]);
  const focused = /^\/(confirm|run)\/|\/evaluate$/.test(path);
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand"><span className="logo" aria-hidden="true" /> Pentagent</Link>
        {!focused && (
          <nav>
            {DEV_TOOLS && <Link to="/dev">Developer tools</Link>}
            <Link to="/evaluations">My evaluations</Link>
            <Link to="/help">Help</Link>
          </nav>
        )}
      </header>
      <main>
        <Routes>
          <Route path="/" element={<UploadScreen key={key} />} />
          <Route path="/confirm/:topicId" element={<CallScreen key={path} />} />
          <Route path="/p/:id/evaluate" element={<AnalyseScreen key={path} />} />
          <Route path="/browse" element={<OpportunityScreen />} />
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
