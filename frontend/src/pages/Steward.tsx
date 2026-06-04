import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, AlertTriangle, ArrowUpRight, Pencil } from "lucide-react";
import { api, MetadataRequest, QuarantineRow } from "../lib/api";
import { useRole } from "../lib/store";

type Tab = "approvals" | "triage";

export function Steward() {
  const [tab, setTab] = useState<Tab>("approvals");
  return (
    <div className="mx-auto max-w-7xl px-6 py-6">
      <div className="mb-5 inline-flex rounded-md border border-gray-200 bg-white p-0.5 text-sm shadow-sm">
        <button
          onClick={() => setTab("approvals")}
          className={`rounded px-4 py-1.5 transition ${
            tab === "approvals" ? "bg-gray-900 text-white" : "text-gray-600 hover:text-gray-900"
          }`}
        >
          Approvals
        </button>
        <button
          onClick={() => setTab("triage")}
          className={`rounded px-4 py-1.5 transition ${
            tab === "triage" ? "bg-gray-900 text-white" : "text-gray-600 hover:text-gray-900"
          }`}
        >
          DQ Triage
        </button>
      </div>
      {tab === "approvals" ? <Approvals /> : <Triage />}
    </div>
  );
}

function Approvals() {
  const displayName = useRole((s) => s.displayName());
  const [pending, setPending] = useState<MetadataRequest[]>([]);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);

  const refresh = () =>
    api.listMetadataRequests({ status: "PENDING" }).then((r) => setPending(r.requests)).catch((e) => setError(String(e)));

  useEffect(() => {
    refresh();
  }, []);

  async function approve(id: number) {
    setBusyId(id);
    setError("");
    try {
      await api.approveRequest(id, displayName);
      await refresh();
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setBusyId(null);
    }
  }

  async function reject(id: number) {
    const reason = window.prompt("Rejection reason?");
    if (!reason) return;
    setBusyId(id);
    setError("");
    try {
      await api.rejectRequest(id, displayName, reason);
      await refresh();
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold">Pending metadata requests</h2>
        <p className="text-sm text-gray-500">
          Approve to issue an <code className="rounded bg-gray-100 px-1 text-xs">ALTER TABLE</code> against Unity Catalog. Reject with a reason.
        </p>
      </div>

      {error && <div className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</div>}

      {pending.length === 0 ? (
        <div className="rounded-lg border border-dashed border-gray-300 bg-white py-12 text-center text-sm text-gray-400">
          No pending requests.
        </div>
      ) : (
        <div className="space-y-3">
          {pending.map((r) => (
            <div key={r.id} className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-start justify-between gap-4">
                <div>
                  <div className="font-mono text-sm text-gray-900">
                    {r.table_name}.<span className="font-semibold">{r.column_name}</span>
                  </div>
                  <div className="mt-0.5 text-xs text-gray-500">
                    Requested by {r.requested_by} · {new Date(r.created_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => approve(r.id)}
                    disabled={busyId === r.id}
                    className="inline-flex items-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <CheckCircle2 size={14} /> Approve
                  </button>
                  <button
                    onClick={() => reject(r.id)}
                    disabled={busyId === r.id}
                    className="inline-flex items-center gap-1.5 rounded border border-gray-300 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                  >
                    <XCircle size={14} /> Reject
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded border border-gray-200 bg-gray-50 p-3">
                  <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Current</div>
                  <div className="mt-1 text-sm text-gray-800">
                    {r.current_comment || <span className="italic text-gray-400">(no comment set)</span>}
                  </div>
                </div>
                <div className="rounded border border-emerald-200 bg-emerald-50 p-3">
                  <div className="text-xs font-medium uppercase tracking-wide text-emerald-800">Proposed</div>
                  <div className="mt-1 text-sm text-gray-900">{r.proposed_comment}</div>
                </div>
              </div>

              {r.rationale && (
                <div className="mt-3 text-sm text-gray-600">
                  <span className="font-medium text-gray-700">Rationale:</span> {r.rationale}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Triage() {
  const displayName = useRole((s) => s.displayName());
  const [rows, setRows] = useState<QuarantineRow[]>([]);
  const [counts, setCounts] = useState({ total: 0, triaged: 0, pending: 0 });
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [newValue, setNewValue] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const refresh = () =>
    api.triageQueue().then((r) => { setRows(r.pending); setCounts(r.counts); }).catch((e) => setError(String(e)));

  useEffect(() => { refresh(); }, []);

  async function decide(record_id: string, decision: string, value?: string, notes?: string) {
    setBusy(record_id);
    setError("");
    try {
      await api.triageDecision({
        record_id, decision, new_value: value, notes, decided_by: displayName,
      });
      setEditing(null);
      setNewValue("");
      await refresh();
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setBusy(null);
    }
  }

  async function escalate(record_id: string) {
    const notes = window.prompt("Escalation notes (optional)?") || "";
    await decide(record_id, "ESCALATED", undefined, notes);
  }

  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h2 className="text-xl font-semibold">DQ Triage Queue</h2>
          <p className="text-sm text-gray-500">Quarantined rows awaiting a decision.</p>
        </div>
        <div className="text-sm text-gray-600">
          <span className="font-semibold text-gray-900">{counts.triaged}</span> triaged
          <span className="mx-2 text-gray-300">·</span>
          <span className="font-semibold text-amber-700">{counts.pending}</span> pending
          <span className="mx-2 text-gray-300">·</span>
          <span className="text-gray-500">{counts.total} total</span>
        </div>
      </div>

      {error && <div className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</div>}

      <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow-sm">
        <table className="min-w-full divide-y divide-gray-200 text-sm">
          <thead className="bg-gray-50 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
            <tr>
              <th className="px-4 py-2">Source table</th>
              <th className="px-4 py-2">Column</th>
              <th className="px-4 py-2">Bad value</th>
              <th className="px-4 py-2">Failure reason</th>
              <th className="px-4 py-2">Flagged at</th>
              <th className="px-4 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-12 text-center text-sm text-gray-400">
                  Queue is clear. Nothing to triage.
                </td>
              </tr>
            ) : (
              rows.map((r) => (
                <tr key={r.record_id} className="align-top">
                  <td className="px-4 py-3 font-mono text-xs text-gray-700">{r.source_table}</td>
                  <td className="px-4 py-3 font-mono text-xs text-gray-700">{r.column_name}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    <code className="rounded bg-rose-50 px-1.5 py-0.5 text-rose-800">{r.bad_value}</code>
                  </td>
                  <td className="px-4 py-3 text-gray-700">
                    <div className="flex items-start gap-1.5">
                      <AlertTriangle size={14} className="mt-0.5 flex-none text-amber-500" />
                      <span>{r.failure_reason}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs text-gray-500">{r.flagged_at}</td>
                  <td className="px-4 py-3 text-right">
                    {editing === r.record_id ? (
                      <div className="inline-flex items-center gap-2">
                        <input
                          autoFocus
                          value={newValue}
                          onChange={(e) => setNewValue(e.target.value)}
                          placeholder="New value"
                          className="w-32 rounded border border-gray-300 px-2 py-1 text-sm focus:border-accent focus:outline-none"
                        />
                        <button
                          onClick={() => decide(r.record_id, "CORRECTED", newValue)}
                          disabled={!newValue || busy === r.record_id}
                          className="rounded bg-emerald-600 px-2 py-1 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          Save
                        </button>
                        <button
                          onClick={() => { setEditing(null); setNewValue(""); }}
                          className="text-xs text-gray-500 hover:text-gray-700"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="inline-flex gap-1.5">
                        <button
                          onClick={() => { setEditing(r.record_id); setNewValue(""); }}
                          className="inline-flex items-center gap-1 rounded border border-gray-300 bg-white px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50"
                        >
                          <Pencil size={11} /> Correct
                        </button>
                        <button
                          onClick={() => decide(r.record_id, "REJECTED")}
                          disabled={busy === r.record_id}
                          className="inline-flex items-center gap-1 rounded border border-gray-300 bg-white px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                        >
                          <XCircle size={11} /> Reject
                        </button>
                        <button
                          onClick={() => escalate(r.record_id)}
                          disabled={busy === r.record_id}
                          className="inline-flex items-center gap-1 rounded border border-gray-300 bg-white px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                        >
                          <ArrowUpRight size={11} /> Escalate
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
