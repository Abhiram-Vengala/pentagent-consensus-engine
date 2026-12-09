import { num, SERIES } from "../format";
import type { RunResult } from "../types";
import GroupedBarChart from "./GroupedBarChart";
import { Indicative } from "./States";
import StatusChip from "./StatusChip";

export default function ThresholdTable({ result }: { result: RunResult }) {
  const ids = result.evaluators.map((e) => e.id);
  return (
    <>
      <Indicative />
      <GroupedBarChart
        title={`Scores per evaluator (${result.framework.axis_noun_plural})`}
        min={result.framework.scale.min} max={result.framework.scale.max}
        series={ids.map((id, i) => ({ name: id, color: SERIES[i % SERIES.length] }))}
        groups={result.criteria.map((c) => ({
          key: c.axis_id, label: c.name, threshold: c.threshold, values: ids.map((id) => c.scores[id] ?? null),
        }))}
      />
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Criterion</th>
              {ids.map((id) => <th key={id} className="n">{id}</th>)}
              <th className="n">Median</th><th className="n">Mean</th><th className="n">Threshold</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {result.criteria.map((c) => (
              <tr key={c.axis_id}>
                <td>{c.name}</td>
                {ids.map((id) => <td key={id} className="n">{num(c.scores[id])}</td>)}
                <td className="n"><strong>{num(c.median)}</strong></td>
                <td className="n">{num(c.mean)}</td>
                <td className="n">{num(c.threshold)}</td>
                <td><StatusChip status={c.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
