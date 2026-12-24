// Importing files ComfyUI already wrote into the library. Replies are HTTP 200 with `ok`.
import { API_BASE } from "@/lib/api";

export interface ImportScan {
  ok: boolean;
  output_dir: string;
  output_dir_exists: boolean;
  /** Media files in ComfyUI's output folder that no library entry lists. */
  new_files: number;
  by_kind: Record<string, number>;
  in_library: number;
}

export interface ImportResult {
  ok: boolean;
  imported: number;
  with_prompt: number;
  without_prompt: number;
  left: number;
  message: string;
  error?: string;
}

async function call<T extends { ok: boolean; error?: string }>(method: "GET" | "POST"): Promise<T> {
  const res = await fetch(`${API_BASE}/api/library/import`, { method });
  if (!res.ok) throw new Error(`The backend answered HTTP ${res.status}.`);
  const reply = (await res.json()) as T;
  if (!reply.ok) throw new Error(reply.error ?? "That did not work.");
  return reply;
}

export const scanOutputs = () => call<ImportScan>("GET");
export const importOutputs = () => call<ImportResult>("POST");
