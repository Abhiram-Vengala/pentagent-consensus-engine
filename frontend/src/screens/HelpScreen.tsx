const STEPS = [
  ["Choose the call", "Search a topic ID, call ID or Funding & Tenders Portal link, or browse the programme."],
  ["Confirm the rules", "Check the topic, its sources and the criteria CASI read from them. Verify them if you can."],
  ["Upload your draft", "CASI compares its structure with the Part B template. This says nothing about quality."],
  ["Read the result", "Five reviewers score independently. You see the score, where they agree, where they differ and the evidence."],
];

export default function HelpScreen() {
  return (
    <div className="narrow">
      <section className="card">
        <p className="eyebrow">Help</p>
        <h1>How CASI works</h1>
        <ol className="numbered">
          {STEPS.map(([title, body], i) => (
            <li key={title}><span>{i + 1}</span><div><strong>{title}</strong><p>{body}</p></div></li>
          ))}
        </ol>
      </section>
      <section className="card">
        <h2>What CASI does not do</h2>
        <ul className="plain">
          <li>Results are indicative, not an official evaluation. Accuracy against human evaluators has not been measured.</li>
          <li>Part A, administrative eligibility and call-specific award rules are not applied.</li>
          <li>The structure check says nothing about quality.</li>
        </ul>
      </section>
    </div>
  );
}
