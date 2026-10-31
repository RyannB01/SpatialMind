"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { paintFireSurface,restoreFireSurface,type ThermalZone } from "../lib/fire-appearance";
import { Box, Eye, Grid3X3, Maximize2, RotateCcw, ScanLine } from "lucide-react";

type View = "perspective" | "front" | "top" | "overview" | "carried";

type ModelBounds = {
  height: number;
  width: number;
  depth: number;
};

type EstimatedEnvelope = {
  center: number[];
  size: number[];
  disclaimer?: string;
};

type SpatialFrame = {
  applied: boolean;
  disclaimer?: string;
};

type Renderable = THREE.Object3D & {
  geometry?: THREE.BufferGeometry;
  material?: THREE.Material | THREE.Material[];
};

type ViewerRuntime = {
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  renderer: THREE.WebGLRenderer;
  controls: OrbitControls;
  model: THREE.Object3D | null;
  modelBounds: ModelBounds;
  estimatedEnvelope: THREE.Group | null;
  ground: THREE.Group | null;
};

const emptyBounds: ModelBounds = { height: 0, width: 0, depth: 0 };

function disposeObject(object: THREE.Object3D) {
  object.traverse((child) => {
    if (child instanceof THREE.InstancedMesh) child.dispose();
    const renderable = child as Renderable;
    renderable.geometry?.dispose();
    const materials = Array.isArray(renderable.material) ? renderable.material : renderable.material ? [renderable.material] : [];
    for (const material of materials) {
      if ("map" in material) (material as THREE.MeshBasicMaterial).map?.dispose();
      material.dispose();
    }
  });
}

function applyWireframe(model: THREE.Object3D, wireframe: boolean) {
  model.traverse((child) => {
    const material = (child as Renderable).material;
    const materials = Array.isArray(material) ? material : material ? [material] : [];
    materials.forEach((item) => {
      if ("wireframe" in item) {
        (item as THREE.MeshBasicMaterial).wireframe = wireframe;
        item.needsUpdate = true;
      }
    });
  });
}

function improvePointVisibility(model: THREE.Object3D) {
  model.traverse((child) => {
    if (child instanceof THREE.Points && child.material instanceof THREE.PointsMaterial) {
      child.material.size = Math.max(child.material.size, 2.25);
      child.material.sizeAttenuation = false;
      child.material.needsUpdate = true;
    }
  });
}

function setObservedPointVisibility(model: THREE.Object3D, visible: boolean) {
  model.traverse((child) => {
    if (child instanceof THREE.Points) child.visible = visible;
  });
}

function improveMeshVisibility(model: THREE.Object3D) {
  model.traverse((child) => {
    if (!(child instanceof THREE.Mesh)) return;
    if (!child.geometry.getAttribute("normal")) child.geometry.computeVertexNormals();
    const materials = Array.isArray(child.material) ? child.material : [child.material];
    materials.forEach((material) => {
      material.side = THREE.DoubleSide;
      if ("vertexColors" in material) material.vertexColors = true;
      if (material instanceof THREE.MeshStandardMaterial) {
        material.color.set("#ffffff");
        material.roughness = 0.88;
        material.metalness = 0;
        material.emissive.set("#18130f");
        material.emissiveIntensity = 0.22;
      }
      material.needsUpdate = true;
    });
  });
}

function replaceGroundGrid(runtime: ViewerRuntime, active: boolean) {
  if (runtime.ground) {
    runtime.scene.remove(runtime.ground);
    disposeObject(runtime.ground);
    runtime.ground = null;
  }
  if (!active) return;

  const footprint = Math.max(runtime.modelBounds.width, runtime.modelBounds.depth, 4);
  const extent = Math.min(12, Math.max(6, Math.ceil(footprint + 2)));
  const divisions = Math.max(8, Math.min(24, Math.round(extent * 2)));
  const ground = new THREE.Group();
  const grid = new THREE.GridHelper(extent, divisions, "#957967", "#5c4d43");
  grid.position.y = -0.015;
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(extent, extent),
    new THREE.ShadowMaterial({ color: "#110e0c", opacity: 0.34 }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.02;
  floor.receiveShadow = true;
  ground.add(grid, floor);
  runtime.scene.add(ground);
  runtime.ground = ground;
}

function applyCamera(runtime: ViewerRuntime, view: View, motion:ObjectMotion|null=null) {
  if ((view==='overview' || view==='carried') && runtime.model && motion) {
    const model=runtime.model;model.updateWorldMatrix(true,true);
    const bounds=new THREE.Box3(new THREE.Vector3(-runtime.modelBounds.width/2,0,-runtime.modelBounds.depth/2),new THREE.Vector3(runtime.modelBounds.width/2,runtime.modelBounds.height,runtime.modelBounds.depth/2));
    const include=(point:number[])=>bounds.expandByPoint(new THREE.Vector3(...point.map(v=>v/motion.scale) as [number,number,number]).applyMatrix4(model.matrixWorld));
    if(view==='carried') {
      const floor=motion.objects.find(o=>o.key==='floor');
      const distance=(p:number[])=>floor?Math.hypot(Math.max(0,Math.abs(p[0]-floor.center[0])-floor.size[0]/2),Math.max(0,Math.abs(p[2]-floor.center[2])-floor.size[2]/2)):Math.hypot(p[0],p[2]);
      const farthest=motion.poses.reduce((d,p)=>Math.max(d,distance(p.position)),0);
      if(farthest>.05) {
        bounds.makeEmpty();
        for(const pose of motion.poses.filter(p=>distance(p.position)>=farthest*.65)) {
          const object=motion.objects.find(o=>o.key===pose.key),radius=object?Math.hypot(...object.size)/2:0;
          include(pose.position.map(v=>v-radius));include(pose.position.map(v=>v+radius));
        }
      }
    } else if(motion.transportBounds) {
      for(const x of [motion.transportBounds.min[0],motion.transportBounds.max[0]]) for(const y of [motion.transportBounds.min[1],motion.transportBounds.max[1]]) for(const z of [motion.transportBounds.min[2],motion.transportBounds.max[2]]) include([x,y,z]);
    } else for(const pose of motion.poses) {
      const object=motion.objects.find(o=>o.key===pose.key),radius=object?Math.hypot(...object.size)/2:0;
      include(pose.position.map(v=>v-radius));include(pose.position.map(v=>v+radius));
    }
    const center=bounds.getCenter(new THREE.Vector3()),radius=Math.max(2,bounds.getSize(new THREE.Vector3()).length()/2);
    const halfVertical=THREE.MathUtils.degToRad(runtime.camera.fov/2),halfHorizontal=Math.atan(Math.tan(halfVertical)*runtime.camera.aspect);
    const distance=radius/Math.sin(Math.min(halfVertical,halfHorizontal))*1.12;
    runtime.camera.position.copy(center).add(new THREE.Vector3(.55,.8,1).normalize().multiplyScalar(distance));
    runtime.camera.near=Math.max(.05,distance/10000);runtime.camera.far=distance+radius*4+100;runtime.camera.updateProjectionMatrix();
    runtime.controls.maxDistance=distance*4;runtime.controls.target.copy(center);runtime.camera.lookAt(center);runtime.controls.update();runtime.controls.saveState();
    runtime.scene.fog=null;return;
  }
  runtime.scene.fog=new THREE.Fog('#332d29',13,28);runtime.controls.maxDistance=23;
  const focusHeight = Math.min(Math.max(runtime.modelBounds.height * 0.42, 0.65), 2.5);
  const positions: Record<Exclude<View,'overview'|'carried'>, [number, number, number]> = {
    perspective: [7.8, Math.max(5.2, runtime.modelBounds.height * 1.8), 7.8],
    front: [0, Math.max(2.7, runtime.modelBounds.height * 1.15), 9.2],
    top: [0.001, 10.5, 0.001],
  };

  runtime.camera.position.set(...positions[view==='overview' || view==='carried'?'perspective':view]);
  runtime.camera.near = 0.05;
  runtime.camera.far = 100;
  runtime.camera.lookAt(0, focusHeight, 0);
  runtime.camera.updateProjectionMatrix();
  runtime.controls.target.set(0, focusHeight, 0);
  runtime.controls.update();
  runtime.controls.saveState();
}

function readEnvelope(envelope: EstimatedEnvelope | null | undefined) {
  if (!envelope || envelope.center.length !== 3 || envelope.size.length !== 3) return null;
  if (![...envelope.center, ...envelope.size].every(Number.isFinite) || envelope.size.some((dimension) => dimension <= 0)) return null;
  return {
    center: new THREE.Vector3(envelope.center[0], envelope.center[1], envelope.center[2]),
    size: new THREE.Vector3(envelope.size[0], envelope.size[1], envelope.size[2]),
  };
}

function replaceEstimatedEnvelope(runtime: ViewerRuntime, envelope: EstimatedEnvelope | null | undefined, active: boolean) {
  if (runtime.estimatedEnvelope) {
    runtime.scene.remove(runtime.estimatedEnvelope);
    disposeObject(runtime.estimatedEnvelope);
    runtime.estimatedEnvelope = null;
  }

  if (!active || !runtime.model) return;
  const rawEnvelope = readEnvelope(envelope);
  if (!rawEnvelope) return;

  const scale = Math.abs(runtime.model.scale.x);
  const size = rawEnvelope.size.multiplyScalar(scale);
  if (Math.min(size.x, size.y, size.z) <= 0.001) return;

  const estimate = new THREE.Group();
  estimate.name = "Observed coverage estimate";
  estimate.position.copy(rawEnvelope.center.multiplyScalar(scale).add(runtime.model.position));

  const geometry = new THREE.BoxGeometry(size.x, size.y, size.z);
  const volume = new THREE.Mesh(
    geometry,
    new THREE.MeshBasicMaterial({ color: "#f5bf72", transparent: true, opacity: 0.06, side: THREE.DoubleSide, depthWrite: false }),
  );
  volume.renderOrder = 2;
  estimate.add(volume);

  const outline = new THREE.LineSegments(
    new THREE.EdgesGeometry(geometry),
    new THREE.LineBasicMaterial({ color: "#ffd895", transparent: true, opacity: 0.94, depthTest: false }),
  );
  outline.renderOrder = 3;
  estimate.add(outline);

  runtime.scene.add(estimate);
  runtime.estimatedEnvelope = estimate;
}

function useDesktopViewer() {
  const [isDesktop, setIsDesktop] = useState(false);

  useEffect(() => {
    const query = window.matchMedia("(min-width: 1024px)");
    const update = () => setIsDesktop(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  return isDesktop;
}

type FieldOverlay = { positions: number[][]; values: number[]; kind?:string };
function updateField(model: THREE.Object3D, overlay: FieldOverlay | null) {
  const prior = model.getObjectByName("scenario-field");
  if (prior) { model.remove(prior); disposeObject(prior); }
  if (!overlay?.positions.length) return;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(overlay.positions.flat(), 3));
  const colors = overlay.values.flatMap((value) => {
    const low=overlay.kind === 'temperature_c' ? '#ffdd66' : overlay.kind === 'pressure_pa' ? '#8dd9ff' : '#b3a0ff';
    const high=overlay.kind === 'temperature_c' ? '#ee3b25' : overlay.kind === 'pressure_pa' ? '#194dff' : '#7538ff';
    const color = value < 0 ? new THREE.Color("#73737d") : new THREE.Color(low).lerp(new THREE.Color(high), Math.min(value, 1));
    return [color.r, color.g, color.b];
  });
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  const points = new THREE.Points(geometry, new THREE.PointsMaterial({ vertexColors: true, size: 6, sizeAttenuation: false, depthTest: false }));
  points.name = "scenario-field";
  points.renderOrder = 10;
  model.add(points);
}

type FireFrame = {parts:Array<{part:string;material:string;position:number[];temperature_c:number;burning:boolean;heat_release_w:number;burned_fraction:number;char_fraction?:number;scorch_fraction?:number;zones?:Array<ThermalZone & {position:number[];flame_position:number[];burning:boolean;heat_release_w:number}>;flame_position?:number[];damage:number}>;source_kind?:string;source_patches?:Array<{position:number[];power:number;footprint?:number[]}>;source_position:number[];source_power_w:number;heat_release_w:number;smoke_mass_kg:number;smoke_layer_bottom_m:number;ceiling_m:number};
type ObjectMotion = {transportBounds?:{min:number[];max:number[]};outsideWaterLevel?:number|null;failedWallParts?:string[];fireTemperatureColors?:boolean;fire?:FireFrame;showFragments?:boolean;crackPaths?:Array<{id:string;part:string;material?:string;style?:string;points:number[][]}>;cracks?:Array<{id:string;progress:number;opening_m:number}>;showCracks?:boolean;groundOffsetM?:number;scale:number;heat:boolean;temperatureMax:number;waterLevel:number|null;objects:Array<{key:string;fragment_of?:string;label?:string;wall_debris?:boolean;material?:string;render_vertices?:number[][];render_faces?:number[][];parts:string[];center:number[];size:number[]}>;poses:Array<{key:string;position:number[];rotation:number[];temperature_c:number;deformation_y?:number}>};
function updateMotion(model:THREE.Object3D,motion:ObjectMotion|null) {
  const oldDebris=model.getObjectByName('scenario-wall-debris');
  if(oldDebris) {model.remove(oldDebris);disposeObject(oldDebris);}
  model.traverse(child=>{if(child.userData.wallFailed) {child.visible=true;child.userData.wallFailed=false;}});
  const failed=new Set((motion?.failedWallParts ?? []).map(p=>THREE.PropertyBinding.sanitizeNodeName(p)));
  model.traverse(child=>{if(failed.has(child.name)) {child.userData.wallFailed=true;child.visible=false;}});
  const oldEdges:THREE.Object3D[]=[];
  model.traverse(child=> {if (child.name==='fragment-edges') oldEdges.push(child);});
  for (const edge of oldEdges) {edge.parent?.remove(edge);disposeObject(edge);}
  const oldLabels=model.getObjectByName('scenario-fragment-labels');
  if (oldLabels) {model.remove(oldLabels);disposeObject(oldLabels);}
  if (model.userData.roomRestPosition) model.position.copy(model.userData.roomRestPosition);
  if (motion?.groundOffsetM) model.position.x += motion.groundOffsetM/motion.scale*model.scale.x;
  model.traverse(child=> {
    if(child instanceof THREE.Mesh)restoreFireSurface(child);
    if (child.userData.restMatrix) { child.matrix.copy(child.userData.restMatrix);child.matrixAutoUpdate=child.userData.restAutoUpdate;child.matrix.decompose(child.position,child.quaternion,child.scale); }
    const renderable=child as Renderable;
    const materials=Array.isArray(renderable.material)?renderable.material:renderable.material?[renderable.material]:[];
    for (const material of materials) if ('color' in material && material.userData.restColor) (material as THREE.MeshStandardMaterial).color.copy(material.userData.restColor);
  });
  const previous=model.getObjectByName('scenario-water');
  if (previous) {model.remove(previous);disposeObject(previous);}
  const priorCracks=model.getObjectByName('scenario-wall-cracks');
  if (priorCracks) {model.remove(priorCracks);disposeObject(priorCracks);}
  const priorFire=model.getObjectByName('scenario-fire');if (priorFire) {model.remove(priorFire);disposeObject(priorFire);}
  if (!motion) return;
  if (motion.showCracks!==false && motion.cracks?.length) {
    const group=new THREE.Group();group.name='scenario-wall-cracks';
    for (const crack of motion.cracks) {
      const path=motion.crackPaths?.find(p=>p.id===crack.id);if (!path || path.points.length<2 || motion.failedWallParts?.some(p=>p.startsWith(path.part+'.'))) continue;
      const points=path.points.map(p=>new THREE.Vector3(...p as [number,number,number]));
      const span=Math.max(0,Math.min(1,crack.progress));
      if (span<=0) continue;
      const first=0,last=span*(points.length-1);
      const sample=(index:number)=>points[Math.floor(index)].clone().lerp(points[Math.min(points.length-1,Math.floor(index)+1)],index-Math.floor(index));
      const visible=[sample(first),...points.slice(Math.ceil(first),Math.floor(last)+1),sample(last)];
      const curve=new THREE.CurvePath<THREE.Vector3>();
      for (let i=1;i<visible.length;i++) if (visible[i-1].distanceTo(visible[i])>1e-9) curve.add(new THREE.LineCurve3(visible[i-1],visible[i]));
      // A chipped border and dark recessed core remain legible against neutral walls.
      // Width is explicitly exaggerated; path and growth still come from wall stress.
      const radius=Math.max(.003,Math.min(.012,.003+crack.opening_m*3))/motion.scale;
      if (!path.style || ['brittle','seam'].includes(path.style)) {
        const chipped=new THREE.Mesh(new THREE.TubeGeometry(curve,Math.max(12,visible.length*3),radius*2.8,6,false),new THREE.MeshBasicMaterial({color:path.material==='concrete'?'#88817a':'#b1a091',depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1}));
        chipped.name=THREE.PropertyBinding.sanitizeNodeName(path.part)+'_crack_border_'+path.id;
        chipped.userData.material_label=path.material;
        group.add(chipped);
      }
      const mesh=new THREE.Mesh(new THREE.TubeGeometry(curve,Math.max(12,visible.length*3),radius,6,false),new THREE.MeshBasicMaterial({color:'#17110d',side:THREE.DoubleSide,depthTest:true,polygonOffset:true,polygonOffsetFactor:-3,polygonOffsetUnits:-3}));
      mesh.renderOrder=3;
      mesh.userData.material_label=path.material;
      mesh.name=THREE.PropertyBinding.sanitizeNodeName(path.part)+'_crack_'+path.id;group.add(mesh);
    }
    model.add(group);
  }
  for (const pose of motion.poses) {
    const object=motion.objects.find(o=>o.key===pose.key);if (!object) continue;
    const inverseScale=1/motion.scale;
    const delta=new THREE.Matrix4().makeTranslation(...pose.position.map(v=>v*inverseScale) as [number,number,number]);
    delta.multiply(new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion(...pose.rotation as [number,number,number,number])));
    if (pose.deformation_y && pose.deformation_y<1) {
      const bottom=-object.size[1]/2*inverseScale;
      delta.multiply(new THREE.Matrix4().makeTranslation(0,bottom,0)).multiply(new THREE.Matrix4().makeScale(1,pose.deformation_y,1)).multiply(new THREE.Matrix4().makeTranslation(0,-bottom,0));
    }
    delta.multiply(new THREE.Matrix4().makeTranslation(...object.center.map(v=>-v*inverseScale) as [number,number,number]));
    const names=object.parts.map(part=>THREE.PropertyBinding.sanitizeNodeName(part));
    model.traverse(child=> {
      if (!names.includes(child.name)) return;
      if (!child.userData.restMatrix) {child.updateMatrix();child.userData.restMatrix=child.matrix.clone();child.userData.restAutoUpdate=child.matrixAutoUpdate;}
      child.matrixAutoUpdate=false;child.matrix.copy(delta).multiply(child.userData.restMatrix);child.matrixWorldNeedsUpdate=true;
      if (object.fragment_of && motion.showFragments!==false && child instanceof THREE.Mesh) {
        const edge=new THREE.LineSegments(new THREE.EdgesGeometry(child.geometry,25),new THREE.LineBasicMaterial({color:'#16120f'}));
        edge.name='fragment-edges';child.add(edge);
      }
      if (motion.heat && child instanceof THREE.Mesh) {
        const materials=Array.isArray(child.material)?child.material:[child.material];
        for (const material of materials) if ('color' in material) {
          const colored=material as THREE.MeshStandardMaterial;
          if (!material.userData.restColor) material.userData.restColor=colored.color.clone();
          const fraction=Math.max(0,Math.min(1,(pose.temperature_c-20)/Math.max(motion.temperatureMax-20,1e-9)));
          colored.color.copy(material.userData.restColor).lerp(new THREE.Color('#f15c32'),fraction);
        }
      }
    });
  }
  const debrisGroup=new THREE.Group();debrisGroup.name='scenario-wall-debris';
  for(const pose of motion.poses) {
    const object=motion.objects.find(o=>o.key===pose.key);
    if(!object?.wall_debris || !object.render_vertices || !object.render_faces) continue;
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(object.render_vertices.flat().map(v=>v/motion.scale),3));
    geometry.setIndex(object.render_faces.flat());geometry.computeVertexNormals();
    const piece=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial({color:object.material==='concrete'?'#99958e':'#b4aaa0',roughness:1,side:THREE.DoubleSide}));
    piece.name=THREE.PropertyBinding.sanitizeNodeName(object.key);piece.userData.material_label=object.material;
    piece.position.set(...pose.position.map(v=>v/motion.scale) as [number,number,number]);
    piece.quaternion.set(...pose.rotation as [number,number,number,number]);
    if(motion.showFragments!==false) piece.add(new THREE.LineSegments(new THREE.EdgesGeometry(geometry,25),new THREE.LineBasicMaterial({color:'#51483e'})));
    debrisGroup.add(piece);
  }
  model.add(debrisGroup);
  if (motion.fire) {
    const fire=motion.fire,fx=new THREE.Group();fx.name='scenario-fire';
    model.traverse(child=> {
      const part=fire.parts.find(p=>THREE.PropertyBinding.sanitizeNodeName(p.part)===child.name);
      if (!part || !(child instanceof THREE.Mesh)) return;
      if (["wood","fabric","plastic","paper"].includes(part.material)) {
        paintFireSurface(child,part,motion.scale,!!motion.fireTemperatureColors);return;
      }
      const materials=Array.isArray(child.material)?child.material:[child.material];
      for (const material of materials) if ('color' in material) {
        const colored=material as THREE.MeshStandardMaterial;
        if (!material.userData.restColor) material.userData.restColor=colored.color.clone();
        colored.color.copy(material.userData.restColor).lerp(new THREE.Color('#1c1713'),Math.min(.95,['wood','fabric','plastic','paper'].includes(part.material)?(part.char_fraction ?? part.burned_fraction):0));
        if (motion.fireTemperatureColors && part.temperature_c>80) colored.color.lerp(new THREE.Color('#dc4b21'),Math.min(.35,(part.temperature_c-80)/1200)*(1-(part.char_fraction ?? 0)*.8));
      }
    });
    const sources:Array<{position:number[];power:number;footprint?:number[]}>= [...(fire.source_power_w>0?(fire.source_patches ?? [{position:fire.source_position,power:fire.source_power_w}]):[]),...fire.parts.flatMap(p=>p.zones?.length ? p.zones.filter(z=>z.burning && z.heat_release_w>0).map(z=>({position:z.flame_position,power:z.heat_release_w})) : p.burning && p.heat_release_w>0 ? [{position:p.flame_position ?? p.position,power:p.heat_release_w}] : [])];
    const floorBase=motion.objects.find(o=>o.key==='floor');
    if (fire.source_kind==='floor' && fire.source_power_w>0 && floorBase) {
      const base=new THREE.Mesh(new THREE.BoxGeometry(floorBase.size[0]/motion.scale,.012/motion.scale,floorBase.size[2]/motion.scale),new THREE.MeshBasicMaterial({color:'#f35c12',transparent:true,opacity:.32,depthWrite:false}));
      base.position.set(floorBase.center[0]/motion.scale,(floorBase.center[1]+floorBase.size[1]/2+.014)/motion.scale,floorBase.center[2]/motion.scale);fx.add(base);
    }
    // Three crossed, softly shaded sheets per source; animated on the render clock.
    for (let i=0;i<3 && sources.length;i++) {
      const material=new THREE.ShaderMaterial({transparent:true,depthWrite:false,side:THREE.DoubleSide,
        uniforms:{time:{value:performance.now()/1000},layer:{value:i}},
        vertexShader:`varying vec2 vUv; varying float seed;
          void main(){vUv=uv;seed=instanceMatrix[3].x*13.7+instanceMatrix[3].z*7.3;
          gl_Position=projectionMatrix*modelViewMatrix*instanceMatrix*vec4(position,1.0);}`,
        fragmentShader:`uniform float time; uniform float layer; varying vec2 vUv; varying float seed;
          void main(){float y=vUv.y;float t=time*2.4+seed;
          float sway=(sin(y*7.0-t*2.0)+.45*sin(y*17.0-t*3.1))*.09*y;
          float width=.48*pow(1.0-y,.65)*(1.0+.16*sin(y*22.0-t*4.0));
          float edge=1.0-smoothstep(width*.35,width,abs(vUv.x-.5-sway));
          float alpha=edge*(1.0-smoothstep(.55,1.0,y))*smoothstep(0.0,.045,y)*.58;
          vec3 color=mix(vec3(1.0,.82,.28),vec3(.95,.16,.015),smoothstep(.05,.9,y));
          gl_FragColor=vec4(color,alpha);}`});
      const flames=new THREE.InstancedMesh(new THREE.PlaneGeometry(1,1),material,sources.length);
      sources.forEach((source,index)=> {
        const height=Math.min(1.6,.18+Math.pow(source.power/1000,.4)*.12)/motion.scale;
        const radius=source.footprint?Math.min(...source.footprint)*(.52-i*.1)/motion.scale:height*(.13-i*.025);
        const position=new THREE.Vector3(source.position[0]/motion.scale,source.position[1]/motion.scale+height*.5,source.position[2]/motion.scale);
        const rotation=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),i*Math.PI/3);
        flames.setMatrixAt(index,new THREE.Matrix4().compose(position,rotation,new THREE.Vector3(radius*2.4,height,1)));
      });
      flames.instanceMatrix.needsUpdate=true;flames.computeBoundingSphere();fx.add(flames);
    }
    const floor=motion.objects.find(o=>o.key==='floor'),depth=fire.ceiling_m-fire.smoke_layer_bottom_m;
    if (floor && depth>.005) {
      const smoke=new THREE.Mesh(new THREE.BoxGeometry(floor.size[0]/motion.scale,depth/motion.scale,floor.size[2]/motion.scale),new THREE.MeshBasicMaterial({color:'#302c2a',transparent:true,opacity:Math.min(.65,.08+fire.smoke_mass_kg*.5),depthWrite:false,side:THREE.DoubleSide}));
      smoke.position.set(floor.center[0]/motion.scale,(fire.ceiling_m-depth/2)/motion.scale,floor.center[2]/motion.scale);fx.add(smoke);
    }
    model.add(fx);
  }
  if (motion.showFragments!==false) {
    const clusters=new Map<string,{positions:number[][]}>();
    for (const pose of motion.poses) {
      const object=motion.objects.find(o=>o.key===pose.key);
      if(pose.key==='cupboard::released-support' && object) clusters.set('Cupboard · unanchored',{positions:[pose.position.map((v,i)=>v+(i===1?object.size[1]/2:0))]});
      const parent=object?.fragment_of;if (!parent) continue;
      if (!clusters.has(parent)) clusters.set(parent,{positions:[]});clusters.get(parent)!.positions.push(pose.position);
    }
    const labels=new THREE.Group();labels.name='scenario-fragment-labels';
    for (const [key,cluster] of Array.from(clusters.entries())) {
      const canvas=document.createElement('canvas');canvas.width=256;canvas.height=64;
      const context=canvas.getContext('2d');if (!context) continue;
      context.fillStyle='rgba(20,17,14,.85)';context.fillRect(0,0,256,64);context.fillStyle='#ffffff';context.font='24px sans-serif';
      context.font=key.includes('unanchored')?'20px sans-serif':'24px sans-serif';
      context.fillText(key.includes('unanchored')?key:`${key.charAt(0).toUpperCase()+key.slice(1)} · ${cluster.positions.length} pieces`,10,40);
      const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(canvas),depthTest:false}));
      const position=[0,1,2].map(axis=>cluster.positions.reduce((sum,p)=>sum+p[axis],0)/cluster.positions.length/motion.scale);
      sprite.position.set(position[0],position[1]+.16/motion.scale,position[2]);sprite.scale.set(.85/motion.scale,.2125/motion.scale,1);sprite.renderOrder=12;labels.add(sprite);
    }
    model.add(labels);
  }
  const floor=motion.objects.find(o=>o.key==='floor');
  if (motion.waterLevel!==null && floor) {
    const group=new THREE.Group();group.name='scenario-water';
    const bottom=floor.center[1]+floor.size[1]/2;
    const x0=floor.center[0]-floor.size[0]/2,x1=floor.center[0]+floor.size[0]/2,z0=floor.center[2]-floor.size[2]/2,z1=floor.center[2]+floor.size[2]/2;
    const extent=motion.transportBounds;
    const left=Math.min(x0,extent?.min[0]??x0)-2,right=Math.max(x1,extent?.max[0]??x1)+2;
    const back=Math.min(z0,extent?.min[2]??z0)-2,front=Math.max(z1,extent?.max[2]??z1)+2;
    const fill=(cx:number,cz:number,width:number,length:number,level:number)=> {
      const depth=Math.max(0,level-bottom);if (depth<1e-6 || width<=0 || length<=0)return;
      const water=new THREE.Mesh(new THREE.BoxGeometry(width/motion.scale,depth/motion.scale,length/motion.scale),new THREE.MeshBasicMaterial({color:'#4ca6ef',transparent:true,opacity:.18,side:THREE.DoubleSide,depthWrite:false}));
      water.position.set(cx/motion.scale,(bottom+depth/2)/motion.scale,cz/motion.scale);group.add(water);
    };
    fill(floor.center[0],floor.center[2],floor.size[0],floor.size[2],motion.waterLevel);
    if(motion.outsideWaterLevel!==null && motion.outsideWaterLevel!==undefined) {
      fill((left+x0)/2,(back+front)/2,x0-left,front-back,motion.outsideWaterLevel);
      fill((right+x1)/2,(back+front)/2,right-x1,front-back,motion.outsideWaterLevel);
      fill(floor.center[0],(back+z0)/2,floor.size[0],z0-back,motion.outsideWaterLevel);
      fill(floor.center[0],(front+z1)/2,floor.size[0],front-z1,motion.outsideWaterLevel);
      const ground=new THREE.Mesh(new THREE.PlaneGeometry((right-left)/motion.scale,(front-back)/motion.scale),new THREE.MeshStandardMaterial({color:'#776956',roughness:1,side:THREE.DoubleSide}));
      ground.rotation.x=-Math.PI/2;ground.position.set((left+right)/2/motion.scale,(bottom-.006)/motion.scale,(back+front)/2/motion.scale);ground.receiveShadow=true;group.add(ground);
      const height=Math.max(bottom,motion.waterLevel,motion.outsideWaterLevel)+.025;
      const outline=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([[x0,height,z0],[x1,height,z0],[x1,height,z1],[x0,height,z1]].map(p=>new THREE.Vector3(...p.map(v=>v/motion.scale) as [number,number,number]))),new THREE.LineBasicMaterial({color:'#f5c77e',depthTest:false}));
      outline.renderOrder=10;group.add(outline);
    }
    model.add(group);
  }
}

type ObservedObject = { id: number; label: string; observed_bounds: number[][] };
type ObservedJunction = { start: number[]; end: number[] };
function updateJunctions(model: THREE.Object3D, junctions: ObservedJunction[]) {
  const prior = model.getObjectByName("observed-junctions");
  if (prior) { model.remove(prior); disposeObject(prior); }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(junctions.flatMap(j => [...j.start,...j.end]),3));
  const lines = new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({color:"white",depthTest:false}));
  lines.name = "observed-junctions"; lines.renderOrder = 7; model.add(lines);
}
function updateObjects(model: THREE.Object3D, objects: ObservedObject[]) {
  const prior = model.getObjectByName("observed-objects");
  if (prior) { model.remove(prior); disposeObject(prior); }
  const group = new THREE.Group(); group.name = "observed-objects";
  for (const object of objects) {
    const box = new THREE.Box3(new THREE.Vector3(...object.observed_bounds[0] as [number, number, number]), new THREE.Vector3(...object.observed_bounds[1] as [number, number, number]));
    const helper = new THREE.Box3Helper(box, new THREE.Color("#ffffff"));
    group.add(helper);
    const canvas = document.createElement("canvas"); canvas.width = 384; canvas.height = 64;
    const context = canvas.getContext("2d");
    if (context) {
      context.fillStyle = "rgba(0,0,0,.8)"; context.fillRect(0,0,384,64);
      context.font = "28px sans-serif"; context.fillStyle = "white";
      context.fillText(`${object.label} · ${object.id}`,12,42);
      const texture = new THREE.CanvasTexture(canvas);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map:texture, depthTest:false}));
      sprite.position.copy(box.getCenter(new THREE.Vector3())); sprite.position.y = box.max.y;
      const width = Math.max(box.getSize(new THREE.Vector3()).length()*.65,.1);
      sprite.scale.set(width,width/6,1); sprite.renderOrder = 8;
      group.add(sprite);
    }
  }
  model.add(group);
}

function filterGeometry(model: THREE.Object3D, names: string[], prefixes: string[]) {
  model.traverse(child => {
    const hidden = child.userData.wallFailed || names.includes(child.name) || names.includes(child.userData.material_label) || prefixes.some(prefix => child.name.startsWith(THREE.PropertyBinding.sanitizeNodeName(prefix)));
    if (hidden) { child.visible = false; child.userData.hiddenByFilters = true; }
    else if (child.userData.hiddenByFilters) { child.visible = true; child.userData.hiddenByFilters = false; }
  });
}

type MaterialAssignment = {key:string;label:string;identity_group?:string;parts:Array<{part:string;material:string;combustible:boolean;simulation_material?:string}>};
type HoverMaterial = {x:number;y:number;object:string;material:string;combustible:boolean;identityGroup?:string;simulationMaterial?:string};
export function RoomViewer({ materialAssignments = [], allowObservedDetail = true, showObservedDetailDefault = false, modelUrl, representation = "surface-mesh", estimatedEnvelope = null, spatialFrame = null, onPointPick, overlay = null, objectMotion = null, hiddenMaterials = [], semanticColors = false, observedObjects = [], observedJunctions = [], hiddenGeometryPrefixes = [], neutralShading = false }: { materialAssignments?:MaterialAssignment[]; allowObservedDetail?:boolean; showObservedDetailDefault?:boolean; modelUrl: string; representation?: string; estimatedEnvelope?: EstimatedEnvelope | null; spatialFrame?: SpatialFrame | null; onPointPick?: (point: number[]) => void; overlay?: FieldOverlay | null; objectMotion?:ObjectMotion|null; hiddenMaterials?: string[]; semanticColors?: boolean; observedObjects?: ObservedObject[]; observedJunctions?: ObservedJunction[]; hiddenGeometryPrefixes?: string[]; neutralShading?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const materialAssignmentsRef=useRef(materialAssignments);
  const [materialLabels,setMaterialLabels]=useState(true);
  const materialLabelsRef=useRef(true);
  const [hoverMaterial,setHoverMaterial]=useState<HoverMaterial|null>(null);
  useEffect(()=>{materialAssignmentsRef.current=materialAssignments;},[materialAssignments]);
  useEffect(()=>{materialLabelsRef.current=materialLabels;if (!materialLabels) setHoverMaterial(null);},[materialLabels]);
  const runtimeRef = useRef<ViewerRuntime | null>(null);
  const pointPickRef = useRef(onPointPick);
  const overlayRef = useRef(overlay);
  const motionRef=useRef(objectMotion);
  useEffect(()=> {motionRef.current=objectMotion;if (runtimeRef.current?.model) {updateMotion(runtimeRef.current.model,objectMotion);filterGeometry(runtimeRef.current.model,hiddenMaterialsRef.current,hiddenGeometryRef.current);}},[objectMotion]);
  const hiddenMaterialsRef = useRef(hiddenMaterials);
  const hiddenGeometryRef = useRef(hiddenGeometryPrefixes);
  const observedObjectsRef = useRef(observedObjects);
  const observedJunctionsRef = useRef(observedJunctions);
  useEffect(() => { observedJunctionsRef.current = observedJunctions; if (runtimeRef.current?.model) updateJunctions(runtimeRef.current.model,observedJunctions); }, [observedJunctions]);
  useEffect(() => { observedObjectsRef.current = observedObjects; if (runtimeRef.current?.model) updateObjects(runtimeRef.current.model, observedObjects); }, [observedObjects]);
  useEffect(() => {
    hiddenMaterialsRef.current = hiddenMaterials;
    hiddenGeometryRef.current = hiddenGeometryPrefixes;
    if (runtimeRef.current?.model) filterGeometry(runtimeRef.current.model,hiddenMaterials,hiddenGeometryPrefixes);
  }, [hiddenMaterials, hiddenGeometryPrefixes]);
  useEffect(() => { pointPickRef.current = onPointPick; }, [onPointPick]);
  useEffect(() => {
    overlayRef.current = overlay;
    if (runtimeRef.current?.model) updateField(runtimeRef.current.model, overlay);
  }, [overlay]);
  const viewRef = useRef<View>("perspective");
  const wireframeRef = useRef(false);
  const showObservedPointsRef = useRef(false);
  const estimatedEnvelopeRef = useRef<EstimatedEnvelope | null>(estimatedEnvelope);
  const estimateOpenRef = useRef(false);
  const isDesktopRef = useRef(false);
  const [wireframe, setWireframe] = useState(false);
  const [showObservedPoints, setShowObservedPoints] = useState(false);
  useEffect(()=>{if(showObservedDetailDefault)setShowObservedPoints(true);},[showObservedDetailDefault,modelUrl]);
  const [view, setView] = useState<View>("perspective");
  const [resetSequence, setResetSequence] = useState(0);
  const [estimateOpen, setEstimateOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [viewerError, setViewerError] = useState("");
  const isDesktop = useDesktopViewer();
  const isPointCloud = representation === "point-cloud";
  const floodFloor=objectMotion?.objects.find(o=>o.key==='floor');
  const transported=(objectMotion?.waterLevel!==null && floodFloor && objectMotion)?objectMotion.poses.map(p=>Math.hypot(Math.max(0,Math.abs(p.position[0]-floodFloor.center[0])-floodFloor.size[0]/2),Math.max(0,Math.abs(p.position[2]-floodFloor.center[2])-floodFloor.size[2]/2))).filter(distance=>distance>.05):[];
  const farthest=transported.reduce((a,b)=>Math.max(a,b),0);
  const gridAvailable = spatialFrame?.applied === true;
  const estimateAvailable = isDesktop && readEnvelope(estimatedEnvelope) !== null;
  const estimateActive = estimateAvailable && estimateOpen;

  useEffect(() => {
    viewRef.current = view;
    const runtime = runtimeRef.current;
    if (runtime?.model) applyCamera(runtime, view, motionRef.current);
  }, [resetSequence, view]);

  useEffect(() => {
    wireframeRef.current = wireframe;
    const model = runtimeRef.current?.model;
    if (model) applyWireframe(model, wireframe);
  }, [wireframe]);

  useEffect(() => {
    showObservedPointsRef.current = showObservedPoints;
    const model = runtimeRef.current?.model;
    if (model && !isPointCloud) setObservedPointVisibility(model, showObservedPoints);
  }, [isPointCloud, showObservedPoints]);

  useEffect(() => {
    estimatedEnvelopeRef.current = estimatedEnvelope;
    estimateOpenRef.current = estimateOpen;
    isDesktopRef.current = isDesktop;
    const runtime = runtimeRef.current;
    if (runtime?.model) replaceEstimatedEnvelope(runtime, estimatedEnvelope, isDesktop && estimateOpen);
  }, [estimatedEnvelope, estimateOpen, isDesktop]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    let frame = 0;
    let disposed = false;
    let resizeObserver: ResizeObserver | undefined;
    setLoading(true);
    setViewerError("");

    try {
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 100);
      const controls = new OrbitControls(camera, canvas);
      const runtime: ViewerRuntime = { scene, camera, renderer, controls, model: null, modelBounds: emptyBounds, estimatedEnvelope: null, ground: null };

      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.15;
      scene.background = new THREE.Color("#332d29");
      scene.fog = new THREE.Fog("#332d29", 13, 28);

      scene.add(new THREE.AmbientLight("#ffffff", 1.2));
      scene.add(new THREE.HemisphereLight("#f8e7d3", "#3a302b", 1.1));
      const keyLight = new THREE.DirectionalLight("#ffffff", 2.35);
      keyLight.position.set(6, 9, 5);
      keyLight.castShadow = true;
      keyLight.shadow.mapSize.set(1024, 1024);
      keyLight.shadow.normalBias = .03;
      keyLight.shadow.bias = -.0001;
      scene.add(keyLight);
      const fillLight = new THREE.DirectionalLight("#d8aeba", 0.65);
      fillLight.position.set(-5, 3, -4);
      scene.add(fillLight);

      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      controls.enablePan = true;
      controls.minDistance = 1.7;
      controls.maxDistance = 23;
      controls.maxPolarAngle = Math.PI / 2.02;
      runtimeRef.current = runtime;
      let pointerStart = { x: 0, y: 0 };
      let hoverCursor:THREE.Vector2|null=null,dragging=false,lastHover=0;
      const hoverRay=new THREE.Raycaster();
      const updateHover=()=> {
        if (!hoverCursor || dragging || !materialLabelsRef.current || pointPickRef.current || !runtime.model) {setHoverMaterial(previous=>previous===null?previous:null);return;}
        const assignments=new Map<string,{object:string;material:string;combustible:boolean;identityGroup?:string;simulationMaterial?:string}>();
        for (const object of materialAssignmentsRef.current) for (const part of object.parts) assignments.set(THREE.PropertyBinding.sanitizeNodeName(part.part),{object:object.label,material:part.material,combustible:part.combustible,identityGroup:object.identity_group,simulationMaterial:part.simulation_material});
        runtime.model.updateWorldMatrix(true,true);camera.updateMatrixWorld();hoverRay.setFromCamera(hoverCursor,camera);
        for (const hit of hoverRay.intersectObject(runtime.model,true)) {
          if (!(hit.object instanceof THREE.Mesh)) continue;
          let node:THREE.Object3D|null=hit.object,visible=true,assignment: Omit<HoverMaterial,"x"|"y">|undefined;
          while (node) {
            if (!node.visible || node.name.startsWith('scenario-') || node.name==='fragment-edges') {visible=false;break;}
            assignment=assignment ?? assignments.get(node.name);node=node.parent;
          }
          if (!visible || !assignment) continue;
          const projected=hit.point.clone().project(camera),width=canvas.clientWidth,height=canvas.clientHeight;
          const next={...assignment,x:Math.round(Math.max(105,Math.min(width-105,(projected.x+1)*width/2))),y:Math.round(Math.max(68,Math.min(height-12,(1-projected.y)*height/2-12)))};
          setHoverMaterial(previous=>previous && previous.object===next.object && previous.material===next.material && previous.simulationMaterial===next.simulationMaterial && previous.x===next.x && previous.y===next.y?previous:next);return;
        }
        setHoverMaterial(previous=>previous===null?previous:null);
      };
      const hoverMove=(event:PointerEvent)=> {
        const rect=canvas.getBoundingClientRect();hoverCursor=new THREE.Vector2((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1);
        if (!event.buttons) {dragging=false;updateHover();}
      };
      const hoverLeave=()=>{hoverCursor=null;dragging=false;setHoverMaterial(null);};
      const hoverUp=(event:PointerEvent)=>{dragging=false;if (Math.hypot(event.clientX-pointerStart.x,event.clientY-pointerStart.y)<=5) hoverMove(event);};
      const pointerDown = (event: PointerEvent) => { pointerStart = { x: event.clientX, y: event.clientY };dragging=true;setHoverMaterial(null); };
      const pick = (event: PointerEvent) => {
        if (!pointPickRef.current || !runtime.model || Math.hypot(event.clientX - pointerStart.x, event.clientY - pointerStart.y) > 5) return;
        const rect = canvas.getBoundingClientRect();
        const cursor = new THREE.Vector2((event.clientX - rect.left) / rect.width * 2 - 1, -(event.clientY - rect.top) / rect.height * 2 + 1);
        const ray = new THREE.Raycaster();
        ray.setFromCamera(cursor, camera);
        const hits = ray.intersectObject(runtime.model, true).filter((hit) => {
          if (!(hit.object instanceof THREE.Mesh)) return false;
          let object: THREE.Object3D | null = hit.object;
          while (object) { if (!object.visible) return false; object = object.parent; }
          return true;
        });
        if (hits.length) pointPickRef.current(runtime.model.worldToLocal(hits[0].point.clone()).toArray());
      };
      canvas.addEventListener("pointerdown", pointerDown);
      canvas.addEventListener("pointerup", pick);
      canvas.addEventListener("pointermove",hoverMove);
      canvas.addEventListener("pointerleave",hoverLeave);
      canvas.addEventListener("pointerup",hoverUp);

      const resize = () => {
        const { clientWidth, clientHeight } = canvas;
        if (!clientWidth || !clientHeight) return;
        renderer.setSize(clientWidth, clientHeight, false);
        camera.aspect = clientWidth / clientHeight;
        camera.updateProjectionMatrix();
      };
      resize();
      resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(canvas);

      const loader = new GLTFLoader();
      loader.load(
        modelUrl,
        (gltf) => {
          if (disposed) {
            disposeObject(gltf.scene);
            return;
          }
          const model = gltf.scene.clone(true);
          const bounds = new THREE.Box3().setFromObject(model);
          const size = bounds.getSize(new THREE.Vector3());
          const maximumDimension = Math.max(size.x, size.y, size.z, 0.001);
          const scale = 5.6 / maximumDimension;
          const center = bounds.getCenter(new THREE.Vector3());

          model.scale.setScalar(scale);
          model.position.set(-center.x * scale, -bounds.min.y * scale, -center.z * scale);
          model.userData.roomRestPosition=model.position.clone();
          model.traverse((child) => {
            if (child instanceof THREE.Mesh) {
              child.castShadow = true;
              child.receiveShadow = true;
            }
          });
          improvePointVisibility(model);
          improveMeshVisibility(model);
          if (neutralShading) model.traverse(child => {
            if (!(child instanceof THREE.Mesh)) return;
            const old = Array.isArray(child.material) ? child.material : [child.material];
            for (const material of old) material.dispose();
            child.material = new THREE.MeshStandardMaterial({color:"#777777",roughness:.9,metalness:0,flatShading:true,side:THREE.DoubleSide});
          });
          if (semanticColors) model.traverse(child => {
            if (!(child instanceof THREE.Mesh)) return;
            const colors = child.geometry.getAttribute("color");
            if (colors) {
              const linear = new Float32Array(colors.count * 3);
              const color = new THREE.Color();
              for (let index = 0; index < colors.count; index++) {
                color.setRGB(colors.getX(index), colors.getY(index), colors.getZ(index), THREE.SRGBColorSpace);
                linear.set([color.r, color.g, color.b], index * 3);
              }
              child.geometry.setAttribute("color", new THREE.Float32BufferAttribute(linear, 3));
            }
            const old = Array.isArray(child.material) ? child.material : [child.material];
            old.forEach(material => material.dispose());
            child.material = new THREE.MeshBasicMaterial({ vertexColors: !!colors, side: THREE.DoubleSide, toneMapped: false });
          });
          // A combined GLB contains a clean Poisson surface plus the dense
          // observations that support it. Points are valuable for inspection,
          // but hide them initially so they do not visually drown out the room
          // structure. Pure point-cloud scans always remain visible.
          setObservedPointVisibility(model, isPointCloud || showObservedPointsRef.current);
          applyWireframe(model, wireframeRef.current);
          scene.add(model);
          runtime.model = model;
          filterGeometry(model,hiddenMaterialsRef.current,hiddenGeometryRef.current);
          updateField(model, overlayRef.current);
          updateObjects(model, observedObjectsRef.current);
          updateJunctions(model, observedJunctionsRef.current);
          updateMotion(model,motionRef.current);
          filterGeometry(model,hiddenMaterialsRef.current,hiddenGeometryRef.current);
          runtime.modelBounds = { height: Math.max(size.y * scale, 0), width: Math.max(size.x * scale, 0), depth: Math.max(size.z * scale, 0) };
          replaceGroundGrid(runtime, gridAvailable);
          applyCamera(runtime, viewRef.current, motionRef.current);
          replaceEstimatedEnvelope(runtime, estimatedEnvelopeRef.current, estimateOpenRef.current && isDesktopRef.current);
          setLoading(false);
        },
        undefined,
        () => {
          if (!disposed) {
            setViewerError("This saved GLB could not be displayed. Try reopening the scan from the 3D library.");
            setLoading(false);
          }
        },
      );

      const render = () => {
        controls.update();
        runtime.model?.getObjectByName('scenario-fire')?.traverse(child=>{
          if (child instanceof THREE.InstancedMesh && child.material instanceof THREE.ShaderMaterial) child.material.uniforms.time.value=performance.now()/1000;
        });
        if (hoverCursor && performance.now()-lastHover>100) {lastHover=performance.now();updateHover();}
        renderer.render(scene, camera);
        frame = window.requestAnimationFrame(render);
      };
      render();

      return () => {
        disposed = true;
        window.cancelAnimationFrame(frame);
        resizeObserver?.disconnect();
        canvas.removeEventListener("pointerdown", pointerDown);
        canvas.removeEventListener("pointerup", pick);
        canvas.removeEventListener("pointermove",hoverMove);
        canvas.removeEventListener("pointerleave",hoverLeave);
        canvas.removeEventListener("pointerup",hoverUp);
        controls.dispose();
        disposeObject(scene);
        renderer.dispose();
        if (runtimeRef.current === runtime) runtimeRef.current = null;
      };
    } catch {
      setViewerError("This browser could not start the 3D viewer. Try the latest Chrome, Edge, Firefox, or Brave on this PC.");
      setLoading(false);
      return;
    }
  }, [gridAvailable, modelUrl, semanticColors, neutralShading]);

  function resetView() {
    setView("perspective");
    setResetSequence((value) => value + 1);
  }

  return (
    <div className="overflow-hidden rounded-3xl border border-white/15 bg-[#332d29] shadow-[0_24px_70px_rgba(29,20,16,.32)]">
      <div className="border-b border-white/10 bg-[#403631]/90 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <p className="text-sm font-medium text-white">{isPointCloud ? "Reconstructed point cloud" : "Reconstructed 3D model"}</p>
            <p className="mt-0.5 text-xs text-slate-300">{isPointCloud ? "Real colored scan points in the saved GLB; not a closed surface mesh." : "Framed from the GLB saved for this scan."}</p>
          </div>
          <div className="flex flex-wrap gap-2" aria-label="3D model controls">
            <button type="button" onClick={() => setView("perspective")} aria-pressed={view === "perspective"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "perspective" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Eye className="mr-1 inline" size={13} />Perspective</button>
            <button type="button" onClick={() => setView("front")} aria-pressed={view === "front"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "front" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Maximize2 className="mr-1 inline" size={13} />Front</button>
            <button type="button" onClick={() => setView("top")} aria-pressed={view === "top"} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${view === "top" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}>Top</button>
            {!!materialAssignments.length && <button type="button" aria-pressed={materialLabels} onClick={()=>setMaterialLabels(v=>!v)} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${materialLabels?"bg-mint text-ink":"border border-white/15 text-slate-100 hover:bg-white/10"}`}>Material labels</button>}
            {!isPointCloud && <button type="button" onClick={() => setWireframe((current) => !current)} aria-pressed={wireframe} className={`rounded-lg px-2.5 py-1.5 text-xs transition ${wireframe ? "bg-lavender text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Grid3X3 className="mr-1 inline" size={13} />Wireframe</button>}
            {!isPointCloud && allowObservedDetail && <button type="button" onClick={() => setShowObservedPoints((current) => !current)} aria-pressed={showObservedPoints} title="Shows the real dense scan points that support the surface mesh." className={`rounded-lg px-2.5 py-1.5 text-xs transition ${showObservedPoints ? "bg-[#f5bf72] text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><ScanLine className="mr-1 inline" size={13} />{showObservedPoints ? "Hide scan detail" : "Observed detail"}</button>}
            {estimateAvailable && <button type="button" onClick={() => setEstimateOpen((current) => !current)} aria-pressed={estimateOpen} title="Shows observed coverage bounds, not room walls or measurements." className={`rounded-lg px-2.5 py-1.5 text-xs transition ${estimateOpen ? "bg-[#f5bf72] text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}><Box className="mr-1 inline" size={13} />{estimateOpen ? "Hide estimate" : "Coverage estimate"}</button>}
            {objectMotion?.waterLevel!==null && objectMotion && <button type="button" onClick={()=>{setView("overview");setResetSequence(v=>v+1);}} aria-pressed={view === "overview"} className={`rounded-lg px-2.5 py-1.5 text-xs ${view === "overview" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}>Show transported objects</button>}
            {transported.length>0 && <button type="button" onClick={()=>{setView("carried");setResetSequence(v=>v+1);}} aria-pressed={view === "carried"} className={`rounded-lg px-2.5 py-1.5 text-xs ${view === "carried" ? "bg-mint text-ink" : "border border-white/15 text-slate-100 hover:bg-white/10"}`}>Inspect carried objects</button>}
            <button type="button" onClick={resetView} className="rounded-lg border border-white/15 px-2.5 py-1.5 text-xs text-slate-100 transition hover:bg-white/10"><RotateCcw className="mr-1 inline" size={13} />Reset</button>
          </div>
        </div>
      </div>
      <div className="relative h-[360px] sm:h-[480px]">
        <canvas ref={canvasRef} className="h-full w-full touch-none" aria-label="Interactive reconstructed room viewer" />
        {transported.length>0 && !loading && <div className="pointer-events-none absolute left-4 top-4 max-w-[320px] rounded-xl border border-sky-200/25 bg-[#211c19]/90 px-3 py-2 text-xs text-white"><p>{transported.length} objects / pieces outside the room · up to {farthest.toFixed(1)} m away</p><p className="mt-1 text-[10px] text-slate-300">{view==='overview'?"Overview includes the recorded transport path. Surrounding ground and water are assumed.":view==='carried'?"Close view of the objects carried farthest away. Surroundings are assumed.":"Choose Show transported objects to see where they went."}</p></div>}
        {hoverMaterial && !loading && <div role="tooltip" className="pointer-events-none absolute z-20 max-w-[210px] -translate-x-1/2 -translate-y-full rounded-xl border border-white/25 bg-[#211c19]/95 px-3 py-2 text-center text-xs text-white shadow-xl" style={{left:hoverMaterial.x,top:hoverMaterial.y}}><strong className="block">{hoverMaterial.object}</strong>{hoverMaterial.identityGroup && <span className="mt-1 block text-[10px] text-mint">{hoverMaterial.identityGroup === "confirmed" ? "Confirmed object" : hoverMaterial.identityGroup === "detected" ? "Original detection" : hoverMaterial.identityGroup === "estimated" ? "Estimated object" : hoverMaterial.identityGroup === "unclassified" ? "Unclassified geometry" : "Room structure"}</span>}<span className="mt-1 block capitalize">{hoverMaterial.material}</span><span className="mt-1 block text-[10px] text-slate-300">{hoverMaterial.material==="unknown"?(hoverMaterial.simulationMaterial && hoverMaterial.simulationMaterial!=="unknown" ? `Scenario assumes ${hoverMaterial.simulationMaterial}; not observed` : "Uncertain material / no fuel assigned"):hoverMaterial.combustible?"Combustible reference material":"Noncombustible"}</span></div>}
        {loading && !viewerError && <div className="pointer-events-none absolute inset-0 grid place-items-center"><span className="rounded-xl border border-white/15 bg-[#3a302b]/95 px-4 py-2 text-xs text-white shadow-xl">Loading the reconstructed model...</span></div>}
        {viewerError && <div role="alert" className="absolute inset-4 grid place-items-center"><p className="max-w-xs rounded-2xl border border-rose-200/25 bg-[#3a302b]/95 p-4 text-center text-sm leading-6 text-rose-50 shadow-2xl">{viewerError}</p></div>}
        <div className="pointer-events-none absolute bottom-4 left-4 rounded-xl border border-white/10 bg-[#3a302b]/85 px-3 py-2 text-xs text-slate-200 backdrop-blur">
          Drag to orbit &middot; scroll or pinch to zoom{gridAvailable ? " · relative grid, not measurement scale" : ""}
        </div>
        {estimateActive && <div className="pointer-events-none absolute right-4 top-4 hidden max-w-[250px] rounded-xl border border-[#f5bf72]/35 bg-[#4a3825]/90 px-3 py-2 text-right text-xs text-[#fff0d4] shadow-lg backdrop-blur"><span className="block font-semibold">Observed coverage estimate</span><span className="mt-0.5 block text-[10px] leading-4 text-[#f6d9a7]">Outline only — not room walls or verified measurements.</span></div>}
      </div>
    </div>
  );
}
