import { Loader2, Search } from "lucide-react";
import { type FormEvent, useState } from "react";
import { type ImmichPhoto, type ImmichStatus, immichSearch, immichThumbnailUrl } from "@/lib/immich-api";

interface Props {
  status: ImmichStatus | null;
  selected: string | null;
  onPick: (photo: ImmichPhoto) => void;
}

/** Find a photograph in Immich and pick it. Says why when Immich cannot be reached. */
export default function ImmichPicker({ status, selected, onPick }: Props) {
  const [query, setQuery] = useState("old black and white photograph");
  const [photos, setPhotos] = useState<ImmichPhoto[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setPhotos(await immichSearch(query));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  if (!status) return null;
  if (!status.ok) {
    return (
      <p data-testid="immich-off" className="text-sm text-zinc-300">
        Photographs from Immich are not available: {status.error}
      </p>
    );
  }
  return (
    <div data-testid="immich-picker" className="space-y-3 border-zinc-700 border-t pt-4">
      <form className="flex flex-wrap items-end gap-3" onSubmit={search}>
        <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm text-zinc-300">
          Or find one in Immich
          <input
            data-testid="immich-query"
            className="input-field"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <button
          type="submit"
          data-testid="immich-search"
          className="btn-secondary flex items-center gap-2"
          disabled={busy || !query.trim()}
        >
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Search size={16} />}
          Search Immich
        </button>
      </form>
      {error && (
        <p role="alert" className="text-red-200">
          {error}
        </p>
      )}
      {photos?.length === 0 && <p className="text-zinc-300">Immich found no photograph for that.</p>}
      {photos && photos.length > 0 && (
        <div data-testid="immich-results" className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6">
          {photos.map((photo) => (
            <button
              type="button"
              key={photo.id}
              title={photo.filename}
              aria-pressed={selected === photo.id}
              onClick={() => onPick(photo)}
              className={`overflow-hidden rounded-md border-2 text-left ${
                selected === photo.id ? "border-amber-400" : "border-zinc-700 hover:border-zinc-400"
              }`}
            >
              <img
                src={immichThumbnailUrl(photo.id)}
                alt={photo.filename}
                loading="lazy"
                className="aspect-square w-full object-cover"
              />
              <span className="block truncate px-1.5 py-1 text-xs text-zinc-200">{photo.filename}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
