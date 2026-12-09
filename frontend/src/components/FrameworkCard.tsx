import { num } from "../format";
import type { Call } from "../types";

export default function FrameworkCard({ call, label }: { call: Call; label: string }) {
  const framework = call.framework;
  if (!framework) return null;
  const status = framework.provenance.status;
  const verified = status === "verified";
  const hasThresholds = framework.criteria.some((c) => c.threshold !== null);
  return (
    <section className="panel">
      <div className="badges">
        <span className={`chip ${verified ? "good" : status ? "warn" : "idle"}`}>
          {verified ? "Verified" : status ? "Draft, unverified" : "No verification status recorded"}
        </span>
        <span className="chip idle">{label}</span>
      </div>
      <h2>{framework.protocol_id}</h2>
      {!verified && status && <p className="hint">Draft, unverified against the official annexes.</p>}
      <p>
        Scale {num(framework.scale.min)} to {num(framework.scale.max)}
        {framework.scale.step ? ` in steps of ${num(framework.scale.step)}` : ""}.
        {framework.overall_threshold !== null && ` Total threshold ${num(framework.overall_threshold)}.`}
      </p>
      <table>
        <thead><tr><th>{framework.axis_noun_plural}</th>{hasThresholds && <th className="n">Threshold</th>}</tr></thead>
        <tbody>
          {framework.criteria.map((c) => (
            <tr key={c.id}><td>{c.name}</td>{hasThresholds && <td className="n">{num(c.threshold)}</td>}</tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
