// Separate post-event stage: no buoyancy, current, heat or new fracture impulses.
import RAPIER from '@dimforge/rapier3d-compat';
import fs from 'node:fs';
await RAPIER.init();
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const world=new RAPIER.World({x:0,y:0,z:-9.80665});
world.timestep=1/120;world.numSolverIterations=20;world.integrationParameters.maxCcdSubsteps=4;
const dynamic=[];
for (const b of input.bodies) {
  const desc=b.dynamic?RAPIER.RigidBodyDesc.dynamic().setCcdEnabled(true).setSoftCcdPrediction(.02).setLinearDamping(.05).setAngularDamping(.4):RAPIER.RigidBodyDesc.fixed();
  desc.setTranslation(...b.center);
  const body=world.createRigidBody(desc);
  for (const part of b.parts) {
    const collider=RAPIER.ColliderDesc.convexHull(new Float32Array(part.vertices));
    if (!collider) throw Error('Degenerate aftermath collider: '+part.name);
    collider.setFriction(b.friction).setRestitution(.02);
    if (b.dynamic) collider.setMass(b.mass/b.parts.length);
    world.createCollider(collider,body);
  }
  if(b.dynamic) dynamic.push({body,key:b.key});
}
const vec=v=>[v.x,v.y,v.z];
const poses=()=>dynamic.map(({body,key})=>{const q=body.rotation();return {key,position:vec(body.translation()),rotation:[q.x,q.y,q.z,q.w],speed_m_s:Math.hypot(...vec(body.linvel()))};});
const frames=[{time_s:0,objects:poses()}];
for (let i=0;i<Math.ceil(input.duration_s*120);i++){world.step();if(input.record_playback && ((i+1)%12===0))frames.push({time_s:(i+1)/120,objects:poses()});}
const objects=poses();
world.free();
process.stdout.write(JSON.stringify({objects,...(input.record_playback?{frames}:{}),max_speed_m_s:Math.max(0,...objects.map(o=>o.speed_m_s))}));
