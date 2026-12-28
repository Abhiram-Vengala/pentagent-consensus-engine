import { useState } from "react";

/** Illustrative only: the price and the membership model are not decided. There is no payment integration. */
const EXAMPLE_PRICE = "$300";
const UNLOCKS = [
  "Detailed weaknesses by proposal section.",
  "Specific changes needed to improve the score.",
  "Evidence and reasoning behind each recommendation.",
  "Suggested improvements aligned with the funding call.",
  "Priority ranking of improvements.",
];

export default function Membership() {
  const [asked, setAsked] = useState(false);
  return (
    <section className="upgrade" aria-labelledby="upgrade-title">
      <h2 id="upgrade-title">Your proposal has potential. Now let's strengthen it.</h2>
      <p><strong>Unlock:</strong></p>
      <ul>{UNLOCKS.map((u) => <li key={u}>{u}</li>)}</ul>
      <div className="buy">
        <div><span className="price">{EXAMPLE_PRICE}</span> <span className="muted">illustrative price, not final</span></div>
        <button type="button" onClick={() => setAsked(true)}>Ask about membership</button>
      </div>
      {asked && <p className="panel caution" role="status">Membership sign-up and payment are not available yet. Nothing
        has been sent or charged.</p>}
      <p className="muted small">Your evaluation above is free. Making these changes does not guarantee a higher score
        or funding.</p>
    </section>
  );
}
