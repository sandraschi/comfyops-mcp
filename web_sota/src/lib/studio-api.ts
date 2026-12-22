// The GPU and Cast pages' calls. Every reply is HTTP 200 with `ok` and `error` in the body.
import { API_BASE } from "@/lib/api";

export interface Reply {
  ok: boolean;
  message?: string;
  error?: string | null;
  error_type?: string;
}

async function call<T>(path: string, body?: Record<string, unknown>): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`The backend answered HTTP ${res.status}.`);
  return res.json() as Promise<T>;
}

// --- graphics card ---

export interface CardState {
  name: string;
  total_gb: number;
  used_gb: number;
  free_gb: number;
  load_percent: number | null;
}

export interface LoadedModel {
  source: "ollama" | "lmstudio" | "comfyui";
  id: string;
  label: string;
  gb: number;
  until?: string | null;
  estimate?: boolean;
}

export interface GpuState {
  ok: boolean;
  card: CardState | null;
  models: LoadedModel[];
  released: LoadedModel[];
  kept_loaded: string | null;
  keepable: { id: string; label: string; gb: number }[];
  programs?: { pid: number; name: string; gb: number }[];
}

export const getGpu = (programs = false) => call<GpuState>(`/api/gpu${programs ? "?programs=1" : ""}`);

export const releaseModels = (models: LoadedModel[]) =>
  call<Reply>("/api/gpu/release", { items: models.map(({ source, id }) => ({ source, id })), confirm: true });

export const restoreModel = (m: LoadedModel) => call<Reply>("/api/gpu/restore", { source: m.source, id: m.id });

export const loadAndKeep = (workflowId: string) => call<Reply>("/api/gpu/load", { workflow_id: workflowId });

// --- spending ---

export interface Budget extends Reply {
  limit_usd: number;
  spent_usd: number;
  left_usd: number;
  key_present: boolean;
  model: string;
  calls: { at: number; purpose: string; size: string; images: number; usd: number; state: string }[];
}

export const getBudget = () => call<Budget>("/api/spend");
export const setLimit = (usd: number) => call<Budget>("/api/spend/limit", { usd });
export const checkKey = () => call<Reply>("/api/spend/key");
export const saveKey = (key: string) => call<Reply>("/api/spend/key", { key });

// --- cast ---

export interface Variant {
  id: string;
  title: string;
  look: string;
  picture: string | null;
}

export interface Character extends Reply {
  slug: string;
  name: string;
  about: string;
  size: string;
  picked: string | null;
  variants: Variant[];
  missing: number;
  cost_of_missing_usd: number;
  folder: string;
  round: {
    state: "running" | "done";
    total: number;
    results: { id: string; ok: boolean; error?: string }[];
  } | null;
}

export const listCast = () => call<{ ok: boolean; cast: Character[] }>("/api/cast").then((r) => r.cast);
export const makeCandidates = (slug: string, only?: string[]) =>
  call<Reply>(`/api/cast/${slug}/candidates`, { only: only ?? null });
export const pickVariant = (slug: string, id: string) => call<Character>(`/api/cast/${slug}/pick`, { id });
export const pictureUrl = (slug: string, name: string) => `${API_BASE}/api/cast/${slug}/file/${name}`;
