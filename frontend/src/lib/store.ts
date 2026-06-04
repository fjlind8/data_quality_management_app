import { create } from "zustand";

export type Role = "business" | "steward";

interface RoleState {
  role: Role;
  setRole: (r: Role) => void;
  displayName: () => string;
}

export const useRole = create<RoleState>((set, get) => ({
  role: "business",
  setRole: (role) => set({ role }),
  displayName: () => (get().role === "business" ? "Demo Business User" : "Demo Steward"),
}));
