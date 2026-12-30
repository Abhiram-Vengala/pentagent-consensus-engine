import { useState } from "react";
import { Link } from "react-router-dom";
import { API_URL } from "../api";

/** Illustrative only: the price and the membership model are not decided. There is no payment integration. */
const EXAMPLE_PRICE = "$300";
const UNLOCKS = [
  "Detailed weaknesses by proposal section.",
  "Specific changes needed to improve the score.",
  "Evidence and reasoning behind each recommendation.",
  "Suggested improvements aligned with the funding call.",
  "Priority ranking of improvements.",
];

/** A view of the results page, not a page of its own. */
export default function Membership({ runId }: { runId: string }) {
  const [asked, setAsked] = useState(false);
  const summary = `${API_URL}/api/runs/${encodeURIComponent(runId)}/esr`;
  return (
    <div className="narrow">
      <p><Link to="?">Back to your result</Link></p>
      <section className="card lift upgrade" aria-labelledby="upgrade-title">
        <h1 id="upgrade-title">Subscribe to see the detailed reasons.</h1>
        <ul>{UNLOCKS.map((u) => <li key={u}>{u}</li>)}</ul>
        <div className="buy">
          <div><span className="price">{EXAMPLE_PRICE}</span> <span className="muted">example price</span></div>
          <button type="button" onClick={() => setAsked(true)}>Subscribe</button>
        </div>
        {asked && <p className="panel caution" role="status">Subscriptions are not available yet. Nothing has been
          charged.</p>}
        <div className="summary-download">
          <h2>Evaluation summary report</h2>
          <p className="muted small">A short summary of this evaluation. Indicative, not an official result.</p>
          <div className="actions">
            <a className="button quiet" href={`${summary}.docx?download=1`}>Download summary (Word)</a>
            <a className="button quiet" href={`${summary}?download=1`}>Printable version</a>
          </div>
        </div>
      </section>
    </div>
  );
}
