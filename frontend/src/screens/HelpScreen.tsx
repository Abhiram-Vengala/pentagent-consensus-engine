const STEPS = [
  ["Upload your Part B", "Pentagent looks for the Call or Topic ID in your file. You can also type it, or browse the programme."],
  ["Confirm the call", "Check the call and how it is scored. Nothing is evaluated until you confirm."],
  ["Read the result", "Several independent AI evaluators score the proposal. You see the scores, the main concerns and how closely they agreed."],
];

export default function HelpScreen() {
  return (
    <div className="narrow">
      <section className="card">
        <p className="eyebrow">Help</p>
        <h1>How Pentagent works</h1>
        <ol className="numbered">
          {STEPS.map(([title, body], i) => (
            <li key={title}><span>{i + 1}</span><div><strong>{title}</strong><p>{body}</p></div></li>
          ))}
        </ol>
      </section>
      <section className="card">
        <h2>What Pentagent does not do</h2>
        <ul className="plain">
          <li>Results are indicative, not an official evaluation. Accuracy against human evaluators has not been measured.</li>
          <li>Part A, administrative eligibility and call-specific award rules are not applied.</li>
          <li>The structure check says nothing about quality.</li>
        </ul>
      </section>
    </div>
  );
}
