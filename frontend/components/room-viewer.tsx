"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { Box, Eye, Grid3X3, Maximize2, RotateCcw, ScanLine } from "lucide-react";

type View = "perspective" | "front" | "top";

type ModelBounds = {
  height: number;
  width: number;
  depth: number;
};

type EstimatedEnvelope = {
  center: number[];
  size: number[];
  disclaimer?: string;
};

type SpatialFrame = {
  applied: boolean;
  disclaimer?: string;
};

type Renderable = THREE.Object3D & {
  geometry?: THREE.BufferGeometry;
  material?: THREE.Material | THREE.Material[];
};

type ViewerRuntime = {
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  renderer: THREE.WebGLRenderer;
  controls: OrbitControls;
  model: THREE.Object3D | null;
  modelBounds: ModelBounds;
  estimatedEnvelope: THREE.Group | null;
  ground: THREE.Group | null;
};

const emptyBounds: ModelBounds = { height: 0, width: 0, depth: 0 };

function disposeObject(object: THREE.Object3D) {
  object.traverse((child) => {
    const renderable = child as Renderable;
    renderable.geometry?.dispose();
    if (Array.isArray(renderable.material)) renderable.material.forEach((material) => material.dispose());
    else renderable.material?.dispose();
  });
}

function applyWireframe(model: THREE.Object3D, wireframe: boolean) {
  model.traverse((child) => {
    const material = (child as Renderable).material;
    const materials = Array.isArray(material) ? material : material ? [material] : [];
    materials.forEach((item) => {
      if ("wireframe" in item) {
        (item as THREE.MeshBasicMaterial).wireframe = wireframe;
        item.needsUpdate = true;
      }
    });
  });
}

function improvePointVisibility(model: THREE.Object3D) {
  model.traverse((child) => {
    if (child instanceof THREE.Points && child.material instanceof THREE.PointsMaterial) {
      child.material.size = Math.max(child.material.size, 2.25);
      child.material.sizeAttenuation = false;
      child.material.needsUpdate = true;
    }
  });
}

function setObservedPointVisibility(model: THREE.Object3D, visible: boolean) {
  model.traverse((child) => {
    if (child instanceof THREE.Points) child.visible = visible;
  });
}

function improveMeshVisibility(model: THREE.Object3D) {
  model.traverse((child) => {
    if (!(child instanceof THREE.Mesh)) return;
    if (!child.geometry.getAttribute("normal")) child.geometry.computeVertexNormals();
    const materials = Array.isArray(child.material) ? child.material : [child.material];
    materials.forEach((material) => {
      material.side = THREE.DoubleSide;
      if ("vertexColors" in material) material.vertexColors = true;
      if (material instanceof THREE.MeshStandardMaterial) {
        material.color.set("#ffffff");
        material.roughness = 0.88;
        material.metalness = 0;
        material.emissive.set("#18130f");
        material.emissiveIntensity = 0.22;
      }
      material.needsUpdate = true;
    });
  });
}

function replaceGroundGrid(runtime: ViewerRuntime, active: boolean) {
  if (runtime.ground) {
    runtime.scene.remove(runtime.ground);
    disposeObject(runtime.ground);
    runtime.ground = null;
  }
  if (!active) return;

  const footprint = Math.max(runtime.modelBounds.width, runtime.modelBounds.depth, 4);
  const extent = Math.min(12, Math.max(6, Math.ceil(footprint + 2)));
  const divisions = Math.max(8, Math.min(24, Math.round(extent * 2)));
  const ground = new THREE.Group();
  const grid = new THREE.GridHelper(extent, divisions, "#957967", "#5c4d43");
  grid.position.y = -0.015;
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(extent, extent),
    new THREE.ShadowMaterial({ color: "#110e0c", opacity: 0.34 }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.02;
  floor.receiveShadow = true;
  ground.add(grid, floor);
  runtime.scene.add(ground);
  runtime.ground = ground;
}

function applyCamera(runtime: ViewerRuntime, view: View) {
  const focusHeight = Math.min(Math.max(runtime.modelBounds.height * 0.42, 0.65), 2.5);
  const positions: Record<View, [number, number, number]> = {
    perspective: [7.8, Math.max(5.2, runtime.modelBounds.height * 1.8), 7.8],
    front: [0, Math.max(2.7, runtime.modelBounds.height * 1.15), 9.2],
    top: [0.001, 10.5, 0.001],
  };

  runtime.camera.position.set(...positions[view]);
  runtime.camera.near = 0.05;
  runtime.camera.far = 100;
  runtime.camera.lookAt(0, focusHeight, 0);
  runtime.camera.updateProjectionMatrix();
  runtime.controls.target.set(0, focusHeight, 0);
  runtime.controls.update();
  runtime.controls.saveState();
}

function readEnvelope(envelope: EstimatedEnvelope | null | undefined) {
  if (!envelope || envelope.center.length !== 3 || envelope.size.length !== 3) return null;
  if (![...envelope.center, ...envelope.size].every(Number.isFinite) || envelope.size.some((dimension) => dimension <= 0)) return null;
  return {
    center: new THREE.Vector3(envelope.center[0], envelope.center[1], envelope.center[2]),
    size: new THREE.Vector3(envelope.size[0], envelope.size[1], envelope.size[2]),
  };
}

function replaceEstimatedEnvelope(runtime: ViewerRuntime, envelope: EstimatedEnvelope | null | undefined, active: boolean) {
  if (runtime.estimatedEnvelope) {
    runtime.scene.remove(runtime.estimatedEnvelope);
    disposeObject(runtime.estimatedEnvelope);
    runtime.estimatedEnvelope = null;
  }

  if (!active || !runtime.model) return;
  const rawEnvelope = readEnvelope(envelope);
  if (!rawEnvelope) return;

  const scale = Math.abs(runtime.model.scale.x);
  const size = rawEnvelope.size.multiplyScalar(scale);
  if (Math.min(size.x, size.y, size.z) <= 0.001) return;

  const estimate = new THREE.Group();
  estimate.name = "Observed coverage estimate";
  estimate.position.copy(rawEnvelope.center.multiplyScalar(scale).add(runtime.model.position));

  const geometry = new THREE.BoxGeometry(size.x, size.y, size.z);
  const volume = new THREE.Mesh(
    geometry,
    new THREE.MeshBasicMaterial({ color: "#f5bf72", transparent: true, opacity: 0.06, side: THREE.DoubleSide, depthWrite: false }),
  );
  volume.renderOrder = 2;
  estimate.add(volume);

  const outline = new THREE.LineSegments(
    new THREE.EdgesGeometry(geometry),
    new THREE.LineBasicMaterial({ color: "#ffd895", transparent: true, opacity: 0.94, depthTest: false }),
  );
  outline.renderOrder = 3;
  estimate.add(outline);

  runtime.scene.add(estimate);
  runtime.estimatedEnvelope = estimate;
}

function useDesktopViewer() {
  const [isDesktop, setIsDesktop] = useState(false);

  useEffect(() => {
    const query = window.matchMedia("(min-width: 1024px)");
    const update = () => setIsDesktop(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  return isDesktop;
}

export function RoomViewer({ modelUrl, representation = "surface-mesh", estimatedEnvelope = null, spatialFrame = null }: { modelUrl: string; representation?: string; estimatedEnvelope?: EstimatedEnvelope | null; spatialFrame?: SpatialFrame | null }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const runtimeRef = useRef<ViewerRuntime | null>(null);
  const viewRef = useRef<View>("perspective");
  const wireframeRef = useRef(false);
  const showObservedPointsRef = useRef(false);
  const estimatedEnvelopeRef = useRef<EstimatedEnvelope | null>(estimatedEnvelope);
  const estimateOpenRef = useRef(false);
  const isDesktopRef = useRef(false);
  const [wireframe, setWireframe] = useState(false);
  const [showObservedPoints, setShowObservedPoints] = useState(false);
  const [view, setView] = useState<View>("perspective");
  const [resetSequence, setResetSequence] = useState(0);
  const [estimateOpen, setEstimateOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [viewerError, setViewerError] = useState("");
  const isDesktop = useDesktopViewer();
  const isPointCloud = representation === "point-cloud";
  const gridAvailable = spatialFrame?.applied === true;
  const estimateAvailable = isDesktop && readEnvelope(estimatedEnvelope) !== null;
  const estimateActive = estimateAvailable && estimateOpen;

  useEffect(() => {
    viewRef.current = view;
    const runtime = runtimeRef.current;
    if (runtime?.model) applyCamera(runtime, view);
  }, [resetSequence, view]);

  useEffect(() => {
    wireframeRef.current = wireframe;
    const model = runtimeRef.current?.model;
    if (model) applyWireframe(model, wireframe);
  }, [wireframe]);

  useEffect(() => {
    showObservedPointsRef.current = showObservedPoints;
    const model = runtimeRef.current?.model;
    if (model && !isPointCloud) setObservedPointVisibility(model, showObservedPoints);
  }, [isPointCloud, showObservedPoints]);

  useEffect(() => {
    estimatedEnvelopeRef.current = estimatedEnvelope;
    estimateOpenRef.current = estimateOpen;
    isDesktopRef.current = isDesktop;
    const runtime = runtimeRef.current;
    if (runtime?.model) replaceEstimatedEnvelope(runtime, estimatedEnvelope, isDesktop && estimateOpen);
  }, [estimatedEnvelope, estimateOpen, isDesktop]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    let frame = 0;
    let disposed = false;
    let resizeObserver: ResizeObserver | undefined;
    setLoading(true);
    setViewerError("");

    try {
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 100);
      const controls = new OrbitControls(camera, canvas);
      const runtime: ViewerRuntime = { scene, camera, renderer, controls, model: null, modelBounds: emptyBounds, estimatedEnvelope: null, ground: null };

      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.15;
      scene.background = new THREE.Color("#332d29");
      scene.fog = new THREE.Fog("#332d29", 13, 28);

      scene.add(new THREE.AmbientLight("#ffffff", 1.2));
      scene.add(new THREE.HemisphereLight("#f8e7d3", "#3a302b", 1.1));
      const keyLight = new THREE.DirectionalLight("#ffffff", 2.35);
      keyLight.position.set(6, 9, 5);
      keyLight.castShadow = true;
      keyLight.shadow.mapSize.set(1024, 1024);
      scene.add(keyLight);
      const fillLight = new THREE.DirectionalLight("#d8aeba", 0.65);
      fillLight.position.set(-5, 3, -4);
      scene.add(fillLight);

      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      controls.enablePan = true;
      controls.minDistance = 1.7;
      controls.maxDistance = 23;
      controls.maxPolarAngle = Math.PI / 2.02;
      runtimeRef.current = runtime;

      const resize = () => {
        const { clientWidth, clientHeight } = canvas;
        if (!clientWidth || !clientHeight) return;
        renderer.setSize(clientWidth, clientHeight, false);
        camera.aspect = clientWidth / clientHeight;
        camera.updateProjectionMatrix();
      };
      resize();
      resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(canvas);

      const loader = new GLTFLoader();
      loader.load(
        modelUrl,
        (gltf) => {
          if (disposed) {
            disposeObject(gltf.scene);
            return;
          }
          const model = gltf.scene.clone(true);
          const bounds = new THREE.Box3().setFromObject(model);
          const size = bounds.getSize(new THREE.Vector3());
          const maximumDimension = Math.max(size.x, size.y, size.z, 0.001);
          const scale = 5.6 / maximumDimension;
          const center = bounds.getCenter(new THREE.Vector3());

          model.scale.setScalar(scale);
          model.position.set(-center.x * scale, -bounds.min.y * scale, -center.z * scale);
          model.traverse((child) => {
            if (child instanceof THREE.Mesh) {
              child.castShadow = true;
              child.receiveShadow = true;
            }
          });
          improvePointVisibility(model);
          improveMeshVisibility(model);
          // A combined GLB contains a clean Poisson surface plus the dense
          // observations that support it. Points are valuable for inspection,
          // but hide them initially so they do not visually drown out the room
          // structure. Pure point-cloud scans always remain visible.
          setObservedPointVisibility(model, isPointCloud || showObservedPointsRef.current);
          applyWireframe(model, wireframeRef.current);
          scene.add(model);
          runtime.model = model;
          runtime.modelBounds = { height: Math.max(size.y * scale, 0), width: Math.max(size.x * scale, 0), depth: Math.max(size.z * scale, 0) };
          replaceGroundGrid(runtime, gridAvailable);
          applyCamera(runtime, viewRef.current);
          replaceEstimatedEnvelope(runtime, estimatedEnvelopeRef.current, estimateOpenRef.current && isDesktopRef.current);
          setLoading(false);
        },
        undefined,
        () => {
          if (!disposed) {
            setViewerError("This saved GLB could not be displayed. Try reopening the scan from the 3D library.");
            setLoading(false);
          }
        },
      );

      const render = () => {
        controls.update();
        renderer.render(scene, camera);
        frame = window.requestAnimationFrame(render);
      };
      render();

      return () => {
        disposed = true;
        window.cancelAnimationFrame(frame);
        resizeObserver?.disconnect();
        controls.dispose();
        disposeObject(scene);
        renderer.dispose();
        if (runtimeRef.current === runtime) runtimeRef.current = null;
      };
    } catch {
      setViewerError("This browser could not start the 3D viewer. Try the latest Chrome, Edge, Firefox, or Brave on this PC.");
      setLoading(false);
      return;
    }
  }, [gridAvailable, modelUrl]);

  function resetView() {
    setView("perspective");
    setResetSequence((value) => value + 1);
  }

  return (
    <div className="overflow-hidden rounded-3xl border border-white/15 bg-[#332d29] shadow-[0_24px_70px_rgba(29,20,16,.32)]">
      <div className="border-b border-white/10 bg-[#403631]/90 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <p className="text-sm font-medium text-white">{isPointCloud ? "Reconstructed point cloud" : "Reconstructed 3D model"}</p>
            <p className="mt-0.5 text-xs text-slate-300">{isPointCloud ? "Real colored scan points in the saved GLB; not a closed surface mesh." : "Framed from the GLB saved for this scan."}</p>
          </div>
          <div className="flex flex-wrap gap-2" aria-label="3D model controls">
            <button type="button" onClick={() => setView("perspective")} aria-pressed={view === "perspective"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "perspective" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Eye className="mr-1 inline" size={13} />Perspective</button>
            <button type="button" onClick={() => setView("front")} aria-pressed={view === "front"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "front" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Maximize2 className="mr-1 inline" size={13} />Front</button>
            <button type="button" onClick={() => setView("top")} aria-pressed={view === "top"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "top" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}>Top</button>
            {!isPointCloud && <button type="button" onClick={() => setWireframe((current) => !current)} aria-pressed={wireframe} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${wireframe ? "bg-lavender text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Grid3X3 className="mr-1 inline" size={13} />Wireframe</button>}
            {!isPointCloud && <button type="button" onClick={() => setShowObservedPoints((current) => !current)} aria-pressed={showObservedPoints} title="Shows the real dense scan points that support the surface mesh." className={`rounded-lg px-2.5 py-1.5 text-xs transition ${showObservedPoints ? "bg-[#f5bf72] text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><ScanLine className="mr-1 inline" size={13} />{showObservedPoints ? "Hide scan detail" : "Observed detail"}</button>}
            {estimateAvailable && <button type="button" onClick={() => setEstimateOpen((current) => !current)} aria-pressed={estimateOpen} title="Shows observed coverage bounds, not room walls or measurements." className={`rounded-lg px-2.5 py-1.5 text-xs transition ${estimateOpen ? "bg-[#f5bf72] text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Box className="mr-1 inline" size={13} />{estimateOpen ? "Hide estimate" : "Coverage estimate"}</button>}
            <button type="button" onClick={resetView} className="rounded-lg border border-white/15 px-2.5 py-1.5 text-xs text-slate-100 transition hover:bg-white/10"><RotateCcw className="mr-1 inline" size={13} />Reset</button>
          </div>
        </div>
      </div>
      <div className="relative h-[360px] sm:h-[480px]">
        <canvas ref={canvasRef} className="h-full w-full touch-none" aria-label="Interactive reconstructed room viewer" />
        {loading && !viewerError && <div className="pointer-events-none absolute inset-0 grid place-items-center"><span className="rounded-xl border border-white/15 bg-[#3a302b]/95 px-4 py-2 text-xs text-white shadow-xl">Loading the reconstructed model...</span></div>}
        {viewerError && <div role="alert" className="absolute inset-4 grid place-items-center"><p className="max-w-xs rounded-2xl border border-rose-200/25 bg-[#3a302b]/95 p-4 text-center text-sm leading-6 text-rose-50 shadow-2xl">{viewerError}</p></div>}
        <div className="pointer-events-none absolute bottom-4 left-4 rounded-xl border border-white/10 bg-[#3a302b]/85 px-3 py-2 text-xs text-slate-200 backdrop-blur">
          Drag to orbit &middot; scroll or pinch to zoom{gridAvailable ? " · relative grid, not measurement scale" : ""}
        </div>
        {estimateActive && <div className="pointer-events-none absolute right-4 top-4 hidden max-w-[250px] rounded-xl border border-[#f5bf72]/35 bg-[#4a3825]/90 px-3 py-2 text-right text-xs text-[#fff0d4] shadow-lg backdrop-blur"><span className="block font-semibold">Observed coverage estimate</span><span className="mt-0.5 block text-[10px] leading-4 text-[#f6d9a7]">Outline only — not room walls or verified measurements.</span></div>}
      </div>
    </div>
  );
}
