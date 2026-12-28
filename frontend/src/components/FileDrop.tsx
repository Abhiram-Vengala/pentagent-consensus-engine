import { useId, useState } from "react";
import { ACCEPT, fileProblem, fileSize } from "../flow";

/** The chosen file, or a drop area that is also an ordinary, keyboard-usable file input. */
export default function FileDrop({ file, busy, onChange }:
  { file: File | null; busy?: boolean; onChange: (file: File | null) => void }) {
  const id = useId();
  const [problem, setProblem] = useState("");
  const take = (next: File | undefined) => {
    if (!next || busy) return;
    const wrong = fileProblem(next);
    setProblem(wrong ?? "");
    if (!wrong) onChange(next);
  };
  const input = (
    <input id={id} className="file-input" type="file" accept={ACCEPT} disabled={busy}
      onChange={(e) => { take(e.target.files?.[0]); e.target.value = ""; }} />
  );
  return (
    <div onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); take(e.dataTransfer.files[0]); }}>
      {file ? (
        <div className="chosen">
          <span className="doc" aria-hidden="true">{/\.pdf$/i.test(file.name) ? "PDF" : "DOCX"}</span>
          <div className="name"><strong>{file.name}</strong><small>{fileSize(file.size)}, ready</small></div>
          {input}
          <label htmlFor={id} className="replace">Replace</label>
          <button type="button" className="link" disabled={busy} onClick={() => onChange(null)}>Remove</button>
        </div>
      ) : (
        <div className="dropzone">
          <h2>Drop your Part B here</h2>
          <p>Word or PDF, up to 25 MB</p>
          {input}
          <label htmlFor={id} className="pick">Choose a file</label>
        </div>
      )}
      {problem && <p className="panel danger" role="alert">{problem}</p>}
    </div>
  );
}
