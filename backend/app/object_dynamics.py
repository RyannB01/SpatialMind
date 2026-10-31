"""Explicit proxy rigid-body scenarios; never infer mass or mounting from pixels."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import trimesh

from .materials import mesh_fingerprint
from .storage import write_json
from .wall_cracks import compute_cracks
from .fire_materials import fire_snapshot, object_material_assignments
from .wall_failure import assign_wall_supports, release_scene, LIMITATION as WALL_FAILURE_LIMITATION
from .flood_dynamics import profile as flood_profile, LIMITATION as FLOOD_LIMITATION
from .estimated_behavior import estimated_behavior

VERSION='rapier-objects-v17'
LIMITATION='Rigid proxy objects with assumed mass, friction, mounting and displaced water volume. No measured object properties, deformable cloth, combustion, structural collapse or fluid flow. Heating alone does not prescribe object motion.'
# kg, effective displaced volume in m3, heat capacity J/(kg K).
PRIORS={'bed':(65,.04,1300),'pillow':(1,.006,1400),'cupboard':(35,.045,1300),
        'chair':(5,.006,1500),'desk':(12,.02,1300),'fan':(2,.001,700),
        'laptop':(2,.0005,900),'backpack':(3,.002,1400),'laundry_basket':(2,.003,1500),
        'toiletries':(.3,.0002,2000),'shoes':(.4,.001,1400),
        'shelf':(4,.003,1300),'mirror':(5,.002,800),'towel':(1.5,.001,1400)}
MOUNTED={'cupboard','shelf','mirror','towel'}
BREAK_IMPULSES={'fan':1.5,'desk':12.,'laptop':3.,'bed':40.,'cupboard':20.}


def prepare_scene(folder:Path,params):
    layout=json.loads((folder/'room-layout.json').read_text())
    calibration=json.loads((folder/'calibration.json').read_text())
    surface=trimesh.load(folder/'mesh.ply',force='mesh',process=False)
    if mesh_fingerprint(surface)!=calibration['mesh_sha256']:raise ValueError('Geometry changed; recalibrate before object simulation')
    scale=calibration['meters_per_unit'];scene=trimesh.load(folder/'model.glb',force='scene',process=False)
    geometries={}
    for name in scene.graph.nodes_geometry:
        transform,geometry=scene.graph[name];mesh=scene.geometry[geometry].copy();mesh.apply_transform(transform);mesh.apply_scale(scale)
        geometries[name]=mesh
    bodies=[]
    for entity in layout['entities']:
        reference=entity.get('physics',{})
        entity_meshes=[geometries[p] for p in entity['parts']]
        entity_size=np.max([m.bounds[1] for m in entity_meshes],axis=0)-np.min([m.bounds[0] for m in entity_meshes],axis=0)
        behavior=estimated_behavior(entity,entity_size)
        if behavior:reference={**reference,**behavior['physics']}
        dynamic=reference.get('dynamic',entity['key'] in PRIORS and entity['key'] not in MOUNTED)
        # Bottles and slippers can fall independently instead of moving as a bundle.
        groups=[[part] for part in entity['parts']] if entity['key'] in {'toiletries','shoes'} else [entity['parts']]
        if entity['key']=='towel' and params['hazard']=='flood':groups=[[part] for part in entity['parts']]
        for parts in groups:
            meshes=[geometries[p] for p in parts]
            bounds=np.array([np.min([m.bounds[0] for m in meshes],axis=0),np.max([m.bounds[1] for m in meshes],axis=0)])
            center=bounds.mean(0);size=bounds[1]-bounds[0]
            mass,volume,cp=PRIORS.get(entity['key'],(0,0,1000))
            mass=reference.get('mass_kg',mass);volume=reference.get('displaced_volume_m3',volume)
            cp=reference.get('heat_capacity_j_kg_k',cp)
            key=parts[0] if len(groups)>1 else entity['key']
            override=params.get('object_overrides',{}).get(key,{})
            allowed={'mass_kg','friction','displaced_volume_m3','break_impulse_ns','trapped_air_m3','air_leak_time_s','water_absorption_kg','wetting_time_s','attachment_force_n'}
            if set(override)-allowed or any(not np.isfinite(v) for v in override.values()):raise ValueError('Invalid object-property override')
            mass=override.get('mass_kg',mass);volume=override.get('displaced_volume_m3',volume)
            if params['hazard']=='flood' and key in {'towel.cloth','towel.rail'}:
                mass=override.get('mass_kg',.3 if key=='towel.cloth' else 1.2)
                if key=='towel.rail':volume=override.get('displaced_volume_m3',.00015)
            friction=override.get('friction',params['object_friction'])
            if (dynamic or entity['key'] in MOUNTED) and not (0<mass<=1000 and 0<=volume<=np.prod(size)+1e-6 and 0<=friction<=2):raise ValueError('Object mass, friction or displacement volume is outside physical bounds')
            colliders=[]
            for part,mesh in zip(parts,meshes):
                hull=mesh.convex_hull
                colliders.append({'part':part,'vertices':(hull.vertices-center).ravel().tolist(),'volume_m3':float(hull.volume)})
            water_profile=None
            if params['hazard']=='flood':
                category=behavior['water_category'] if behavior else entity['key']
                part_category='towel.cloth' if behavior and category=='towel' else parts[0]
                volume,water_profile=flood_profile(category,part_category,volume,sum(c['volume_m3'] for c in colliders),float(np.prod(size)))
                if water_profile:
                    for field in ('trapped_air_m3','air_leak_time_s','water_absorption_kg','wetting_time_s'):
                        if field in override:water_profile[field]=override[field]
                    if not (0<=water_profile['trapped_air_m3']<=np.prod(size) and 0<water_profile['air_leak_time_s']<=100000 and 0<water_profile['wetting_time_s']<=100000 and 0<=water_profile['water_absorption_kg']<=1000):raise ValueError('Invalid waterlogging assumptions')
                    volume=water_profile['solid_volume_m3']+water_profile['trapped_air_m3']
                if 'displaced_volume_m3' in override:
                    volume=override['displaced_volume_m3']
                    water_profile={**(water_profile or {}),'solid_volume_m3':volume,'trapped_air_m3':0,'water_absorption_kg':0,'air_leak_time_s':90.,'wetting_time_s':45.,'description':'Explicit constant displacement override; no trapped-air or uptake assumption'}
                if volume>np.prod(size)+1e-6:raise ValueError('Flood displacement exceeds object bounds')
            # Allocate displacement to actual components instead of spreading it
            # over empty space between legs, shelves or mattress and frame.
            component_volumes=np.array([c['volume_m3'] for c in colliders])
            profile='component-weighted reference displaced volume'
            if entity['key']=='bed':
                allocations=np.array([v*.65 if part=='bed.mattress' else v for part,v in zip(parts,component_volumes)])
                profile='foam mattress retains 65% effective air volume; solid frame volumes; mass remains a 65 kg reference'
            elif entity['key']=='cupboard':
                allocations=component_volumes/component_volumes.sum()*(mass/600)
                profile='open wooden panels: reference bulk density 600 kg/m3; no trapped cabinet-box air'
            else:
                allocations=component_volumes/component_volumes.sum()*volume
            if 'displaced_volume_m3' in override:
                allocations*=volume/max(allocations.sum(),1e-12)
            volume=float(allocations.sum())
            samples=[]
            for mesh,allocated in zip(meshes,allocations):
                bounds=mesh.bounds;part_size=bounds[1]-bounds[0];part_center=bounds.mean(0)-center
                samples.append({'center':part_center.tolist(),'size':part_size.tolist(),'displaced_volume_m3':float(allocated)})
            body={'key':key,'label':entity['label'],'parts':parts,'dynamic':dynamic,'center':center.tolist(),
                           'size':size.tolist(),'mass_kg':mass,'friction':friction,'displaced_volume_m3':volume,
                           'heat_capacity_j_kg_k':cp,'colliders':colliders,
                           'buoyancy_components':samples,'buoyancy_profile':profile,
                           'mounting':reference.get('mounting','user-confirmed fixed cupboard' if entity['key']=='cupboard' else 'assumed wall-fixed' if entity['key'] in MOUNTED else 'free' if dynamic else 'fixed envelope')}
            if behavior:body['estimated_behavior']=behavior
            if water_profile:
                body['flood_profile']=water_profile;body['buoyancy_profile']=water_profile['description']
            if entity['key']=='towel' and params['hazard']=='flood':
                body['support_entity']='towel'
                if key=='towel.cloth':
                    force=override.get('attachment_force_n',1.)
                    if not 0<=force<=100000:raise ValueError('Invalid cloth attachment force')
                    body['flood_attachment_force_n']=force
                    body['flood_fragments']=[{**body,'key':key+'::washed-off','dynamic':True,'released_from':key,'mounting':'cloth washed off rail'}]
            threshold=override.get('break_impulse_ns',reference.get('break_impulse_ns',BREAK_IMPULSES.get(entity['key'],0)))
            if not 0<=threshold<=10000:raise ValueError('Invalid breakage impulse threshold')
            body['break_impulse_ns']=threshold
            if (dynamic or entity['key']=='cupboard') and threshold and len(parts)>1:
                fragments=[]
                for part,collider,sample in zip(parts,colliders,samples):
                    offset=np.asarray(sample['center']);fraction=collider['volume_m3']/component_volumes.sum()
                    fragments.append({**body,'key':key+'::'+part,'label':entity['label']+' detached part','parts':[part],
                                      'center':(center+offset).tolist(),'size':sample['size'],'mass_kg':mass*fraction,
                                      'displaced_volume_m3':sample['displaced_volume_m3'],'break_impulse_ns':0,'fragment_of':key,'dynamic':True,
                                      'colliders':[{**collider,'vertices':(np.asarray(collider['vertices']).reshape(-1,3)-offset).ravel().tolist()}],
                                      'buoyancy_components':[{**sample,'center':[0,0,0]}]})
                body['fragments']=fragments
            bodies.append(body)
    if set(params.get('object_overrides',{}))-set(b['key'] for b in bodies):raise ValueError('Unknown object-property override key')
    assigned=object_material_assignments(folder) if (folder/'materials/labeled.glb').exists() else {'objects':[]}
    wall_materials={p['part']:p['material'] for o in assigned['objects'] for p in o['parts']}
    if params['hazard']=='flood':
        water_materials={p['part']:p.get('simulation_material',p['material']) for o in assigned['objects'] for p in o['parts']}
        def wood_uptake(body):
            if not body.get('flood_profile') and body['mass_kg']>0:
                volumes=body['colliders'];total=sum(c['volume_m3'] for c in volumes)
                wood=sum(c['volume_m3'] for c in volumes if water_materials.get(c['part'])=='wood')/max(total,1e-12)
                if wood>0:
                    body['flood_profile']={'solid_volume_m3':body['displaced_volume_m3'],'trapped_air_m3':0.,
                        'air_leak_time_s':90.,'water_absorption_kg':body['mass_kg']*wood*.2,'wetting_time_s':1800.,
                        'description':'Scenario wooden component fraction, observed or separately category-assumed: reference uptake up to 20% of dry wood mass over 1800 s; no instant rot or water resistance inferred.'}
            for child in body.get('fragments',[]):wood_uptake(child)
        for body in bodies:wood_uptake(body)
    reference_panels={box['name']:box for box in layout.get('solid_boxes',[])}
    panels=[]
    for name,mesh in geometries.items():
        if not name.startswith('wall.'):continue
        material=wall_materials.get(name,'unknown');reference=reference_panels.get(name,{})
        panels.append({'part':name,'material':reference.get('reference_material','unknown') if material=='unknown' else material,
                       'surface_material':material,'material_basis':reference.get('reference_material_basis') if material=='unknown' else 'surface prediction',
                       'center':mesh.bounds.mean(0).tolist(),'size':mesh.extents.tolist()})
    assign_wall_supports(bodies,panels)
    script=Path(__file__).resolve().parents[2]/'frontend/scripts/object-simulation.mjs'
    return {'bodies':bodies,'params':params,'meters_per_unit':scale,'calibration':calibration,'part_materials':wall_materials,
            'wall_panels':panels,
            'fire':fire_snapshot(folder,geometries,bodies,scale) if params['hazard']=='fire' and params.get('fire_mode')=='material-fire' else None,
            'engine_script_sha256':hashlib.sha256(script.read_bytes()+(script.parent/'component-fire.mjs').read_bytes()+(script.parent/'flood-water.mjs').read_bytes()+(script.parent/'thermal-structure.mjs').read_bytes()).hexdigest(),
            'wall_solver_sha256':hashlib.sha256(Path(__file__).with_name('wall_cracks.py').read_bytes()+Path(__file__).with_name('wall_membrane.py').read_bytes()+Path(__file__).with_name('wall_failure.py').read_bytes()+Path(__file__).with_name('flood_dynamics.py').read_bytes()).hexdigest(),
            'engine_version':'0.21.0','model_glb_sha256':hashlib.sha256((folder/'model.glb').read_bytes()).hexdigest(),
            'layout_sha256':hashlib.sha256(json.dumps(layout,sort_keys=True).encode()).hexdigest(),
            'estimated_behavior_sha256':hashlib.sha256(Path(__file__).with_name('estimated_behavior.py').read_bytes()).hexdigest(),
            'fire_structure_sha256':hashlib.sha256(Path(__file__).with_name('fire_structure.py').read_bytes()).hexdigest(),
            'mesh_sha256':calibration['mesh_sha256']}


def run_objects(folder:Path,target:Path,params,progress,*,snapshot):
    if prepare_scene(folder,params)!=snapshot:raise ValueError('Object geometry, scale or assumptions changed while queued')
    times=np.linspace(0,params['duration_s'],params['steps']+1)
    cracks=compute_cracks(snapshot['wall_panels'],params,times,snapshot['meters_per_unit'])
    snapshot=release_scene(snapshot,params,times,cracks)
    if snapshot.get('fire'):
        from .fire_structure import thermal_release_scene
        snapshot=thermal_release_scene(snapshot,params)
    root=Path(__file__).resolve().parents[2];script=root/'frontend/scripts/object-simulation.mjs'
    node=shutil.which('node')
    if not node:raise ValueError('Node.js and frontend npm dependencies are required for object physics')
    progress(10,'Solving contacts, friction, rotation and hazard forces')
    # Dense wall/furniture debris contacts take longer than intact-room scenarios.
    timeout=360 if any(body.get('wall_fragments') or body.get('fire_fragments') for body in snapshot['bodies']) else 180
    completed=subprocess.run([node,str(script)],input=json.dumps(snapshot),capture_output=True,text=True,timeout=timeout,cwd=root/'frontend')
    if completed.returncode:raise ValueError('Object engine failed: '+completed.stderr[-1200:])
    result=json.loads(completed.stdout)
    if snapshot.get('environment'):
        floor=next((body for body in snapshot['bodies'] if body['key']=='floor'),None)
        if floor:
            floor_bottom=floor['center'][1]-floor['size'][1]/2
            def all_bodies(body):
                yield body
                for child in body.get('fragments',[])+body.get('wall_fragments',[])+body.get('fire_fragments',[])+body.get('flood_fragments',[]):yield from all_bodies(child)
            radii={b['key']:float(np.linalg.norm(b['size'])/2) for parent in snapshot['bodies'] for b in all_bodies(parent)}
            for frame in result['frames']:
                for pose in frame['objects']:
                    if pose['position'][1]+radii[pose['key']]<floor_bottom-.05:
                        raise ValueError(f"Physics contact failure: {pose['key']} passed below the reference ground at {frame['time_s']:.2f} s. No valid aftermath exported.")
    for step,frame in enumerate(result['frames']):frame['wall_cracks']=cracks['frames'][step]
    target.mkdir(parents=True,exist_ok=True)
    # Released mounted assemblies can subsequently lose their component joints.
    # Preserve the release metadata on those descendants, with one registry key.
    registered={}
    def register(body):
        registered[body['key']]=body
        for child in body.get('fragments',[])+body.get('wall_fragments',[])+body.get('flood_fragments',[])+body.get('fire_fragments',[]):register(child)
    for body in snapshot['bodies']:register(body)
    registry=list(registered.values())
    dynamic=[b for b in registry if b['dynamic']];indices={b['key']:i for i,b in enumerate(dynamic)}
    poses=np.zeros((len(result['frames']),len(dynamic),7));poses[:,:,6]=1
    active=np.zeros(poses.shape[:2],bool);temperature=np.full(active.shape,20.)
    deformations=np.ones(active.shape);thermal_damage=np.zeros(active.shape);effective_mass=np.zeros(active.shape)
    submerged=np.zeros(active.shape);layers=np.zeros((*active.shape,3));volumes=np.zeros(active.shape);buoyancy=np.zeros(active.shape)
    for step,frame in enumerate(result['frames']):
        for pose in frame['objects']:
            i=indices[pose['key']];poses[step,i]=pose['position']+pose['rotation'];active[step,i]=True
            deformations[step,i]=pose.get('deformation_y',1);thermal_damage[step,i]=pose.get('thermal_damage',0);effective_mass[step,i]=pose.get('effective_mass_kg',dynamic[i]['mass_kg'])
            temperature[step,i]=pose['temperature_c'];submerged[step,i]=pose['submerged_fraction'];layers[step,i]=pose['wet_layers']
            volumes[step,i]=pose['submerged_volume_m3'];buoyancy[step,i]=pose['buoyancy_n']
    if not np.isfinite(poses).all():raise ValueError('Object engine returned non-finite poses')
    np.savez_compressed(target/'fields.npz',times=[f['time_s'] for f in result['frames']],
                        object_keys=[b['key'] for b in dynamic],positions_m=poses[:,:,:3],quaternions_xyzw=poses[:,:,3:],
                        wall_crack_ids=[p['id'] for p in cracks['paths']],wall_stress_pa=cracks['stress_pa'],wall_crack_growth=cracks['growth'],
                        active=active,temperatures_c=temperature,deformation_y=deformations,thermal_damage=thermal_damage,effective_mass_kg=effective_mass,submerged_fraction=submerged,wet_layers=layers,
                        submerged_volume_m3=volumes,buoyancy_n=buoyancy)
    manifest=[{k:v for k,v in b.items() if k not in {'colliders','fragments','wall_fragments','fire_fragments'}} for b in registry]
    preview={'centers':[],'frames':result['frames'],'objects':manifest,'meters_per_unit':snapshot['meters_per_unit'],
             'playback_frames':result.get('playback_frames',[]),
             'environment':snapshot.get('environment'),
             'wall_crack_paths':cracks['paths'],'fire':snapshot.get('fire'),
             'field_kind':'temperature_c' if params['hazard']=='fire' else 'water_depth_m' if params['hazard']=='flood' else 'displacement_m'}
    # A stable camera overview can include the full recorded transport path,
    # rather than refitting to each frame or losing bodies beyond the room.
    extent_min=np.full(3,np.inf);extent_max=np.full(3,-np.inf)
    for frame in result['frames']:
        for pose in frame['objects']:
            radius=np.linalg.norm(registered[pose['key']]['size'])/2
            extent_min=np.minimum(extent_min,np.asarray(pose['position'])-radius)
            extent_max=np.maximum(extent_max,np.asarray(pose['position'])+radius)
    if np.isfinite(extent_min).all():preview['transport_bounds_m']={'min':extent_min.tolist(),'max':extent_max.tolist()}
    summary={'id':target.name,'hazard':params['hazard'],'solver_version':VERSION,'engine':'Rapier 3D rigid bodies',
             'parameters':params,'calibration':snapshot['calibration'],'mesh_sha256':snapshot['mesh_sha256'],
             'objects':manifest,'history':result['history'],'failure_sequence':result['failures'],'limitation':LIMITATION+' Breakage releases named assembly parts after assumed impact-impulse thresholds; it is not continuum fracture or measured joint strength.',
             'fire':result.get('fire_summary'),
             'wall_cracking':{'version':cracks['version'],'events':cracks['events'],'limitation':cracks['limitation']},
             'wall_failure':{'enabled':params.get('wall_failure',True),'limitation':WALL_FAILURE_LIMITATION},
             'assumptions':['Compound convex hull per named mesh part; no room-wide bounding-box collider',
                            'Cupboard floor-supported with an assumed wall attachment; shelf, mirror and towel rail secured to their nearest modeled wall patch until it fails',
                            'Assembly joints release on contact impulse threshold; mass and rigid velocity inherited without explosive impulses',
                            'Tentative category estimates use scenario-only mass, displacement and free-mount assumptions; observed materials override estimated material fallbacks',
                            'Earthquake inertial force in translating room coordinates; Coulomb contacts',
                            'Prescribed rising still water; 27 body-space volume cells per component across three vertical layers; estimated displaced volume, buoyancy and drag',
                            'Lumped object heating with conserved source allocation; no combustion or induced movement'],
             'initial_settling_s':3,'layout_sha256':snapshot['layout_sha256']}
    if result.get('fire_summary'):
        from .fire_structure import LIMITATION as FIRE_STRUCTURE_LIMITATION
        summary['limitation']=snapshot['fire']['limitation']
        summary['assumptions'][-1]='Material-labeled components: two-capacity heating, finite fuel, residual capacity, reference restraint and gravity demand; heat/support failure releases fixed assemblies'
        summary['fire_structure']={'limitation':FIRE_STRUCTURE_LIMITATION,'restraint_ratio':params.get('fire_restraint_ratio',.1),
                                   'cold_utilization':params.get('fire_cold_utilization',.25),
                                   'events':[event for event in result['failures'] if event['cause'].startswith('fire ')]}
        summary['fire']['materials']=sorted(set(p['material'] for p in snapshot['fire']['parts']))
        write_json(target/'fire-fields.json',{'parts':snapshot['fire']['parts'],'frames':[{'time_s':f['time_s'],**f['fire']} for f in result['frames']]})
    if any(e['cause'] in {'wall tensile failure','wall support loss','flood wall failure'} for e in result['failures']):
        summary['limitation']=WALL_FAILURE_LIMITATION
    if params['hazard']=='flood':
        from .flood_dynamics import wet_capacity
        summary['limitation']=FLOOD_LIMITATION
        summary['flood_structure']={'wet_strength_enabled':params.get('flood_wet_strength',True),
            'wetting_time_s':params.get('flood_wetting_time_s',600.),
            'parts':[{'part':p['part'],'material':p['material'],**{key:float(value[-1]) for key,value in wet_capacity(p,params,times).items()}} for p in snapshot['wall_panels']],
            'events':[event for event in result['failures'] if event['cause'] in {'flood wall failure','wall support loss'}]}
        summary['assumptions'][4]='Prescribed inside/outside water levels and uniform current; reference sealing, air leakage, absorption and pressure-driven brittle wall release'
    write_json(target/'preview.json',preview);write_json(target/'summary.json',summary)
    progress(100,'Object trajectories and temperatures saved')
    return summary
