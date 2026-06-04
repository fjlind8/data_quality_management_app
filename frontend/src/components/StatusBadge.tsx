type Status = "PENDING" | "APPROVED" | "REJECTED" | "CORRECTED" | "ESCALATED";

const styles: Record<string, string> = {
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  APPROVED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  REJECTED: "bg-rose-50 text-rose-800 border-rose-200",
  CORRECTED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  ESCALATED: "bg-violet-50 text-violet-800 border-violet-200",
};

export function StatusBadge({ status }: { status: Status | string }) {
  return (
    <span
      className={`inline-flex rounded border px-2 py-0.5 text-xs font-medium ${
        styles[status] || "bg-gray-50 text-gray-700 border-gray-200"
      }`}
    >
      {status}
    </span>
  );
}
