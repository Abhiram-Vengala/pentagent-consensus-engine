"""Consensus report renderers (Markdown + self-contained HTML). The canonical record is consensus.json."""
from __future__ import annotations

from jinja2 import Environment, select_autoescape

from pentagent.protocol import Protocol
from pentagent.schemas import ConsensusResult, Evaluation, InformationPackage

LIMITATION = (
    "Consensus is not proof of correctness. Multiple models can share biases or reach the same incorrect "
    "conclusion. Pentagent evaluates only the information supplied and is decision support; final decisions "
    "remain with accountable humans."
)


def _context(res: ConsensusResult, evals: dict[str, Evaluation], protocol: Protocol, package: InformationPackage) -> dict:
    inv = {v: k for k, v in res.label_map.items()}
    ids = sorted(evals)

    def who(label: str) -> str:
        return f"{label} ({res.label_map[label]})" if label in res.label_map else label

    rows = []
    for d in protocol.dimensions:
        st = res.per_dimension.get(d.id)
        rows.append({
            "id": d.id, "name": d.name,
            "scores": [evals[e].scores.get(d.id) for e in ids],
            "mean": st.mean if st else None, "sd": st.sd if st else None,
            "cv": st.cv if st else None, "dci": st.dci if st else None, "label": st.dci_label if st else "",
            "flag": bool(st and st.cv is not None and st.cv > protocol.statistics.cv_consensus_max),
        })
    chair = res.chair
    return {
        "res": res, "ids": ids, "rows": rows, "package": package, "protocol": protocol, "evals": evals,
        "who": who, "inv": inv, "chair": chair, "limitation": LIMITATION,
        "pct": lambda v: "n/a" if v is None else f"{v * 100:.1f}%",
        "f2": lambda v: "n/a" if v is None else f"{v:.2f}",
        "f0": lambda v: "n/a" if v is None else f"{v:.0f}",
        "g": lambda v: "n/a" if v is None else f"{v:g}",
        # score colour: red (0) to green (120) across the scale; identical to the v1.0 colours on 1-10
        "hue": lambda v: int(round((1 if v is None else v) * 120 / protocol.scale.max)),
    }


MD = """\
{% if res.is_development %}> **DEVELOPMENT RUN - NOT VALID FOR PROTOCOL VALIDATION** (profile `{{ res.profile }}`)

{% endif %}# Pentagent Consensus Report

Run `{{ res.run_id }}` | protocol `{{ res.protocol_id }}` | package `{{ package.package_id }}` (sha256 `{{ res.package_sha256[:12] }}`) | status **{{ res.status }}**
{% if res.status == 'INVALID' %}

## Consensus INVALID
{% for r in res.invalid_reasons %}- {{ r }}
{% endfor %}
{% else %}

## Outcome
- **Final consensus recommendation:** {{ res.final_recommendation }}
- Mean {{ f2(res.overall.mean) }} | SD {{ f2(res.overall.sd) }} | CV {{ pct(res.overall.cv) }} | PCS {{ f2(res.pcs) }} | PCI {{ "%.0f"|format(res.pci) }} ({{ res.pci_rating }})
- Confidence: **{{ res.confidence }}** | Consensus achieved (CV <= {{ pct(protocol.statistics.cv_consensus_max) }}): **{{ 'yes' if res.consensus_achieved else 'no' }}** | Score spread within {{ protocol.score_spread_max() }} points: {{ 'yes' if res.score_spread_ok else 'no' }}
- Review cycles used: {{ res.rounds_used - 1 }} | Stage-B context reveal recommended: {{ 'yes' if res.context_reveal_recommended else 'no' }} (informational)
{% if res.triggers %}- Active triggers: {% for t in res.triggers %}{{ t.trigger }} ({{ t.detail }}){% if not loop.last %}; {% endif %}{% endfor %}
{% endif %}{% for n in res.notes %}- Note: {{ n }}
{% endfor %}

## Score matrix
| {{ protocol.axis_noun|capitalize }} | {% for e in ids %}{{ e }} | {% endfor %}mean | SD | CV | DCI |
|---|{% for e in ids %}---|{% endfor %}---|---|---|---|
{% for r in rows %}| {{ r.name }}{% if r.flag %} (!){% endif %} | {% for s in r.scores %}{{ s }} | {% endfor %}{{ f2(r.mean) }} | {{ f2(r.sd) }} | {{ pct(r.cv) }} | {{ f0(r.dci) }} |
{% endfor %}| **{{ 'Total (sum of criteria)' if protocol.scoring.aggregation == 'sum' else 'Overall' }}** | {% for e in ids %}{{ f2(res.evaluator_overall[e]) }} | {% endfor %}{{ f2(res.overall.mean) }} | {{ f2(res.overall.sd) }} | {{ pct(res.overall.cv) }} | |

(!) {{ protocol.axis_noun }} CV above the consensus threshold. Overall scores are computed in code from the {{ protocol.axis_noun }} scores.
{% if res.thresholds %}

## Threshold check (computed in code, indicative)
| {{ protocol.axis_noun|capitalize }} | Threshold | Median | Mean | At or above | Below | Status |
|---|---|---|---|---|---|---|
{% for d in protocol.dimensions if d.id in res.thresholds %}
{% set t = res.thresholds[d.id] %}
| {{ d.name }} | {{ g(t.threshold) }} | {{ g(t.median) }} | {{ f2(t.mean) }} | {{ t.n_meeting }} | {{ t.n_below }} | {{ t.status }} |
{% endfor %}
{% if res.indicative %}
{% set ind = res.indicative %}

- {{ 'Total of criteria' if ind.aggregation == 'sum' else 'Mean of axes' }}: median {{ f2(ind.median_total) }}, mean {{ f2(ind.mean_total) }}{% if ind.overall_threshold is not none %} (overall threshold {{ g(ind.overall_threshold) }}: {{ ind.total_n_meeting }} of {{ ind.evaluator_totals|length }} evaluators at or above; median {{ 'meets' if ind.median_total_meets else 'is below' }} it){% endif %}

{% if ind.all_criteria_meet_by_median is not none %}
- Every criterion meets its threshold by median: {{ 'yes' if ind.all_criteria_meet_by_median else 'no' }}
{% endif %}
{% if ind.median_ranking is not none %}
- Weighted ranking figure (weights never affect thresholds): median {{ f2(ind.median_ranking) }}, mean {{ f2(ind.mean_ranking) }}
{% endif %}

*{{ ind.note }}*
{% endif %}
{% endif %}

## Evaluator recommendations and reliability
| Evaluator | Model | Recommendation | Round | ERS | Verified quotes |
|---|---|---|---|---|---|
{% for e in ids %}| {{ e }} | {{ evals[e].model }} | {{ evals[e].output.recommendation }} | {{ evals[e].round }} | {{ "%.0f"|format(evals[e].reliability.ers) }} | {{ evals[e].verified_quotes }}/{{ evals[e].total_quotes }} |
{% endfor %}
{% if res.minority_flags %}
## Minority view flags (RFC 6.3.6)
{% for m in res.minority_flags %}- {{ m.evaluator_id }}: {{ m.reason }}
{% endfor %}{% endif %}
{% if chair %}
## Chair synthesis (anonymised evaluators de-anonymised here for the record)
{{ chair.information_package_summary }}

**Justification:** {{ chair.justification }}

### Agreement
{% for x in chair.strong_agreement %}- strong: {{ x }}
{% endfor %}{% for x in chair.moderate_agreement %}- moderate: {{ x }}
{% endfor %}
### Disagreements
{% for d in chair.disagreements %}- **{{ d.dimension_id }}** - {{ d.summary }} Evidence: {{ d.evidence_assessment }}; better supported: {{ who(d.better_supported_position) }}; resolved: {{ d.resolved }}
{% else %}- none recorded
{% endfor %}
### Minority views
{% for m in chair.minority_views %}- {{ who(m.evaluator_label) }} on {{ m.dimension_id }}: {{ m.position }} Chair: {{ m.chair_assessment }}
{% else %}- none recorded
{% endfor %}
### Assumptions, bias screen, residual risks
{% for x in chair.shared_assumptions %}- shared assumption: {{ x }}
{% endfor %}{% for x in chair.divergent_assumptions %}- divergent assumption: {{ x }}
{% endfor %}{% for x in chair.unsupported_assumptions %}- unsupported assumption: {{ x }}
{% endfor %}{% for x in chair.bias_screen %}- bias screen: {{ x }}
{% endfor %}{% for x in chair.residual_risks %}- residual risk: {{ x }}
{% endfor %}{% endif %}
{% if res.icc %}
## Inter-evaluator reliability (informational)
{% for k, v in res.icc.items() %}- {{ k }} = {{ "%.3f"|format(v) }}
{% endfor %}{{ res.icc_note }}
{% endif %}{% endif %}
## Audit
Profile `{{ res.profile }}` | protocol sha256 `{{ protocol.sha256()[:12] }}` | see MANIFEST.json for file hashes and the event-chain head.

*{{ limitation }}*
"""

HTML = """\
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Pentagent Consensus Report {{ res.run_id }}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#fff;--fg:#1a1d23;--mut:#5b6472;--line:#dfe3ea;--card:#f6f8fb;--warn:#b42318;--ok:#067647;--acc:#1d4ed8}
@media (prefers-color-scheme:dark){:root{--bg:#12151a;--fg:#e8ebf0;--mut:#9aa4b2;--line:#2a313c;--card:#1a1f27;--warn:#f97066;--ok:#47cd89;--acc:#7aa2ff}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0;padding:24px 16px}
main{max-width:980px;margin:auto}h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.stamp{background:var(--warn);color:#fff;border-radius:8px;padding:8px 12px;font-weight:600;margin-bottom:12px}
.kpis{display:flex;flex-wrap:wrap;gap:10px}.kpi{flex:1 1 130px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.kpi b{display:block;font-size:20px}.kpi span{color:var(--mut);font-size:12px}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.flag{color:var(--warn);font-weight:600}
.s{display:inline-block;min-width:1.6em;text-align:center;border-radius:4px;padding:0 4px}
.mut{color:var(--mut)}.ok{color:var(--ok)}.bad{color:var(--warn)}code{font-size:12.5px}
</style></head><body><main>
{% if res.is_development %}<div class="stamp">DEVELOPMENT RUN - NOT VALID FOR PROTOCOL VALIDATION (profile {{ res.profile }})</div>{% endif %}
<h1>Pentagent Consensus Report</h1>
<div class="mut">Run <code>{{ res.run_id }}</code> | protocol <code>{{ res.protocol_id }}</code> | package <code>{{ package.package_id }}</code> sha256 <code>{{ res.package_sha256[:12] }}</code> | status <b class="{{ 'ok' if res.status=='VALID' else 'bad' }}">{{ res.status }}</b></div>
{% if res.status == 'INVALID' %}
<div class="card"><h2>Consensus INVALID</h2><ul>{% for r in res.invalid_reasons %}<li>{{ r }}</li>{% endfor %}</ul></div>
{% else %}
<div class="card"><div class="mut">Final consensus recommendation</div><div style="font-size:22px;font-weight:650">{{ res.final_recommendation }}</div></div>
<div class="kpis">
<div class="kpi"><b>{{ f2(res.overall.mean) }}</b><span>Mean score</span></div>
<div class="kpi"><b>{{ f2(res.overall.sd) }}</b><span>Std deviation (ddof={{ protocol.statistics.sd_ddof }})</span></div>
<div class="kpi"><b>{{ pct(res.overall.cv) }}</b><span>CV</span></div>
<div class="kpi"><b>{{ f2(res.pcs) }}</b><span>PCS</span></div>
<div class="kpi"><b>{{ res.confidence }}</b><span>Confidence</span></div>
<div class="kpi"><b>{{ 'Yes' if res.consensus_achieved else 'No' }}</b><span>Consensus (CV &le; {{ pct(protocol.statistics.cv_consensus_max) }})</span></div>
</div>
<p class="mut">Review cycles used: {{ res.rounds_used - 1 }}. {% for t in res.triggers %}<span class="bad">{{ t.trigger }}: {{ t.detail }}.</span> {% endfor %}{% for n in res.notes %}{{ n }} {% endfor %}</p>
<h2>Score matrix</h2>
<table><tr><th>{{ protocol.axis_noun|capitalize }}</th>{% for e in ids %}<th class="n">{{ e }}</th>{% endfor %}<th class="n">mean</th><th class="n">SD</th><th class="n">CV</th><th class="n">DCI</th></tr>
{% for r in rows %}<tr><td>{{ r.name }}{% if r.flag %} <span class="flag">!</span>{% endif %}</td>{% for s in r.scores %}<td class="n"><span class="s" style="background:hsl({{ hue(s) }},60%,{{ 40 if False else 48 }}%);color:#fff">{{ s }}</span></td>{% endfor %}<td class="n">{{ f2(r.mean) }}</td><td class="n">{{ f2(r.sd) }}</td><td class="n {{ 'flag' if r.flag }}">{{ pct(r.cv) }}</td><td class="n">{{ f0(r.dci) }}</td></tr>{% endfor %}
<tr><th>{{ 'Total (sum of criteria)' if protocol.scoring.aggregation == 'sum' else 'Overall (computed)' }}</th>{% for e in ids %}<th class="n">{{ f2(res.evaluator_overall[e]) }}</th>{% endfor %}<th class="n">{{ f2(res.overall.mean) }}</th><th class="n">{{ f2(res.overall.sd) }}</th><th class="n">{{ pct(res.overall.cv) }}</th><th></th></tr></table>
{% if res.thresholds %}
<h2>Threshold check (computed in code, indicative)</h2>
<table><tr><th>{{ protocol.axis_noun|capitalize }}</th><th class="n">Threshold</th><th class="n">Median</th><th class="n">Mean</th><th class="n">At or above</th><th class="n">Below</th><th>Status</th></tr>
{% for d in protocol.dimensions if d.id in res.thresholds %}
{% set t = res.thresholds[d.id] %}
<tr><td>{{ d.name }}</td><td class="n">{{ g(t.threshold) }}</td><td class="n">{{ g(t.median) }}</td><td class="n">{{ f2(t.mean) }}</td><td class="n">{{ t.n_meeting }}</td><td class="n">{{ t.n_below }}</td><td class="{{ 'flag' if t.status != 'meets' }}">{{ t.status }}</td></tr>
{% endfor %}
</table>
{% if res.indicative %}
{% set ind = res.indicative %}
<p>{{ 'Total of criteria' if ind.aggregation == 'sum' else 'Mean of axes' }}: median {{ f2(ind.median_total) }}, mean {{ f2(ind.mean_total) }}{% if ind.overall_threshold is not none %} (overall threshold {{ g(ind.overall_threshold) }}: {{ ind.total_n_meeting }} of {{ ind.evaluator_totals|length }} evaluators at or above; median {{ 'meets' if ind.median_total_meets else 'is below' }} it){% endif %}.
{% if ind.all_criteria_meet_by_median is not none %}Every criterion meets its threshold by median: {{ 'yes' if ind.all_criteria_meet_by_median else 'no' }}.{% endif %}
{% if ind.median_ranking is not none %}Weighted ranking figure (weights never affect thresholds): median {{ f2(ind.median_ranking) }}, mean {{ f2(ind.mean_ranking) }}.{% endif %}</p>
<p class="mut"><i>{{ ind.note }}</i></p>
{% endif %}
{% endif %}
<h2>Evaluators</h2>
<table><tr><th>Evaluator</th><th>Model</th><th>Recommendation</th><th class="n">Round</th><th class="n">ERS</th><th class="n">Verified quotes</th></tr>
{% for e in ids %}<tr><td>{{ e }}</td><td>{{ evals[e].model }}</td><td>{{ evals[e].output.recommendation }}</td><td class="n">{{ evals[e].round }}</td><td class="n">{{ "%.0f"|format(evals[e].reliability.ers) }}</td><td class="n">{{ evals[e].verified_quotes }}/{{ evals[e].total_quotes }}</td></tr>{% endfor %}</table>
{% if res.minority_flags %}<h2>Minority view flags</h2><ul>{% for m in res.minority_flags %}<li>{{ m.evaluator_id }}: {{ m.reason }}</li>{% endfor %}</ul>{% endif %}
{% if chair %}<h2>Chair synthesis</h2><div class="card"><p>{{ chair.information_package_summary }}</p><p><b>Justification.</b> {{ chair.justification }}</p></div>
<h2>Disagreements</h2>{% for d in chair.disagreements %}<div class="card"><b>{{ d.dimension_id }}</b> - {{ d.summary }}<br><span class="mut">Evidence: {{ d.evidence_assessment }} | better supported: {{ who(d.better_supported_position) }} | resolved: {{ d.resolved }}</span></div>{% else %}<p class="mut">None recorded.</p>{% endfor %}
<h2>Minority views</h2>{% for m in chair.minority_views %}<div class="card"><b>{{ who(m.evaluator_label) }}</b> on {{ m.dimension_id }}: {{ m.position }}<br><span class="mut">Chair: {{ m.chair_assessment }}</span></div>{% else %}<p class="mut">None recorded.</p>{% endfor %}
<h2>Assumptions, bias screen and residual risks</h2><ul>
{% for x in chair.shared_assumptions %}<li>Shared assumption: {{ x }}</li>{% endfor %}{% for x in chair.divergent_assumptions %}<li>Divergent assumption: {{ x }}</li>{% endfor %}{% for x in chair.unsupported_assumptions %}<li>Unsupported assumption: {{ x }}</li>{% endfor %}{% for x in chair.bias_screen %}<li>Bias screen: {{ x }}</li>{% endfor %}{% for x in chair.residual_risks %}<li>Residual risk: {{ x }}</li>{% endfor %}</ul>{% endif %}
{% if res.icc %}<h2>Inter-evaluator reliability (informational)</h2><p>{% for k, v in res.icc.items() %}{{ k }} = {{ "%.3f"|format(v) }}{% if not loop.last %} | {% endif %}{% endfor %}<br><span class="mut">{{ res.icc_note }}</span></p>{% endif %}
{% endif %}
<h2>Audit</h2><p class="mut">Profile {{ res.profile }} | protocol sha256 <code>{{ protocol.sha256()[:12] }}</code> | see MANIFEST.json for file hashes and the event-chain head.</p>
<p class="mut"><i>{{ limitation }}</i></p>
</main></body></html>
"""

_env = Environment(autoescape=select_autoescape(["html"]), trim_blocks=True, lstrip_blocks=True)
_md = Environment(autoescape=False, trim_blocks=True, lstrip_blocks=True)


def render_markdown(res, evals, protocol, package) -> str:
    return _md.from_string(MD).render(**_context(res, evals, protocol, package))


def render_html(res, evals, protocol, package) -> str:
    return _env.from_string(HTML).render(**_context(res, evals, protocol, package))
