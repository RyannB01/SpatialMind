"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle, ArrowLeft, ArrowRight, Box, CheckCircle2, Download, FolderOpen,
  Layers3, Monitor, ShieldCheck, Sparkles, Video,
} from "lucide-react";
import { ScanScenePanel } from "../components/scan-scene-panel";

const RoomViewer = dynamic(
  () => import("../components/room-viewer").then(({ RoomViewer: Viewer }) => Viewer),
  {
    ssr: false,
    loading: () => <div className="h-[480px] animate-pulse rounded-3xl border border-white/10 bg-white/[.06]" aria-label="Loading 3D viewer" />,
  },
);

type ModelAsset = { name: string; label: string; url: string };
type ModelQuality = { status: string; viewer_recommended: boolean; vertices: number; faces: number; message: string };
type CaptureEvidence = {
  registered_views: number;
  frame_count: number;
  registration_ratio: number;
  analysis_recommended: boolean;
  guidance: string;
  selected_component?: string;
};
type EstimatedEnvelope = {
  kind: string;
  center: number[];
  size: number[];
  observed_point_count?: number;
  source?: string;
  disclaimer?: string;
};
type SpatialFrame = {
  applied: boolean;
  disclaimer?: string;
};

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function vectorValue(value: unknown) {
  if (!Array.isArray(value) || value.length !== 3) return null;
  const vector = value.map(numberValue);
  return vector.every((item): item is number => item !== null) ? vector : null;
}

function readCaptureEvidence(value: unknown): CaptureEvidence | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  const registeredViews = numberValue(record.registered_views);
  const frameCount = numberValue(record.frame_count);
  if (registeredViews === null || frameCount === null || frameCount <= 0) return null;

  const ratio = numberValue(record.registration_ratio) ?? registeredViews / frameCount;
  return {
    registered_views: registeredViews,
    frame_count: frameCount,
    registration_ratio: ratio,
    analysis_recommended: record.analysis_recommended === true,
    guidance: typeof record.guidance === "string" ? record.guidance : "Capture overlapping views of the walls and furniture from a few positions around the room.",
    selected_component: typeof record.selected_component === "string"
      ? record.selected_component
      : numberValue(record.selected_component)?.toString(),
  };
}

function readEstimatedEnvelope(value: unknown): EstimatedEnvelope | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  const center = vectorValue(record.center);
  const size = vectorValue(record.size);
  if (!center || !size || size.some((dimension) => dimension <= 0)) return null;

  return {
    kind: typeof record.kind === "string" ? record.kind : "observed-coverage-envelope",
    center,
    size,
    observed_point_count: numberValue(record.observed_point_count) ?? undefined,
    source: typeof record.source === "string" ? record.source : undefined,
    disclaimer: typeof record.disclaimer === "string" ? record.disclaimer : undefined,
  };
}

function readSpatialFrame(value: unknown): SpatialFrame | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  if (typeof record.applied !== "boolean") return null;
  return {
    applied: record.applied,
    disclaimer: typeof record.disclaimer === "string" ? record.disclaimer : undefined,
  };
}

export default function Home() {
  const [modelId, setModelId] = useState<string | null>(null);
  const [modelUrl, setModelUrl] = useState<string | null>(null);
  const [assets, setAssets] = useState<ModelAsset[]>([]);
  const [quality, setQuality] = useState<ModelQuality | null>(null);
  const [representation, setRepresentation] = useState("surface-mesh");
  const [captureEvidence, setCaptureEvidence] = useState<CaptureEvidence | null>(null);
  const [estimatedEnvelope, setEstimatedEnvelope] = useState<EstimatedEnvelope | null>(null);
  const [spatialFrame, setSpatialFrame] = useState<SpatialFrame | null>(null);
  const [analysisAvailable, setAnalysisAvailable] = useState(false);
  const [error, setError] = useState("");
  const [isPhone, setIsPhone] = useState<boolean | null>(null);

  useEffect(() => {
    const selectedModel = new URLSearchParams(window.location.search).get("model");
    if (!selectedModel) return;
    const controller = new AbortController();
    setModelId(selectedModel);
    fetch("/api/model/" + encodeURIComponent(selectedModel), { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("The saved 3D model is not available on this PC.");
        return response.json();
      })
      .then((model) => {
        if (model.structural_model_id && !new URLSearchParams(window.location.search).has("observed")) {
          window.location.replace(`/lab/${encodeURIComponent(model.structural_model_id)}`);
          return;
        }
        setModelUrl(model.url);
        setAssets(Array.isArray(model.assets) ? model.assets : []);
        setQuality(model.quality ?? null);
        setRepresentation(typeof model.representation === "string" ? model.representation : "surface-mesh");
        setCaptureEvidence(readCaptureEvidence(model.capture_evidence));
        setEstimatedEnvelope(readEstimatedEnvelope(model.estimated_envelope));
        setSpatialFrame(readSpatialFrame(model.spatial_frame));
        setAnalysisAvailable(model.analysis_available === true);
      })
      .catch((reason: Error) => {
        if (reason.name !== "AbortError") setError(reason.message);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const update = () => setIsPhone(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  if (modelId) {
    return <ScanResult modelId={modelId} modelUrl={modelUrl} assets={assets} quality={quality} representation={representation} captureEvidence={captureEvidence} estimatedEnvelope={estimatedEnvelope} spatialFrame={spatialFrame} analysisAvailable={analysisAvailable} error={error} isPhone={isPhone} />;
  }
  return <Landing error={error} />;
}

function ScanResult({ modelId, modelUrl, assets, quality, representation, captureEvidence, estimatedEnvelope, spatialFrame, analysisAvailable, error, isPhone }: {
  modelId: string; modelUrl: string | null; assets: ModelAsset[]; quality: ModelQuality | null;
  representation: string; captureEvidence: CaptureEvidence | null; estimatedEnvelope: EstimatedEnvelope | null; spatialFrame: SpatialFrame | null;
  analysisAvailable: boolean; error: string; isPhone: boolean | null;
}) {
  const pointCloud = representation === "point-cloud";
  const legacyUnverified = !captureEvidence && !analysisAvailable;
  const noUsableMotion = captureEvidence !== null && captureEvidence.registered_views < 4;
  const overline = noUsableMotion ? "Capture needs movement" : legacyUnverified ? "Unverified legacy scan" : quality?.viewer_recommended === false ? "Scan quality review" : pointCloud ? "Point-cloud reconstruction" : "Digital twin ready";
  const title = noUsableMotion ? "No usable 3D scan yet" : "Your reconstructed room";
  const description = noUsableMotion
    ? "This recording did not contain enough camera movement to create trustworthy 3D depth. Start a new scan and move through the room with overlapping views."
    : "The video and full 3D assets are stored locally on the PC that processed this scan.";
  const showSceneAnalysis = analysisAvailable;

  return (
    <main className="min-h-screen grid-bg">
      <Nav />
      <section className="mx-auto max-w-7xl px-5 pb-14 pt-5 sm:px-6 sm:pt-8">
        <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
          <div>
            <Link href="/library" className="inline-flex items-center gap-1 text-sm text-slate-300 transition hover:text-white"><ArrowLeft size={16} />3D library</Link>
            <p className="mt-6 text-xs font-medium uppercase tracking-[.22em] text-mint">{overline}</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h1>
            <p className="mt-2 max-w-xl text-sm leading-6 text-slate-300">{description}</p>
          </div>
          <div className="flex flex-wrap gap-3"><Link href={`/lab/${encodeURIComponent(modelId)}`} className="rounded-xl bg-mint px-4 py-2.5 text-sm font-medium text-ink">Materials & hazards</Link><Link href="/scan" className="inline-flex items-center gap-2 rounded-xl border border-white/15 px-4 py-2.5 text-sm font-medium text-slate-100 transition hover:border-mint/50 hover:bg-white/[.07]"><Video size={16} />New scan</Link></div>
        </div>

        {error ? (
          <div role="alert" className="rounded-3xl border border-rose-200/25 bg-rose-200/[.08] p-6 text-rose-50">
            <h2 className="font-semibold">This 3D model is unavailable</h2>
            <p className="mt-2 text-sm leading-6 text-rose-100/90">{error}</p>
            <Link href="/library" className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-mint hover:text-white">Return to the 3D library <ArrowRight size={15} /></Link>
          </div>
        ) : !modelUrl || isPhone === null ? (
          <div role="status" className="glass rounded-3xl p-7 text-sm leading-6 text-slate-200">Preparing your private scan view...</div>
        ) : (
          <div className={showSceneAnalysis ? "grid gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(320px,.8fr)]" : "mx-auto max-w-4xl"}>
            <div>
              {quality && !captureEvidence && <ModelQualityPanel quality={quality} representation={representation} />}
              {captureEvidence && <CaptureEvidencePanel evidence={captureEvidence} />}
              {legacyUnverified && <LegacyScanNotice />}
              {noUsableMotion ? <MotionRequiredNotice /> : isPhone ? <PhoneCompanionNotice /> : <><RoomViewer modelUrl={modelUrl} representation={representation} estimatedEnvelope={estimatedEnvelope} spatialFrame={spatialFrame} /><ExportPanel assets={assets} modelUrl={modelUrl} /></>}
              {!isPhone && !noUsableMotion && <p className="mt-4 text-xs leading-5 text-slate-400">Viewer controls change only the browser camera. They never alter the saved model.</p>}
            </div>
            {showSceneAnalysis && <ScanScenePanel modelId={modelId} />}
          </div>
        )}
      </section>
    </main>
  );
}

function LegacyScanNotice() {
  return <div className="mb-4 rounded-2xl border border-amber-200/30 bg-amber-100/[.08] p-4 text-sm leading-6 text-slate-200"><p className="font-semibold text-white">View-only older scan</p><p className="mt-1">This saved model predates camera-coverage validation. You can inspect and export its geometry, but SpatialMind will not use it for a floor plan, report, or room conclusions.</p></div>;
}

function CaptureEvidencePanel({ evidence }: { evidence: CaptureEvidence }) {
  const coveragePercent = Math.round(Math.max(0, Math.min(1, evidence.registration_ratio)) * 100);
  const ready = evidence.analysis_recommended;
  const noUsableMotion = evidence.registered_views < 4;
  const tone = ready ? "border-mint/30 bg-mint/[.08]" : "border-amber-200/30 bg-amber-100/[.08]";
  const title = ready ? "Camera coverage supports room analysis" : "Partial camera coverage — 3D preview only";
  const text = ready
    ? "The strongest connected camera track has enough observed coverage to support the room-analysis features."
    : "The saved GLB remains useful for visual review, but this capture is not trusted for room measurements, floor plans, reports, or room-level conclusions.";
  const displayTitle = noUsableMotion ? "No usable 3D camera motion detected" : title;
  const displayText = noUsableMotion
    ? "A nearly still recording has no parallax for 3D depth. SpatialMind will not present its saved preview as a usable room model."
    : text;

  return (
    <div className={"mb-4 rounded-2xl border p-4 " + tone}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">{displayTitle}</p>
          <p className="mt-1 text-sm leading-6 text-slate-200">{displayText}</p>
        </div>
        <span className={"rounded-full px-2.5 py-1 text-xs font-semibold " + (ready ? "bg-mint/15 text-mint" : "bg-amber-100/15 text-amber-100")}>{coveragePercent}% registered</span>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-300">
        <span><strong className="font-semibold text-slate-100">{evidence.registered_views}</strong> registered camera views</span>
        <span>from <strong className="font-semibold text-slate-100">{evidence.frame_count}</strong> selected frames</span>
        {evidence.selected_component !== undefined && <span>using strongest camera track #{evidence.selected_component}</span>}
      </div>
      <p className="mt-3 border-t border-white/10 pt-3 text-xs leading-5 text-slate-300"><strong className="font-semibold text-slate-100">Capture guidance:</strong> {evidence.guidance}</p>
    </div>
  );
}

function MotionRequiredNotice() {
  return (
    <div className="glass rounded-3xl p-6 sm:p-8">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-100/15 text-amber-100"><Video size={24} /></div>
      <h2 className="mt-6 text-2xl font-semibold">Move through the room to create 3D depth</h2>
      <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-200">COLMAP needs the camera to see the same room features from different positions. A fixed view of a door, bed, or wall may be sharp, but it cannot reveal depth. Record one calm loop around the room, moving a little between overlapping views.</p>
      <Link href="/scan" className="mt-6 inline-flex items-center gap-2 rounded-xl bg-mint px-4 py-2.5 text-sm font-semibold text-ink transition hover:brightness-110"><Video size={16} />Start a new room scan <ArrowRight size={15} /></Link>
    </div>
  );
}

function ModelQualityPanel({ quality, representation }: { quality: ModelQuality; representation: string }) {
  const needsAttention = !quality.viewer_recommended;
  const pointCloud = representation === "point-cloud" || quality.status === "point-cloud";
  const Icon = needsAttention ? AlertTriangle : pointCloud ? Layers3 : CheckCircle2;
  const tone = needsAttention ? "border-amber-200/30 bg-amber-100/[.08] text-amber-50" : pointCloud ? "border-lavender/30 bg-lavender/[.08] text-slate-100" : "border-mint/30 bg-mint/[.08] text-slate-100";
  const title = needsAttention ? "This scan needs a stronger room loop" : pointCloud ? "Real point-cloud reconstruction" : "Surface-mesh reconstruction";
  const geometry = quality.faces > 0
    ? quality.vertices.toLocaleString() + " vertices | " + quality.faces.toLocaleString() + " faces"
    : quality.vertices.toLocaleString() + " vertices";

  return (
    <div className={"mb-4 rounded-2xl border p-4 " + tone}>
      <div className="flex items-start gap-3">
        <Icon className={needsAttention ? "mt-0.5 shrink-0 text-amber-200" : "mt-0.5 shrink-0 text-mint"} size={18} />
        <div><p className="text-sm font-semibold">{title}</p><p className="mt-1 text-sm leading-6 text-slate-200">{quality.message}</p><p className="mt-2 text-xs text-slate-400">{geometry}</p></div>
      </div>
    </div>
  );
}

function ExportPanel({ assets, modelUrl }: { assets: ModelAsset[]; modelUrl: string }) {
  const downloads = assets.length ? assets : [{ name: "model.glb", label: "GLB model", url: modelUrl }];
  const hasSurfaceMesh = downloads.some((asset) => asset.name === "mesh.ply" || asset.name === "mesh.obj");
  return (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-white/[.04] px-4 py-3">
      <div><p className="text-sm font-medium text-white">Export this reconstruction</p><p className="mt-0.5 text-xs leading-5 text-slate-400">Only files created by this scan are offered for download.</p></div>
      <div className="flex flex-wrap gap-2">
        {downloads.map((asset) => <a key={asset.name} href={asset.url} download className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 px-2.5 py-1.5 text-xs text-slate-100 transition hover:border-mint/50 hover:bg-white/[.07]"><Download size={13} />{asset.label}</a>)}
        {!hasSurfaceMesh && <span className="rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-slate-400">OBJ and mesh PLY are unavailable for this scan.</span>}
      </div>
    </div>
  );
}

function PhoneCompanionNotice() {
  return (
    <div className="glass rounded-3xl p-6 sm:p-8">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-mint/15 text-mint"><Monitor size={24} /></div>
      <h2 className="mt-6 text-2xl font-semibold">The full 3D model stays on your PC</h2>
      <p className="mt-3 max-w-xl text-sm leading-7 text-slate-200">This lightweight phone view keeps capture responsive. For a strong enough scan, you can still review its floor plan, detected objects, report, and local spatial assistant here.</p>
      <div className="mt-6 rounded-2xl border border-mint/25 bg-mint/[.08] p-4 text-sm leading-6 text-mint">For orbit, top, front, wireframe, exports, and any optional coverage estimate, open the <strong>3D library</strong> on the PC that created this scan.</div>
    </div>
  );
}

function Landing({ error }: { error: string }) {
  return (
    <main className="min-h-screen grid-bg">
      <Nav />
      <section className="mx-auto max-w-6xl px-5 pb-20 pt-10 sm:px-6 sm:pt-16">
        <div className="relative overflow-hidden rounded-[2rem] border border-white/12 bg-[#433832]/80 px-6 py-10 shadow-[0_26px_90px_rgba(30,22,18,.35)] sm:px-10 sm:py-14">
          <div className="absolute -right-20 -top-24 h-64 w-64 rounded-full bg-mint/15 blur-3xl" />
          <div className="absolute -bottom-28 left-1/3 h-60 w-60 rounded-full bg-lavender/15 blur-3xl" />
          <div className="relative max-w-3xl">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-mint/25 bg-mint/15 text-mint"><Sparkles size={26} /></div>
            <p className="mt-7 text-xs font-medium uppercase tracking-[.24em] text-mint">Your space, understood</p>
            <h1 className="mt-3 text-4xl font-semibold tracking-tight sm:text-6xl">Turn a room scan into a <span className="text-lavender">digital twin.</span></h1>
            <p className="mt-6 max-w-2xl text-base leading-8 text-slate-200 sm:text-lg">Capture a room with your phone. SpatialMind builds a private PC-hosted 3D model, then provides a floor plan, report, detections, and local spatial assistance from the saved scene.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/scan" className="inline-flex items-center gap-2 rounded-xl bg-mint px-5 py-3 font-semibold text-ink transition hover:brightness-110"><Video size={17} />Start room scan <ArrowRight size={16} /></Link>
              <Link href="/library" className="inline-flex items-center gap-2 rounded-xl border border-white/15 px-5 py-3 font-medium text-white transition hover:border-mint/50 hover:bg-white/[.06]"><FolderOpen size={17} />Open 3D library</Link>
            </div>
          </div>
        </div>
        {error && <p role="alert" className="mt-6 rounded-2xl border border-rose-200/25 bg-rose-200/[.08] p-4 text-sm text-rose-100">{error}</p>}
        <div className="mt-10 grid gap-4 md:grid-cols-3">
          <FeatureCard number="01" title="Capture" body="Use a calm phone walkthrough or upload an existing room video." icon={<Video size={18} />} />
          <FeatureCard number="02" title="Reconstruct" body="The PC chooses a bounded set of strong views and builds the model locally." icon={<Box size={18} />} />
          <FeatureCard number="03" title="Explore" body="Review the full model on the PC and lightweight scene details on the phone." icon={<ShieldCheck size={18} />} />
        </div>
      </section>
    </main>
  );
}

function FeatureCard({ number, title, body, icon }: { number: string; title: string; body: string; icon: React.ReactNode }) {
  return <div className="glass rounded-3xl p-5 transition duration-300 hover:-translate-y-0.5 hover:border-mint/35"><div className="flex items-center justify-between text-mint"><span className="text-xs tracking-[.2em]">{number}</span>{icon}</div><h2 className="mt-7 text-lg font-semibold">{title}</h2><p className="mt-2 text-sm leading-6 text-slate-200">{body}</p></div>;
}

function Nav() {
  return (
    <nav className="mx-auto flex max-w-7xl items-center justify-between gap-5 px-5 py-5 sm:px-6">
      <Link href="/" className="flex shrink-0 items-center gap-2 font-semibold text-white"><span className="flex h-8 w-8 items-center justify-center rounded-lg bg-mint text-ink"><Box size={18} /></span>SpatialMind</Link>
      <span className="hidden text-sm text-slate-300 md:block">Private digital twins for real spaces</span>
      <div className="flex items-center gap-3 sm:gap-4"><Link href="/library" className="text-sm text-slate-200 transition hover:text-white">3D library</Link><Link href="/scan" className="rounded-lg bg-mint/15 px-2.5 py-1.5 text-sm text-mint transition hover:bg-mint hover:text-ink">Use phone camera</Link></div>
    </nav>
  );
}
