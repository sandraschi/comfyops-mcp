import { CloudUpload, ImagePlus, Loader2, Palette } from "lucide-react";
import { type ChangeEvent, useEffect, useState } from "react";
import ImmichPicker from "@/components/ImmichPicker";
import { API_BASE, type GenerationOutput, outputUrl } from "@/lib/api";
import { type ImmichPhoto, type ImmichStatus, immichStatus, immichThumbnailUrl, immichUpload } from "@/lib/immich-api";

interface ColorizeReply {
  ok: boolean;
  error?: string;
  seed?: number;
  size?: string;
  message?: string;
  colorized?: GenerationOutput;
  original?: GenerationOutput;
  model_picture?: GenerationOutput;
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

/** Two pictures on top of each other; a slider decides how much of the upper one shows. */
function Compare({ before, after }: { before: string; after: string }) {
  const [split, setSplit] = useState(50);
  return (
    <div className="space-y-3">
      <div data-testid="compare" className="relative overflow-hidden rounded-lg border border-zinc-700">
        <img src={after} alt="Colorized" className="block w-full" />
        <img
          src={before}
          alt="Original"
          className="absolute inset-0 block h-full w-full"
          style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}
        />
        <div className="absolute inset-y-0 w-0.5 bg-amber-400" style={{ left: `${split}%` }} />
      </div>
      <label className="flex items-center gap-3 text-sm text-zinc-200">
        Original
        <input
          type="range"
          min={0}
          max={100}
          value={split}
          onChange={(e) => setSplit(Number(e.target.value))}
          className="flex-1"
          aria-label="How much of the original shows"
        />
        Colorized
      </label>
    </div>
  );
}

/** Colorize: add colour to a black and white photograph, and compare it with the original. */
export default function Colorize() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [fromImmich, setFromImmich] = useState<ImmichPhoto | null>(null);
  const [immich, setImmich] = useState<ImmichStatus | null>(null);
  const [hint, setHint] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ColorizeReply | null>(null);
  const [showModel, setShowModel] = useState(false);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);

  useEffect(() => {
    immichStatus()
      .then(setImmich)
      .catch(() => setImmich(null));
  }, []);

  function reset() {
    setResult(null);
    setError(null);
    setSent(null);
    setSendError(null);
  }

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] ?? null;
    reset();
    setFromImmich(null);
    setFile(chosen);
    setPreview(chosen ? await readAsDataUrl(chosen) : null);
  }

  function pick(photo: ImmichPhoto) {
    reset();
    setFile(null);
    setFromImmich(photo);
    setPreview(immichThumbnailUrl(photo.id));
  }

  async function run() {
    if (!preview || (!file && !fromImmich)) return;
    setBusy(true);
    reset();
    const source = fromImmich
      ? { immich_asset_id: fromImmich.id, immich_filename: fromImmich.filename }
      : { name: file?.name, data: preview };
    try {
      const res = await fetch(`${API_BASE}/api/colorize`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...source, hint }),
      });
      if (!res.ok) throw new Error(`The backend answered HTTP ${res.status}.`);
      const reply = (await res.json()) as ColorizeReply;
      if (!reply.ok) throw new Error(reply.error ?? "That did not work.");
      setResult(reply);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const made = result?.colorized;
    if (!made) return;
    setSending(true);
    setSendError(null);
    try {
      const done = await immichUpload(`${made.subfolder}/${made.filename}`);
      setSent(done.message ?? "Added to Immich.");
    } catch (err) {
      setSendError(err instanceof Error ? err.message : String(err));
    } finally {
      setSending(false);
    }
  }

  const after = result?.colorized && outputUrl(showModel && result.model_picture ? result.model_picture : result.colorized);
  // The saved copy of the original, not the browser's preview: it is full size, and a TIFF shows as PNG.
  const before = result?.original ? outputUrl(result.original) : preview;
  return (
    <div data-testid="colorize-page" className="page-container space-y-6">
      <section className="glass-card space-y-4 p-5">
        <p className="text-zinc-200">
          Adds colour to a black and white photograph. The photograph itself is kept: every shape, face and grain stays
          as it is, at its own size, and only colour is added. The colours are the model's guess, not a record of what
          was there.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="btn-secondary flex cursor-pointer items-center gap-2">
            <ImagePlus size={16} />
            {file ? file.name : "Choose a photograph"}
            <input
              data-testid="colorize-file"
              type="file"
              accept="image/png,image/jpeg,image/webp,image/bmp,image/tiff"
              className="sr-only"
              onChange={choose}
            />
          </label>
          <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm text-zinc-300">
            What you know about the colours (optional)
            <input
              data-testid="colorize-hint"
              className="input-field"
              placeholder="e.g. her dress was dark green, the car was red"
              value={hint}
              onChange={(e) => setHint(e.target.value)}
            />
          </label>
          <button
            type="button"
            data-testid="colorize-run"
            className="btn-primary flex items-center gap-2"
            disabled={(!file && !fromImmich) || busy}
            onClick={run}
          >
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Palette size={16} />}
            {busy ? "Colorizing..." : "Colorize"}
          </button>
        </div>
        <ImmichPicker status={immich} selected={fromImmich?.id ?? null} onPick={pick} />
        {busy && <p className="text-zinc-300">This takes about 20 seconds, longer when the model has to be loaded.</p>}
        {error && (
          <p role="alert" className="text-red-200">
            {error}
          </p>
        )}
      </section>

      {preview && !result && (
        <figure className="space-y-2">
          <img src={preview} alt="The chosen photograph" className="max-h-[32rem] rounded-lg border border-zinc-700" />
          {fromImmich && (
            <figcaption className="text-sm text-zinc-300">
              {fromImmich.filename}, from Immich. This is its small preview; the original is fetched in full size.
            </figcaption>
          )}
        </figure>
      )}

      {result && before && after && (
        <section className="glass-card max-w-4xl space-y-4 p-5">
          <Compare before={before} after={after} />
          <p data-testid="colorize-message" className="text-zinc-100">
            {result.message}
          </p>
          <div className="flex flex-wrap items-center gap-4 text-sm text-zinc-200">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={showModel} onChange={(e) => setShowModel(e.target.checked)} />
              Show the model's own picture instead (it redraws details)
            </label>
            <span>
              Saved as {result.colorized?.subfolder}/{result.colorized?.filename}, seed {result.seed}. It is in the
              Gallery.
            </span>
          </div>
          {immich?.ok && (
            <div className="flex flex-wrap items-center gap-3 border-zinc-700 border-t pt-4 text-sm text-zinc-200">
              <button
                type="button"
                data-testid="immich-send"
                className="btn-secondary flex items-center gap-2"
                disabled={sending || sent !== null}
                onClick={send}
              >
                {sending ? <Loader2 size={16} className="animate-spin" /> : <CloudUpload size={16} />}
                Add to Immich
              </button>
              <span data-testid="immich-sent">
                {sent ??
                  `Adds the colorized picture to the album "${immich.album}" as a new picture. Nothing in Immich is replaced.`}
              </span>
              {sendError && (
                <span role="alert" className="text-red-200">
                  {sendError}
                </span>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
