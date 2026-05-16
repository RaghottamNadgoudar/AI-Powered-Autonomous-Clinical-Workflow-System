import apiClient from "@/lib/api-client";

export interface ConfigStatus {
  is_configured: boolean;
  phase: "bootstrap" | "dept_setup" | "data_import" | "role_setup" | "complete";
  hospital_name: string;
  hospital_domain: string;
  departments: { slug: string; display_name: string; agent_type: string }[];
  board_email?: string;
}

export interface Department {
  slug: string;
  display_name: string;
  agent_type: "builtin" | "dynamic";
}

export interface CsvUploadResult {
  status: string;
  department: string;
  table_name: string;
  row_count: number;
  columns: string[];
  column_types: Record<string, string>;
  errors: string[];
  message: string;
}

export const configService = {
  /** Get current setup phase — no auth required */
  async getStatus(): Promise<ConfigStatus> {
    const { data } = await apiClient.get<ConfigStatus>("/config/status");
    return data;
  },

  /** Send a department-setup message to the Config Agent */
  async chat(message: string, token: string): Promise<{ status: string; message: string; result: Record<string, unknown> }> {
    const { data } = await apiClient.post(
      "/config/chat",
      { message },
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data;
  },

  /** Advance phase from dept_setup → data_import */
  async finalizeDepartments(token: string): Promise<{ status: string; message: string }> {
    const { data } = await apiClient.post(
      "/config/finalize-depts",
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data;
  },

  /** Upload a CSV for a specific department */
  async uploadCsv(
    departmentSlug: string,
    file: File,
    token: string,
    onProgress?: (pct: number) => void
  ): Promise<CsvUploadResult> {
    const form = new FormData();
    form.append("department_slug", departmentSlug);
    form.append("file", file);
    const { data } = await apiClient.post<CsvUploadResult>("/config/upload-csv", form, {
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "multipart/form-data",
      },
      onUploadProgress: onProgress
        ? (evt) => {
            if (evt.total) onProgress(Math.round((evt.loaded * 100) / evt.total));
          }
        : undefined,
    });
    return data;
  },

  /** Mark setup complete → is_configured = true */
  async finalizeSetup(token: string): Promise<{ status: string; message: string }> {
    const { data } = await apiClient.post(
      "/config/finalize-setup",
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data;
  },

  /** Set hospital name and domain — called from Setup Wizard */
  async setHospital(
    hospital_name: string,
    hospital_domain: string,
    token: string
  ): Promise<{ status: string; hospital_name: string; hospital_domain: string; message: string }> {
    const { data } = await apiClient.post(
      "/config/set-hospital",
      { hospital_name, hospital_domain },
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data;
  },

  /** List all registered departments */
  async listDepartments(token: string): Promise<Department[]> {
    const { data } = await apiClient.get<{ result: { departments: Department[] } }>(
      "/config/departments",
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data.result?.departments ?? [];
  },

  /** Create a single department by name (Board only, works post-setup) */
  async createDepartment(display_name: string, token: string): Promise<{ status: string; message: string }> {
    const { data } = await apiClient.post(
      "/config/departments",
      { display_name },
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return data;
  },

  /** Delete a department during setup (before finalize) */
  async deleteDepartment(slug: string, token: string): Promise<{ status: string; message: string }> {
    const { data } = await apiClient.delete(`/config/departments/${slug}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return data;
  },

  /** Mark board password as changed — call after successful password update */
  async confirmPasswordChanged(token: string): Promise<void> {
    await apiClient.post(
      "/config/board-password-changed",
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    );
  },

  /**
   * Trigger Phase 0 bootstrap — creates board account + advances to dept_setup.
   * Called automatically by the Setup Wizard when it detects phase=bootstrap.
   * Safe to call multiple times (idempotent).
   */
  async triggerBootstrap(): Promise<{ phase: string; board_email: string; board_password: string }> {
    const { data } = await apiClient.post("/config/bootstrap", {});
    return data?.result ?? data;
  },
};
