import { useCallback, useEffect, useState } from "react";
import { API_BASE } from "./api";

interface AuditEventItem {
  event_id: string;
  seq: number;
  prev_hash: string;
  event_hash: string;
  timestamp_utc: string;
  event_type: string;
  actor: string;
  record_id: string;
  outcome: string;
  details: Record<string, unknown>;
}

interface AuditEventsResponse {
  total: number;
  limit: number;
  offset: number;
  items: AuditEventItem[];
}

interface AuditVerifyResponse {
  valid: boolean;
  count: number;
  broken_index: number | null;
  reason: string;
}

const EVENT_TYPE_OPTIONS = [
  "",
  "inspection_completed",
  "inspection_reviewed",
  "model_activated",
  "model_deactivated",
  "recommendation_approved",
  "recommendation_rejected",
];

const PAGE_SIZE = 25;

export function AuditTab() {
  const [events, setEvents] = useState<AuditEventItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [eventType, setEventType] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verifyResult, setVerifyResult] = useState<AuditVerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
        ascending: "false",
      });
      if (eventType) params.set("event_type", eventType);
      const res = await fetch(`${API_BASE}/audit/events?${params.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: AuditEventsResponse = await res.json();
      setEvents(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit events.");
    } finally {
      setLoading(false);
    }
  }, [offset, eventType]);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  const runVerify = async () => {
    setVerifying(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/audit/verify`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setVerifyResult(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Audit verification failed.");
    } finally {
      setVerifying(false);
    }
  };

  const exportCheckpoint = async () => {
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/audit/checkpoint`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "aegis_audit_checkpoint.json";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export checkpoint.");
    }
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Audit Ledger</h2>
          <p className="muted">
            Local SHA-256 hash-linked event ledger. <strong>Note:</strong> tamper-evident against
            accidental corruption or partial edits, <em>not</em> tamper-proof against unrestricted
            local DB access. No authentication/RBAC is enforced in this local-first build.
          </p>
        </div>
        <div className="actions">
          <button type="button" onClick={runVerify} disabled={verifying}>
            {verifying ? "Verifying..." : "Verify Chain"}
          </button>
          <button type="button" onClick={exportCheckpoint}>
            Export Checkpoint
          </button>
          <button type="button" onClick={() => void loadEvents()} disabled={loading}>
            Refresh
          </button>
        </div>
      </div>

      {verifyResult && (
        <div
          className={verifyResult.valid ? "badge-ok" : "badge-error"}
          style={{ padding: "0.6rem 0.9rem", marginBottom: "0.75rem", borderRadius: "6px" }}
        >
          <strong>{verifyResult.valid ? "CHAIN VALID" : "VERIFICATION FAILED"}</strong> —{" "}
          {verifyResult.reason} (events: {verifyResult.count}
          {verifyResult.broken_index !== null ? `, broken at seq ${verifyResult.broken_index}` : ""})
        </div>
      )}

      {error && (
        <div
          className="badge-error"
          style={{ padding: "0.6rem 0.9rem", marginBottom: "0.75rem", borderRadius: "6px" }}
        >
          Error: {error}
        </div>
      )}

      <div style={{ display: "flex", gap: "0.75rem", alignItems: "center", marginBottom: "0.75rem" }}>
        <label htmlFor="audit-event-filter">Event type:</label>
        <select
          id="audit-event-filter"
          value={eventType}
          onChange={(e) => {
            setOffset(0);
            setEventType(e.target.value);
          }}
        >
          {EVENT_TYPE_OPTIONS.map((opt) => (
            <option key={opt || "all"} value={opt}>
              {opt || "All events"}
            </option>
          ))}
        </select>
        <span className="muted">Total: {total}</span>
      </div>

      {loading ? (
        <p className="muted">Loading audit events...</p>
      ) : events.length === 0 ? (
        <p className="muted">No audit events recorded yet.</p>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Seq</th>
                <th>Timestamp (UTC)</th>
                <th>Event Type</th>
                <th>Actor</th>
                <th>Record ID</th>
                <th>Outcome</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {events.map((evt) => (
                <tr key={evt.event_id}>
                  <td>{evt.seq}</td>
                  <td>{evt.timestamp_utc}</td>
                  <td><code>{evt.event_type}</code></td>
                  <td>{evt.actor}</td>
                  <td><code>{evt.record_id}</code></td>
                  <td>{evt.outcome}</td>
                  <td>
                    <code>{JSON.stringify(evt.details)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.75rem", alignItems: "center" }}>
        <button
          type="button"
          disabled={offset === 0 || loading}
          onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
        >
          Previous
        </button>
        <button
          type="button"
          disabled={offset + PAGE_SIZE >= total || loading}
          onClick={() => setOffset(offset + PAGE_SIZE)}
        >
          Next
        </button>
        <span className="muted">
          Showing {events.length === 0 ? 0 : offset + 1}–{offset + events.length} of {total}
        </span>
      </div>
    </section>
  );
}
