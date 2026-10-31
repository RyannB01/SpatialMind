import RAPIER from '@dimforge/rapier3d-compat';
import fs from 'node:fs';
import {ComponentFire} from './component-fire.mjs';
import {thermalCapacity,failureDemand} from './thermal-structure.mjs';
import {waterState,currentVelocity,dragForce,localWaterLevel} from './flood-water.mjs';
await RAPIER.init();
const input=JSON.parse(fs.readFileSync(0,'utf8')), p=input.params;
const world=new RAPIER.World({x:0,y:-9.80665,z:0});
const floodContacts=p.hazard==='flood' && p.wall_failure!==false;
const substeps=Math.max(1,Math.ceil(p.duration_s/p.steps*(floodContacts?240:120)));
const stepDt=p.duration_s/p.steps/substeps;
world.timestep=stepDt;
world.numSolverIterations=20;
world.integrationParameters.maxCcdSubsteps=4;
const moving=[],owners=new Map(),queue=new RAPIER.EventQueue(true),failures=[];
const wallParents=[],failedWallParts=[],thermalParents=[],thermalHistory=new Map();
const attachments=[],flow=currentVelocity(p);
function createBody(b,position=b.center,rotation=null) {
  const desc=b.dynamic?RAPIER.RigidBodyDesc.dynamic().setCcdEnabled(true).setCanSleep(false).setLinearDamping(.05).setAngularDamping(.4):RAPIER.RigidBodyDesc.fixed();
  if(b.dynamic)desc.setSoftCcdPrediction(.02);
  desc.setTranslation(...position);if (rotation) desc.setRotation(rotation);
  const body=world.createRigidBody(desc),entry={b,body,temperature:20};
  const total=b.colliders.reduce((sum,c)=>sum+c.volume_m3,0);
  for (const c of b.colliders) {
    const collider=RAPIER.ColliderDesc.convexHull(new Float32Array(c.vertices));
    if (!collider) throw Error('Degenerate collider: '+c.part);
    collider.setFriction(b.friction).setRestitution(0.02).setActiveEvents(RAPIER.ActiveEvents.CONTACT_FORCE_EVENTS);
    if (b.dynamic) collider.setMass(b.mass_kg*c.volume_m3/total);
    const created=world.createCollider(collider,body);owners.set(created.handle,entry);
  }
  body.recomputeMassPropertiesFromColliders();return entry;
}
for (const b of input.bodies) {const entry=createBody(b);if (b.dynamic) moving.push(entry);if(b.wall_release && b.wall_fragments?.length) wallParents.push(entry);if(b.flood_fragments?.length) attachments.push(entry);if(b.fire_release && b.fire_fragments?.length)thermalParents.push(entry);}
// Settle actual contacts before applying hazards. This is recorded explicitly.
const hazardDt=stepDt;world.timestep=1/120;
for (let i=0;i<360;i++) world.step();
world.timestep=hazardDt;
for (const o of moving) {o.initial={...o.body.translation()};o.initialRotation={...o.body.rotation()};o.body.setLinvel({x:0,y:0,z:0},true);o.body.setAngvel({x:0,y:0,z:0},true);}
const origin=p.source_position.map(v=>v*input.meters_per_unit);
const weights=moving.map(o=>Math.exp(-.5*o.b.center.reduce((sum,v,i)=>sum+(v-origin[i])**2,0)/p.source_radius_m**2)*o.b.mass_kg);
const weightSum=weights.reduce((a,b)=>a+b,0);
const fire=input.fire?new ComponentFire(input.fire,p,origin):null;let thermalElapsed=0,thermalAccumulator=0;
const frames=[],history=[];
const playback=[];let lastPlayback=-Infinity,lastFailureTime=-Infinity;
const floor=input.bodies.find(b=>b.key==='floor');
const floorTop=floor?floor.center[1]+floor.size[1]/2:-Infinity;
const vec=v=>[v.x,v.y,v.z];
function rotate(v,q) {
  const u=[q.x,q.y,q.z],cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const t=cross(u,v).map(x=>2*x),c=cross(u,t);return v.map((x,i)=>x+q.w*t[i]+c[i]);
}
function recordPlayback(t,force=false) {
  if(!p.record_playback)return;
  const interval=t-lastFailureTime<3?.1:Math.max(.1,p.duration_s/72);
  if(!force && t-lastPlayback<interval-1e-7)return;
  const objects=moving.map(o=>{const q=o.body.rotation();return {key:o.b.key,position:vec(o.body.translation()),rotation:[q.x,q.y,q.z,q.w],deformation_y:o.deformationY??1,effective_mass_kg:o.floodMass??o.b.mass_kg*(o.massFraction??1)};});
  const state=fire?.frame();
  playback.push({time_s:Math.max(0,t),objects,failed_wall_parts:[...failedWallParts],
    ...(state?{fire:{parts:state.parts.map(s=>({part:s.part,material:s.material,char_fraction:s.char_fraction,scorch_fraction:s.scorch_fraction,burning:s.burning,heat_release_w:s.heat_release_w,flame_position:s.flame_position})),
      source_patches:state.source_patches,source_power_w:state.source_power_w,smoke_layer_bottom_m:state.smoke_layer_bottom_m,ceiling_m:state.ceiling_m}}:{}),
    water_level_m:p.hazard==='flood'?(p.water_reference_y_m??0)+p.water_level_m*t/p.duration_s:null,
    outside_water_level_m:p.hazard==='flood'?(p.water_reference_y_m??0)+(p.flood_outside_level_m??p.water_level_m)*t/p.duration_s:null});
  lastPlayback=t;
}
// 27 body-space volume cells, including three vertical layers. Clip each
// cell's vertical support against the water level for continuous wet fractions.
function immersion(o,level,apply=false,outside=level) {
  const {body,b}=o,pos=body.translation(),q=body.rotation();
  const displaced=waterState(b,o.wetTime??0).volume,volumeScale=displaced/Math.max(b.displaced_volume_m3,1e-12);
  const components=b.buoyancy_components ?? [{center:[0,0,0],size:b.size,displaced_volume_m3:b.displaced_volume_m3}];
  let volume=0;const layers=[0,0,0];
  for (const component of components) {
    const size=component.size,amount=component.displaced_volume_m3*volumeScale;
    const cellHeight=Math.max(.001,(Math.abs(rotate([size[0],0,0],q)[1])+Math.abs(rotate([0,size[1],0],q)[1])+Math.abs(rotate([0,0,size[2]],q)[1]))/3);
    for (let y=0;y<3;y++) for (const x of [-1/3,0,1/3]) for (const z of [-1/3,0,1/3]) {
      const local=rotate([component.center[0]+x*size[0],component.center[1]+(y-1)*size[1]/3,component.center[2]+z*size[2]],q);
      const point={x:pos.x+local[0],y:pos.y+local[1],z:pos.z+local[2]};
      const water=localWaterLevel(point,floor,level,outside);
      const fraction=Math.max(0,Math.min(1,(Math.min(water,point.y+cellHeight/2)-Math.max(floorTop,point.y-cellHeight/2))/cellHeight));
      volume+=amount*fraction/27;layers[y]+=amount*fraction/9;
      if (apply) body.addForceAtPoint({x:0,y:1000*9.80665*amount*fraction/27,z:0},point,true);
    }
  }
  const total=Math.max(displaced,1e-12);
  return {wet:volume/total,layers:layers.map(v=>v/total),volume};
}
function releaseFixed(parent,definitions,release,t) {
  recordPlayback(t-.000001,true);lastFailureTime=t;
  parent.released=true;
  for(let i=0;i<parent.body.numColliders();i++) owners.delete(parent.body.collider(i).handle);
  world.removeRigidBody(parent.body);
  for(const b of definitions) {
    let position=b.center,rotation=null;
    if(release.bow_radians && parent.b.fire_release?.kind==='wall') {
      const config=parent.b.fire_release,normal=config.normal_axis,angle=config.bow_sign*release.bow_radians;
      const bottom=parent.b.center[1]-parent.b.size[1]/2,dy=b.center[1]-bottom;
      position=[...b.center];position[normal]+=Math.sin(angle)*dy;position[1]=bottom+Math.cos(angle)*dy;
      const axis=normal===0?2:0,signed=normal===0?-angle:angle;
      rotation={x:axis===0?Math.sin(signed/2):0,y:0,z:axis===2?Math.sin(signed/2):0,w:Math.cos(signed/2)};
    }
    const child=createBody(b,position,rotation);child.wetTime=parent.wetTime??0;child.initial={...child.body.translation()};child.initialRotation={...child.body.rotation()};moving.push(child);
  }
  failedWallParts.push(...parent.b.parts.filter(part=>part.startsWith('wall.')));
  failures.push({cause:release.cause??'wall tensile failure',support_part:release.support_part,object:parent.b.key,time_s:t,impulse_ns:0,threshold_ns:0,
    stress_pa:release.stress_pa,threshold_pa:release.threshold_pa,mode:release.mode,material:release.material,force_n:release.force_n,threshold_n:release.threshold_n,
    temperature_c:release.temperature_c,core_temperature_c:release.core_temperature_c,capacity_ratio:release.capacity_ratio,bow_radians:release.bow_radians,load_ratio:release.load_ratio,
    wet_exposure_s:release.wet_exposure_s,saturation:release.saturation,residual_strength_ratio:release.residual_strength_ratio,dry_strength_pa:release.dry_strength_pa,
    parts:definitions.map(b=>b.key),released_mass_kg:definitions.reduce((sum,b)=>sum+b.mass_kg,0)});
  recordPlayback(t,true);
}
for (let frame=0;frame<=p.steps;frame++) {
  const time=frame*p.duration_s/p.steps;
  if (frame) for (let sub=0;sub<substeps;sub++) {
    const t=(frame-1)*p.duration_s/p.steps+(sub+1)*stepDt;
    for (const parent of wallParents) {
      if(parent.released || t<parent.b.wall_release.time_s) continue;
      releaseFixed(parent,parent.b.wall_fragments,parent.b.wall_release,t);
    }
    if (p.hazard==='flood') for (const o of attachments) {
      if(o.released) continue;
      const level=(p.water_reference_y_m??0)+p.water_level_m*t/p.duration_s;
      const outside=(p.water_reference_y_m??0)+(p.flood_outside_level_m??p.water_level_m)*t/p.duration_s;
      const wet=immersion(o,level,false,outside);o.wetTime=(o.wetTime??0)+wet.wet*stepDt;
      const state=waterState(o.b,o.wetTime),drag=dragForce(o.b,[0,0,0],flow,wet.wet,stepDt,state.mass);
      const load=Math.hypot(drag[0],drag[2],Math.max(0,1000*9.80665*wet.volume-state.mass*9.80665));
      if(load>o.b.flood_attachment_force_n) releaseFixed(o,o.b.flood_fragments,{cause:'cloth washed off rail',force_n:load,threshold_n:o.b.flood_attachment_force_n},t);
    }
    const heatWeights=moving.map(o=>Math.exp(-.5*o.b.center.reduce((sum,v,i)=>sum+(v-origin[i])**2,0)/p.source_radius_m**2)*o.b.mass_kg);
    const heatWeightSum=heatWeights.reduce((a,b)=>a+b,0);
    moving.forEach((o,i)=> {
      const {body,b}=o;body.resetForces(true);body.resetTorques(true);
      if (p.hazard==='earthquake' && t<=(p.earthquake_motion_duration_s ?? p.duration_s)) body.addForce({x:-b.mass_kg*p.acceleration_g*9.80665*Math.sin(2*Math.PI*p.frequency_hz*t),y:0,z:0},true);
      if (p.hazard==='flood') {
        const level=(p.water_reference_y_m??0)+p.water_level_m*t/p.duration_s;
        const outside=(p.water_reference_y_m??0)+(p.flood_outside_level_m??p.water_level_m)*t/p.duration_s;
        const contact=immersion(o,level,false,outside);o.wetTime=(o.wetTime??0)+contact.wet*stepDt;
        const state=waterState(b,o.wetTime);
        if (b.flood_profile && Math.abs(state.mass-(o.floodMass??b.mass_kg))>.0001) {
          const total=b.colliders.reduce((sum,c)=>sum+c.volume_m3,0);
          for (let j=0;j<body.numColliders();j++) body.collider(j).setMass(state.mass*b.colliders[j].volume_m3/total);
          body.recomputeMassPropertiesFromColliders();o.floodMass=state.mass;
        }
        const {wet}=immersion(o,level,true,outside);
        const drag=dragForce(b,vec(body.linvel()),flow,wet,stepDt,state.mass);
        body.addForce({x:drag[0],y:drag[1],z:drag[2]},true);
        if (b.flood_pressure_axis!==undefined) {
          const axis=b.flood_pressure_axis,pos=body.translation(),outside=(p.water_reference_y_m??0)+(p.flood_outside_level_m??0)*t/p.duration_s;
          const bottom=pos.y-b.size[1]/2,top=pos.y+b.size[1]/2;
          const integral=h=>(Math.max(0,h-bottom)**2-Math.max(0,h-top)**2)/2;
          const area=b.colliders.reduce((sum,c)=>sum+c.volume_m3,0)/b.size[axis];
          const seal=Math.max(0,1-Math.abs(vec(pos)[axis]-b.center[axis])/(b.size[axis]+.05));
          const force=[0,0,0];force[axis]=1000*9.80665*(integral(level)-integral(outside))/b.size[1]*area*b.flood_outward_sign*seal;
          body.addForce({x:force[0],y:0,z:force[2]},true);
        }
        const w=body.angvel();body.addTorque({x:-b.mass_kg*wet*w.x,y:-b.mass_kg*wet*w.y,z:-b.mass_kg*wet*w.z},true);
      }
      if (p.hazard==='fire' && !fire) {
        const heat=heatWeightSum>0?p.heat_power_w*heatWeights[i]/heatWeightSum:0;
        const loss=p.heat_loss_rate_s,rate=heat/(b.mass_kg*b.heat_capacity_j_kg_k);
        o.temperature=loss>0?20+(o.temperature-20)*Math.exp(-loss*stepDt)+rate/loss*(1-Math.exp(-loss*stepDt)):o.temperature+rate*stepDt;
      }
    });
    if (fire) {
      thermalAccumulator+=stepDt;
      if (thermalAccumulator>=.1-1e-9 || (sub===substeps-1)) {
        const thermalDt=thermalAccumulator;
        fire.step(thermalDt,t,part=> {
          const o=moving.find(o=>o.b.parts.includes(part.part));
          if (!o) {
            const fragments=moving.filter(o=>o.b.wall_part===part.part);
            if(fragments.length)return [0,1,2].map(i=>fragments.reduce((sum,o)=>sum+vec(o.body.translation())[i],0)/fragments.length);
            return part.center;
          }
          const q=o.body.rotation(),local=part.center.map((x,i)=>x-o.b.center[i]),scale=o.deformationY??1,bottom=-o.b.size[1]/2;
          local[1]=bottom+(local[1]-bottom)*scale;
          const offset=rotate(local,q),pos=o.body.translation();
          const dimensions=[part.restSize[0],part.restSize[1]*scale,part.restSize[2]];
          const axes=dimensions.map((v,i)=>rotate([i===0?v:0,i===1?v:0,i===2?v:0],q));
          return {position:[pos.x+offset[0],pos.y+offset[1],pos.z+offset[2]],size:[0,1,2].map(i=>axes.reduce((sum,a)=>sum+Math.abs(a[i]),0))};
        });thermalElapsed=t;thermalAccumulator=0;
        const capacity=thermalCapacity(fire.frame().parts,thermalDt,thermalHistory);
        for (const parent of thermalParents) {
          if(parent.released)continue;
          const config=parent.b.fire_release;
          const lower=config.support_parts??[];
          const supportLost=(config.support_part && failedWallParts.includes(config.support_part)) ||
            (lower.length && (config.support_mode==='all'?lower.every(name=>failedWallParts.includes(name)):lower.some(name=>failedWallParts.includes(name))));
          const state=failureDemand(config,capacity.filter(part=>parent.b.parts.includes(part.part)));
          if(supportLost || (state.failed && (config.kind==='wall'?p.wall_failure!==false:p.enable_breakage!==false))) {
            const release={...state,cause:supportLost?'fire support loss':config.kind==='wall'?'fire wall capacity failure':'fire assembly capacity failure',
              support_part:config.support_part,mode:supportLost?(config.kind==='wall'?'all adjoining lower wall supports failed':'attachment released with thermally failed wall'):state.mode};
            releaseFixed(parent,parent.b.fire_fragments,release,t);
            fire.events.push({type:release.cause,part:parent.b.key,time_s:t,temperature_c:state.temperature_c,capacity_ratio:state.capacity_ratio});
          }
        }
        for (const o of moving) {
          const state=fire.bodyState(o.b.fragment_of??o.b.key,o.b.parts);o.temperature=state.temperature;o.thermalDamage=state.damage;o.structuralDamage=state.structuralDamage;
          const structure=capacity.filter(part=>o.b.parts.includes(part.part) && ['wood','metal','plastic'].includes(part.material));
          o.residualCapacity=structure.length?Math.min(...structure.map(part=>part.capacity)):1;
          const remaining=Math.max(.1,1-state.burned);
          if (Math.abs(remaining-(o.massFraction??1))>.01) {
            o.massFraction=remaining;
            const volume=o.b.colliders.reduce((sum,c)=>sum+c.volume_m3,0);
            for (let i=0;i<o.body.numColliders();i++) o.body.collider(i).setMass(o.b.mass_kg*remaining*o.b.colliders[i].volume_m3/volume);
            o.body.recomputeMassPropertiesFromColliders();
          }
          const scale=1-.65*state.soften;
          if (Math.abs(scale-(o.deformationY??1))>.02) {
            o.deformationY=scale;const bottom=-o.b.size[1]/2;
            for (let i=0;i<o.body.numColliders();i++) {
              const collider=o.body.collider(i),vertices=[...o.b.colliders[i].vertices];
              for (let j=1;j<vertices.length;j+=3) vertices[j]=bottom+(vertices[j]-bottom)*scale;
              collider.setShape(new RAPIER.ConvexPolyhedron(new Float32Array(vertices)));
            }
            if (!o.softened) {o.softened=true;fire.events.push({type:'softening',part:o.b.key,time_s:t});}
          }
        }
      }
    }
    world.step(queue);
    const pending=new Map();
    queue.drainContactForceEvents(event=> {
      const impulse=event.totalForceMagnitude()*stepDt;
      for (const handle of [event.collider1(),event.collider2()]) {
        const o=owners.get(handle);
        if (p.enable_breakage!==false && o?.b.dynamic && o.b.fragments?.length && impulse>o.b.break_impulse_ns) pending.set(o,Math.max(pending.get(o)??0,impulse));
      }
    });
    if (fire && p.enable_breakage!==false) for (const o of moving) {
      if (o.b.fragments?.length && o.residualCapacity<(p.fire_cold_utilization??.25)) pending.set(o,0);
    }
    for (const [parent,impulse] of pending) {
      recordPlayback(t-.000001,true);lastFailureTime=t;
      const parentMass=parent.body.mass();
      const pos={...parent.body.translation()},q={...parent.body.rotation()},v={...parent.body.linvel()},w={...parent.body.angvel()},com={...parent.body.worldCom()};
      for (let i=0;i<parent.body.numColliders();i++) owners.delete(parent.body.collider(i).handle);
      world.removeRigidBody(parent.body);moving.splice(moving.indexOf(parent),1);
      const released=[];
      for (const b of parent.b.fragments) {
        const offset=b.center.map((x,i)=>x-parent.b.center[i]),rotated=rotate(offset,q);
        const child=createBody(b,[pos.x+rotated[0],pos.y+rotated[1],pos.z+rotated[2]],q),c=child.body.worldCom();
        child.massFraction=parentMass/parent.b.mass_kg;
        for (let i=0;i<child.body.numColliders();i++) child.body.collider(i).setMass(child.body.collider(i).mass()*child.massFraction);
        child.body.recomputeMassPropertiesFromColliders();
        const r={x:c.x-com.x,y:c.y-com.y,z:c.z-com.z};
        child.body.setLinvel({x:v.x+w.y*r.z-w.z*r.y,y:v.y+w.z*r.x-w.x*r.z,z:v.z+w.x*r.y-w.y*r.x},true);child.body.setAngvel(w,true);
        const initialOffset=rotate(offset,parent.initialRotation);child.initial={x:parent.initial.x+initialOffset[0],y:parent.initial.y+initialOffset[1],z:parent.initial.z+initialOffset[2]};
        child.initialRotation=parent.initialRotation;child.temperature=parent.temperature;moving.push(child);released.push(child);
      }
      const momentum=released.reduce((sum,o)=>{const v=o.body.linvel();return [sum[0]+o.body.mass()*v.x,sum[1]+o.body.mass()*v.y,sum[2]+o.body.mass()*v.z];},[0,0,0]);
      const momentumError=Math.hypot(momentum[0]-parentMass*v.x,momentum[1]-parentMass*v.y,momentum[2]-parentMass*v.z);
      failures.push({cause:impulse===0?'thermal strength loss':'contact impulse',capacity_ratio:parent.residualCapacity,load_ratio:impulse===0?(p.fire_cold_utilization??.25):undefined,linear_momentum_error_kg_m_s:momentumError,object:parent.b.key,time_s:t,impulse_ns:impulse,threshold_ns:parent.b.break_impulse_ns,parts:parent.b.fragments.map(b=>b.key),released_mass_kg:released.reduce((sum,o)=>sum+o.body.mass(),0)});
      recordPlayback(t,true);
    }
    recordPlayback(t);
  }
  const objects=moving.map(o=> {
    const pos=o.body.translation(),q=o.body.rotation();
    const submerged=p.hazard==='flood'?immersion(o,(p.water_reference_y_m??0)+p.water_level_m*time/p.duration_s,false,(p.water_reference_y_m??0)+(p.flood_outside_level_m??p.water_level_m)*time/p.duration_s):{wet:0,layers:[0,0,0],volume:0};
    const waterStateNow=waterState(o.b,o.wetTime??0);
    return {key:o.b.key,parts:o.b.parts,position:vec(pos),rotation:[q.x,q.y,q.z,q.w],temperature_c:o.temperature,effective_mass_kg:o.floodMass??o.b.mass_kg*(o.massFraction??1),absorbed_water_kg:waterStateNow.absorbed,trapped_air_m3:waterStateNow.air,deformation_y:o.deformationY??1,thermal_damage:o.thermalDamage??0,
            submerged_fraction:submerged.wet,submerged_volume_m3:submerged.volume,wet_layers:submerged.layers,buoyancy_n:1000*9.80665*submerged.volume,
            displacement_m:Math.hypot(pos.x-o.initial.x,pos.y-o.initial.y,pos.z-o.initial.z),speed_m_s:Math.hypot(...vec(o.body.linvel()))};
  });
  const water=(p.water_reference_y_m??0)+p.water_level_m*time/p.duration_s;
  frames.push({time_s:time,damage:[],objects,failed_wall_parts:[...failedWallParts],...(fire?{fire:fire.frame(),thermal_structure:[...thermalHistory.values()].map(p=>({part:p.part,material:p.material,residual_capacity:p.capacity,exposure_dose:p.dose,temperature_c:p.temperature_c,core_temperature_c:p.core_temperature_c}))}:{}),water_level_m:p.hazard==='flood'?water:null,outside_water_level_m:p.hazard==='flood'?(p.flood_outside_level_m??p.water_level_m)*time/p.duration_s+(p.water_reference_y_m??0):null});
  history.push({time_s:time,max_temperature_c:Math.max(20,...objects.map(o=>o.temperature_c),...(fire?fire.parts.map(p=>p.temperature):[])),
                submerged_objects:objects.filter(o=>o.submerged_fraction>1e-6).length,
                max_displacement_m:Math.max(0,...objects.map(o=>o.displacement_m)),max_water_pressure_pa:p.hazard==='flood'?1000*9.80665*p.water_level_m*time/p.duration_s:0,
                mean_damage:failures.length/Math.max(1,input.bodies.filter(b=>b.dynamic).length),broken_objects:failures.length,max_object_speed_m_s:Math.max(0,...objects.map(o=>o.speed_m_s))});
  if(frame===0 || frame===p.steps)recordPlayback(time,true);
}
queue.free();world.free();process.stdout.write(JSON.stringify({frames,history,failures,...(p.record_playback?{playback_frames:playback}:{}),...(fire?{fire_summary:{events:fire.events,energy:fire.frame().energy,limitation:input.fire.limitation,version:input.fire.version}}:{})}));
