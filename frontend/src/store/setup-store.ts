import { create } from "zustand";
import type { ConfigStatus, Department } from "@/services/config.service";

export type SetupPhase = ConfigStatus["phase"];

interface UploadedFile {
  fileName: string;
  tableName: string;
  rowCount: number;
  columns: string[];
  deptSlug: string;
}

interface SetupState {
  // Config state
  isConfigured: boolean;
  phase: SetupPhase;
  hospitalName: string;
  hospitalDomain: string;
  boardEmail: string | null;
  departments: Department[];
  uploadedFiles: UploadedFile[];
  isLoading: boolean;
  error: string | null;

  // Actions
  setConfigStatus: (status: ConfigStatus) => void;
  setPhase: (phase: SetupPhase) => void;
  setDepartments: (depts: Department[]) => void;
  addUploadedFile: (file: UploadedFile) => void;
  setIsConfigured: (v: boolean) => void;
  setLoading: (v: boolean) => void;
  setError: (msg: string | null) => void;
  reset: () => void;
}

export const useSetupStore = create<SetupState>((set) => ({
  isConfigured: false,
  phase: "bootstrap",
  hospitalName: "",
  hospitalDomain: "",
  boardEmail: null,
  departments: [],
  uploadedFiles: [],
  isLoading: false,
  error: null,

  setConfigStatus: (status) =>
    set({
      isConfigured: status.is_configured,
      phase: status.phase,
      hospitalName: status.hospital_name,
      hospitalDomain: status.hospital_domain ?? "",
      boardEmail: status.board_email ?? null,
      departments: status.departments ?? [],
    }),

  setPhase: (phase) => set({ phase }),
  setDepartments: (departments) => set({ departments }),
  addUploadedFile: (file) =>
    set((s) => ({ uploadedFiles: [...s.uploadedFiles, file] })),
  setIsConfigured: (v) => set({ isConfigured: v }),
  setLoading: (v) => set({ isLoading: v }),
  setError: (msg) => set({ error: msg }),
  reset: () =>
    set({
      isConfigured: false,
      phase: "bootstrap",
      hospitalName: "",
      hospitalDomain: "",
      boardEmail: null,
      departments: [],
      uploadedFiles: [],
      isLoading: false,
      error: null,
    }),
}));
