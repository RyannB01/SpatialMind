// Reduced, energy-accounted component fire. All coefficients are reference inputs.
const norm=v=>Math.hypot(...v),sub=(a,b)=>a.map((v,i)=>v-b[i]);
export function blocked(a,b,boxes,skip) {
  for (const box of boxes) {
    if (Array.isArray(skip)?skip.includes(box.part):box.part===skip) continue;
    let lo=.001,hi=.999;
    for (let axis=0;axis<3;axis++) {
      const center=box.position??box.center;
      const d=b[axis]-a[axis],min=center[axis]-box.size[axis]/2,max=center[axis]+box.size[axis]/2;
      if (Math.abs(d)<1e-10) {if (a[axis]<min || a[axis]>max) {lo=1;hi=0;break;}}
      else {const x=(min-a[axis])/d,y=(max-a[axis])/d;lo=Math.max(lo,Math.min(x,y));hi=Math.min(hi,Math.max(x,y));}
    }
    if (lo<=hi) return true;
  }
  return false;
}
export class ComponentFire {
  constructor(snapshot,params,origin) {
    this.p=params;this.origin=origin;this.events=[];this.elapsed=0;this.ignitionEnergy=0;this.fuelEnergy=0;this.absorbedEnergy=0;this.lostEnergy=0;this.smokeMass=0;
    this.parts=snapshot.parts.flatMap(p=> {
      const count=Math.min(6,Math.max(1,p.vertical_zones??1));
      return Array.from({length:count},(_,index)=> {
        const size=[...p.size];size[1]/=count;
        const center=[...p.center];center[1]+=p.size[1]*((index+.5)/count-.5);
        const mass=p.mass_kg/count;
        return {...p,zone_id:`${p.part}::thermal-${index}`,zone_index:index,zone_count:count,
          center,restCenter:[...center],size,restSize:[...size],mass_kg:mass,skin_mass_kg:p.skin_mass_kg/count,area_m2:p.area_m2/count,
          temperature:20,core:20,fuel:mass*p.fuel_fraction,burned:0,char:0,scorch:0,burning:false,damage:0,soften:0,power:0,position:[...center]};
      });
    });
    this.groups=[...new Set(this.parts.map(p=>p.part))].map(name=>this.parts.filter(p=>p.part===name));
    // A single reference room-air reservoir carries heat around occluding furniture.
    // It is deliberately not a resolved plume, smoke layer, or ventilation model.
    this.gasCapacity=(snapshot.room_volume_m3??0)*1.2*1005;this.gasTemperature=20;
    this.boxes=[];
    this.ceil=Math.max(...this.parts.map(p=>p.center[1]+p.size[1]/2));
    const floor=this.parts.find(p=>p.part==='floor.slab');this.floorTop=floor?floor.center[1]+floor.size[1]/2:0;this.area=floor?floor.size[0]*floor.size[2]:12;
    this.sourceKind=params.fire_source??'point';this.sourcePatches=[];
    if (this.sourceKind==='floor') {
      if (!floor) throw Error('Entire-floor fire requires an explicit floor component');
      const nx=Math.min(8,Math.max(2,Math.ceil(floor.size[0]/.6))),nz=Math.min(8,Math.max(2,Math.ceil(floor.size[2]/.6)));
      for (let x=0;x<nx;x++) for (let z=0;z<nz;z++) this.sourcePatches.push({
        position:[floor.center[0]-floor.size[0]/2+(x+.5)*floor.size[0]/nx,this.floorTop+.02,floor.center[2]-floor.size[2]/2+(z+.5)*floor.size[2]/nz],
        floor_base:true,power:params.heat_power_w/(nx*nz),footprint:[floor.size[0]/nx,floor.size[2]/nz],part:null});
    } else this.sourcePatches.push({position:origin,power:params.heat_power_w,part:null});

  }
  step(dt,time,positionForPart) {
    for (const part of this.parts) {
      const transformed=positionForPart(part);
      if (Array.isArray(transformed)) part.position=transformed;
      else {part.position=transformed.position;part.size=transformed.size;}
    }
    // Occlusion uses original physical panels, not artificial thermal boundaries.
    this.boxes=this.groups.map(group=> {
      const low=[0,1,2].map(i=>Math.min(...group.map(p=>p.position[i]-p.size[i]/2)));
      const high=[0,1,2].map(i=>Math.max(...group.map(p=>p.position[i]+p.size[i]/2)));
      return {part:group[0].part,center:low.map((v,i)=>(v+high[i])/2),size:low.map((v,i)=>high[i]-v)};
    });
    const emitters=[...this.sourcePatches];
    let demand=0;
    for (const part of this.parts) {
      if ((this.p.fire_ventilation_limit_w??300000)>0 && !part.burning && part.ignition_c!=null && part.temperature>=part.ignition_c && part.fuel>0) {
        part.burning=true;this.events.push({type:'ignition',part:part.part,zone:part.zone_index,zones:part.zone_count,material:part.material,time_s:time,temperature_c:part.temperature});
      }
      part.power=part.burning?Math.min(part.hrr_w_m2*part.area_m2*.25,part.fuel*part.heat_of_combustion/dt):0;demand+=part.power;
    }
    const limit=this.p.fire_ventilation_limit_w??300000,vent=demand>0?Math.min(1,limit/demand):0;
    for (const part of this.parts) {
      part.power*=vent;
      if (part.power>0) {
        const mass=part.power*dt/part.heat_of_combustion;part.fuel=Math.max(0,part.fuel-mass);part.burned+=mass;part.char=Math.min(.95,1-Math.exp(-part.burned/Math.max(.001,part.skin_mass_kg*.1)));this.smokeMass+=mass*.08;
        this.fuelEnergy+=part.power*dt;emitters.push({position:part.position,power:part.power,part:part.part,zone_id:part.zone_id});
      }
      if (part.burning && part.fuel<1e-8) {part.burning=false;this.events.push({type:'burnout',part:part.part,time_s:time});}
    }
    const heat=new Float64Array(this.parts.length),floorHeat=new Float64Array(this.parts.length);
    // Fixed floor burners refresh geometric exposure at 2 Hz; heat integration
    // remains at the solver thermal step and preserves the source energy bound.
    const reuseFloor=this.sourceKind==='floor' && this.floorHeat && time-this.floorHeatTime<.5-1e-8;
    for (const emitter of emitters) {
      if (!emitter.power || (emitter.floor_base && reuseFloor)) continue;
      const receiver=emitter.floor_base?floorHeat:heat;
      const weights=this.parts.map(part=> {
        if (emitter.zone_id===part.zone_id) return 0;
        // A custom source on/inside a component deposits local heat directly.
        if (emitter.position.every((v,i)=>Math.abs(v-part.position[i])<=part.size[i]/2+1e-8)) return .8;
        // Nearest point on the component box receives exposure, not empty room pixels.
        const target=part.position.map((c,i)=>Math.max(c-part.size[i]/2,Math.min(c+part.size[i]/2,emitter.position[i])));
        if (blocked(emitter.position,target,this.boxes,[part.part,emitter.part])) return 0;
        const delta=sub(target,emitter.position),distance=Math.max(.12,norm(delta));
        // Bound the apparent solid angle. A large floor/wall must not absorb
        // almost all the heat merely because its nearest point is close.
        const direction=delta.map(v=>Math.abs(v)/distance);
        const projected=direction[0]*part.size[1]*part.size[2]+direction[1]*part.size[0]*part.size[2]+direction[2]*part.size[0]*part.size[1];
        const radiation=.35*Math.min(.5,projected/(4*Math.PI*distance*distance));
        const horizontal=Math.hypot(delta[0],delta[2]),width=.25+.12*Math.max(0,delta[1]);
        // Plume exposure is upward only; a floor under the source gets radiation.
        const capture=1-Math.exp(-part.size[0]*part.size[2]/(Math.PI*width*width));
        const plume=delta[1]>.03?.55*capture*Math.exp(-horizontal*horizontal/(2*width*width))/(1+.15*delta[1]**2):0;
        return Math.max(0,radiation+plume);
      });
      const own=this.parts.findIndex(p=>p.zone_id===emitter.zone_id);
      if (own>=0) receiver[own]+=emitter.power*.2;
      const cap=own>=0?.6:.8;
      const total=weights.reduce((a,b)=>a+b,0),factor=total>cap?cap/total:1;
      weights.forEach((w,i)=>receiver[i]+=emitter.power*w*factor);
    }
    if (this.sourceKind==='floor') {
      if (!reuseFloor) {this.floorHeat=floorHeat;this.floorHeatTime=time;}
      for (let i=0;i<heat.length;i++) heat[i]+=this.floorHeat[i];
    }
    this.ignitionEnergy+=this.p.heat_power_w*dt;
    if (this.gasCapacity>0) {
      const totalPower=emitters.reduce((s,e)=>s+e.power,0),directPower=heat.reduce((s,h)=>s+h,0);
      const gasHeat=Math.max(0,totalPower-directPower)*.8*dt;
      this.gasTemperature+=gasHeat/this.gasCapacity;this.absorbedEnergy+=gasHeat;
      // Unresolved air replacement: fixed reference 0.02/s, accounted as a loss.
      const before=this.gasTemperature;
      this.gasTemperature=20+(before-20)*Math.exp(-.02*dt);
      this.lostEnergy+=(before-this.gasTemperature)*this.gasCapacity;
    }
    for (let i=0;i<this.parts.length;i++) {
      const part=this.parts[i],capacity=part.skin_mass_kg*part.cp,bulk=Math.max(0,part.mass_kg-part.skin_mass_kg)*part.cp;
      // Exact two-capacity conduction exchange conserves energy without dt instability.
      const conduct=part.conductivity*part.area_m2/.03;
      if (bulk>1e-8) {
        const difference=part.temperature-part.core,equilibrium=(capacity*part.temperature+bulk*part.core)/(capacity+bulk);
        const decayed=difference*Math.exp(-conduct*(1/capacity+1/bulk)*dt);
        part.temperature=equilibrium+bulk/(capacity+bulk)*decayed;part.core=equilibrium-capacity/(capacity+bulk)*decayed;
      }
      part.temperature+=heat[i]*dt/capacity;this.absorbedEnergy+=heat[i]*dt;
      if (this.gasCapacity>0) {
        const gasK=this.gasTemperature+273.15,skinK=part.temperature+273.15;
        const transfer=(8+5.67e-8*.2*(gasK*gasK+skinK*skinK)*(gasK+skinK))*part.area_m2;
        const difference=this.gasTemperature-part.temperature;
        const exchange=difference*(1-Math.exp(-transfer*(1/capacity+1/this.gasCapacity)*dt))/(1/capacity+1/this.gasCapacity);
        part.temperature+=exchange/capacity;this.gasTemperature-=exchange/this.gasCapacity;
      }
      const previous=part.temperature;
      const radiative=5.67e-8*.85*((part.temperature+273.15)**4-293.15**4)/Math.max(part.temperature-20,1e-8);
      // Enclosed furniture exchanges heat with room air above. Sending it also
      // directly to 20 C creates a fictitious outdoor sink on every cabinet panel.
      // Only the explicitly tagged room envelope loses heat to outside ambient.
      const cooling=this.gasCapacity>0?0:(8+radiative)*part.area_m2/capacity+(this.p.heat_loss_rate_s??0);
      part.temperature=20+(part.temperature-20)*Math.exp(-cooling*dt);
      this.lostEnergy+=(previous-part.temperature)*capacity;
      if(this.gasCapacity>0 && part.ambient_boundary && bulk>1e-8) {
        // The inner face cannot radiate through solid masonry to outdoor ambient.
        // Heat reaches the exterior/core reservoir by the conduction exchange above.
        const exterior=part.core,externalRadiation=5.67e-8*.85*((exterior+273.15)**4-293.15**4)/Math.max(exterior-20,1e-8);
        part.core=20+(exterior-20)*Math.exp(-(8+externalRadiation)*part.area_m2/bulk*dt);
        this.lostEnergy+=(exterior-part.core)*bulk;
      }
      const damage=Math.min(1,Math.max(0,(part.temperature-part.degradation_c)/Math.max(100,(part.ignition_c??600)-part.degradation_c+100)));
      part.damage=Math.max(part.damage,damage);
      if (part.material==='wood') part.scorch=Math.min(1,part.scorch+dt*.015*Math.max(0,(part.temperature-part.degradation_c)/Math.max(1,(part.ignition_c??320)-part.degradation_c)));
      if (part.material==='plastic') part.soften=Math.max(part.soften,Math.min(1,Math.max(0,(part.temperature-part.degradation_c)/120)));
    }
    this.elapsed=time;
  }
  bodyState(key,names=null) {
    const parts=this.parts.filter(p=>p.body_key===key && (!names || names.includes(p.part)));
    const structural=this.groups.filter(g=>g[0].body_key===key && (!names || names.includes(g[0].part)) && ["wood","metal","plastic"].includes(g[0].material));
    return {temperature:parts.length?Math.max(...parts.map(p=>p.temperature)):20,
      damage:Math.max(0,...parts.map(p=>p.damage)),
      structuralDamage:Math.max(0,...structural.map(g=>g.reduce((s,p)=>s+p.damage*p.area_m2,0)/Math.max(1e-9,g.reduce((s,p)=>s+p.area_m2,0)))),
      soften:Math.max(0,...parts.filter(p=>p.material==='plastic').map(p=>p.soften)),
      burned:parts.reduce((s,p)=>s+p.burned,0)/Math.max(.005,parts.reduce((s,p)=>s+p.mass_kg,0))};
  }
  frame() {
    const depth=Math.min(this.ceil,Math.max(0,this.smokeMass*15/this.area));
    const state=p=>({position:p.position,rest_center:p.restCenter,rest_size:p.restSize,
      flame_position:[p.position[0],Math.max(this.floorTop+.01,p.position[1]-p.size[1]/2),p.position[2]],
      char_fraction:p.char,scorch_fraction:p.scorch,softening_fraction:p.soften,temperature_c:p.temperature,
      core_temperature_c:p.core,burning:p.burning,heat_release_w:p.power,
      burned_fraction:p.burned/Math.max(.005,p.mass_kg*p.fuel_fraction),damage:p.damage});
    const parts=this.groups.map(group=> {
      const first=group[0],mass=group.reduce((s,p)=>s+p.mass_kg,0),fuel=group.reduce((s,p)=>s+p.mass_kg*p.fuel_fraction,0);
      const strongest=group.reduce((a,b)=>b.power>a.power?b:a);
      const weighted=field=>group.reduce((s,p)=>s+p[field]*p.mass_kg,0)/Math.max(1e-9,mass);
      return {...state(first),part:first.part,body_key:first.body_key,material:first.material,
        position:[0,1,2].map(i=>group.reduce((s,p)=>s+p.position[i],0)/group.length),
        flame_position:state(strongest).flame_position,temperature_c:Math.max(...group.map(p=>p.temperature)),
        core_temperature_c:weighted('core'),char_fraction:weighted('char'),scorch_fraction:weighted('scorch'),
        burned_fraction:group.reduce((s,p)=>s+p.burned,0)/Math.max(.005,fuel),
        burning:group.some(p=>p.burning),heat_release_w:group.reduce((s,p)=>s+p.power,0),
        damage:weighted('damage'),zones:group.length>1?group.map(state):undefined};
    });
    return {parts,gas_temperature_c:this.gasTemperature,
      source_kind:this.sourceKind,source_patches:this.sourcePatches,source_position:this.origin,source_power_w:this.p.heat_power_w,heat_release_w:this.p.heat_power_w+this.parts.reduce((s,p)=>s+p.power,0),smoke_mass_kg:this.smokeMass,smoke_layer_bottom_m:this.ceil-depth,ceiling_m:this.ceil,
      energy:{ignition_j:this.ignitionEnergy,fuel_j:this.fuelEnergy,absorbed_j:this.absorbedEnergy,cooling_j:this.lostEnergy,gas_stored_j:(this.gasTemperature-20)*this.gasCapacity,stored_j:this.parts.reduce((s,p)=>s+(p.temperature-20)*p.skin_mass_kg*p.cp+(p.core-20)*Math.max(0,p.mass_kg-p.skin_mass_kg)*p.cp,(this.gasTemperature-20)*this.gasCapacity)}};
  }
}
