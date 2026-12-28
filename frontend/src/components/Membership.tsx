import { useState } from "react";
import { Link } from "react-router-dom";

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
export default function Membership() {
  const [asked, setAsked] = useState(false);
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
      </section>
    </div>
  );
}
