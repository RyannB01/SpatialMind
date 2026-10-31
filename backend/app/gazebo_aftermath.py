"""Portable mission inputs and an explicit dry, extinguished aftermath settling pass."""
import copy
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import trimesh


def mission_source(source, output):
    """Accept a saved structured model, extracted full export, or full export ZIP."""
    source=Path(source).resolve()
    if source.is_file():
        if source.suffix.lower()!='.zip':
            raise ValueError('Use the full SpatialMind export ZIP or a structured model folder, not a standalone GLB/SDF')
        destination=Path(output)/'imported-source'
        if destination.exists():
            raise ValueError('This mission already has an imported-source folder. Use a new output folder for a fresh ZIP import')
        with zipfile.ZipFile(source) as archive:
            # Validate every entry before writing; no archive symlinks or path escapes.
            for entry in archive.infolist():
                target=(destination/entry.filename).resolve()
                if '\\' in entry.filename or not target.is_relative_to(destination.resolve()) or (entry.external_attr>>16)&0o170000==0o120000:
                    raise ValueError('Unsafe path in export ZIP')
            archive.extractall(destination)
        source=destination
    required=['model.glb','mesh.ply','room-layout.json','calibration.json']
    missing=[name for name in required if not (source/name).is_file()]
    if missing:raise ValueError('A defined room structure with calibration is required; missing '+', '.join(missing)+'. Export the generated structure from SpatialMind.')
    # Portable bundles store material artifacts at materials/, independent of the original job directory.
    manifest=source/'materials/manifest.json'
    if manifest.exists():
        artifact=json.loads(manifest.read_text()).get('artifact_dir','materials')
        if not (source/artifact).resolve().is_relative_to(source):raise ValueError('Material artifact paths must remain inside the export folder')
        if not (source/artifact/'labeled.glb').is_file() and (source/'materials/labeled.glb').is_file():
            raise ValueError('This older export has nonportable material paths. Export it again using the current SpatialMind version.')
    return source


def fire_appearance(preview):
    return {part['part']:copy.deepcopy(part) for part in preview['frames'][-1].get('fire',{}).get('parts',[])}


def settle_aftermath(meshes, preview, output, seconds=12,record_playback=False):
    """Let displaced bodies land after water/heat removal; never project them onto the floor."""
    registry={item['key']:item for item in preview['objects']}
    groups={};fixed=[]
    for pose in preview['frames'][-1]['objects']:
        body=registry[pose['key']]
        names=[name for name in meshes if name==body['key'] or name.startswith(body['key']+'__')]
        if names:groups[body['key']]=(body,pose,names)
    moving={name for _,_,names in groups.values() for name in names}
    fixed=[name for name in meshes if name not in moving]
    bodies=[]
    for key,(body,pose,names) in groups.items():
        center=np.mean([np.min([meshes[n].bounds[0] for n in names],0),np.max([meshes[n].bounds[1] for n in names],0)],0)
        bodies.append({'key':key,'dynamic':True,'center':center.tolist(),
                       'mass':pose.get('effective_mass_kg',body['mass_kg']),
                       'friction':body.get('friction',.4),
                       'parts':[{'name':n,'vertices':(meshes[n].vertices-center).reshape(-1).tolist()} for n in names]})
    for name in fixed:
        bodies.append({'key':name,'dynamic':False,'center':[0,0,0],'mass':0,'friction':.6,
                       'parts':[{'name':name,'vertices':meshes[name].vertices.reshape(-1).tolist()}]})
    for body in registry.values():
        if not body['key'].startswith('reference-ground-'):continue
        # Solver-only surrounding ground keeps fallen pieces supported outside
        # the scanned floor. It does not invent visible building geometry.
        size=np.asarray(body['size']);center=np.asarray(body['center'])
        vertices=np.array([[x,y,z] for x in [-.5,.5] for y in [-.5,.5] for z in [-.5,.5]])*size+center
        vertices=vertices[:,[0,2,1]];vertices[:,1]*=-1
        bodies.append({'key':body['key'],'dynamic':False,'center':[0,0,0],'mass':0,'friction':.6,
                       'parts':[{'name':body['key'],'vertices':vertices.reshape(-1).tolist()}]})
    root=Path(__file__).resolve().parents[2]
    result=subprocess.run([shutil.which('node') or 'node',str(root/'frontend/scripts/settle-gazebo-aftermath.mjs')],
                          input=json.dumps({'bodies':bodies,'duration_s':seconds,'record_playback':record_playback}),text=True,capture_output=True,timeout=180,cwd=root/'frontend')
    if result.returncode:raise ValueError('Aftermath settling failed: '+result.stderr[-1000:])
    settled=json.loads(result.stdout);after={n:m.copy() for n,m in meshes.items()}
    by_key={b['key']:b for b in bodies}
    for pose in settled['objects']:
        body=by_key[pose['key']];q=pose['rotation']
        rotation=trimesh.transformations.quaternion_matrix([q[3],*q[:3]])
        for part in body['parts']:
            mesh=after[part['name']];mesh.apply_translation(-np.array(body['center']))
            mesh.apply_transform(rotation);mesh.apply_translation(pose['position'])
    if not all(np.isfinite(m.vertices).all() for m in after.values()):raise ValueError('Non-finite settled aftermath')
    settled.update(duration_s=seconds,water_present=False,active_fire=False,
                   starting_centers={b['key']:b['center'] for b in bodies if b['dynamic']},
                   limitation='Heat and water forces switched off; restart from terminal poses at rest, then gravity/contact settling. Not fluid drainage, cooling or extinguishment dynamics.')
    (output/'settling.json').write_text(json.dumps(settled,indent=2))
    if settled['max_speed_m_s']>.15:
        fastest=max(settled['objects'],key=lambda p:p['speed_m_s'])
        raise ValueError(f"Aftermath still moving after settling ({fastest['key']}: {fastest['speed_m_s']:.3f} m/s); use a longer --settle-s")
    return after,settled
