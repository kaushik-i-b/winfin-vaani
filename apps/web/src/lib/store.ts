import { create } from "zustand";
import { persist } from "zustand/middleware";

export type User = {
  id: string;
  tenant_id: string;
  email: string;
  name: string;
  role: string;
  permissions: string[];
};

type AuthState = {
  token: string | null;
  user: User | null;
  setAuth: (token: string, user: User) => void;
  logout: () => void;
  can: (perm: string) => boolean;
};

export const useAuth = create<AuthState>()(
  persist(
    (set, get) => ({
      token: null,
      user: null,
      setAuth: (token, user) => set({ token, user }),
      logout: () => set({ token: null, user: null }),
      can: (perm) => !!get().user?.permissions.includes(perm),
    }),
    { name: "winfin-vaani-auth", partialize: (s) => ({ token: s.token, user: s.user }) },
  ),
);

type UIState = {
  auditOpen: boolean;
  showTranslation: boolean;
  setAuditOpen: (v: boolean) => void;
  setShowTranslation: (v: boolean) => void;
};

export const useUI = create<UIState>()(
  persist(
    (set) => ({
      auditOpen: true,
      showTranslation: true,
      setAuditOpen: (auditOpen) => set({ auditOpen }),
      setShowTranslation: (showTranslation) => set({ showTranslation }),
    }),
    { name: "winfin-vaani-ui" },
  ),
);
