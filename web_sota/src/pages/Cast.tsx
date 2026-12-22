import { Check, Loader2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  type Budget,
  type Character,
  checkKey,
  getBudget,
  listCast,
  makeCandidates,
  pictureUrl,
  pickVariant,
  type Reply,
  saveKey,
  setLimit,
} from "@/lib/studio-api";

/** Characters for animation: buy one round of candidates, look, pick the one everything else is drawn from. */
export default function Cast() {
  const [cast, setCast] = useState<Character[] | null>(null);
  const [budget, setBudget] = useState<Budget | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [people, money] = await Promise.all([listCast(), getBudget()]);
      setCast(people);
      setBudget(money);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const running = cast?.some((c) => c.round?.state === "running") ?? false;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [running, refresh]);

  if (!cast || !budget) {
    return (
      <div data-testid="cast-page" className="page-container text-zinc-300">
        {error ?? "Loading the cast..."}
      </div>
    );
  }

  return (
    <div data-testid="cast-page" className="page-container space-y-6">
      <Money budget={budget} onChanged={refresh} />
      {error && (
        <p role="alert" className="rounded-lg border border-red-500 p-4 text-red-100">
          {error}
        </p>
      )}
      {cast.length === 0 && (
        <p className="text-zinc-200">
          No characters yet. Ask your assistant to write a brief with <code>comfy_cast</code>.
        </p>
      )}
      {cast.map((c) => (
        <Person key={c.slug} person={c} budget={budget} onChanged={refresh} onError={setError} />
      ))}
    </div>
  );
}

function Money({ budget, onChanged }: { budget: Budget; onChanged: () => Promise<void> }) {
  const [limit, setLimitText] = useState(String(budget.limit_usd));
  const [key, setKey] = useState("");
  const [keyState, setKeyState] = useState<Reply | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    checkKey()
      .then(setKeyState)
      .catch(() => setKeyState(null));
  }, []);

  return (
    <section className="glass-card p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl font-semibold text-zinc-100">Spending</h2>
        <p data-testid="cast-budget" className="text-lg text-zinc-100">
          ${budget.spent_usd.toFixed(2)} of ${budget.limit_usd.toFixed(2)} used
        </p>
      </div>
      <form
        className="mt-4 flex flex-wrap items-center gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          await setLimit(Number(limit));
          await onChanged();
        }}
      >
        <label className="text-zinc-200" htmlFor="cast-limit">
          Never spend more than, in dollars
        </label>
        <input
          id="cast-limit"
          type="number"
          min="0"
          max="100"
          step="0.5"
          className="input-field w-28"
          value={limit}
          onChange={(e) => setLimitText(e.target.value)}
        />
        <button type="submit" className="btn-secondary">
          Set limit
        </button>
      </form>

      {keyState && !keyState.ok && (
        <form
          data-testid="cast-key"
          className="mt-5 rounded-lg border border-amber-500 p-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setSaving(true);
            try {
              setKeyState(await saveKey(key));
              setKey("");
              await onChanged();
            } finally {
              setSaving(false);
            }
          }}
        >
          <p className="text-zinc-100">{keyState.error}</p>
          <p className="mt-1 text-sm text-zinc-300">
            Make a key at{" "}
            <a className="underline text-amber-300" href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">
              aistudio.google.com/apikey
            </a>{" "}
            in a project with billing switched on. It is stored only in the .env file on this PC.
          </p>
          <div className="mt-3 flex flex-wrap gap-3">
            <input
              type="password"
              autoComplete="off"
              aria-label="Gemini API key"
              className="input-field w-80"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
            <button type="submit" className="btn-primary flex items-center gap-2" disabled={saving || !key.trim()}>
              {saving && <Loader2 size={16} className="animate-spin" />}
              Check and save
            </button>
          </div>
        </form>
      )}
      {keyState?.ok && <p className="mt-4 text-sm text-green-200">{keyState.message}</p>}
    </section>
  );
}

interface PersonProps {
  person: Character;
  budget: Budget;
  onChanged: () => Promise<void>;
  onError: (text: string | null) => void;
}

function Person({ person, budget, onChanged, onError }: PersonProps) {
  const [asking, setAsking] = useState(false);
  const [large, setLarge] = useState<string | null>(null);
  const running = person.round?.state === "running";
  const failed = person.round?.results.filter((r) => !r.ok) ?? [];
  const affordable = person.cost_of_missing_usd <= budget.left_usd;

  async function act(action: () => Promise<Reply>) {
    onError(null);
    try {
      const reply = await action();
      if (!reply.ok) onError(reply.error ?? "That did not work.");
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    }
    setAsking(false);
    await onChanged();
  }

  return (
    <section className="glass-card p-6" data-testid={`cast-${person.slug}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-3xl">
          <h2 className="text-xl font-semibold text-zinc-100">{person.name}</h2>
          <p className="mt-1 text-sm text-zinc-300">{person.about}</p>
        </div>
        {person.missing > 0 && !asking && (
          <button
            type="button"
            data-testid="cast-buy"
            className="btn-primary flex items-center gap-2"
            disabled={running || !affordable}
            onClick={() => setAsking(true)}
          >
            {running && <Loader2 size={16} className="animate-spin" />}
            {running
              ? `Drawing, ${person.round?.results.length} of ${person.round?.total} back`
              : `Draw ${person.missing} pictures...`}
          </button>
        )}
      </div>
      {!affordable && !running && (
        <p className="mt-3 text-sm text-amber-200">
          This round can cost up to ${person.cost_of_missing_usd.toFixed(2)}; ${budget.left_usd.toFixed(2)} is left.
        </p>
      )}
      {asking && (
        <div data-testid="cast-confirm" className="mt-4 rounded-lg border border-amber-500 bg-zinc-950 p-4">
          <p className="text-zinc-100">
            Buy {person.missing} pictures from Google for at most ${person.cost_of_missing_usd.toFixed(2)}?
          </p>
          <div className="mt-3 flex gap-3">
            <button type="button" className="btn-primary" onClick={() => act(() => makeCandidates(person.slug))}>
              Buy them
            </button>
            <button type="button" className="btn-secondary" onClick={() => setAsking(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {failed.length > 0 && !running && (
        <p className="mt-3 text-sm text-red-200">
          {failed.length} did not arrive: {failed[0].error}
        </p>
      )}

      <div className="mt-6 grid grid-cols-1 md:grid-cols-2 gap-5">
        {person.variants.map((v) => (
          <figure
            key={v.id}
            className={`rounded-lg border-2 p-3 ${person.picked === v.id ? "border-green-500" : "border-zinc-700"}`}
          >
            {v.picture ? (
              <button type="button" className="block w-full" onClick={() => setLarge(v.id)} title="Show large">
                <img src={pictureUrl(person.slug, v.picture)} alt={v.title} loading="lazy" className="w-full rounded" />
              </button>
            ) : (
              <p className="rounded bg-zinc-800 p-4 text-sm text-zinc-200">{v.look}</p>
            )}
            <figcaption className="mt-3 flex items-center justify-between gap-3">
              <span className="font-medium text-zinc-100">
                {v.id.toUpperCase()}. {v.title}
              </span>
              {v.picture &&
                (person.picked === v.id ? (
                  <span className="flex items-center gap-1 text-green-200">
                    <Check size={16} /> Master
                  </span>
                ) : (
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => act(() => pickVariant(person.slug, v.id))}
                  >
                    Pick her
                  </button>
                ))}
            </figcaption>
          </figure>
        ))}
      </div>

      {large && (
        <button
          type="button"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-4"
          onClick={() => setLarge(null)}
          aria-label="Close the large picture"
        >
          <img
            src={pictureUrl(person.slug, `candidates/${large}.png`)}
            alt={large}
            className="max-h-full max-w-full object-contain"
          />
        </button>
      )}
    </section>
  );
}
