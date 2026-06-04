async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

export type Column = { column_name: string; data_type: string; comment: string };
export type MetadataRequest = {
  id: number;
  table_name: string;
  column_name: string;
  current_comment: string | null;
  proposed_comment: string;
  rationale: string | null;
  requested_by: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  reviewer: string | null;
  decision_at: string | null;
  rejection_reason: string | null;
  created_at: string;
};
export type QuarantineRow = {
  record_id: string;
  source_table: string;
  column_name: string;
  bad_value: string;
  failure_reason: string;
  flagged_at: string;
};

export const api = {
  listTables: () => req<{ tables: string[] }>("/api/tables"),
  getColumns: (t: string) => req<{ columns: Column[] }>(`/api/tables/${encodeURIComponent(t)}/columns`),
  createMetadataRequest: (body: any) =>
    req<{ id: number; created_at: string }>("/api/metadata-requests", { method: "POST", body: JSON.stringify(body) }),
  listMetadataRequests: (q: { requested_by?: string; status?: string } = {}) => {
    const params = new URLSearchParams();
    if (q.requested_by) params.set("requested_by", q.requested_by);
    if (q.status) params.set("status", q.status);
    const qs = params.toString();
    return req<{ requests: MetadataRequest[] }>(`/api/metadata-requests${qs ? "?" + qs : ""}`);
  },
  approveRequest: (id: number, reviewer: string) =>
    req<{ ok: true }>(`/api/metadata-requests/${id}/approve`, { method: "POST", body: JSON.stringify({ reviewer }) }),
  rejectRequest: (id: number, reviewer: string, rejection_reason: string) =>
    req<{ ok: true }>(`/api/metadata-requests/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reviewer, rejection_reason }),
    }),
  triageQueue: () =>
    req<{ pending: QuarantineRow[]; counts: { total: number; triaged: number; pending: number } }>("/api/triage/queue"),
  triageDecision: (body: any) =>
    req<{ ok: true }>("/api/triage/decisions", { method: "POST", body: JSON.stringify(body) }),
};
