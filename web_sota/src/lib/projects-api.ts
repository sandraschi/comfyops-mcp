// The Projects page's calls. Every reply is HTTP 200 with `ok` and `error` in the body.
import { API_BASE } from "@/lib/api";

export type FileKind = "image" | "video" | "model" | "audio" | "file";

export interface ShownFile {
  filename: string;
  /** Path below ComfyUI's output folder, with forward slashes. */
  rel: string;
  kind: FileKind;
  bytes: number;
}

export interface Frame {
  job_id: string;
  workflow_id: string;
  prompt: string;
  seed: number | null;
  created_at: string;
  files: ShownFile[];
  files_missing: number;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
  generations: number;
  last_generation_at: string | null;
  cover?: ShownFile | null;
}

interface Reply {
  ok: boolean;
  error?: string;
  error_type?: string;
}

async function call<T extends Reply>(path: string, body?: Record<string, unknown>): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`The backend answered HTTP ${res.status}.`);
  const reply = (await res.json()) as T;
  if (!reply.ok) throw new Error(reply.error ?? "That did not work.");
  return reply;
}

const at = (ref: number | string) => `/api/projects/${encodeURIComponent(String(ref))}`;

export const fileUrl = (file: ShownFile) =>
  `${API_BASE}/api/output/${file.rel.split("/").map(encodeURIComponent).join("/")}`;

export const listProjects = () =>
  call<Reply & { projects: Project[]; unfiled_generations: number }>("/api/projects");

export const getProject = (id: number) => call<Reply & { project: Project; frames: Frame[] }>(at(id));

export const listUnfiled = async () => (await call<Reply & { frames: Frame[] }>("/api/projects/unfiled")).frames;

export const createProject = async (name: string, description: string) =>
  (await call<Reply & { project: Project }>("/api/projects", { name, description })).project;

export const updateProject = (id: number, name: string, description: string) =>
  call<Reply>(`${at(id)}/update`, { name, description });

export const deleteProject = (id: number) => call<Reply>(`${at(id)}/delete`, {});

export const addFrame = (id: number, jobId: string) => call<Reply>(`${at(id)}/add`, { job_id: jobId });

export const removeFrame = (id: number, jobId: string) => call<Reply>(`${at(id)}/remove`, { job_id: jobId });
