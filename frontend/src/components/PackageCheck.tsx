import { text } from "../format";
import type { CheckReport } from "../types";

export default function PackageCheck({ report }: { report: CheckReport }) {
  const count = Array.isArray(report.sections) ? report.sections.length : report.sections;
  return (
    <section className="panel">
      <h3>Package check {report.ok ? <span className="chip good">✓ ok</span> : <span className="chip bad">✕ problems</span>}</h3>
      <dl className="facts">
        <div><dt>Sections</dt><dd>{count}</dd></div>
        <div><dt>Characters</dt><dd>{report.chars.toLocaleString()}</dd></div>
        <div><dt>Estimated tokens</dt><dd>{report.est_tokens.toLocaleString()}</dd></div>
        <div><dt>Package hash</dt><dd><code title={report.sha256}>{report.sha256.slice(0, 16)}…</code></dd></div>
      </dl>
      {report.problems.length > 0 && (
        <div className="panel danger"><strong>Problems</strong>
          <ul>{report.problems.map((p, i) => <li key={i}>{text(p)}</li>)}</ul></div>
      )}
      {report.injection_hits.length > 0 ? (
        <div className="panel caution"><strong>Injection-scan warnings</strong>
          <ul>{report.injection_hits.map((h, i) => <li key={i}>{text(h)}</li>)}</ul></div>
      ) : <p className="hint">Injection scan: no warnings.</p>}
    </section>
  );
}
