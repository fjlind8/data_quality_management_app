import { Database, User, Shield } from "lucide-react";
import { useRole } from "../lib/store";

export function Header() {
  const { role, setRole } = useRole();
  return (
    <header className="border-b border-gray-200 bg-white">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-accent text-white">
            <Database size={18} />
          </div>
          <div>
            <h1 className="text-lg font-semibold leading-tight">Data Quality Management</h1>
            <p className="text-xs text-gray-500">Metadata governance & DQ triage</p>
          </div>
        </div>
        <div className="inline-flex rounded-md border border-gray-200 bg-gray-50 p-0.5 text-sm">
          <button
            onClick={() => setRole("business")}
            className={`flex items-center gap-1.5 rounded px-3 py-1.5 transition ${
              role === "business" ? "bg-white text-gray-900 shadow-sm" : "text-gray-600 hover:text-gray-900"
            }`}
          >
            <User size={14} /> Business User
          </button>
          <button
            onClick={() => setRole("steward")}
            className={`flex items-center gap-1.5 rounded px-3 py-1.5 transition ${
              role === "steward" ? "bg-white text-gray-900 shadow-sm" : "text-gray-600 hover:text-gray-900"
            }`}
          >
            <Shield size={14} /> Data Steward
          </button>
        </div>
      </div>
    </header>
  );
}
