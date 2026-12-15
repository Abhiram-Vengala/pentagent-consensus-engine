import { Link } from "react-router-dom";
import HistorySidebar from "../components/HistorySidebar";

export default function EvaluationsScreen() {
  return (
    <>
      <h1>My evaluations</h1>
      <p><Link to="/">Start a new one</Link> · <Link to="/compare">Compare versions</Link></p>
      <HistorySidebar />
    </>
  );
}
