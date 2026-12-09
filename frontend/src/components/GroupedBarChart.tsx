import { num } from "../format";

export interface Group {
  key: string;
  label: string;
  values: (number | null)[];
  threshold?: number | null;
}

interface Props {
  groups: Group[];
  series: { name: string; color: string }[];
  min: number;
  max: number;
  title: string;
}

const WIDTH = 920, HEIGHT = 300, LEFT = 34, TOP = 18, BOTTOM = 30;

/** Plain SVG grouped bars. Bars start at 0 so lengths stay honest. */
export default function GroupedBarChart({ groups, series, min, max, title }: Props) {
  const floor = Math.min(0, min);
  const plot = HEIGHT - TOP - BOTTOM;
  const y = (v: number) => TOP + plot - ((v - floor) / (max - floor)) * plot;
  const groupWidth = (WIDTH - LEFT) / Math.max(groups.length, 1);
  const barWidth = Math.min(30, (groupWidth * 0.8) / series.length);
  const step = max <= 5 ? 1 : 2;
  const ticks = Array.from({ length: Math.floor((max - floor) / step) + 1 }, (_, i) => floor + i * step);
  const hasThreshold = groups.some((g) => typeof g.threshold === "number");

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <div className="legend">
        {series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}
        {hasThreshold && <span><i className="dash" />Threshold</span>}
      </div>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={title}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={LEFT} x2={WIDTH} y1={y(t)} y2={y(t)} className="grid" />
            <text x={LEFT - 8} y={y(t) + 4} textAnchor="end">{t}</text>
          </g>
        ))}
        {groups.map((group, gi) => {
          const start = LEFT + gi * groupWidth + (groupWidth - barWidth * series.length) / 2;
          const room = Math.floor(groupWidth / 7);
          const label = group.label.length <= room ? group.label
            : group.key.length <= room ? group.key : `${group.label.slice(0, room - 1)}…`;
          return (
            <g key={group.key}>
              {group.values.map((value, si) => value === null ? null : (
                <rect key={si} x={start + si * barWidth + 1} y={y(value)} width={Math.max(barWidth - 2, 2)}
                  height={Math.max(y(floor) - y(value), 0)} rx={2} fill={series[si].color}>
                  <title>{`${group.label} · ${series[si].name}: ${num(value)}`}</title>
                </rect>
              ))}
              {typeof group.threshold === "number" && (
                <line className="threshold" x1={start - 6} x2={start + barWidth * series.length + 6}
                  y1={y(group.threshold)} y2={y(group.threshold)}>
                  <title>{`Threshold ${num(group.threshold)}`}</title>
                </line>
              )}
              <text x={LEFT + gi * groupWidth + groupWidth / 2} y={HEIGHT - 9} textAnchor="middle">
                <title>{group.label}</title>{label}
              </text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}
