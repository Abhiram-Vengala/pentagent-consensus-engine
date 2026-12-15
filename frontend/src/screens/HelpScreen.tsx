export default function HelpScreen() {
  return (
    <>
      <h1>Help</h1>
      <section className="panel">
        <ol>
          <li>Search a topic ID, call ID or Funding & Tenders Portal link, or browse the hierarchy.</li>
          <li>Check the topic, the sources and the criteria read from them. Verify them if you can.</li>
          <li>Upload your draft. CASI compares its structure with the Part B template.</li>
          <li>Run the evaluation and read the result with its evidence.</li>
        </ol>
      </section>
      <section className="panel caution">
        <h3>What CASI does not do</h3>
        <ul>
          <li>Results are indicative, not an official evaluation. Accuracy against human evaluators has not been measured.</li>
          <li>Part A, administrative eligibility and call-specific award rules are not applied.</li>
          <li>The structure check says nothing about quality.</li>
        </ul>
      </section>
    </>
  );
}
