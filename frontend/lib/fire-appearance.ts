import * as THREE from "three";

export type ThermalZone = {rest_center:number[];rest_size:number[];temperature_c:number;char_fraction?:number;scorch_fraction?:number};
export type FireSurface = {material:string;temperature_c:number;char_fraction?:number;burned_fraction:number;scorch_fraction?:number;zones?:ThermalZone[]};

export function sampleFireSurface(part:FireSurface,y:number) {
  const zones=part.zones?.slice().sort((a,b)=>a.rest_center[1]-b.rest_center[1]);
  if (!zones?.length) return {char:part.char_fraction??part.burned_fraction,scorch:part.scorch_fraction??0,temperature:part.temperature_c};
  let a=zones[0],b=a;
  for (const zone of zones) {if(zone.rest_center[1]<=y)a=zone;if(zone.rest_center[1]>=y){b=zone;break;}b=zone;}
  const t=Math.max(0,Math.min(1,(y-a.rest_center[1])/Math.max(1e-9,b.rest_center[1]-a.rest_center[1])));
  return {char:THREE.MathUtils.lerp(a.char_fraction??0,b.char_fraction??0,t),
    scorch:THREE.MathUtils.lerp(a.scorch_fraction??0,b.scorch_fraction??0,t),
    temperature:THREE.MathUtils.lerp(a.temperature_c,b.temperature_c,t)};
}

export function restoreFireSurface(mesh:THREE.Mesh) {
  const saved=mesh.userData.fireSurface;
  if(!saved)return;
  if(saved.originalColors)mesh.geometry.setAttribute("color",saved.originalColors);else mesh.geometry.deleteAttribute("color");
  const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];
  materials.forEach((material,i)=> {
    if("color" in material && material.userData.restColor)(material as THREE.MeshStandardMaterial).color.copy(material.userData.restColor);
    if("vertexColors" in material && material.vertexColors!==saved.vertexColors[i]){material.vertexColors=saved.vertexColors[i];material.needsUpdate=true;}
  });
}

export function paintFireSurface(mesh:THREE.Mesh,part:FireSurface,scale:number,temperatureColors:boolean) {
  if(!["wood","fabric","plastic","paper"].includes(part.material))return;
  const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];
  if(!mesh.userData.fireSurface)mesh.userData.fireSurface={originalColors:mesh.geometry.getAttribute("color"),vertexColors:materials.map(m=>"vertexColors" in m && m.vertexColors)};
  const saved=mesh.userData.fireSurface,positions=mesh.geometry.getAttribute("position");
  const colors=saved.colors??new THREE.Float32BufferAttribute(new Float32Array(positions.count*3),3);saved.colors=colors;
  const material=materials[0] as THREE.MeshStandardMaterial;
  if(!material.userData.restColor)material.userData.restColor=material.color.clone();
  const base=material.userData.restColor as THREE.Color;
  const vertex=new THREE.Vector3(),color=new THREE.Color(),brown=new THREE.Color("#5a3924"),char=new THREE.Color("#120e0a"),hot=new THREE.Color("#dc4b21");
  const rest=mesh.userData.restMatrix??mesh.matrix;
  for(let i=0;i<positions.count;i++) {
    vertex.fromBufferAttribute(positions,i).applyMatrix4(rest);
    const value=sampleFireSurface(part,vertex.y*scale);
    color.copy(base);
    if(saved.vertexColors[0] && saved.originalColors)color.multiply(new THREE.Color().fromBufferAttribute(saved.originalColors,i));
    color.lerp(brown,Math.min(.7,value.scorch*.65)).lerp(char,Math.min(.98,value.char));
    if(temperatureColors && value.temperature>80)color.lerp(hot,Math.min(.35,(value.temperature-80)/1200)*(1-value.char*.8));
    colors.setXYZ(i,color.r,color.g,color.b);
  }
  colors.needsUpdate=true;mesh.geometry.setAttribute("color",colors);
  for(const material of materials)if("color" in material) {
    (material as THREE.MeshStandardMaterial).color.set("#ffffff");
    if("vertexColors" in material && !material.vertexColors){material.vertexColors=true;material.needsUpdate=true;}
  }
}
