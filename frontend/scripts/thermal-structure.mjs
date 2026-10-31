// These reduced curves and restraint/load assumptions are scenario inputs, not material tests.
const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v));
function interpolate(x,points) {
  for(let i=1;i<points.length;i++)if(x<=points[i][0]) {
    const [a,u]=points[i-1],[b,v]=points[i];return u+(v-u)*clamp((x-a)/(b-a));
  }
  return points.at(-1)[1];
}
export function residualStrength(material,surface,core,burned=0,softening=0,dose=0) {
  const curves={
    metal:[[20,1],[200,1],[400,.9],[600,.47],[800,.11],[1000,.04]],
    concrete:[[20,1],[100,1],[300,.9],[500,.6],[700,.3],[900,.1]],
    plaster:[[20,1],[100,.95],[200,.65],[400,.2],[600,.05]],
    drywall:[[20,1],[100,.95],[200,.55],[400,.15],[600,.03]],
    wood:[[20,1],[100,.9],[200,.65],[300,.25],[500,.04]],
    plastic:[[20,1],[80,1],[120,.6],[200,.08],[350,.01]],
    glass:[[20,1],[300,.9],[500,.6],[700,.1]]};
  const curve=curves[material];if(!curve)return 1;
  // A hot exposed face is not evidence that the whole cross section is equally hot.
  const section=.45*interpolate(surface,curve)+.55*interpolate(core,curve);
  const loss=['wood','plastic'].includes(material)?Math.max(.01,1-clamp(burned))**2:1;
  const softened=material==='plastic'?Math.max(.03,1-.95*softening):1;
  return clamp(section*loss*softened*Math.exp(-.12*dose),.005,1);
}
export function thermalCapacity(parts,dt,previous=new Map()) {
  return parts.map(part=> {
    const old=previous.get(part.part)??{dose:0,capacity:1};
    const onset={plaster:100,drywall:100,concrete:300,wood:200,metal:400,plastic:100,glass:350}[part.material]??Infinity;
    const dose=old.dose+dt*Math.max(0,(part.temperature_c-onset)/300)/300;
    const capacity=Math.min(old.capacity,residualStrength(part.material,part.temperature_c,part.core_temperature_c??part.temperature_c,
                   part.burned_fraction,part.softening_fraction??0,dose));
    const state={...part,dose,capacity};previous.set(part.part,state);return state;
  });
}
export function failureDemand(config,parts) {
  if(!parts.length)return {failed:false,capacity_ratio:1};
  const capacity=Math.min(...parts.map(p=>p.capacity));
  const surface=Math.max(...parts.map(p=>p.temperature_c)),core=Math.max(...parts.map(p=>p.core_temperature_c??p.temperature_c));
  if(config.kind==='assembly')return {failed:capacity<config.cold_utilization,capacity_ratio:capacity,
    temperature_c:surface,core_temperature_c:core,load_ratio:config.cold_utilization,mode:'thermal residual assembly capacity below assumed gravity demand'};
  const gradient=Math.max(0,surface-core),h=config.height_m,t=config.thickness_m;
  const bow=Math.min(h*.08,config.expansion_1_k*gradient*h*h/(8*t));
  const stress=config.young_pa*config.expansion_1_k*gradient*config.restraint_ratio+
               6*config.density_kg_m3*9.80665*h*bow/t;
  const strength=config.strength_pa*capacity;
  return {failed:stress>strength,capacity_ratio:capacity,temperature_c:surface,core_temperature_c:core,
          stress_pa:stress,threshold_pa:strength,material:config.material,
          bow_radians:Math.min(.25,config.expansion_1_k*gradient*h/(2*t)),
          mode:'restrained thermal gradient and gravity eccentricity exceed residual wall capacity'};
}
