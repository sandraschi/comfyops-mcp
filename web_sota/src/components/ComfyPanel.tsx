import { useCallback, useEffect, useRef, useState } from "react";
import { Download, ExternalLink, Play, RotateCw, Loader2 } from "lucide-react";
import {
  getComfyStatus,
  installComfy,
  restartComfy,
  startComfy,
  type ComfyAction,
  type ComfyStatus,
} from "@/lib/api";

interface ComfyPanelProps {
  /** Called after ComfyUI was started, restarted or installed, so the page can reload its numbers. */
  onChanged: () => void;
  onNavigate: (page: string) => void;
}

type Busy = "start" | "restart" | "install" | null;

/** ComfyUI state with the one action that fits it: install, start or restart. */
export default function ComfyPanel({ onChanged, onNavigate }: ComfyPanelProps) {
  const [status, setStatus] = useState<ComfyStatus | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [result, setResult] = useState<ComfyAction | null>(null);
  const [confirmInstall, setConfirmInstall] = useState(false);
  const taskWasRunning = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const next = await getComfyStatus();
      setStatus(next);
      setUnreachable(false);
      return next;
    } catch {
      setUnreachable(true);
      return null;
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // While an install runs in the background, follow it.
  const taskRunning = status?.task?.state === "running";
  useEffect(() => {
    if (taskRunning) {
      taskWasRunning.current = true;
      const timer = setInterval(refresh, 3000);
      return () => clearInterval(timer);
    }
    if (taskWasRunning.current) {
      taskWasRunning.current = false;
      // Replace "install started" with how it ended.
      setResult(status?.task?.state === "succeeded" ? { ok: true, message: "ComfyUI is installed." } : null);
      onChanged();
    }
  }, [taskRunning, status, refresh, onChanged]);

  async function run(kind: Exclude<Busy, null>, action: () => Promise<ComfyAction>) {
    setBusy(kind);
    setResult(null);
    try {
      setResult(await action());
    } catch (err) {
      setResult({ ok: false, error: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(null);
      setConfirmInstall(false);
      await refresh();
      onChanged();
    }
  }

  if (unreachable) {
    return (
      <div data-testid="comfy-panel" className="glass-card p-6 mb-8 border-red-500/60">
        <h3 className="text-lg font-semibold text-red-200">The comfyops backend does not answer</h3>
        <p className="text-sm text-zinc-300 mt-1">
          This page cannot see or control ComfyUI without it. Run <code className="text-zinc-100">start.ps1</code> in
          the repo, then reload.
        </p>
        <button type="button" onClick={refresh} className="btn-secondary mt-4">
          Try again
        </button>
      </div>
    );
  }

  if (!status) {
    return (
      <div data-testid="comfy-panel" className="glass-card p-6 mb-8 text-zinc-400 flex items-center gap-2">
        <Loader2 className="w-4 h-4 animate-spin" /> Checking ComfyUI...
      </div>
    );
  }

  const { install, running, task } = status;
  const needsInstall = !install.installed || install.usable === false;
  const state = taskRunning ? "installing" : needsInstall ? "missing" : running ? "running" : "stopped";

  const headline = {
    installing: `${task?.operation === "update" ? "Updating" : "Installing"} ComfyUI...`,
    missing: install.installed ? "ComfyUI is incomplete" : "ComfyUI is not installed",
    stopped: "ComfyUI is installed but not running",
    running: "ComfyUI is running",
  }[state];

  const detail = {
    installing: `${task?.seconds ?? 0} s so far. This page follows it; you can leave and come back.`,
    missing: install.installed
      ? `${install.dir} has no Python environment. Installing again repairs it and deletes nothing.`
      : `Nothing at ${install.dir}.`,
    stopped: `Version ${install.version ?? "unknown"} in ${install.dir}.`,
    running: `Version ${status.running_version ?? install.version ?? "unknown"} at ${status.url}${
      status.pid ? `, process ${status.pid}` : ""
    }.`,
  }[state];

  const tone = {
    installing: "border-amber-500/60",
    missing: "border-red-500/70",
    stopped: "border-amber-500/60",
    running: "border-green-500/50",
  }[state];

  return (
    <div data-testid="comfy-panel" data-state={state} className={`glass-card p-6 mb-8 ${tone}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h3 className="text-lg font-semibold text-zinc-100">{headline}</h3>
          <p className="text-sm text-zinc-300 mt-1 break-words">{detail}</p>
        </div>

        <div className="flex flex-wrap gap-3">
          {state === "missing" && !confirmInstall && (
            <button
              type="button"
              data-testid="comfy-install"
              className="btn-primary flex items-center gap-2"
              onClick={() => setConfirmInstall(true)}
            >
              <Download size={16} />
              Download and install ComfyUI
            </button>
          )}
          {state === "stopped" && (
            <button
              type="button"
              data-testid="comfy-start"
              className="btn-primary flex items-center gap-2"
              disabled={busy !== null}
              onClick={() => run("start", startComfy)}
            >
              {busy === "start" ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />}
              {busy === "start" ? "Starting..." : "Start ComfyUI"}
            </button>
          )}
          {state === "running" && status.url && (
            <a
              data-testid="comfy-open"
              href={status.url}
              target="_blank"
              rel="noreferrer"
              className="btn-primary flex items-center gap-2"
            >
              <ExternalLink size={16} />
              Open ComfyUI
            </a>
          )}
          {state === "running" && (
            <button
              type="button"
              data-testid="comfy-restart"
              className="btn-secondary flex items-center gap-2"
              disabled={busy !== null}
              onClick={() => run("restart", () => restartComfy(false))}
            >
              {busy === "restart" ? <Loader2 size={16} className="animate-spin" /> : <RotateCw size={16} />}
              {busy === "restart" ? "Restarting..." : "Restart ComfyUI"}
            </button>
          )}
          {state === "installing" && <Loader2 className="w-6 h-6 text-amber-400 animate-spin" />}
        </div>
      </div>

      {busy === "start" || busy === "restart" ? (
        <p className="text-sm text-zinc-400 mt-3">Loading ComfyUI usually takes 20 to 60 seconds.</p>
      ) : null}

      {state === "missing" && confirmInstall && (
        <div data-testid="comfy-install-confirm" className="mt-4 rounded-lg border border-zinc-700 bg-zinc-950/60 p-4">
          <p className="text-sm text-zinc-200">
            This downloads ComfyUI from GitHub into <code className="text-zinc-100">{install.dir}</code> and installs
            PyTorch for it: several GB, and it can take 10 minutes or more. It needs <code>git</code> and{" "}
            <code>uv</code>. No models are downloaded.
          </p>
          <div className="flex flex-wrap gap-3 mt-3">
            <button
              type="button"
              data-testid="comfy-install-confirm-yes"
              className="btn-primary flex items-center gap-2"
              disabled={busy !== null}
              onClick={() => run("install", installComfy)}
            >
              {busy === "install" ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
              Install now
            </button>
            <button type="button" className="btn-secondary" onClick={() => setConfirmInstall(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {state === "missing" && status.other_installs && status.other_installs.length > 0 && (
        <p className="text-sm text-zinc-300 mt-3">
          A ComfyUI was found at <code className="text-zinc-100">{status.other_installs[0]}</code>. To use that one
          instead of installing, set <code className="text-zinc-100">COMFYOPS_COMFYUI_DIR</code> to it in{" "}
          <code className="text-zinc-100">.env</code> and restart comfyops.
        </p>
      )}

      {result && !result.ok && (
        <div data-testid="comfy-error" className="mt-4 rounded-lg border border-red-500/70 bg-red-950/50 p-4">
          <p className="text-sm font-semibold text-red-100">{result.error ?? "That did not work."}</p>
          {result.suggestions?.map((s) => (
            <p key={s} className="text-sm text-red-200 mt-1 font-mono break-words">
              {s}
            </p>
          ))}
          {result.error_type === "busy" && state === "running" && (
            <button
              type="button"
              data-testid="comfy-restart-force"
              className="btn-secondary mt-3"
              disabled={busy !== null}
              onClick={() => run("restart", () => restartComfy(true))}
            >
              Restart anyway and drop those jobs
            </button>
          )}
          {result.log_tail && <LogTail lines={result.log_tail} />}
        </div>
      )}
      {result?.ok && result.message && state !== "installing" && (
        <p data-testid="comfy-result" className="text-sm text-green-300 mt-3">
          {result.message}
        </p>
      )}

      {task && task.state !== "succeeded" && task.output_tail && task.output_tail.length > 0 && (
        <div className="mt-4">
          {task.state === "failed" && (
            <p className="text-sm font-semibold text-red-200">
              The last {task.operation} failed (exit code {task.exit_code}). Its last lines:
            </p>
          )}
          <LogTail lines={task.output_tail} />
        </div>
      )}

      {state !== "running" && (
        <div data-testid="onboarding-cue" className="mt-4 text-sm text-zinc-400">
          Generation is blocked until ComfyUI runs. The folder and the models folder are set by{" "}
          <code className="text-zinc-200">COMFYOPS_COMFYUI_DIR</code> and{" "}
          <code className="text-zinc-200">COMFYOPS_MODELS_DIR</code> in <code className="text-zinc-200">.env</code>;
          the script behind the install button is <code className="text-zinc-200">scripts\install-comfyui.ps1</code>.{" "}
          <button
            type="button"
            data-testid="onboarding-cta-help"
            onClick={() => onNavigate("help")}
            className="underline text-amber-400 hover:text-amber-300"
          >
            Open onboarding Help
          </button>
        </div>
      )}
    </div>
  );
}

function LogTail({ lines }: { lines: string[] }) {
  return (
    <pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-black/60 p-3 text-xs text-zinc-200 whitespace-pre-wrap break-words">
      {lines.join("\n")}
    </pre>
  );
}
