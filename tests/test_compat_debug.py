import sys
from pathlib import Path

import casi_fixtures as fx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import compat_debug  # noqa: E402


def test_debug_tool_prints_headings_template_and_decisions(tmp_path, capsys):
    draft, template = tmp_path / "d.docx", tmp_path / "t.pdf"
    draft.write_bytes(fx.draft_docx())
    template.write_bytes(fx.template_pdf())
    assert compat_debug.main([str(draft), str(template)]) == 0
    out = capsys.readouterr().out
    assert "headings in the draft" in out and "1.1 Objectives and ambition" in out and "result:" in out
    assert "fictional team intends" not in out  # no body text
    assert all(len(x) <= compat_debug.WIDTH for x in out.splitlines()[2:])
