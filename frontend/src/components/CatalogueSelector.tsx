import type { Call } from "../types";

interface Props {
  calls: Call[];
  callId: string;
  topicId: string;
  destinationId: string;
  onChange: (next: { call: string; topic: string; destination: string }) => void;
}

export default function CatalogueSelector({ calls, callId, topicId, destinationId, onChange }: Props) {
  const call = calls.find((c) => c.call_id === callId && c.status === "available");
  return (
    <div className="selector">
      <label>
        Call
        <select value={call ? callId : ""} onChange={(e) => onChange({ call: e.target.value, topic: "", destination: "" })}>
          <option value="">Choose a call</option>
          {calls.map((c) => (
            <option key={c.call_id} value={c.call_id} disabled={c.status !== "available"}>
              {c.title}{c.status !== "available" ? " (planned)" : ""}
            </option>
          ))}
        </select>
      </label>
      <label>
        Topic
        <select value={topicId} disabled={!call}
          onChange={(e) => onChange({ call: callId, topic: e.target.value, destination: destinationId })}>
          <option value="">Choose a topic</option>
          {call?.topics?.map((t) => <option key={t.topic_id} value={t.topic_id}>{t.title}</option>)}
        </select>
      </label>
      <label>
        Destination
        <select value={destinationId} disabled={!call || !topicId}
          onChange={(e) => onChange({ call: callId, topic: topicId, destination: e.target.value })}>
          <option value="">Choose a destination</option>
          {call?.destinations?.map((d) => <option key={d.destination_id} value={d.destination_id}>{d.title}</option>)}
        </select>
      </label>
      <p className="hint">Criteria depend on the action type in this demo; per-topic criteria arrive in Phase 3.</p>
    </div>
  );
}
