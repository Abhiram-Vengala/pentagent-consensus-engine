import { Link, Route, Routes } from "react-router-dom";
import HistorySidebar from "./components/HistorySidebar";
import CompareScreen from "./screens/CompareScreen";
import NewProposalScreen from "./screens/NewProposalScreen";
import RunScreen from "./screens/RunScreen";
import SelectScreen from "./screens/SelectScreen";
import WorkspaceScreen from "./screens/WorkspaceScreen";

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">CASI Consensus Evaluator</Link>
        <nav>
          <Link to="/">New proposal</Link>
          <Link to="/compare">Compare</Link>
        </nav>
        <span className="dev-banner">Development run · synthetic data only</span>
      </header>
      <HistorySidebar />
      <main>
        <Routes>
          <Route path="/" element={<SelectScreen />} />
          <Route path="/proposal/new" element={<NewProposalScreen />} />
          <Route path="/proposal/:id" element={<WorkspaceScreen />} />
          <Route path="/run/:runId" element={<RunScreen />} />
          <Route path="/compare" element={<CompareScreen />} />
          <Route path="*" element={<p className="empty">Page not found. <Link to="/">Go to the start</Link>.</p>} />
        </Routes>
      </main>
    </div>
  );
}
