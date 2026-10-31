"""Export material-aware, time-resolved visual replay of the computed solver states.

Replay visuals have no hazard-time collisions. The parked mission robot keeps a
floor collider; the full collidable aftermath replaces the replay before rescue.
"""
import hashlib
import json
import math
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as E
import numpy as np
import trimesh
from .gazebo_export import element as el,xml


def flame_mesh(height):
    """A curved tapered heat-release marker; not a combustion geometry solver."""
    vertices=[];faces=[];rings=10;segments=12
    for j in range(rings):
        u=j/(rings-1);radius=max(.001,min(.2,height*.2)*math.sin(math.pi*(.12+.88*u))*(1-u)**.45)
        for i in range(segments):
            angle=i*math.tau/segments;warp=1+.12*math.sin(3*angle+u*5)
            vertices.append([radius*warp*math.cos(angle)+height*.1*u*u*math.sin(u*4),
                             radius*warp*math.sin(angle)+height*.055*u*u,height*u])
    for j in range(rings-1):
        for i in range(segments):
            a=j*segments+i;b=j*segments+(i+1)%segments;c=b+segments;d=a+segments
            faces.extend([[a,b,c],[a,c,d]])
    return trimesh.Trimesh(vertices,faces,process=False)


def write_playback(folder,meshes,preview,params,hidden,settled,seconds=40):
    from .gazebo_mission import z_up,aftermath_meshes
    if not 5<=seconds<=300:raise ValueError('Playback duration must be between 5 and 300 seconds')
    geometry_dir=folder/'playback-meshes';model_dir=folder/'playback-models'
    geometry_dir.mkdir(exist_ok=True);model_dir.mkdir(exist_ok=True)
    registry={b['key']:b for b in preview['objects']};definitions={};assets={};frames=[]
    from .fire_materials import object_material_assignments
    assignments=object_material_assignments(folder/'source') if (folder/'source/materials/manifest.json').exists() else {'objects':[]}
    observed={p['part']:{'observed_material':p['material'],'material':p.get('simulation_material',p['material'])} for o in assignments['objects'] for p in o['parts']}
    observed.update({p['part']:p for p in (preview.get('fire') or {}).get('parts',[])})
    def render(logical,part,mesh,pose,shade=.72,alpha=1,role='surface'):
        if not np.isfinite(mesh.vertices).all() or not np.isfinite(pose).all():raise ValueError('Non-finite playback geometry/pose')
        color=shade if isinstance(shade,tuple) else (shade,shade,shade)
        digest=hashlib.sha256(np.asarray(mesh.vertices,dtype=np.float32).tobytes()+mesh.faces.tobytes()+repr((color,alpha)).encode()).hexdigest()[:16]
        mesh_file=geometry_dir/(digest+'.stl')
        if not mesh_file.exists():mesh_file.write_bytes(trimesh.exchange.stl.export_stl(mesh))
        label=re.sub(r'[^a-zA-Z0-9_]','_',part)[:28]
        source_part=part.split('.debris.')[0]
        material=observed.get(source_part,{}).get('observed_material','unknown')
        name='evt_'+label+'_'+material+'_'+hashlib.sha256(logical.encode()).hexdigest()[:6]+'_'+digest[:8]
        if name not in definitions:
            root=E.Element('sdf',version='1.9');model=el(root,'model',name=name);el(model,'static','true')
            link=el(model,'link',name='surface');visual=el(link,'visual',name=re.sub(r'[^a-zA-Z0-9_]','_',part))
            el(el(el(visual,'geometry'),'mesh'),'uri','../playback-meshes/'+mesh_file.name)
            # SDF transparency alone controls opacity; multiplying diffuse alpha
            # by transparency again made flood water and smoke almost invisible.
            mat=el(visual,'material');rgba=' '.join(map(str,[*color,1]));el(mat,'ambient',rgba);el(mat,'diffuse',rgba)
            if role=='schematic heat release':
                el(mat,'emissive',rgba)
                core=el(link,'visual',name='hot_core');geometry=el(el(core,'geometry'),'mesh')
                el(geometry,'uri','../playback-meshes/'+mesh_file.name);el(geometry,'scale','.48 .48 .78')
                core_mat=el(core,'material')
                for channel in ['ambient','diffuse','emissive']:el(core_mat,channel,'1 .85 .22 1')
                el(core,'cast_shadows','false')
            if alpha<1:el(visual,'transparency',1-alpha);el(visual,'cast_shadows','false')
            (model_dir/(name+'.sdf')).write_bytes(xml(root))
            definitions[name]={'sdf':'playback-models/'+name+'.sdf','part':part,'role':role,
                               'observed_material':material,
                               'scenario_material':observed.get(source_part,{}).get('material','unknown')}
        return name,list(map(float,pose))
    def surface(logical,part,mesh,pose,thermal):
        if part.startswith(tuple(hidden)) and '.debris.' not in part:return None
        state=thermal.get(part,{})
        char=round(min(1,max(state.get('char_fraction',0),state.get('scorch_fraction',0)))*5)/5
        return render(logical,part,mesh,pose,.72*(1-.88*char))
    samples={round(float(f['time_s']),8):f for f in preview.get('playback_frames',[]) or preview['frames']}
    if len(samples)>1800:raise ValueError('Disaster playback exceeds 1800 recorded states')
    floor=next((m for n,m in meshes.items() if n=='floor.slab'),None)
    if floor is None:raise ValueError('Disaster playback requires a defined floor slab')
    floor_z=z_up(floor);fb=floor_z.bounds;floor_top=float(fb[1,2]);width,depth=map(float,floor_z.extents[:2])
    center=floor_z.bounds.mean(0)
    identity=[0,0,0,0,0,0,1]
    for time,frame in sorted(samples.items()):
        poses={};used=set();failed=set(frame.get('failed_wall_parts',[]))
        thermal={s['part']:s for s in frame.get('fire',{}).get('parts',[])}
        for motion in frame['objects']:
            body=registry[motion['key']];used.update(body['parts'])
            x,y,z,w=motion['rotation'];p=motion['position'];world_pose=[p[0],-p[2],p[1],x,-z,y,w]
            if body.get('render_vertices'):
                mesh=z_up(trimesh.Trimesh(body['render_vertices'],body['render_faces'],process=False))
                item=surface(body['key'],body['key'],mesh,world_pose,thermal)
                if item:poses[item[0]]=item[1]
            else:
                for part in body['parts']:
                    logical=body['key']+'__'+part
                    scale=round(motion.get('deformation_y',1)*20)/20
                    key=(body['key'],part,scale)
                    if key not in assets:
                        mesh=meshes[part].copy();mesh.apply_translation(-np.array(body['center']))
                        bottom=-body['size'][1]/2;mesh.vertices[:,1]=bottom+(mesh.vertices[:,1]-bottom)*scale
                        assets[key]=z_up(mesh)
                    item=surface(logical,part,assets[key],world_pose,thermal)
                    if item:poses[item[0]]=item[1]
        for part,mesh in meshes.items():
            if part in used or part in failed:continue
            item=surface('fixed__'+part,part,z_up(mesh),identity,thermal)
            if item:poses[item[0]]=item[1]
        # Explicit schematic hazard visuals; their dimensions follow saved fields.
        if params['hazard']=='flood':
            inside=max(0,(frame.get('water_level_m') or 0)-floor_top);outside=max(0,(frame.get('outside_water_level_m') or 0)-floor_top)
            regions=[('inside',[center[0],center[1]],[width,depth],inside)]
            margin=.5
            regions.extend([(f'outside-{i}',c,s,outside) for i,(c,s) in enumerate([
                ([center[0]-width/2-margin/2,center[1]],[margin,depth+2*margin]),
                ([center[0]+width/2+margin/2,center[1]],[margin,depth+2*margin]),
                ([center[0],center[1]-depth/2-margin/2],[width,margin]),
                ([center[0],center[1]+depth/2+margin/2],[width,margin])])])
            for label,c,size,height in regions:
                height=round(height*20)/20
                if height<=0:continue
                mesh=trimesh.creation.box([*size,height]);item=render('water-'+label,'water-'+label,mesh,[*c,floor_top+height/2,0,0,0,1],(.18,.48,.64),.22,'prescribed water level')
                poses[item[0]]=item[1]
        if params['hazard']=='fire':
            field=frame.get('fire',{})
            sources=[('source-'+str(i),s['position'],s['power']) for i,s in enumerate(field.get('source_patches',[]))]
            sources.extend((s['part'],s['flame_position'],s['heat_release_w']) for s in thermal.values() if s.get('burning') and s.get('heat_release_w',0)>0)
            for label,p,power in sources:
                if power<=0:continue
                height=round(min(1.4,.15+.18*math.sqrt(power/1000))*5)/5
                mesh=flame_mesh(height)
                item=render('flame-'+label,'flame-'+label,mesh,[p[0],-p[2],p[1],0,0,0,1],(1.,.42,.05),.7,'schematic heat release')
                poses[item[0]]=item[1]
            bottom=field.get('smoke_layer_bottom_m',params.get('height_m',3));ceiling=field.get('ceiling_m',bottom)
            thickness=round(max(0,ceiling-bottom)*10)/10
            if thickness>.05:
                item=render('smoke-layer','smoke-layer',trimesh.creation.box([width,depth,thickness]),[center[0],center[1],ceiling-thickness/2,0,0,0,1],(.22,.22,.22),.12,'qualitative smoke layer')
                poses[item[0]]=item[1]
        if params['hazard']=='earthquake':
            # Grow stress-guided surface cracks from the original solver fields.
            original=preview['frames'];original_times=[f['time_s'] for f in original]
            for path in preview.get('wall_crack_paths',[]):
                progress=float(np.interp(time,original_times,[next((c['progress'] for c in f.get('wall_cracks',[]) if c['id']==path['id']),0) for f in original]))
                if progress<=0 or any(n.startswith(path['part']+'.') for n in failed):continue
                points=np.asarray(path['points'])*preview['meters_per_unit'];lengths=np.linalg.norm(np.diff(points,axis=0),axis=1);end=lengths.sum()*progress;distance=0
                for i,(a,b,length) in enumerate(zip(points,points[1:],lengths)):
                    if distance>=end:break
                    b=a+(b-a)*min(1,(end-distance)/max(length,1e-9));distance+=length
                    az=np.array([a[0],-a[2],a[1]]);bz=np.array([b[0],-b[2],b[1]])
                    if np.linalg.norm(bz-az)<.001:continue
                    tube=trimesh.creation.cylinder(radius=.007,segment=[az,bz],sections=5)
                    item=render('crack-'+path['id']+'-'+str(i),'crack',tube,identity,.09,1,'stress-guided crack')
                    poses[item[0]]=item[1]
        frames.append({'time_s':time,'phase':'hazard','poses':poses})
    # The post-event gravity pass is a distinct recorded stage, not invented drainage.
    terminal=aftermath_meshes(meshes,preview);thermal={s['part']:s for s in preview['frames'][-1].get('fire',{}).get('parts',[])}
    for frame in settled.get('frames',[]):
        poses={};used=set()
        for body in frame['objects']:
            key=body['key'];origin=np.array(settled['starting_centers'][key])
            for part,source in terminal.items():
                if part!=key and not part.startswith(key+'__'):continue
                used.add(part);mesh=source.copy();mesh.apply_translation(-origin)
                item=surface('settled__'+part,part,mesh,[*body['position'],*body['rotation']],{part:thermal.get(part.split('__')[-1],{})})
                if item:poses[item[0]]=item[1]
        for part,mesh in terminal.items():
            if part in used:continue
            item=surface('settled-fixed__'+part,part,mesh,identity,{part:thermal.get(part.split('__')[-1],{})})
            if item:poses[item[0]]=item[1]
        frames.append({'time_s':params['duration_s']+frame['time_s']+.0001,'phase':'post-event gravity settling','poses':poses})
    # Allocate more viewing time to movement and fractures than uneventful heating.
    elapsed=0.;frames[0]['display_s']=0.
    for a,b in zip(frames,frames[1:]):
        delta=max(0,b['time_s']-a['time_s']);common=set(a['poses'])&set(b['poses'])
        movement=max((math.dist(a['poses'][n][:3],b['poses'][n][:3]) for n in common),default=0)
        weight=max(.015,min(delta,.2)) if movement>.015 else max(.01,min(delta*.08,.18))
        if set(a['poses'])!=set(b['poses']):weight=max(weight,.06)
        elapsed+=weight;b['display_s']=elapsed
    for frame in frames:frame['display_s']*=seconds/max(elapsed,1e-12)
    floor_root=E.Element('sdf',version='1.9');floor_model=el(floor_root,'model',name='event_floor');el(floor_model,'static','true')
    floor_file=geometry_dir/'support-floor.stl';floor_file.write_bytes(trimesh.exchange.stl.export_stl(floor_z))
    collision=el(el(floor_model,'link',name='support'),'collision',name='floor');el(el(el(collision,'geometry'),'mesh'),'uri','../playback-meshes/support-floor.stl')
    (model_dir/'event_floor.sdf').write_bytes(xml(floor_root))
    manifest={'schema':'spatialmind-gazebo-playback/v1','hazard':params['hazard'],'duration_display_s':seconds,
              'duration_model_s':frames[-1]['time_s'],'definitions':definitions,'frames':frames,
              'floor_sdf':'playback-models/event_floor.sdf','samples':len(frames),
              'asset_bundle':'playback-assets.zip',
              'basis':'Recorded Rapier poses, adaptive event samples, shortest-arc quaternion interpolation; no native Gazebo hazard solver',
              'limitation':'Event geometry/effects are visual replay without hazard-time collisions or robot exposure. Parked robot retains floor support. Full aftermath collisions restored before rescue; no fluid CFD, smoke transport or robot survivability test.'}
    files={manifest['floor_sdf'],*[d['sdf'] for d in definitions.values()]}
    for path in list(files):
        for uri in E.parse(folder/path).findall('.//mesh/uri'):
            asset=((folder/path).parent/uri.text).resolve()
            files.add(asset.relative_to(folder.resolve()).as_posix())
    with zipfile.ZipFile(folder/manifest['asset_bundle'],'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):archive.write(folder/path,path)
    (folder/'playback.json').write_text(json.dumps(manifest,separators=(',',':')))
    return {k:manifest[k] for k in ['schema','duration_display_s','duration_model_s','samples','basis','limitation']}
