import { useEffect, useRef, useState } from "react";
import { API_URL } from "../api";

/** Download of the indicative report. Plain links to the API: no keys, nothing sent from the page. */
export default function ReportDownload({ runId }: { runId: string }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const base = `${API_URL}/api/runs/${encodeURIComponent(runId)}`;

  useEffect(() => {
    if (!open) return;
    const away = (event: MouseEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  return (
    <div className="menu-wrap" ref={box} onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      <button type="button" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)}>
        Download report ▾
      </button>
      {open && (
        <div className="menu" role="menu">
          <p className="menu-head">Summary report (short)</p>
          <a role="menuitem" href={`${base}/esr.docx?download=1`} onClick={() => setOpen(false)}>Summary (.docx)</a>
          <a role="menuitem" href={`${base}/esr?download=1`} onClick={() => setOpen(false)}>Printable summary (.html)</a>
          <p className="menu-head">Audit report (every reviewer, evidence, record)</p>
          <a role="menuitem" href={`${base}/esr/audit.docx?download=1`} onClick={() => setOpen(false)}>Audit report (.docx)</a>
          <a role="menuitem" href={`${base}/esr/audit?download=1`} onClick={() => setOpen(false)}>Printable audit report (.html)</a>
          <p className="foot">Indicative, not an official evaluation result. To make a PDF, open an .html file and print it.</p>
        </div>
      )}
    </div>
  );
}
