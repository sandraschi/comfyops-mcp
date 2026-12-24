import { useEffect, useRef, useState } from "react";
import {
  ACESFilmicToneMapping,
  Box3,
  type Material,
  Mesh,
  type Object3D,
  PerspectiveCamera,
  PMREMGenerator,
  Scene,
  type Texture,
  Vector3,
  WebGLRenderer,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

interface Loaded {
  triangles: number;
  textures: number;
}

function release(root: Object3D) {
  root.traverse((node) => {
    if (!(node instanceof Mesh)) return;
    node.geometry.dispose();
    const materials: Material[] = Array.isArray(node.material) ? node.material : [node.material];
    for (const material of materials) {
      for (const value of Object.values(material)) {
        if (value && typeof value === "object" && (value as Texture).isTexture) (value as Texture).dispose();
      }
      material.dispose();
    }
  });
}

/** A GLB on a turntable: drag to turn, wheel to zoom, right-drag to move. */
export default function ModelViewer({ url, bytes }: { url: string; bytes: number }) {
  const holder = useRef<HTMLDivElement>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const homeRef = useRef<(() => void) | null>(null);
  const [percent, setPercent] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [turning, setTurning] = useState(true);

  useEffect(() => {
    const box = holder.current;
    if (!box) return;
    let alive = true;
    let model: Object3D | null = null;

    const renderer = new WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.2;
    // setSize(.., false) sizes only the drawing buffer; the element itself must fill the box.
    renderer.domElement.style.cssText = "display:block;width:100%;height:100%";
    box.appendChild(renderer.domElement);

    const scene = new Scene();
    // The materials are fully metallic-roughness: without surroundings to reflect they render black.
    const pmrem = new PMREMGenerator(renderer);
    const surroundings = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = surroundings.texture;

    const camera = new PerspectiveCamera(35, 1, 0.01, 100);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 1.5;
    controlsRef.current = controls;

    const fit = () => {
      const { clientWidth: w, clientHeight: h } = box;
      if (!w || !h) return;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    const watcher = new ResizeObserver(fit);
    watcher.observe(box);
    fit();

    renderer.setAnimationLoop(() => {
      controls.update();
      renderer.render(scene, camera);
    });

    new GLTFLoader().load(
      url,
      (gltf) => {
        if (!alive) {
          release(gltf.scene);
          return;
        }
        model = gltf.scene;
        const bounds = new Box3().setFromObject(model);
        const size = bounds.getSize(new Vector3());
        const centre = bounds.getCenter(new Vector3());
        model.position.sub(centre);
        scene.add(model);

        const reach = Math.max(size.x, size.y, size.z) || 1;
        const distance = (reach / 2 / Math.tan((camera.fov * Math.PI) / 360)) * 1.5;
        camera.near = distance / 100;
        camera.far = distance * 100;
        camera.updateProjectionMatrix();
        homeRef.current = () => {
          camera.position.set(distance * 0.6, distance * 0.25, distance * 0.8);
          controls.target.set(0, 0, 0);
          controls.update();
        };
        homeRef.current();

        let triangles = 0;
        const textures = new Set<string>();
        model.traverse((node) => {
          if (!(node instanceof Mesh)) return;
          const geometry = node.geometry;
          triangles += (geometry.index ? geometry.index.count : geometry.attributes.position.count) / 3;
          const materials: Material[] = Array.isArray(node.material) ? node.material : [node.material];
          for (const material of materials) {
            for (const value of Object.values(material)) {
              if (value && typeof value === "object" && (value as Texture).isTexture) textures.add((value as Texture).uuid);
            }
          }
        });
        setLoaded({ triangles: Math.round(triangles), textures: textures.size });
      },
      (progress) => {
        const total = progress.total || bytes;
        if (alive && total) setPercent(Math.min(99, Math.round((progress.loaded / total) * 100)));
      },
      (err) => {
        if (alive) setError(err instanceof Error ? err.message : "The model file could not be read.");
      },
    );

    return () => {
      alive = false;
      watcher.disconnect();
      renderer.setAnimationLoop(null);
      controls.dispose();
      if (model) release(model);
      surroundings.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      controlsRef.current = null;
      homeRef.current = null;
    };
  }, [url, bytes]);

  useEffect(() => {
    if (controlsRef.current) controlsRef.current.autoRotate = turning;
  }, [turning]);

  return (
    <div data-testid="model-viewer" className="relative h-full w-full overflow-hidden">
      <div ref={holder} className="h-full w-full cursor-grab active:cursor-grabbing" />
      {!loaded && !error && (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3">
          <div className="h-1.5 w-48 overflow-hidden rounded-full bg-zinc-800">
            <div className="h-full bg-amber-500 transition-all" style={{ width: `${percent}%` }} />
          </div>
          <p className="text-sm text-zinc-300">Loading the model, {percent}%</p>
        </div>
      )}
      {error && (
        <p role="alert" className="absolute inset-0 flex items-center justify-center p-6 text-center text-red-200">
          {error}
        </p>
      )}
      {loaded && (
        <div className="absolute inset-x-0 bottom-0 flex flex-wrap items-center justify-between gap-2 bg-zinc-950/70 px-3 py-2 text-xs text-zinc-200">
          <span data-testid="model-facts">
            {loaded.triangles.toLocaleString("en-US")} triangles, {loaded.textures} texture maps
          </span>
          <span className="flex gap-2">
            <button type="button" className="rounded bg-zinc-800 px-2 py-1 hover:bg-zinc-700" onClick={() => setTurning((v) => !v)}>
              {turning ? "Stop turning" : "Turn"}
            </button>
            <button type="button" className="rounded bg-zinc-800 px-2 py-1 hover:bg-zinc-700" onClick={() => homeRef.current?.()}>
              Reset view
            </button>
          </span>
        </div>
      )}
    </div>
  );
}
