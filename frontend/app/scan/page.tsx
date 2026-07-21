"use client";

import Link from "next/link";
import { ChangeEvent, useEffect, useRef, useState } from "react";
import { Camera, Check, ChevronLeft, Circle, LoaderCircle, Square, Upload, Video, Zap } from "lucide-react";

type Mode = "quick" | "full";
type ScanStatus = "ready" | "recording" | "uploading" | "processing" | "error";

const apiUrl = "/api";
const MAX_UPLOAD_BYTES = 500 * 1024 * 1024;
const ACCEPTED_VIDEO_EXTENSION = /\.(mp4|mov|m4v|webm|avi|mkv)$/i;

function recordingOptions(mode: Mode): MediaRecorderOptions {
  const mimeType = ["video/webm;codecs=vp8,opus", "video/webm", "video/mp4"].find((candidate) => MediaRecorder.isTypeSupported(candidate));
  return {
    ...(mimeType ? { mimeType } : {}),
    videoBitsPerSecond: mode === "quick" ? 1_500_000 : 2_250_000,
  };
}

export default function ScanPage() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const previewProbeRef = useRef<Uint8ClampedArray | null>(null);
  const pollRef = useRef<number | null>(null);
  const pollInFlightRef = useRef(false);
  const pollFailuresRef = useRef(0);
  const [status, setStatus] = useState<ScanStatus>("ready");
  const [mode, setMode] = useState<Mode>("quick");
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [progress, setProgress] = useState<number | null>(null);
  const [message, setMessage] = useState("Choose a scan pace, then point your camera at the room.");
  const [captureHint, setCaptureHint] = useState("");

  const minimumSeconds = mode === "quick" ? 20 : 35;
  const recommendedSeconds = mode === "quick" ? 40 : 60;
  const isBusy = status === "uploading" || status === "processing";
  const canStop = status === "recording" && elapsedSeconds >= minimumSeconds;
  const recommendedDurationReached = elapsedSeconds >= recommendedSeconds;

  function clearPolling() {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
    pollInFlightRef.current = false;
    pollFailuresRef.current = 0;
  }

  function stopCamera() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  async function startCamera(): Promise<MediaStream | null> {
    const activeStream = streamRef.current;
    if (activeStream?.active) {
      if (videoRef.current && videoRef.current.srcObject !== activeStream) {
        videoRef.current.srcObject = activeStream;
        await videoRef.current.play().catch(() => undefined);
      }
      setStatus("ready");
      setMessage("Camera ready. Move gently and keep the whole room in view.");
      return activeStream;
    }

    stopCamera();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1280 },
          height: { ideal: 720 },
          frameRate: { ideal: 24, max: 30 },
        },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      setStatus("ready");
      setMessage("Camera ready. Move gently and keep the whole room in view.");
      return stream;
    } catch {
      stopCamera();
      setStatus("error");
      setMessage("Allow camera access in your browser, then try again.");
      return null;
    }
  }

  function pollForCompletion(scanId: string) {
    clearPolling();
    pollRef.current = window.setInterval(async () => {
      if (pollInFlightRef.current) return;
      pollInFlightRef.current = true;
      try {
        const response = await fetch(`${apiUrl}/jobs/${encodeURIComponent(scanId)}`);
        if (!response.ok) throw new Error("Status unavailable");
        const result = await response.json();
        const candidateProgress = Number(result.progress);
        setProgress(Number.isFinite(candidateProgress) ? Math.min(100, Math.max(0, candidateProgress)) : null);
        setMessage(result.message || "Reconstructing your room on the PC...");
        pollFailuresRef.current = 0;

        if (result.status === "complete") {
          clearPolling();
          setProgress(100);
          window.location.assign(`/?model=${encodeURIComponent(scanId)}`);
        }

        if (result.status === "failed") {
          clearPolling();
          setProgress(null);
          setStatus("error");
          setMessage(result.message || "Reconstruction could not create a reliable model. Try a brighter, slower room loop.");
        }
      } catch {
        pollFailuresRef.current += 1;
        if (pollFailuresRef.current >= 3) {
          clearPolling();
          setProgress(null);
          setStatus("error");
          setMessage("The connection to your PC was interrupted while checking the scan. Keep the frontend and backend running, then try again.");
        } else {
          setMessage("The connection paused briefly. Retrying your scan status...");
        }
      } finally {
        pollInFlightRef.current = false;
      }
    }, 2500);
  }

  async function submitVideo(video: Blob, filename: string) {
    clearPolling();
    setProgress(null);
    if (!video.size) {
      setStatus("error");
      setMessage("The selected video is empty. Please choose or record the room scan again.");
      return;
    }
    if (video.size > MAX_UPLOAD_BYTES) {
      setStatus("error");
      setMessage("This video is larger than the 500 MB upload limit. Trim it to a short room loop, then try again.");
      return;
    }
    setStatus("uploading");
    setMessage("Uploading your scan to the PC. The full 3D twin remains there.");

    try {
      const form = new FormData();
      form.append("video", video, filename);
      const upload = await fetch(`${apiUrl}/upload`, { method: "POST", body: form });
      if (!upload.ok) throw new Error("Upload failed");
      const { scan_id: scanId } = await upload.json();
      const job = await fetch(`${apiUrl}/reconstruct?scan_id=${encodeURIComponent(scanId)}&quality=${mode}`, { method: "POST" });
      if (!job.ok) throw new Error("Reconstruction could not start");

      setStatus("processing");
      setMessage(mode === "quick" ? "Selecting key views for a quick room preview..." : "Selecting key views for a detailed room model...");
      pollForCompletion(scanId);
    } catch {
      setProgress(null);
      setStatus("error");
      setMessage("Upload failed. Confirm that SpatialMind is running on the PC, then try again.");
    }
  }

  async function startRecording() {
    if (typeof MediaRecorder === "undefined") {
      setStatus("error");
      setMessage("This browser cannot record video. Use Chrome or Brave, or upload an existing video instead.");
      return;
    }

    const stream = streamRef.current ?? await startCamera();
    if (!stream) return;

    try {
      const recorder = new MediaRecorder(stream, recordingOptions(mode));
      const chunks: Blob[] = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onerror = () => {
        stopCamera();
        setStatus("error");
        setMessage("The phone could not save this recording. Please try the scan again.");
      };
      recorder.onstop = async () => {
        const recording = new Blob(chunks, { type: recorder.mimeType || "video/webm" });
        recorderRef.current = null;
        stopCamera();
        if (!recording.size) {
          setStatus("error");
          setMessage("No video was captured. Please try again with camera permission enabled.");
          return;
        }
        await submitVideo(recording, "room-scan.webm");
      };
      recorderRef.current = recorder;
      recorder.start(1000);
      setStartedAt(Date.now());
      setElapsedSeconds(0);
      previewProbeRef.current = null;
      setCaptureHint("Checking your camera pace…");
      setStatus("recording");
      setMessage("Recording. Walk one calm, slow loop around the room.");
    } catch {
      setStatus("error");
      setMessage("This browser cannot start a compatible recording. Try Chrome or Brave and allow camera access.");
    }
  }

  function stopRecording() {
    if (!canStop) {
      setMessage(`Keep recording for ${Math.max(0, minimumSeconds - elapsedSeconds)} more seconds so there are enough overlapping room views.`);
      return;
    }
    if (recorderRef.current?.state === "recording") {
      setStatus("uploading");
      setMessage("Preparing your recording for upload to the PC...");
      recorderRef.current.stop();
    }
  }

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("video/") && !ACCEPTED_VIDEO_EXTENSION.test(file.name)) {
      setStatus("error");
      setMessage("Please choose an MP4, MOV, WebM, AVI, MKV, or M4V video for the room scan.");
      return;
    }
    await submitVideo(file, file.name || "room-scan-video");
  }

  useEffect(() => {
    if (status !== "recording" || !startedAt) return;
    const timer = window.setInterval(() => setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000)), 500);
    return () => window.clearInterval(timer);
  }, [startedAt, status]);

  useEffect(() => {
    if (status !== "recording") {
      previewProbeRef.current = null;
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = 96;
    canvas.height = 54;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context) return;

    const guide = window.setInterval(() => {
      const video = videoRef.current;
      if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const current = context.getImageData(0, 0, canvas.width, canvas.height).data;
      const previous = previewProbeRef.current;
      previewProbeRef.current = current.slice();
      if (!previous) return;

      let difference = 0;
      let channelsCompared = 0;
      for (let index = 0; index < current.length; index += 12) {
        difference += Math.abs(current[index] - previous[index]);
        difference += Math.abs(current[index + 1] - previous[index + 1]);
        difference += Math.abs(current[index + 2] - previous[index + 2]);
        channelsCompared += 3;
      }
      const averageDifference = difference / channelsCompared;
      if (averageDifference < 6) {
        setCaptureHint("Move a little—this view is barely changing.");
      } else if (averageDifference > 42) {
        setCaptureHint("Slow down slightly so adjacent views overlap.");
      } else {
        setCaptureHint("Good pace—keep walls and furniture in view.");
      }
    }, 1200);
    return () => window.clearInterval(guide);
  }, [status]);

  useEffect(() => () => {
    clearPolling();
    stopCamera();
  }, []);

  return (
    <main className="min-h-screen grid-bg px-5 py-6 sm:py-8">
      <div className="mx-auto max-w-xl">
        <Link href="/" className="inline-flex items-center gap-1 text-sm text-slate-300 transition hover:text-white"><ChevronLeft size={16} />Home</Link>
        <header className="mt-8">
          <p className="text-xs font-medium uppercase tracking-[.24em] text-mint">Mobile capture</p>
          <h1 className="mt-2 text-4xl font-semibold tracking-tight">Scan once. Keep the twin on your PC.</h1>
          <p className="mt-3 leading-7 text-slate-300">The phone records the walkthrough. The PC stores the video and produces the full 3D model; this phone stays lightweight.</p>
        </header>

        <div className="mt-6 grid grid-cols-2 gap-3" aria-label="Scan quality">
          <ModeCard active={mode === "quick"} title="Quick preview" detail="18-28 key views. Fastest path." disabled={isBusy || status === "recording"} onClick={() => setMode("quick")} />
          <ModeCard active={mode === "full"} title="Detailed scan" detail="24-42 bridge-aware views. More room coverage." disabled={isBusy || status === "recording"} onClick={() => setMode("full")} />
        </div>

        <ol className="mt-5 grid grid-cols-3 gap-2 text-center text-xs" aria-label="Scan progress">
          <Step label="Capture" active={status === "ready" || status === "recording"} done={isBusy} />
          <Step label="Upload" active={status === "uploading"} done={status === "processing"} />
          <Step label="Build on PC" active={status === "processing"} done={false} />
        </ol>

        <div className="relative mt-5 aspect-[3/4] overflow-hidden rounded-[28px] border border-white/15 bg-panel/50 shadow-[0_20px_60px_rgba(28,20,16,.2)]">
          <video ref={videoRef} autoPlay playsInline muted className="h-full w-full object-cover opacity-90" />
          <div className="pointer-events-none absolute inset-5 rounded-2xl border border-mint/60 shadow-[inset_0_0_50px_rgba(229,189,134,.08)]" />
          {status === "recording" && <div className="absolute left-5 top-5 flex items-center gap-2 rounded-full border border-white/15 bg-[#3a302b]/85 px-3 py-1.5 text-xs font-medium text-white backdrop-blur"><span className="h-2 w-2 animate-pulse rounded-full bg-lavender" />Recording {elapsedSeconds}s <span className="text-slate-300">- target {recommendedSeconds}s</span></div>}
          {status === "recording" && captureHint && <div className="absolute left-5 right-5 top-16 rounded-xl border border-white/15 bg-[#3a302b]/80 px-3 py-2 text-xs leading-5 text-slate-100 backdrop-blur">{captureHint}</div>}
          <div aria-live="polite" className="absolute bottom-4 left-4 right-4 rounded-2xl border border-white/15 bg-[#3a302b]/85 p-4 backdrop-blur"><p className="text-sm leading-6 text-white">{message}</p>{status === "processing" && <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">{progress === null ? <div className="h-full w-1/2 animate-pulse rounded-full bg-mint" /> : <div className="h-full rounded-full bg-mint transition-all duration-500" style={{ width: `${progress}%` }} />}</div>}</div>
        </div>

        <div className="mt-5 flex justify-center gap-3">
          {status === "recording" ? (
            <button type="button" onClick={stopRecording} className={`inline-flex min-w-[172px] items-center justify-center gap-2 rounded-xl px-5 py-3 font-semibold transition ${canStop ? "bg-lavender text-ink hover:brightness-110" : "cursor-not-allowed bg-white/10 text-slate-300"}`}><Square size={17} fill="currentColor" />{canStop ? recommendedDurationReached ? "Stop now for best speed" : "Stop and upload" : `Keep scanning ${minimumSeconds - elapsedSeconds}s`}</button>
          ) : (
            <button type="button" onClick={startRecording} disabled={isBusy} className="inline-flex items-center gap-2 rounded-xl bg-mint px-5 py-3 font-semibold text-ink transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50">{isBusy ? <LoaderCircle className="animate-spin" size={17} /> : <Circle size={17} fill="currentColor" />}{status === "uploading" ? "Uploading" : status === "processing" ? "Building on PC" : "Start scan"}</button>
          )}
          <button type="button" onClick={startCamera} aria-label="Open camera preview" disabled={isBusy || status === "recording"} className="rounded-xl border border-white/15 px-4 text-slate-100 transition hover:border-mint/50 hover:bg-white/[.06] disabled:cursor-not-allowed disabled:opacity-50"><Camera size={18} /></button>
        </div>

        <input ref={fileInputRef} type="file" accept="video/*" onChange={handleFileChange} className="sr-only" />
        <button type="button" onClick={() => fileInputRef.current?.click()} disabled={isBusy || status === "recording"} className="mx-auto mt-4 flex items-center gap-2 text-sm text-slate-200 underline decoration-mint/60 underline-offset-4 transition hover:text-white disabled:cursor-not-allowed disabled:opacity-50"><Upload size={15} />Use a video already on this phone</button>

        {status === "error" && <div role="alert" className="mt-4 rounded-2xl border border-rose-200/30 bg-rose-200/[.08] p-4 text-sm leading-6 text-rose-100">{message}</div>}

        <div className="mt-8 glass rounded-2xl p-4 text-sm leading-6 text-slate-200"><Zap className="mr-2 inline text-mint" size={16} /><strong>Best result:</strong> start at a doorway, include corners and a few bridge views between walls, then stop around {recommendedSeconds} seconds. For a saved video, choose or trim a 20-60 second room loop. Avoid close-ups, blank walls, and abrupt movement.</div>
      </div>
    </main>
  );
}

function ModeCard({ active, title, detail, disabled, onClick }: { active: boolean; title: string; detail: string; disabled: boolean; onClick: () => void }) {
  return <button type="button" disabled={disabled} onClick={onClick} aria-pressed={active} className={`rounded-2xl border p-4 text-left transition disabled:cursor-not-allowed disabled:opacity-50 ${active ? "border-mint bg-mint/15 shadow-[0_10px_28px_rgba(229,189,134,.08)]" : "border-white/15 bg-white/[.05] hover:border-white/30"}`}><p className="font-medium">{title}</p><p className="mt-1 text-xs leading-5 text-slate-300">{detail}</p></button>;
}

function Step({ label, active, done }: { label: string; active: boolean; done: boolean }) {
  return <li className={`rounded-xl border px-2 py-2.5 transition ${active ? "border-mint/55 bg-mint/10 text-mint" : done ? "border-lavender/45 bg-lavender/10 text-lavender" : "border-white/10 bg-white/[.03] text-slate-400"}`}><span className="mr-1 inline-block align-[-2px]">{done ? <Check size={13} /> : <Video size={13} />}</span>{label}</li>;
}
