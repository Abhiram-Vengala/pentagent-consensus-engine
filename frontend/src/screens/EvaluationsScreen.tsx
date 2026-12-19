import { Link } from "react-router-dom";
import HistorySidebar from "../components/HistorySidebar";

export default function EvaluationsScreen() {
  return (
    <div className="narrow">
      <div className="card-head page-head">
        <div>
          <p className="eyebrow">My work</p>
          <h1>My evaluations</h1>
        </div>
        <div className="actions">
          <Link className="button" to="/">New evaluation</Link>
          <Link className="button quiet" to="/compare">Compare versions</Link>
        </div>
      </div>
      <HistorySidebar />
    </div>
  );
}
