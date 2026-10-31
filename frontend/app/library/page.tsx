"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, Box, ChevronLeft, Clock3, FolderOpen, Monitor, RefreshCw, ScanLine } from "lucide-react";

type Scan = {
  id: string;
  created_at: number;
  has_scene_analysis: boolean;
  representation?: string;
  scan_mode?: string;
  capture_status?: string;
  has_structure?: boolean;
  structural_model_id?: string;
  summary: string;
  quality?: { status: string; viewer_recommended: boolean; message: string };
};

function formatCreatedAt(timestamp: number) {
  const date = new Date(timestamp * 1000);
  return Number.isNaN(date.getTime()) ? "Saved locally" : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function LibraryPage() {
  const [scans, setScans] = useState<Scan[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLibrary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await fetch("/api/library");
      if (response.status === 401) {
        window.location.assign("/sign-in");
        return;
      }
      if (!response.ok) throw new Error();
      const data = await response.json();
      setScans(data.scans ?? []);
    } catch {
      setError("The PC reconstruction service is not reachable. Start the backend, then refresh this library.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLibrary();
  }, [loadLibrary]);

  return (
    <main className="min-h-screen grid-bg">
      <nav className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-6"><Link href="/" className="flex items-center gap-2 font-semibold text-white"><span className="flex h-8 w-8 items-center justify-center rounded-lg bg-mint text-ink"><Box size={18} /></span>SpatialMind</Link><Link href="/scan" className="rounded-lg bg-mint/15 px-2.5 py-1.5 text-sm text-mint transition hover:bg-mint hover:text-ink">Use phone camera</Link></nav>
      <section className="mx-auto max-w-6xl px-5 pb-16 pt-5 sm:px-6 sm:pt-8">
        <Link href="/" className="inline-flex items-center gap-1 text-sm text-slate-300 transition hover:text-white"><ChevronLeft size={16} />Home</Link>
        <div className="mt-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-[.22em] text-mint">Desktop 3D library</p>
            <h1 className="mt-2 text-4xl font-semibold tracking-tight">Your room scans</h1>
            <p className="mt-3 max-w-2xl leading-7 text-slate-300">Inspect generated room structures and saved observations. Captures without enough evidence show rescan guidance.</p>
          </div>
          <button type="button" onClick={() => void loadLibrary()} disabled={loading} className="inline-flex items-center gap-2 rounded-xl border border-white/15 px-3.5 py-2.5 text-sm text-slate-100 transition hover:border-mint/50 hover:bg-white/[.06] disabled:cursor-not-allowed disabled:opacity-50"><RefreshCw className={loading ? "animate-spin" : ""} size={16} />Refresh</button>
        </div>

        {loading ? (
          <div role="status" className="mt-10 grid gap-4 md:grid-cols-2"><LibrarySkeleton /><LibrarySkeleton /></div>
        ) : error ? (
          <div role="alert" className="mt-10 rounded-3xl border border-rose-200/25 bg-rose-200/[.08] p-6 text-rose-50"><h2 className="font-semibold">Library unavailable</h2><p className="mt-2 text-sm leading-6 text-rose-100/90">{error}</p><button type="button" onClick={() => void loadLibrary()} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-mint px-3 py-2 text-sm font-medium text-ink"><RefreshCw size={15} />Try again</button></div>
        ) : scans.length ? (
          <div className="mt-10 grid gap-4 md:grid-cols-2">
            {scans.map((scan) => (
              <Link href={scan.capture_status !== "needs-rescan" && (scan.structural_model_id || scan.has_structure) ? `/lab/${encodeURIComponent(scan.structural_model_id || scan.id)}` : `/?model=${encodeURIComponent(scan.id)}`} key={scan.id} className="glass group rounded-3xl p-6 transition duration-300 hover:-translate-y-0.5 hover:border-mint/45 hover:shadow-[0_20px_50px_rgba(31,22,17,.22)]">
                <div className="flex items-start justify-between gap-4"><div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-lavender/15 text-lavender"><ScanLine size={21} /></div><QualityBadge scan={scan} /></div>
                <h2 className="mt-6 break-all font-mono text-sm text-white">{scan.id}</h2>
                <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-400"><span className="flex items-center gap-1.5"><Clock3 size={13} />{formatCreatedAt(scan.created_at)}</span>{scan.scan_mode && <span className="rounded-full border border-white/10 px-2 py-0.5 capitalize">{scan.scan_mode}</span>}</p>
                <p className="mt-4 line-clamp-3 text-sm leading-6 text-slate-200">{scan.summary}</p>
                {scan.quality && <p className={`mt-3 flex items-start gap-1.5 text-xs leading-5 ${scan.quality.viewer_recommended ? "text-slate-400" : "text-amber-100"}`}>{!scan.quality.viewer_recommended && <AlertTriangle className="mt-0.5 shrink-0" size={13} />}{scan.quality.message}</p>}
                <p className="mt-6 flex items-center gap-2 text-sm font-medium text-mint">{scan.capture_status === "needs-rescan" ? "Review capture guidance" : "Open 3D viewer"} <ArrowRight className="transition group-hover:translate-x-1" size={15} /></p>
              </Link>
            ))}
          </div>
        ) : (
          <div className="mt-10 glass rounded-3xl px-6 py-10 text-center sm:px-12"><div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-mint/15 text-mint"><FolderOpen size={23} /></div><h2 className="mt-5 text-xl font-semibold">No completed 3D models yet</h2><p className="mx-auto mt-2 max-w-md text-sm leading-6 text-slate-300">Scan a room from your phone, then return to this PC library when its reconstruction finishes.</p><Link href="/scan" className="mt-6 inline-flex items-center gap-2 rounded-xl bg-mint px-4 py-2.5 text-sm font-semibold text-ink"><Monitor size={16} />Start a room scan</Link></div>
        )}
      </section>
    </main>
  );
}

function QualityBadge({ scan }: { scan: Scan }) {
  if (scan.capture_status === "needs-rescan") return <span className="rounded-full border border-amber-200/30 bg-amber-100/[.08] px-2.5 py-1 text-xs text-amber-100">Needs rescan</span>;
  if (scan.structural_model_id || scan.has_structure) return <span className="rounded-full border border-mint/30 bg-mint/10 px-2.5 py-1 text-xs text-mint">Room structure</span>;
  if (scan.quality?.viewer_recommended === false) return <span className="rounded-full border border-amber-200/30 bg-amber-100/[.08] px-2.5 py-1 text-xs text-amber-100">Needs rescan</span>;
  if (scan.representation === "point-cloud" || scan.quality?.status === "point-cloud") return <span className="rounded-full border border-lavender/30 bg-lavender/10 px-2.5 py-1 text-xs text-lavender">Point cloud</span>;
  return <span className={`rounded-full border px-2.5 py-1 text-xs ${scan.has_scene_analysis ? "border-mint/30 bg-mint/10 text-mint" : "border-white/15 text-slate-300"}`}>Observed geometry</span>;
}

function LibrarySkeleton() {
  return <div className="h-64 animate-pulse rounded-3xl border border-white/10 bg-white/[.05]" aria-hidden="true" />;
}
