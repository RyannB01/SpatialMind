// Reference wetting and current. No sealing, fabric or flood velocity is inferred.
export function waterState(body,wetTime=0) {
  const p=body.flood_profile;
  if (!p) return {volume:body.displaced_volume_m3,mass:body.mass_kg,absorbed:0,air:0};
  const air=p.trapped_air_m3*Math.exp(-wetTime/p.air_leak_time_s);
  const absorbed=p.water_absorption_kg*(1-Math.exp(-wetTime/p.wetting_time_s));
  return {volume:p.solid_volume_m3+air,mass:body.mass_kg+absorbed,absorbed,air};
}
export function currentVelocity(params) {
  const a=(params.flood_flow_direction_deg??0)*Math.PI/180,s=params.flood_flow_speed_m_s??0;
  return [s*Math.cos(a),0,s*Math.sin(a)];
}
export function localWaterLevel(point,floor,inside,outside=inside) {
  if (!floor) return inside;
  return Math.abs(point.x-floor.center[0])<=floor.size[0]/2 && Math.abs(point.z-floor.center[2])<=floor.size[2]/2?inside:outside;
}
export function dragForce(body,velocity,flow,wet,dt,mass=body.mass_kg) {
  const relative=flow.map((v,i)=>v-velocity[i]),speed=Math.hypot(...relative);
  const area=[body.size[1]*body.size[2],body.size[0]*body.size[2],body.size[0]*body.size[1]];
  // A dissipative impulse cannot overshoot the imposed fluid velocity in one step.
  return relative.map((v,i)=>Math.sign(v)*Math.min(.5*1000*area[i]*wet*speed*Math.abs(v),mass*Math.abs(v)/dt));
}
