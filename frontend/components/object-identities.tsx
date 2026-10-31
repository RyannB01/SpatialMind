"use client";

export type Recognition = {status:"supported"|"confirmed"|"detected"|"tentative"|"unclassified";category:string;display_label:string;score?:number;basis:string;alternatives:Array<{label:string;score:number;view_count:number;reasons:string[]}>};
export type Refinement = {support_points:number;yaw_deg:number;changes:string[];reason?:string};
export type IdentityEntity = {id:number;key:string;label:string;recognition?:Recognition;refinement?:Refinement;protection?:{locked:boolean};identity?:{group:"confirmed"|"detected"|"estimated"|"unclassified"|"structure";primary_label:string;classification_supported:boolean;human_confirmed:boolean};detection?:{label:string;confidence?:number;views:string[]}|null;estimation?:Recognition|null;estimated_behavior?:{category:string;material_prior:string|null;physics:{mass_kg:number;dynamic:boolean};basis:string;limitation:string}|null};

export function ObjectIdentities({entities}:{entities:IdentityEntity[]}) {
  const group=(e:IdentityEntity)=>e.identity?.group ?? (e.recognition?.status==="confirmed" ? "confirmed" : (e.recognition?.status==="supported" || e.recognition?.status==="detected") ? "detected" : e.recognition?.status==="tentative" ? "estimated" : e.recognition ? "unclassified" : "structure");
  const detected=entities.filter(e=>["confirmed","detected"].includes(group(e)));
  const estimated=entities.filter(e=>group(e)==="estimated");
  const unknown=entities.filter(e=>group(e)==="unclassified");
  return <div className="mt-4 space-y-5">
    <section aria-label="Confirmed and detected objects" className="rounded-xl border border-mint/30 p-4">
      <h3 className="font-semibold">Confirmed &amp; detected objects <span className="text-sm font-normal">({detected.length})</span></h3>
      <p className="mt-2 text-xs text-slate-300">Original labels are retained. These objects are excluded from estimation. Detector observations remain distinct from human confirmation.</p>
      <div className="mt-3 space-y-2">{detected.map(e=><details key={e.key} className="rounded-lg border border-white/15 p-3 text-sm">
        <summary className="cursor-pointer"><span>{e.identity?.primary_label ?? e.label}</span><span className="ml-2 text-xs text-mint">{group(e)==="confirmed" ? "Confirmed" : e.identity?.classification_supported || e.recognition?.status==="supported" ? "Supported detection" : "Original detection"}</span></summary>
        {e.detection && <p className="mt-2 text-xs text-slate-300">Original detector class: {e.detection.label}{e.detection.views?.length ? ` · ${e.detection.views.length} views` : ""}.</p>}
        {e.protection?.locked && <p className="mt-2 text-xs text-mint">Protected identity, material, shape and behaviour.</p>}
      </details>)}</div>
      {!detected.length && <p className="mt-3 text-xs text-slate-400">No confirmed or supported detector observations for this scan yet.</p>}
    </section>
    <section aria-label="Estimated objects" className="rounded-xl border border-amber-200/25 p-4">
      <h3 className="font-semibold">Estimated objects <span className="text-sm font-normal">({estimated.length})</span></h3>
      <p className="mt-2 text-xs text-slate-300">Estimation applies only to objects without an established identity. Their estimated categories guide movement, flooding and fire assumptions; identities remain tentative. Already labelled objects are skipped.</p>
      <div className="mt-3 space-y-2">{estimated.map(e=>{
        const rec=e.estimation ?? e.recognition;
        return <details key={e.key} className="rounded-lg border border-white/15 p-3 text-sm">
          <summary className="cursor-pointer"><span>{rec?.display_label ?? e.label}</span><span className="ml-2 text-xs text-amber-200">Estimated object</span></summary>
          <p className="mt-2 text-xs text-slate-300">{rec?.basis}</p>
          {e.estimated_behavior ? <p className="mt-2 text-xs text-amber-200">Scenario behaviour: {e.estimated_behavior.category} · {e.estimated_behavior.physics.dynamic ? "assumed free object" : "assumed wall attachment"} · {e.estimated_behavior.physics.mass_kg.toFixed(2)} kg reference mass. {e.estimated_behavior.material_prior ? `Unknown material uses a ${e.estimated_behavior.material_prior} scenario assumption; observed materials take priority.` : "Material remains unresolved; heating without guessed fuel."}</p> : <p className="mt-2 text-xs text-slate-400">No usable behaviour estimate; retained as a reference obstacle.</p>}
          <ul className="mt-2 space-y-1 text-xs">{rec?.alternatives.map(c=><li key={c.label}><span className="capitalize">{c.label}</span> · evidence score {c.score.toFixed(2)}{c.view_count ? ` · ${c.view_count} tracked views` : " · geometry estimate"}<p className="text-slate-400">{c.reasons.join("; ")}</p></li>)}</ul>
          {e.refinement && <p className="mt-3 text-xs text-slate-400">{e.refinement.support_points} observed points. {e.refinement.changes.join(". ") || e.refinement.reason || "Existing geometry retained"}</p>}
        </details>;
      })}</div>
      {!estimated.length && <p className="mt-3 text-xs text-slate-400">No estimates for this scan.</p>}
    </section>
    {!!unknown.length && <section aria-label="Unclassified objects" className="rounded-xl border border-white/15 p-4"><h3 className="font-semibold">Unclassified objects ({unknown.length})</h3><p className="mt-2 text-xs text-slate-300">Observed geometry without enough evidence for an identity.</p><ul className="mt-2 space-y-1 text-sm">{unknown.map(e=><li key={e.key}>{e.label}</li>)}</ul></section>}
  </div>;
}
