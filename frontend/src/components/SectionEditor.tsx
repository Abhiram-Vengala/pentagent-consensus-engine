import type { Section } from "../types";

interface Props {
  sections: Section[];
  onChange?: (sections: Section[]) => void; // omitted = read only
}

export default function SectionEditor({ sections, onChange }: Props) {
  const readOnly = !onChange;
  const update = (index: number, patch: Partial<Section>) =>
    onChange?.(sections.map((s, i) => (i === index ? { ...s, ...patch } : s)));

  return (
    <div className="sections">
      {sections.map((section, index) => (
        <fieldset key={index}>
          <div className="section-head">
            <input className="section-id" aria-label="Section id" placeholder="B-1.1" value={section.id}
              readOnly={readOnly} onChange={(e) => update(index, { id: e.target.value })} />
            <input className="section-title" aria-label="Section title" placeholder="Title" value={section.title}
              readOnly={readOnly} onChange={(e) => update(index, { title: e.target.value })} />
            {!readOnly && sections.length > 1 && (
              <button type="button" className="quiet" onClick={() => onChange(sections.filter((_, i) => i !== index))}>
                Remove
              </button>
            )}
          </div>
          <textarea aria-label={`Text of section ${section.id}`} rows={5} value={section.text} readOnly={readOnly}
            onChange={(e) => update(index, { text: e.target.value })} />
        </fieldset>
      ))}
      {!readOnly && (
        <button type="button" className="quiet" onClick={() => onChange([...sections, { id: "", title: "", text: "" }])}>
          Add section
        </button>
      )}
    </div>
  );
}
