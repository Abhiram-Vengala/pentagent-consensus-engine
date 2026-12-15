"""Run the real opportunity -> framework -> template chain against europa.eu and report what happened.

    python tools/live_check.py HORIZON-CL3-2026-02-CS-ECCC-01

Writes live_check_report.txt (public documents only; no proposal is involved). It uses its own
folder, data/live_check/, so your application data is not touched. Compare every quoted value in
the report with the PDF before trusting the app.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import db  # noqa: E402
from api.casi import Casi  # noqa: E402
from api.errors import ApiError  # noqa: E402
from api.net import SourceError  # noqa: E402
from api.service import Settings  # noqa: E402


class _NoRunner:
    def __init__(self, settings):
        self.settings = settings


def main(argv: list[str], settings: Settings | None = None, out: Path | None = None) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    if settings is None:
        settings = Settings.from_env()
        settings.data_dir = ROOT / "data" / "live_check"
        settings.db_path = settings.data_dir / "casi.db"
    settings.inline_jobs = True
    out = out or ROOT / "live_check_report.txt"
    db.init(settings.db_path)
    flow = Casi(_NoRunner(settings))
    lines = [f"CASI live check for {argv[0]}", ""]
    ok = False
    try:
        resolved = flow.opportunities.resolve(argv[0], refresh=True)
        item = resolved.get("opportunity") or resolved["topics"][0]
        lines += [f"RESOLVE ok ({resolved['kind']}) from: {resolved['source']}"]
        lines += [f"  note: {n}" for n in resolved["notes"]]
        for name in ("topic_id", "title", "call_id", "destination", "destination_note", "action_type", "status",
                     "deadlines", "two_stage", "lump_sum", "budget_total", "source_pages"):
            lines.append(f"  {name}: {item.get(name)!r}")
        for name in ("expected_outcomes_text", "scope_text", "conditions_text"):
            lines.append(f"  {name} ({len(item.get(name, ''))} characters) starts: {item.get(name, '')[:200]!r}")
        job = flow.frameworks.start(item["topic_id"], None, refresh=True)
        lines += ["", f"RULES JOB {job['state']}"]
        lines += [f"  {s['name']}: {s['state']} {s['message']}" for s in job["steps"]]
        lines += [f"  source: {s['kind']} {s['sha256']} {s['url']}" for s in job["sources"]]
        lines += [f"  rule not applied: {r['sentence']}" for r in job["rules"]]
        if job["framework_id"]:
            record = flow.frameworks.get(job["framework_id"])["record"]
            lines += ["", "FRAMEWORK"]
            lines += [f"  {k} = {v['value']} (page {v['page']}): {v['quote']}" for k, v in record["numbers"].items()]
            for c in record["criteria"]:
                lines.append(f"  criterion {c['id']}: threshold {c['threshold']}, weight {c['weight']}")
                lines += [f"    aspect (page {p}): {a}" for a, p in zip(c["aspects"], c["aspect_pages"])]
            lines += [f"  warning: {w}" for w in record["checks"]["warnings"]]
        elif job["excerpt"]:
            lines += ["", "TEXT THAT WAS READ", job["excerpt"][:3000]]
        if "application_form" not in job["needs_upload"] and job["state"] == "READY":
            source = flow.frameworks.template_for(flow.opportunities.get(item["topic_id"]), job["stage"])
            built, _ = flow._template(source)
            lines += ["", f"TEMPLATE page limit {built['page_limit']}, lump sum {built['page_limit_lump_sum']}"]
            lines += [f"  section {s['number']} {s['title']}{' (optional)' if s['optional'] else ''}"
                      for s in built["sections"]]
            lines += [f"  table {t['number']}: {t['title']}" for t in built["tables"]]
        ok = job["state"] == "READY" and not job["needs_upload"]
    except (ApiError, SourceError) as exc:
        lines.append(f"FAILED: {exc.code}: {exc.message}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8").encode("ascii", "replace").decode("ascii"))
    print(f"Saved to {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
