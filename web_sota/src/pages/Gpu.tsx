import { Loader2, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  type GpuState,
  getGpu,
  type LoadedModel,
  loadAndKeep,
  type Reply,
  releaseModels,
  restoreModel,
} from "@/lib/studio-api";

const SOURCE_NAMES = { ollama: "Ollama", lmstudio: "LM Studio", comfyui: "ComfyUI" };
const keyOf = (m: LoadedModel) => `${m.source}:${m.id}`;

function untilText(until?: string | null): string {
  const at = until ? new Date(until) : null;
  if (!at || Number.isNaN(at.getTime())) return "";
  if (at.getFullYear() > new Date().getFullYear() + 1) return "Set to stay loaded.";
  return `Leaves by itself at ${at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} unless it is used again.`;
}

/** What is on the graphics card, and handing it over. Nothing on this page happens without a click. */
export default function Gpu() {
  const [state, setState] = useState<GpuState | null>(null);
  const [offline, setOffline] = useState(false);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<Reply | null>(null);
  const [programs, setPrograms] = useState<GpuState["programs"]>();
  const [workflow, setWorkflow] = useState("");

  const refresh = useCallback(async () => {
    try {
      setState(await getGpu());
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);

  async function run(what: string, action: () => Promise<Reply>) {
    setBusy(what);
    setResult(null);
    try {
      setResult(await action());
    } catch (err) {
      setResult({ ok: false, error: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(null);
      setAsking(false);
      setChosen(new Set());
      await refresh();
    }
  }

  if (!state) {
    return (
      <div data-testid="gpu-page" className="page-container text-zinc-300">
        {offline ? "The comfyops backend does not answer." : "Reading the graphics card..."}
      </div>
    );
  }

  const { card, models, released, keepable } = state;
  const picked = models.filter((m) => chosen.has(keyOf(m)));
  const pickedGb = picked.reduce((sum, m) => sum + m.gb, 0);
  const wanted = keepable.find((k) => k.id === workflow) ?? keepable[0];
  const own = models.find((m) => m.source === "comfyui")?.gb ?? 0;
  const fits = card ? card.free_gb + own >= wanted.gb : true;

  return (
    <div data-testid="gpu-page" className="page-container space-y-6">
      <section className="glass-card p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xl font-semibold text-zinc-100">{card?.name ?? "No NVIDIA card found"}</h2>
          {card && (
            <p data-testid="gpu-free" className="text-xl font-semibold text-zinc-100">
              {card.free_gb} GB free <span className="text-base font-normal text-zinc-300">of {card.total_gb} GB</span>
            </p>
          )}
        </div>
        {card && (
          <div
            className="mt-4 h-3 rounded-full bg-zinc-700 overflow-hidden"
            role="img"
            aria-label={`${card.used_gb} of ${card.total_gb} GB in use`}
          >
            <div className="h-full bg-amber-500" style={{ width: `${(100 * card.used_gb) / card.total_gb}%` }} />
          </div>
        )}
        {card?.load_percent != null && card.load_percent > 20 && (
          <p className="mt-3 text-sm text-amber-200">
            The card is computing right now ({card.load_percent} %). Unloading a model may interrupt that work.
          </p>
        )}
      </section>

      <section className="glass-card p-6">
        <h3 className="text-lg font-semibold text-zinc-100">Models on the card</h3>
        <p className="mt-1 text-sm text-zinc-300">Tick what may go. Nothing is unloaded until you confirm.</p>
        {models.length === 0 && <p className="mt-4 text-zinc-200">No model is loaded.</p>}
        <ul className="mt-4 space-y-2">
          {models.map((m) => (
            <li key={keyOf(m)}>
              <label className="flex items-center gap-4 rounded-lg border border-zinc-700 px-4 py-3 cursor-pointer hover:border-zinc-500">
                <input
                  type="checkbox"
                  className="h-5 w-5 accent-amber-500"
                  checked={chosen.has(keyOf(m))}
                  disabled={busy !== null}
                  onChange={() => {
                    const next = new Set(chosen);
                    if (!next.delete(keyOf(m))) next.add(keyOf(m));
                    setChosen(next);
                    setAsking(false);
                  }}
                />
                <span className="min-w-0 flex-1">
                  <span className="block font-medium text-zinc-100 break-words">{m.label}</span>
                  <span className="block text-sm text-zinc-300">
                    {SOURCE_NAMES[m.source]}. {untilText(m.until)}
                  </span>
                </span>
                <span className="font-semibold text-zinc-100">
                  {m.estimate ? "about " : ""}
                  {m.gb} GB
                </span>
              </label>
            </li>
          ))}
        </ul>

        {picked.length > 0 && !asking && (
          <button
            type="button"
            data-testid="gpu-release"
            className="btn-primary mt-4"
            disabled={busy !== null}
            onClick={() => setAsking(true)}
          >
            Unload {picked.length === 1 ? "this model" : `these ${picked.length} models`}...
          </button>
        )}
        {asking && (
          <div data-testid="gpu-confirm" className="mt-4 rounded-lg border border-amber-500 bg-zinc-950 p-4">
            <p className="text-zinc-100">
              Unload {picked.map((m) => m.label).join(", ")} and free about {pickedGb.toFixed(1)} GB? If an agent or app
              is using it, its next answer has to load the model again.
            </p>
            <div className="mt-3 flex flex-wrap gap-3">
              <button
                type="button"
                data-testid="gpu-confirm-yes"
                className="btn-primary flex items-center gap-2"
                disabled={busy !== null}
                onClick={() => run("release", () => releaseModels(picked))}
              >
                {busy === "release" && <Loader2 size={16} className="animate-spin" />}
                Unload
              </button>
              <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => setAsking(false)}>
                Keep
              </button>
            </div>
          </div>
        )}

        {released.length > 0 && (
          <div className="mt-6">
            <h4 className="font-medium text-zinc-100">Unloaded from here</h4>
            <ul className="mt-2 space-y-2">
              {released.map((m) => (
                <li key={keyOf(m)} className="flex flex-wrap items-center gap-3 text-zinc-200">
                  <span>
                    {m.label} ({SOURCE_NAMES[m.source]}, {m.gb} GB)
                  </span>
                  <button
                    type="button"
                    className="btn-secondary flex items-center gap-2"
                    disabled={busy !== null}
                    onClick={() => run(`restore ${m.id}`, () => restoreModel(m))}
                  >
                    {busy === `restore ${m.id}` ? <Loader2 size={16} className="animate-spin" /> : <RotateCcw size={16} />}
                    Load it again
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="glass-card p-6">
        <h3 className="text-lg font-semibold text-zinc-100">Load a picture model and keep it</h3>
        <p className="mt-1 text-sm text-zinc-300">
          Normally ComfyUI gives the card back after each picture. A model kept here stays until you unload it above.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <select
            aria-label="Picture model"
            className="input-field"
            value={wanted.id}
            onChange={(e) => setWorkflow(e.target.value)}
          >
            {keepable.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}, needs about {k.gb} GB
              </option>
            ))}
          </select>
          <button
            type="button"
            data-testid="gpu-load"
            className="btn-primary flex items-center gap-2"
            disabled={busy !== null || !fits}
            onClick={() => run("load", () => loadAndKeep(wanted.id))}
          >
            {busy === "load" && <Loader2 size={16} className="animate-spin" />}
            {busy === "load" ? "Loading, up to 2 minutes..." : "Load and keep"}
          </button>
        </div>
        {!fits && (
          <p data-testid="gpu-too-big" className="mt-3 text-sm text-amber-200">
            It needs about {wanted.gb} GB and {card?.free_gb} GB is free. Unload something above first.
          </p>
        )}
      </section>

      {result && (
        <p
          role="status"
          data-testid="gpu-result"
          className={`rounded-lg border p-4 ${
            result.ok ? "border-green-500 text-green-200" : "border-red-500 text-red-100"
          }`}
        >
          {result.ok ? result.message : result.error}
        </p>
      )}

      <section className="glass-card p-6">
        <h3 className="text-lg font-semibold text-zinc-100">Other programs on the card</h3>
        <p className="mt-1 text-sm text-zinc-300">Close these yourself if you need more room. comfyops never does.</p>
        <button
          type="button"
          className="btn-secondary mt-4"
          disabled={busy !== null}
          onClick={async () => setPrograms((await getGpu(true)).programs)}
        >
          {programs ? "List again" : "List them"}
        </button>
        {programs && (
          <ul className="mt-4 space-y-1 text-zinc-200">
            {programs.length === 0 && <li>Nothing above 200 MB.</li>}
            {programs.map((p) => (
              <li key={p.pid} className="flex justify-between max-w-md">
                <span>
                  {p.name} <span className="text-zinc-400">(process {p.pid})</span>
                </span>
                <span>{p.gb} GB</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
