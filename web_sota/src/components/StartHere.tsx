import { Download, Loader2, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  type ComfyStatus,
  type GenerateResult,
  generateImage,
  getComfyStatus,
  listWorkflows,
  outputUrl,
  type Workflow,
} from "@/lib/api";
import { type ImportScan, importOutputs, scanOutputs } from "@/lib/import-api";

const FIRST_PROMPT = "a lighthouse on a cliff at dusk, calm sea, photograph";
// Tried in this order; the first one whose model files are present is used.
const PREFERRED = ["sd15-t2i", "flux2-klein-t2i", "flux-schnell-t2i", "sdxl-t2i"];
const KIND_NAMES: Record<string, [string, string]> = {
  image: ["picture", "pictures"],
  video: ["video", "videos"],
  model: ["3D model", "3D models"],
  audio: ["audio file", "audio files"],
};

/** The backend's own sentence when an error carries its JSON reply, else the error text. */
function message(err: unknown): string {
  const text = err instanceof Error ? err.message : String(err);
  const start = text.indexOf("{");
  if (start < 0) return text;
  try {
    const reply = JSON.parse(text.slice(start)) as { error?: string };
    return reply.error ?? text;
  } catch {
    return text;
  }
}

function kinds(byKind: Record<string, number>): string {
  return Object.entries(byKind)
    .map(([kind, n]) => `${n} ${(KIND_NAMES[kind] ?? ["file", "files"])[n === 1 ? 0 : 1]}`)
    .join(", ");
}

function textToImage(workflows: Workflow[]): Workflow[] {
  const candidates = workflows.filter((w) => w.model_type === "image" && w.id.includes("t2i"));
  const rank = (w: Workflow) => (PREFERRED.includes(w.id) ? PREFERRED.indexOf(w.id) : PREFERRED.length);
  return candidates.sort((a, b) => rank(a) - rank(b) || a.id.localeCompare(b.id));
}

/**
 * What to do when the library is empty, and the import of files ComfyUI made on its own.
 * With `empty` false it shows only the import line, and only when there is something to import.
 */
export default function StartHere({
  empty,
  onChanged,
  onNavigate,
}: {
  empty: boolean;
  onChanged: () => void;
  onNavigate: (page: string) => void;
}) {
  const [scan, setScan] = useState<ImportScan | null>(null);
  const [comfy, setComfy] = useState<ComfyStatus | null>(null);
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [busy, setBusy] = useState<"import" | "generate" | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [made, setMade] = useState<GenerateResult | null>(null);

  const look = useCallback(() => {
    scanOutputs()
      .then(setScan)
      .catch((err) => setError(message(err)));
  }, []);

  useEffect(() => {
    look();
    if (!empty) return;
    getComfyStatus()
      .then(setComfy)
      .catch(() => setComfy(null));
    listWorkflows()
      .then(setWorkflows)
      .catch(() => setWorkflows([]));
  }, [empty, look]);

  async function runImport() {
    setBusy("import");
    setError(null);
    try {
      setNote((await importOutputs()).message);
      look();
      onChanged();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  const candidates = workflows ? textToImage(workflows) : [];
  const ready = candidates.find((w) => w.runnable);
  const closest = [...candidates].sort(
    (a, b) => (a.missing_models?.length ?? 0) - (b.missing_models?.length ?? 0)
  )[0];

  async function firstPicture() {
    if (!ready) return;
    setBusy("generate");
    setError(null);
    try {
      const result = await generateImage({ workflow_id: ready.id, prompt: FIRST_PROMPT });
      if (!result.success) throw new Error(result.error ?? "The generation failed.");
      setMade(result);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  const importLine = scan && scan.new_files > 0 && (
    <div className="flex flex-wrap items-center gap-3">
      <p className="min-w-64 flex-1 text-zinc-100">
        ComfyUI's output folder holds {kinds(scan.by_kind)} that the library does not list. Prompt, seed and model are
        read from PNG files; other files come in with file name and date only. No file is moved or changed.
      </p>
      <button
        type="button"
        data-testid="import-outputs"
        className="btn-primary flex items-center gap-2"
        disabled={busy !== null}
        onClick={runImport}
      >
        {busy === "import" ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
        Import {scan.new_files} {scan.new_files === 1 ? "file" : "files"}
      </button>
    </div>
  );
  const feedback = (
    <>
      {note && (
        <p data-testid="import-note" className="text-emerald-300">
          {note}
        </p>
      )}
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-red-200">{error}</p>
          {error.includes("GPU page") && (
            <button type="button" className="btn-secondary" onClick={() => onNavigate("gpu")}>
              Open GPU
            </button>
          )}
        </div>
      )}
    </>
  );

  if (!empty) {
    if (!importLine && !note && !error) return null;
    return (
      <section data-testid="start-here" className="glass-card mb-5 space-y-3 p-5">
        {importLine}
        {feedback}
      </section>
    );
  }

  const firstOutput = made?.outputs.find((o) => o.type === "output");
  return (
    <section data-testid="start-here" className="glass-card mb-5 space-y-5 p-6">
      <div>
        <h3 className="text-lg font-semibold text-zinc-50">The library is empty</h3>
        <p className="mt-1 text-zinc-300">
          It fills when ComfyOps runs a generation. Files ComfyUI made on its own can be imported.
        </p>
      </div>

      <div className="space-y-2">
        <h4 className="font-medium text-zinc-100">1. ComfyUI</h4>
        {!comfy && <p className="text-zinc-300">Checking ComfyUI...</p>}
        {comfy?.running && (
          <p className="text-zinc-100">
            Running{comfy.running_version ? `, version ${comfy.running_version}` : ""}.
          </p>
        )}
        {comfy && !comfy.running && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-64 flex-1 text-zinc-100">
              {comfy.install.installed
                ? `Installed at ${comfy.install.dir}, not running. It is started when a generation needs it.`
                : `Not installed at ${comfy.install.dir}. The Dashboard can download and install it.`}
            </p>
            <button type="button" className="btn-secondary" onClick={() => onNavigate("dashboard")}>
              Open the Dashboard
            </button>
          </div>
        )}
      </div>

      <div className="space-y-2">
        <h4 className="font-medium text-zinc-100">2. Import what ComfyUI already made</h4>
        {!scan && !error && <p className="text-zinc-300">Looking in ComfyUI's output folder...</p>}
        {scan && !scan.output_dir_exists && (
          <p className="text-zinc-100">There is no output folder at {scan.output_dir}, so there is nothing to import.</p>
        )}
        {scan?.output_dir_exists && scan.new_files === 0 && !note && (
          <p className="text-zinc-100">{scan.output_dir} holds no pictures, videos or 3D models yet.</p>
        )}
        {importLine}
      </div>

      <div className="space-y-2">
        <h4 className="font-medium text-zinc-100">3. Make a first picture</h4>
        {!workflows && <p className="text-zinc-300">Checking which workflows have their model files...</p>}
        {workflows && ready && !made && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-64 flex-1 text-zinc-100">
              {ready.name} has its model files. It will run with the prompt "{FIRST_PROMPT}".
              {comfy && !comfy.running && " ComfyUI is started first, which can take a minute."}
            </p>
            <button
              type="button"
              data-testid="first-picture"
              className="btn-primary flex items-center gap-2"
              disabled={busy !== null || (comfy !== null && !comfy.install.installed)}
              onClick={firstPicture}
            >
              {busy === "generate" ? <Loader2 size={16} className="animate-spin" /> : <Sparkles size={16} />}
              {busy === "generate" ? "Generating..." : "Make it"}
            </button>
          </div>
        )}
        {workflows && !ready && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-64 flex-1 text-zinc-100">
              No text-to-image workflow has all its model files.
              {closest && ` The closest is ${closest.name}, which lacks ${(closest.missing_models ?? []).join(", ")}.`}
            </p>
            <button type="button" className="btn-secondary" onClick={() => onNavigate("models")}>
              Open Models
            </button>
          </div>
        )}
        {made && (
          <div className="space-y-3">
            {firstOutput && (
              <img
                data-testid="first-picture-result"
                src={outputUrl(firstOutput)}
                alt={FIRST_PROMPT}
                className="max-h-96 rounded-lg border border-zinc-700"
              />
            )}
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-zinc-100">{made.message} It is in the library now.</p>
              <button type="button" className="btn-primary" onClick={onChanged}>
                Show the library
              </button>
              <button type="button" className="btn-secondary" onClick={() => onNavigate("generate")}>
                Make more
              </button>
            </div>
          </div>
        )}
      </div>
      {feedback}
    </section>
  );
}
