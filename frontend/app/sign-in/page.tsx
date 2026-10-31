"use client";
import { useState } from "react";
export default function SignIn() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  return <main className="grid-bg flex min-h-screen items-center justify-center p-6"><form className="glass w-full max-w-sm rounded-3xl p-7" onSubmit={async event => {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      const response = await fetch("/api/auth/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username, password }) });
      const value = await response.json();
      if (!response.ok) throw new Error(value.detail ?? "Sign-in failed");
      window.location.assign("/library");
    } catch (error) { setMessage((error as Error).message); } finally { setBusy(false); }
  }}><h1 className="text-2xl font-semibold">Sign in to SpatialMind</h1><p className="mt-2 text-sm text-slate-300">Use the account created on this PC.</p><label className="mt-5 block text-sm">Username<input autoComplete="username" required className="mt-1 w-full rounded-lg border border-white/20 bg-black/20 p-2" value={username} onChange={e => setUsername(e.target.value)} /></label><label className="mt-4 block text-sm">Password<input autoComplete="current-password" required type="password" className="mt-1 w-full rounded-lg border border-white/20 bg-black/20 p-2" value={password} onChange={e => setPassword(e.target.value)} /></label>{message && <p className="mt-3 text-sm" role="alert">{message}</p>}<button disabled={busy} className="mt-6 w-full rounded-lg bg-mint p-3 font-medium text-ink disabled:opacity-50">{busy ? "Signing in…" : "Sign in"}</button></form></main>;
}
