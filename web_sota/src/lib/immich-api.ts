// Immich, reached through the backend, which reaches it through immich-mcp. Replies are HTTP 200 with `ok`.
import { API_BASE } from "@/lib/api";

export interface ImmichStatus {
  ok: boolean;
  url?: string;
  /** The album a colorized picture is added to. */
  album?: string;
  error?: string;
  error_type?: string;
}

export interface ImmichPhoto {
  id: string;
  filename: string;
  date: string;
}

export interface ImmichUpload {
  ok: boolean;
  duplicate?: boolean;
  album?: string;
  message?: string;
  error?: string;
}

async function reply<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`The backend answered HTTP ${res.status}.`);
  return (await res.json()) as T;
}

export async function immichStatus(): Promise<ImmichStatus> {
  return reply<ImmichStatus>(await fetch(`${API_BASE}/api/immich/status`));
}

export async function immichSearch(query: string): Promise<ImmichPhoto[]> {
  const found = await reply<{ ok: boolean; photos?: ImmichPhoto[]; error?: string }>(
    await fetch(`${API_BASE}/api/immich/search?q=${encodeURIComponent(query)}`),
  );
  if (!found.ok) throw new Error(found.error ?? "The search did not work.");
  return found.photos ?? [];
}

export function immichThumbnailUrl(id: string): string {
  return `${API_BASE}/api/immich/thumbnail/${id}`;
}

/** Adds one colorized result to Immich as a new picture. `rel` is its path below ComfyUI's output folder. */
export async function immichUpload(rel: string): Promise<ImmichUpload> {
  const done = await reply<ImmichUpload>(
    await fetch(`${API_BASE}/api/immich/upload`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rel }),
    }),
  );
  if (!done.ok) throw new Error(done.error ?? "The upload did not work.");
  return done;
}
