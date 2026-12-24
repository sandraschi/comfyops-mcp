import { ArrowLeft, Box, Clapperboard, FileQuestion, FolderPlus, Music, Plus, Trash2, X } from "lucide-react";
import { type FormEvent, lazy, Suspense, useCallback, useEffect, useState } from "react";
import {
  addFrame,
  createProject,
  deleteProject,
  type Frame,
  fileUrl,
  getProject,
  listProjects,
  listUnfiled,
  type Project,
  removeFrame,
  type ShownFile,
  updateProject,
} from "@/lib/projects-api";

import StartHere from "@/components/StartHere";

// three.js is large; it is fetched only when someone opens a 3D model.
const ModelViewer = lazy(() => import("@/components/ModelViewer"));

const megabytes = (bytes: number) => `${(bytes / 1048576).toFixed(bytes < 10485760 ? 1 : 0)} MB`;
const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
const message = (err: unknown) => (err instanceof Error ? err.message : String(err));

/** Projects: each one a storyboard of what was made in it, in the order it was made. */
export default function Projects({ onNavigate }: { onNavigate: (page: string) => void }) {
  const [open, setOpen] = useState<number | null>(null);
  return open === null ? (
    <Shelf onOpen={setOpen} onNavigate={onNavigate} />
  ) : (
    <Storyboard id={open} onBack={() => setOpen(null)} />
  );
}

function Shelf({ onOpen, onNavigate }: { onOpen: (id: number) => void; onNavigate: (page: string) => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [unfiled, setUnfiled] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const refresh = useCallback(async () => {
    try {
      const reply = await listProjects();
      setProjects(reply.projects);
      setUnfiled(reply.unfiled_generations);
    } catch (err) {
      setError(message(err));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function create(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const made = await createProject(name, description);
      onOpen(made.id);
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <div data-testid="projects-page" className="page-container space-y-6">
      <form onSubmit={create} className="glass-card flex flex-wrap items-end gap-3 p-5">
        <label className="flex min-w-48 flex-1 flex-col gap-1 text-sm text-zinc-300">
          New project
          <input
            data-testid="project-name"
            className="input-field"
            placeholder="Name, e.g. Fox short"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="flex min-w-64 flex-[2] flex-col gap-1 text-sm text-zinc-300">
          What it is about (optional)
          <input className="input-field" value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <button type="submit" data-testid="project-create" className="btn-primary flex items-center gap-2" disabled={!name.trim()}>
          <FolderPlus size={16} />
          Create
        </button>
      </form>

      {error && (
        <p role="alert" className="rounded-lg border border-red-500 p-4 text-red-100">
          {error}
        </p>
      )}
      {!projects && !error && <p className="text-zinc-300">Loading projects...</p>}
      {projects && (
        <StartHere empty={projects.length === 0 && unfiled === 0} onChanged={refresh} onNavigate={onNavigate} />
      )}
      {projects?.length === 0 && (
        <p className="glass-card p-6 text-zinc-300">
          No projects yet. A project keeps the pictures, videos and 3D models of one piece of work together, in the order
          they were made. {unfiled > 0 && `${unfiled} generations in the library are not in any project.`}
        </p>
      )}

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        {projects?.map((project) => (
          <button
            type="button"
            key={project.id}
            data-testid={`project-card-${project.id}`}
            onClick={() => onOpen(project.id)}
            className="glass-card-hover group overflow-hidden text-left"
          >
            <div className="aspect-video bg-zinc-900">
              {project.cover ? (
                <img
                  src={fileUrl(project.cover)}
                  alt=""
                  loading="lazy"
                  className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                />
              ) : (
                <div className="flex h-full items-center justify-center text-zinc-600">
                  <Clapperboard size={40} />
                </div>
              )}
            </div>
            <div className="p-4">
              <h2 className="text-lg font-semibold text-zinc-100">{project.name}</h2>
              {project.description && <p className="mt-1 line-clamp-2 text-sm text-zinc-300">{project.description}</p>}
              <p className="mt-2 text-xs text-zinc-400">
                {project.generations} {project.generations === 1 ? "generation" : "generations"}
                {project.last_generation_at && `, last on ${when(project.last_generation_at)}`}
              </p>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

function Storyboard({ id, onBack }: { id: number; onBack: () => void }) {
  const [project, setProject] = useState<Project | null>(null);
  const [frames, setFrames] = useState<Frame[]>([]);
  const [loose, setLoose] = useState<Frame[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const refresh = useCallback(async () => {
    try {
      const reply = await getProject(id);
      setProject(reply.project);
      setFrames(reply.frames);
      setName(reply.project.name);
      setDescription(reply.project.description);
    } catch (err) {
      setError(message(err));
    }
  }, [id]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function act(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(message(err));
    }
    await refresh();
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    await act(() => updateProject(id, name, description));
    setEditing(false);
  }

  async function remove() {
    setError(null);
    try {
      await deleteProject(id);
      onBack();
    } catch (err) {
      setError(message(err));
    }
  }

  async function showLoose() {
    try {
      setLoose(await listUnfiled());
    } catch (err) {
      setError(message(err));
    }
  }

  if (!project) {
    return (
      <div data-testid="storyboard" className="page-container text-zinc-300">
        {error ?? "Loading the project..."}
      </div>
    );
  }

  return (
    <div data-testid="storyboard" className="page-container space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          <button type="button" data-testid="projects-back" onClick={onBack} className="btn-secondary !px-3" aria-label="All projects">
            <ArrowLeft size={18} />
          </button>
          {editing ? (
            <form onSubmit={save} className="flex flex-wrap items-center gap-2">
              <input className="input-field" aria-label="Name" value={name} onChange={(e) => setName(e.target.value)} />
              <input
                className="input-field w-96 max-w-full"
                aria-label="Description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
              <button type="submit" className="btn-primary" disabled={!name.trim()}>
                Save
              </button>
              <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>
                Cancel
              </button>
            </form>
          ) : (
            <div className="min-w-0">
              <h2 className="text-2xl font-semibold text-zinc-100">{project.name}</h2>
              {project.description && <p className="mt-1 text-zinc-300">{project.description}</p>}
              <p className="mt-1 text-xs text-zinc-400">
                {frames.length} {frames.length === 1 ? "step" : "steps"}, started {when(project.created_at)}
              </p>
            </div>
          )}
        </div>
        {!editing && (
          <div className="flex gap-2">
            <button type="button" className="btn-secondary" onClick={() => setEditing(true)}>
              Rename
            </button>
            {confirmDelete ? (
              <>
                <button type="button" data-testid="project-delete-yes" className="btn-primary !bg-red-700 hover:!bg-red-600" onClick={remove}>
                  Delete the project, keep its files
                </button>
                <button type="button" className="btn-secondary" onClick={() => setConfirmDelete(false)}>
                  Cancel
                </button>
              </>
            ) : (
              <button type="button" data-testid="project-delete" className="btn-secondary flex items-center gap-2" onClick={() => setConfirmDelete(true)}>
                <Trash2 size={16} />
                Delete
              </button>
            )}
          </div>
        )}
      </div>

      {error && (
        <p role="alert" className="rounded-lg border border-red-500 p-4 text-red-100">
          {error}
        </p>
      )}

      {frames.length === 0 && (
        <p className="glass-card p-6 text-zinc-300">
          Nothing in this project yet. Add generations from the library below, or pass{" "}
          <code className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-sm">project="{project.name}"</code> to
          comfy_generate.
        </p>
      )}

      <ol className="grid gap-6 lg:grid-cols-2 2xl:grid-cols-3">
        {frames.map((frame, index) => (
          <li key={frame.job_id} data-testid={`frame-${index + 1}`} className="glass-card overflow-hidden">
            <FrameMedia frame={frame} />
            <div className="space-y-2 p-4">
              <div className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-amber-600 text-white">
                    {index + 1}
                  </span>
                  {frame.workflow_id}
                </span>
                <button
                  type="button"
                  className="rounded p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white"
                  title="Take out of this project (the files stay)"
                  aria-label={`Take step ${index + 1} out of this project`}
                  onClick={() => act(() => removeFrame(id, frame.job_id))}
                >
                  <X size={16} />
                </button>
              </div>
              {frame.prompt && <p className="text-sm text-zinc-200">{frame.prompt}</p>}
              <p className="font-mono text-xs text-zinc-400">
                {frame.seed !== null && `seed ${frame.seed}, `}
                {when(frame.created_at)}
              </p>
              {frame.files_missing > 0 && (
                <p className="text-xs text-amber-200">
                  {frame.files_missing} {frame.files_missing === 1 ? "file is" : "files are"} no longer on disk.
                </p>
              )}
            </div>
          </li>
        ))}
      </ol>

      <section className="glass-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold text-zinc-100">Add from the library</h3>
          {loose === null && (
            <button type="button" data-testid="show-unfiled" className="btn-secondary flex items-center gap-2" onClick={showLoose}>
              <Plus size={16} />
              Show generations that are in no project
            </button>
          )}
        </div>
        {loose?.length === 0 && <p className="mt-3 text-sm text-zinc-300">Every generation is already in a project.</p>}
        {loose && loose.length > 0 && (
          <ul className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {loose.map((frame) => (
              <li key={frame.job_id} className="overflow-hidden rounded-lg border border-zinc-800 bg-zinc-900">
                <Thumb file={frame.files[0]} />
                <div className="space-y-2 p-2">
                  <p className="line-clamp-2 text-xs text-zinc-300">{frame.prompt || frame.workflow_id}</p>
                  <button
                    type="button"
                    className="w-full rounded bg-zinc-800 px-2 py-1 text-xs text-zinc-100 hover:bg-amber-600"
                    onClick={async () => {
                      await act(() => addFrame(id, frame.job_id));
                      await showLoose();
                    }}
                  >
                    Add to this project
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

const KIND_ICON = { model: Box, audio: Music, file: FileQuestion, image: FileQuestion, video: Clapperboard };

function Thumb({ file }: { file?: ShownFile }) {
  if (file?.kind === "image") return <img src={fileUrl(file)} alt="" loading="lazy" className="aspect-square w-full object-cover" />;
  if (file?.kind === "video") return <video src={fileUrl(file)} muted preload="metadata" className="aspect-square w-full object-cover" />;
  const Icon = KIND_ICON[file?.kind ?? "file"];
  return (
    <div className="flex aspect-square w-full flex-col items-center justify-center gap-1 text-zinc-500">
      <Icon size={28} />
      <span className="text-xs">{file ? file.filename : "no file on disk"}</span>
    </div>
  );
}

/** The main file of a step, shown as what it is. */
function FrameMedia({ frame }: { frame: Frame }) {
  const [show3d, setShow3d] = useState(false);
  const file = frame.files.find((f) => f.kind !== "file") ?? frame.files[0];
  const box = "aspect-square w-full bg-zinc-950";

  if (!file) {
    return <div className={`${box} flex items-center justify-center text-sm text-zinc-500`}>No file of this step is on disk.</div>;
  }
  if (file.kind === "image") {
    return (
      <a href={fileUrl(file)} target="_blank" rel="noreferrer">
        <img src={fileUrl(file)} alt={frame.prompt} loading="lazy" className={`${box} object-contain`} />
      </a>
    );
  }
  if (file.kind === "video") {
    // biome-ignore lint/a11y/useMediaCaption: generated clips have no captions
    return <video src={fileUrl(file)} controls loop playsInline preload="metadata" className={`${box} object-contain`} />;
  }
  if (file.kind === "audio") {
    return (
      <div className={`${box} flex flex-col items-center justify-center gap-4 p-6`}>
        <Music size={40} className="text-zinc-500" />
        {/* biome-ignore lint/a11y/useMediaCaption: generated audio has no captions */}
        <audio src={fileUrl(file)} controls className="w-full" />
      </div>
    );
  }
  if (file.kind === "model") {
    return (
      <div className={box}>
        {show3d ? (
          <Suspense fallback={<p className="flex h-full items-center justify-center text-sm text-zinc-300">Loading the viewer...</p>}>
            <ModelViewer url={fileUrl(file)} bytes={file.bytes} />
          </Suspense>
        ) : (
          <button
            type="button"
            data-testid="open-3d"
            onClick={() => setShow3d(true)}
            className="group flex h-full w-full flex-col items-center justify-center gap-3 bg-gradient-to-br from-zinc-900 to-zinc-950 text-zinc-300 hover:text-white"
          >
            <Box size={56} className="text-amber-500 transition-transform duration-300 group-hover:scale-110" />
            <span className="font-medium">Open the 3D model</span>
            <span className="text-xs text-zinc-400">
              {file.filename}, {megabytes(file.bytes)}
            </span>
          </button>
        )}
      </div>
    );
  }
  return (
    <a href={fileUrl(file)} target="_blank" rel="noreferrer" className={`${box} flex items-center justify-center text-sm text-amber-300 underline`}>
      {file.filename}, {megabytes(file.bytes)}
    </a>
  );
}
