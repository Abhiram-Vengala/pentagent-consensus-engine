import { Link } from "react-router-dom";
import { num, text } from "../format";
import type { ResultEvaluator } from "../types";

export default function EvaluatorPanel({ evaluator, sections }: { evaluator: ResultEvaluator; sections: string | null }) {
  return (
    <details className="panel">
      <summary>
        <strong>{evaluator.id}</strong>
        {evaluator.is_chair && <span className="chip info">Chair</span>}
        <span>{evaluator.provider} · {evaluator.model}</span>
        <span>Overall {num(evaluator.overall_score)}</span>
        <span>Reliability {text(evaluator.reliability)}</span>
      </summary>
      <p className="hint">
        Recommendation: {text(evaluator.recommendation)}. Evaluation round {evaluator.round ?? "n/a"}.
        {evaluator.total_quotes != null && ` Quotes found in the package: ${evaluator.verified_quotes} of ${evaluator.total_quotes}.`}
      </p>
      {evaluator.criteria.map((c) => (
        <section key={c.axis_id} className="criterion">
          <h4>{c.name}<span>{num(c.score)}</span></h4>
          <p>{c.justification ?? "No justification recorded."}</p>
          {c.evidence.map((e, i) => (
            <blockquote key={i}>
              “{e.quote ?? "n/a"}”
              <cite>
                {sections && typeof e.locator === "string"
                  ? <Link to={`${sections}#${encodeURIComponent(e.locator.split(/[\s,;:]/)[0])}`}>{e.locator}</Link>
                  : e.locator ? text(e.locator) : "no locator"}
                {e.verified === true && " · quote verified"}
                {e.verified === false && " · quote not found in package"}
              </cite>
            </blockquote>
          ))}
        </section>
      ))}
    </details>
  );
}
