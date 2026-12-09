import { Fragment } from "react";
import { num, PROFILE_NAMES, SERIES, signed } from "../format";
import type { Comparison, CompareSide } from "../types";
import GroupedBarChart from "./GroupedBarChart";
import { Indicative } from "./States";
import StatusChip from "./StatusChip";

function Side({ name, side, figure }: { name: string; side: CompareSide; figure: string }) {
  return (
    <section className="panel">
      <h3>{name}: version {side.version}</h3>
      <p className="total">{num(side.total_median)}<small> indicative {figure}</small></p>
      <p><StatusChip status={side.status} /> {side.recommendation ?? "No recommendation"}</p>
      <p className="hint">{PROFILE_NAMES[side.profile] ?? side.profile} · {side.run_id}</p>
    </section>
  );
}

const delta = (value: number | null) => (
  <span className={value ? (value > 0 ? "up" : "down") : ""}>{value ? (value > 0 ? "▲ " : "▼ ") : ""}{signed(value)}</span>
);

export default function VersionCompare({ data }: { data: Comparison }) {
  const figure = data.aggregation === "sum" ? "total" : "overall score";
  return (
    <>
      <Indicative />
      {data.warnings.length > 0 && (
        <div className="panel caution"><ul>{data.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}
      <div className="columns three">
        <Side name="A" side={data.a} figure={figure} />
        <Side name="B" side={data.b} figure={figure} />
        <section className="panel"><h3>Change in {figure}</h3><p className="total">{delta(data.total_delta)}</p></section>
      </div>
      <GroupedBarChart
        title="Median score per criterion" min={data.scale.min} max={data.scale.max}
        series={[
          { name: `A (version ${data.a.version})`, color: SERIES[0] },
          { name: `B (version ${data.b.version})`, color: SERIES[1] },
        ]}
        groups={data.criteria.map((c) => ({
          key: c.axis_id, label: c.name, threshold: c.threshold, values: [c.median_a, c.median_b],
        }))}
      />
      <table>
        <thead>
          <tr><th>Criterion</th><th className="n">Median A</th><th className="n">Median B</th><th className="n">Change</th><th>Status</th></tr>
        </thead>
        <tbody>
          {data.criteria.map((c) => (
            <Fragment key={c.axis_id}>
              <tr className={c.status_changed ? "changed" : ""}>
                <td>{c.name}</td>
                <td className="n">{num(c.median_a)}</td>
                <td className="n">{num(c.median_b)}</td>
                <td className="n">{delta(c.delta)}</td>
                <td>
                  <StatusChip status={c.status_a} /> → <StatusChip status={c.status_b} />
                  {c.status_changed && <strong> changed</strong>}
                </td>
              </tr>
              <tr className="by-evaluator">
                <td colSpan={5}>
                  <details>
                    <summary>By evaluator</summary>
                    {c.by_evaluator.map((e) => (
                      <span key={e.evaluator_id}>{e.evaluator_id}: {num(e.a)} → {num(e.b)} ({signed(e.delta)})</span>
                    ))}
                  </details>
                </td>
              </tr>
            </Fragment>
          ))}
        </tbody>
      </table>
    </>
  );
}
