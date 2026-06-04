import { useEffect, useState } from "react";
import { Send, Table2, Columns3 } from "lucide-react";
import { api, Column, MetadataRequest } from "../lib/api";
import { useRole } from "../lib/store";
import { StatusBadge } from "../components/StatusBadge";

export function BusinessUser() {
  const displayName = useRole((s) => s.displayName());
  const [tables, setTables] = useState<string[]>([]);
  const [selectedTable, setSelectedTable] = useState<string>("");
  const [columns, setColumns] = useState<Column[]>([]);
  const [selectedColumn, setSelectedColumn] = useState<string>("");
  const [proposed, setProposed] = useState("");
  const [rationale, setRationale] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [requests, setRequests] = useState<MetadataRequest[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listTables().then((r) => setTables(r.tables)).catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!selectedTable) return;
    setSelectedColumn("");
    api.getColumns(selectedTable).then((r) => setColumns(r.columns)).catch((e) => setError(String(e)));
  }, [selectedTable]);

  const refreshRequests = () =>
    api.listMetadataRequests({ requested_by: displayName }).then((r) => setRequests(r.requests));

  useEffect(() => {
    refreshRequests().catch(() => {});
  }, [displayName]);

  const currentColumn = columns.find((c) => c.column_name === selectedColumn);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedTable || !selectedColumn || !proposed.trim()) return;
    setSubmitting(true);
    setError("");
    try {
      await api.createMetadataRequest({
        table_name: selectedTable,
        column_name: selectedColumn,
        current_comment: currentColumn?.comment || "",
        proposed_comment: proposed,
        rationale,
        requested_by: displayName,
      });
      setProposed("");
      setRationale("");
      setSelectedColumn("");
      await refreshRequests();
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-6 py-6">
      <div>
        <h2 className="text-xl font-semibold">Submit Metadata Request</h2>
        <p className="text-sm text-gray-500">
          Propose changes to column descriptions. A data steward will review and apply approved changes to Unity Catalog.
        </p>
      </div>

      {error && (
        <div className="rounded border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</div>
      )}

      <form onSubmit={submit} className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <label className="mb-1 flex items-center gap-1.5 text-xs font-medium text-gray-700">
              <Table2 size={12} /> Table
            </label>
            <select
              value={selectedTable}
              onChange={(e) => setSelectedTable(e.target.value)}
              className="w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm focus:border-accent focus:outline-none"
              required
            >
              <option value="">Select a table</option>
              {tables.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 flex items-center gap-1.5 text-xs font-medium text-gray-700">
              <Columns3 size={12} /> Column
            </label>
            <select
              value={selectedColumn}
              onChange={(e) => setSelectedColumn(e.target.value)}
              disabled={!selectedTable}
              className="w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm focus:border-accent focus:outline-none disabled:bg-gray-50"
              required
            >
              <option value="">Select a column</option>
              {columns.map((c) => (
                <option key={c.column_name} value={c.column_name}>
                  {c.column_name} <span className="text-gray-400">({c.data_type})</span>
                </option>
              ))}
            </select>
          </div>
        </div>

        {currentColumn && (
          <div className="mt-4 rounded border border-gray-200 bg-gray-50 p-3">
            <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Current comment</div>
            <div className="mt-1 text-sm text-gray-800">
              {currentColumn.comment || <span className="italic text-gray-400">(no comment set)</span>}
            </div>
          </div>
        )}

        <div className="mt-4">
          <label className="mb-1 block text-xs font-medium text-gray-700">Proposed new comment</label>
          <textarea
            value={proposed}
            onChange={(e) => setProposed(e.target.value)}
            rows={3}
            className="w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm focus:border-accent focus:outline-none"
            placeholder="Describe what this column means, where it comes from, and how it should be used."
            required
          />
        </div>

        <div className="mt-3">
          <label className="mb-1 block text-xs font-medium text-gray-700">Rationale (optional)</label>
          <input
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            className="w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm focus:border-accent focus:outline-none"
            placeholder="Why this change is needed"
          />
        </div>

        <div className="mt-5 flex justify-end">
          <button
            type="submit"
            disabled={submitting || !selectedColumn || !proposed.trim()}
            className="inline-flex items-center gap-1.5 rounded bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-gray-300"
          >
            <Send size={14} /> {submitting ? "Submitting..." : "Submit request"}
          </button>
        </div>
      </form>

      <div>
        <h3 className="mb-3 text-base font-semibold">My requests</h3>
        <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-gray-200 text-sm">
            <thead className="bg-gray-50 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
              <tr>
                <th className="px-4 py-2">Table</th>
                <th className="px-4 py-2">Column</th>
                <th className="px-4 py-2">Proposed</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Submitted</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {requests.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-sm text-gray-400">
                    No requests yet. Submit one above.
                  </td>
                </tr>
              ) : (
                requests.map((r) => (
                  <tr key={r.id}>
                    <td className="px-4 py-2 font-mono text-xs text-gray-700">{r.table_name}</td>
                    <td className="px-4 py-2 font-mono text-xs text-gray-700">{r.column_name}</td>
                    <td className="px-4 py-2 max-w-md truncate text-gray-800" title={r.proposed_comment}>
                      {r.proposed_comment}
                    </td>
                    <td className="px-4 py-2"><StatusBadge status={r.status} /></td>
                    <td className="px-4 py-2 text-xs text-gray-500">
                      {new Date(r.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
