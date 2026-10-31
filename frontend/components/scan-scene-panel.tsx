"use client";

import { useEffect, useRef, useState } from "react";
import { FileText, Info, LoaderCircle, Send, Sparkles } from "lucide-react";

type Scene = {
  summary: string;
  room_type: string;
  metrics: { length: number; width: number; height: number; floor_area: number; unit: string };
  objects: Array<{ id: string; label: string; confidence: number }>;
  observations: string[];
};

export function ScanScenePanel({ modelId }: { modelId: string }) {
  const [scene, setScene] = useState<Scene | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(true);
  const [asking, setAsking] = useState(false);
  const activeModel = useRef(modelId);

  useEffect(() => {
    const controller = new AbortController();
    activeModel.current = modelId;
    setScene(null);
    setAnswer("");
    setQuestion("");
    setAsking(false);
    setLoading(true);
    fetch(`/api/scene/${encodeURIComponent(modelId)}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          let detail = "Scene analysis is unavailable for this model. You can still inspect its saved geometry and structure.";
          if (response.status === 401) detail = "Sign in to view this room's scene analysis.";
          if (response.status >= 500) detail = "The local scene-analysis service is unavailable. Check that the backend is running.";
          const payload = await response.json().catch(() => null);
          throw new Error(typeof payload?.detail === "string" ? payload.detail : detail);
        }
        return response.json();
      })
      .then((value: Scene) => { if (!controller.signal.aborted) setScene(value); })
      .catch((error: Error) => {
        if (!controller.signal.aborted) setAnswer(error.message || "Scene analysis could not be loaded. Check the local backend and try again.");
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });

    return () => controller.abort();
  }, [modelId]);

  async function ask() {
    const message = question.trim();
    if (!message || asking) return;
    const requestedModel = modelId;

    setQuestion("");
    setAsking(true);
    setAnswer("Checking the saved scene information...");
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ room_id: modelId, message }),
      });
      if (!response.ok) throw new Error();
      const payload = await response.json();
      if (activeModel.current === requestedModel) setAnswer(payload.answer ?? "I could not answer that from this scene.");
    } catch {
      if (activeModel.current === requestedModel) setAnswer("Spatial chat is temporarily unavailable.");
    } finally {
      if (activeModel.current === requestedModel) setAsking(false);
    }
  }

  if (loading) return <div role="status" className="glass rounded-3xl p-5 text-sm text-slate-300">Loading scene analysis...</div>;
  if (!scene) return <aside><div className="glass rounded-3xl p-5 text-sm leading-6 text-slate-300">{answer}</div></aside>;

  const metrics = scene.metrics;
  return (
    <aside className="space-y-5">
      <div className="glass rounded-3xl p-5"><div className="flex items-center justify-between"><h2 className="font-medium">Scene understanding</h2><Sparkles size={17} className="text-mint" /></div><p className="mt-3 text-sm leading-6 text-slate-200">{scene.summary}</p></div>
      <div className="grid grid-cols-2 gap-3"><Metric label="Floor footprint" value={`${metrics.floor_area} sq. ${metrics.unit}`} /><Metric label="Scale" value={metrics.unit} /><Metric label="Length" value={`${metrics.length} ${metrics.unit}`} /><Metric label="Width" value={`${metrics.width} ${metrics.unit}`} /></div>
      <div className="glass overflow-hidden rounded-3xl p-4">
        <div className="mb-3 flex items-start justify-between gap-3"><div><h2 className="font-medium">Schematic floor plan</h2><p className="mt-1 text-xs leading-5 text-slate-400">Room footprint only; it does not claim furniture positions.</p></div><a href={`/api/report/${encodeURIComponent(modelId)}`} className="shrink-0 rounded-lg bg-white px-2.5 py-1.5 text-xs font-medium text-ink"><FileText className="mr-1 inline" size={13} />PDF</a></div>
        <img src={`/api/floor-plan/${encodeURIComponent(modelId)}`} alt="Schematic floor plan of the reconstructed room footprint" className="w-full rounded-xl" />
      </div>
      <div className="glass rounded-3xl p-5"><h2 className="font-medium">Image-based object predictions <span className="text-sm font-normal text-slate-500">{scene.objects.length}</span></h2>{scene.objects.length ? <div className="mt-3 space-y-2">{scene.objects.map((object) => <p key={object.id} className="text-sm text-slate-200">{object.label} <span className="text-slate-400">{Math.round(object.confidence * 100)}%</span></p>)}</div> : <p className="mt-3 text-sm leading-6 text-slate-400">No object predictions were saved for this analysis.</p>}<p className="mt-3 text-xs leading-5 text-slate-400">These are image detections, not verified identities or complete 3D objects. Inspect the hazard lab for structured object and material provenance.</p></div>
      <div className="rounded-3xl border border-lavender/30 bg-lavender/[.08] p-5"><div className="flex items-center justify-between gap-3"><h2 className="font-medium">Spatial assistant</h2><Info size={16} className="text-lavender" /></div><p aria-live="polite" className="mt-2 text-sm leading-6 text-slate-200">{answer || "Ask a question grounded in the saved scene data."}</p><div className="mt-4 flex rounded-xl border border-white/10 bg-black/15 p-1"><input value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => event.key === "Enter" && void ask()} disabled={asking} className="min-w-0 flex-1 bg-transparent px-2 text-sm outline-none placeholder:text-slate-500 disabled:opacity-60" placeholder="Ask about this room" aria-label="Ask about this room" /><button type="button" onClick={() => void ask()} disabled={asking || !question.trim()} aria-label="Send room question" className="rounded-lg bg-mint p-2 text-ink transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50">{asking ? <LoaderCircle className="animate-spin" size={15} /> : <Send size={15} />}</button></div></div>
    </aside>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="glass rounded-2xl p-3"><p className="break-words text-sm font-semibold text-white">{value}</p><p className="mt-1 text-xs text-slate-400">{label}</p></div>;
}
