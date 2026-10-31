"""Geometry-derived room resizing, material-aware aftermaths, and Gazebo robot worlds."""
from __future__ import annotations
import copy
import io
import json
import math
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as E

import numpy as np
import trimesh

from .gazebo_export import element as el, xml, write_gazebo_export
from .gazebo_navigation import Grid,segment_intersects_polygon,polygon_distance_squared,obstacle_polygon
from .materials import mesh_fingerprint


def save(path, value):
    path.write_text(json.dumps(value,indent=2))


def enlarge(source, output, factor):
    if not 1<=factor<=4:raise ValueError('Horizontal factor must be between 1 and 4')
    layout=json.loads((source/'room-layout.json').read_text())
    calibration=json.loads((source/'calibration.json').read_text());scale=calibration['meters_per_unit']
    original=trimesh.load(source/'mesh.ply',force='mesh',process=False)
    if mesh_fingerprint(original)!=calibration['mesh_sha256'] or not np.isfinite(scale) or scale<=0:
        raise ValueError('Source calibration does not match its saved mesh')
    scene=trimesh.load(source/'model.glb',force='scene',process=False)
    meshes={}
    for node in scene.graph.nodes_geometry:
        t,g=scene.graph[node]
        if isinstance(scene.geometry[g],trimesh.Trimesh):
            meshes[node]=scene.geometry[g].copy();meshes[node].apply_transform(t)
            meshes[node].apply_scale(scale)
    entities=layout['entities'];bounds={}
    assigned={part for item in entities for part in item['parts']}
    if assigned!=set(meshes):raise ValueError('Structured entity map must cover every named mesh part; rebuild the structure before exporting')
    for item in entities:
        ms=[meshes[n] for n in item['parts']]
        bounds[item['key']]=np.array([np.min([m.bounds[0] for m in ms],0),np.max([m.bounds[1] for m in ms],0)])
    envelope={item['key'] for item in entities if item['key']=='floor' or any(p.startswith(('wall.','window.','door.')) for p in item['parts'])}
    offsets={};supports={}
    # Infer support only from a lower top surface and horizontal overlap.
    for item in sorted(entities,key=lambda e:bounds[e['key']][0,1]):
        key=item['key'];b=bounds[key];center=b.mean(0)
        if key in envelope:offsets[key]=np.zeros(3);continue
        candidates=[]
        for other in entities:
            pk=other['key'];pb=bounds[pk]
            if pk==key or pk in envelope or pb[0,1]>=b[0,1]-.05:continue
            overlap=np.maximum(0,np.minimum(b[1,[0,2]],pb[1,[0,2]])-np.maximum(b[0,[0,2]],pb[0,[0,2]]))
            ratio=np.prod(overlap)/max(np.prod(b[1,[0,2]]-b[0,[0,2]]),1e-8)
            gap=abs(b[0,1]-pb[1,1])
            if gap<.13 and ratio>.3 and pk in offsets:candidates.append((gap,pk))
        if candidates:
            parent=min(candidates)[1];offsets[key]=offsets[parent].copy();supports[key]=parent
        else:offsets[key]=center*np.array([factor-1,0,factor-1])
    output.mkdir(parents=True,exist_ok=True)
    for name in ['room-entities.npz','object-materials.json']:
        if (source/name).exists():shutil.copy2(source/name,output/name)
    if (source/'materials').exists():shutil.copytree(source/'materials',output/'materials',dirs_exist_ok=True)
    target=trimesh.Scene();ordered=[]
    for item in entities:
        key=item['key'];points=[]
        for name in item['parts']:
            m=meshes[name]
            if key in envelope:
                original_vertices=m.vertices.copy()
                m.apply_scale([factor,1,factor])
                if key!='floor':
                    normal=min([0,2],key=lambda axis:bounds[key][1,axis]-bounds[key][0,axis])
                    # Enlarge room spans and opening widths, retaining thickness.
                    m.vertices[:,normal]=original_vertices[:,normal]+bounds[key].mean(0)[normal]*(factor-1)
            else:m.apply_translation(offsets[key])
            target.add_geometry(m,node_name=name,geom_name=name+'.geometry');ordered.append(m);points.extend(m.bounds)
        p=np.array(points);item['observed_bounds']=[p.min(0).tolist(),p.max(0).tolist()]
    merged=trimesh.util.concatenate(ordered);merged.export(output/'mesh.ply')
    merged=trimesh.load(output/'mesh.ply',force='mesh',process=False)
    merged.export(output/'mesh.obj');target.export(output/'model.glb')
    fingerprint=mesh_fingerprint(merged)
    dims=layout['dimensions'];dims['width_m']*=scale*factor;dims['length_m']*=scale*factor;dims['height_m']*=scale
    for box in layout.get('solid_boxes',[]):
        m=meshes[box['name']];box['center']=m.bounds.mean(0).tolist();box['size']=m.extents.tolist()
    measurement=layout.get('measurement_status',calibration.get('measurement_status','reference dimensions; not measured'))
    if factor!=1:measurement='enlarged reference scenario; not measured'
    layout.update(mesh_sha256=fingerprint,dimensions=dims,measurement_status=measurement,
                  resizing={'horizontal_factor':factor,'height_factor':1,'supported_objects':supports,'furniture_size_preserved':True,'wall_thickness_preserved':True})
    save(output/'room-layout.json',layout)
    save(output/'calibration.json',{**calibration,'meters_per_unit':1.,'mesh_sha256':fingerprint,'measurement_status':measurement})
    if (output/'materials/manifest.json').exists():
        mf=json.loads((output/'materials/manifest.json').read_text());mf['mesh_sha256']=fingerprint;save(output/'materials/manifest.json',mf)
        original=trimesh.load(source/mf.get('artifact_dir','materials')/'labeled.glb',force='scene',process=False)
        colored=target.copy()
        for node in colored.graph.nodes_geometry:
            _,g=colored.graph[node]
            _,old=original.graph[node]
            colored.geometry[g].metadata=copy.deepcopy(original.geometry[old].metadata)
        artifact=output/mf.get('artifact_dir','materials');artifact.mkdir(parents=True,exist_ok=True)
        colored.export(artifact/'labeled.glb')
    return meshes,layout


def z_up(mesh):
    result=mesh.copy();result.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2,[1,0,0]));return result


def aftermath_meshes(meshes, preview):
    registry={o['key']:o for o in preview['objects']};final=preview['frames'][-1]
    poses=final['objects'];used=set();result={}
    failed=set(final.get('failed_wall_parts',[]))
    for pose in poses:
        body=registry[pose['key']];used.update(body['parts'])
        q=pose['rotation'];rotation=trimesh.transformations.quaternion_matrix([q[3],*q[:3]])
        if body.get('render_vertices'):
            local=trimesh.Trimesh(body['render_vertices'],body['render_faces'],process=False)
            local.apply_transform(rotation);local.apply_translation(pose['position']);result[body['key']]=z_up(local)
        else:
            for part in body['parts']:
                if part not in meshes:raise ValueError('Missing source part for aftermath: '+part)
                m=meshes[part].copy();m.apply_translation(-np.array(body['center']))
                bottom=-body['size'][1]/2
                m.vertices[:,1]=bottom+(m.vertices[:,1]-bottom)*pose.get('deformation_y',1)
                m.apply_transform(rotation);m.apply_translation(pose['position']);result[body['key']+'__'+part]=z_up(m)
    for name,mesh in meshes.items():
        if name not in used and name not in failed:result[name]=z_up(mesh)
    return result


def obstacles(meshes, height=.38):
    from scipy.spatial import ConvexHull
    boxes=[]
    for name,mesh in meshes.items():
        b=mesh.bounds
        # Entire robot height, not a single horizontal slice.
        if b[1,2]>.002 and b[0,2]<height:
            vertices=mesh.vertices
            points=list(vertices[(vertices[:,2]>=.002)&(vertices[:,2]<=height)])
            for plane in [.002,height]:
                for edge in mesh.edges_unique:
                    a,c=vertices[edge]
                    if (a[2]-plane)*(c[2]-plane)<0:points.append(a+(c-a)*(plane-a[2])/(c[2]-a[2]))
            if not points:continue
            xy=np.unique(np.asarray(points)[:,:2],axis=0)
            if len(xy)>=3 and np.linalg.matrix_rank(xy-xy.mean(0))==2:boxes.append(xy[ConvexHull(xy).vertices].tolist())
    return boxes


def choose_mission(bounds, before, after, wall_debris, loaded_after=None, require_wall_detour=True,
                   prefer_wall_detour=False,_limit=None,_direct=False):
    if prefer_wall_detour and wall_debris:
        try:
            return choose_mission(bounds,before,after,wall_debris,loaded_after,True,
                                  _limit=256,_direct=True)
        except ValueError:
            pass  # A bounded challenge search cannot justify inventing/moving debris.
    if require_wall_detour and not wall_debris:raise ValueError('This aftermath has no demonstrated wall-debris detour; no wall debris was supplied')
    a,b=Grid(bounds,before,radius=.4),Grid(bounds,after,radius=.4)
    carrying=Grid(bounds,loaded_after if loaded_after is not None else after,radius=.4)
    pickup=Grid(bounds,loaded_after if loaded_after is not None else after,radius=.45)
    delivery=Grid(bounds,loaded_after if loaded_after is not None else after,radius=.52)
    common=[a.point((i,j)) for i in range(0,a.nx,3) for j in range(0,a.ny,3) if a.free((i,j)) and carrying.free((i,j))]
    if not common:raise ValueError('No free space for the robot in both scenes')
    choices=[];blocked_routes=0;reachable_detours=0;best_detour=0.;candidates=0
    length=lambda path:sum(math.dist(x,y) for x,y in zip(path,path[1:]))
    # Select an explicit avoidance challenge; never move or omit debris to make
    # a goal reachable. Equal unloaded footprints isolate debris from load size.
    base_order=sorted(common,key=lambda p:(p[1],abs(p[0])))
    if _direct:
        # Search near real fallen wall outlines first, rather than exhaust the
        # budget on unobstructed goals at the opposite end of a large room.
        shapes=[obstacle_polygon(p) for p in wall_debris]
        base_order.sort(key=lambda p:min(polygon_distance_squared(*p,shape) for shape in shapes))
    for base in base_order:
        if not delivery.clear(base):continue
        for goal in sorted(common,key=lambda p:-math.dist(base,p)) if not require_wall_detour else common:
            if math.dist(base,goal)<1.2:continue
            if _direct and not any(segment_intersects_polygon(base,goal,p) for p in wall_debris):continue
            candidates+=1
            if _limit and candidates>_limit:raise ValueError('Bounded wall-detour goal search exhausted')
            normal=a.path(base,goal)
            if not normal:continue
            intersects=any(segment_intersects_polygon(x,y,p) for x,y in zip(normal,normal[1:]) for p in wall_debris)
            if require_wall_detour and not intersects:continue
            blocked_routes+=1
            rescue=b.path(base,goal)
            if not rescue:continue
            reachable_detours+=1;best_detour=max(best_detour,length(rescue)-length(normal))
            if require_wall_detour and length(rescue)-length(normal)<.25:continue
            if not carrying.path(base,goal):continue
            approaches=[[goal[0]-.32*math.cos(i*math.tau/24),goal[1]-.32*math.sin(i*math.tau/24)] for i in range(24)]
            if not any(pickup.clear(p) and b.path(base,p) and carrying.path(p,base) for p in approaches):continue
            if not require_wall_detour:return base,goal,normal,rescue
            choices.append((length(rescue)-length(normal),base,goal,normal,rescue))
            if choices[-1][0]>=.3:return base,goal,normal,rescue
    if not choices:raise ValueError(f'No safe rescue mission found; mission not generated (wall detour required: {require_wall_detour}, blocked routes {blocked_routes}, reachable {reachable_detours}, best detour {best_detour:.3f} m)')
    _,base,goal,normal,rescue=max(choices,key=lambda v:v[0])
    return base,goal,normal,rescue


def inertial(link,mass,size):
    item=el(link,'inertial');el(item,'mass',mass);inertia=el(item,'inertia')
    x,y,z=size
    for k,v in [('ixx',mass*(y*y+z*z)/12),('iyy',mass*(x*x+z*z)/12),('izz',mass*(x*x+y*y)/12)]:el(inertia,k,max(v,1e-5))
    for k in ['ixy','ixz','iyz']:el(inertia,k,0)


def primitive(link,kind,size,pose,color,collision=True):
    for tag in ['visual','collision'] if collision else ['visual']:
        part=el(link,tag,name=f'{tag}_{len(list(link))}');el(part,'pose',pose)
        shape=el(el(part,'geometry'),kind)
        if kind=='box':el(shape,'size',' '.join(map(str,size)))
        elif kind=='sphere':el(shape,'radius',size[0])
        else:el(shape,'radius',size[0]);el(shape,'length',size[1])
        if tag=='visual':
            material=el(part,'material');el(material,'ambient',color);el(material,'diffuse',color)
        else:
            friction=el(el(part,'surface'),'friction')
            for engine in ['ode','bullet']:
                f=el(friction,engine)
                for name in (['mu','mu2'] if engine=='ode' else ['friction','friction2']):el(f,name,1)


def robot_model(base):
    model=E.Element('model',name='rescue_robot');el(model,'pose',f'{base[0]} {base[1]} .105 0 0 0')
    chassis=el(model,'link',name='chassis');inertial(chassis,8,[.36,.29,.16])
    primitive(chassis,'box',[.36,.29,.16],'0 0 .085 0 0 0','0.18 0.35 0.48 1')
    slide=el(model,'link',name='pickup_slide');inertial(slide,.25,[.3,.08,.04])
    primitive(slide,'box',[.3,.04,.02],'.08 0 .14 0 0 0','0.5 0.5 0.5 1',collision=False)
    reach=el(model,'joint',name='reach_joint',type='prismatic');el(reach,'parent','chassis');el(reach,'child','pickup_slide')
    axis=el(reach,'axis');el(axis,'xyz','1 0 0');limit=el(axis,'limit');el(limit,'lower',-.34);el(limit,'upper',0);el(limit,'effort',100);el(limit,'velocity',.08)
    plugin=el(model,'plugin',filename='gz-sim-joint-controller-system',name='gz::sim::systems::JointController')
    for key,value in {'joint_name':'reach_joint','topic':'/rescue/reach_velocity','initial_velocity':0}.items():el(plugin,key,value)
    carriage=el(model,'link',name='pickup_carriage');inertial(carriage,.5,[.3,.15,.04])
    primitive(carriage,'box',[.26,.12,.04],'.21 0 .1 0 0 0','0.7 0.7 0.7 1')
    lift=el(model,'joint',name='lift_joint',type='prismatic');el(lift,'parent','pickup_slide');el(lift,'child','pickup_carriage')
    axis=el(lift,'axis');el(axis,'xyz','0 0 1');limit=el(axis,'limit');el(limit,'lower',0);el(limit,'upper',.45);el(limit,'effort',100);el(limit,'velocity',.08)
    plugin=el(model,'plugin',filename='gz-sim-joint-controller-system',name='gz::sim::systems::JointController')
    for key,value in {'joint_name':'lift_joint','topic':'/rescue/lift_velocity','initial_velocity':0}.items():el(plugin,key,value)
    for side,sign in [('left',1),('right',-1)]:
        name=side+'_wheel';link=el(model,'link',name=name);el(link,'pose',f'0 {sign*.18} 0 -1.57079632679 0 0')
        inertial(link,.4,[.2,.2,.04]);primitive(link,'sphere',[.1],'0 0 0 0 0 0','0.12 0.12 0.12 1')
        joint=el(model,'joint',name=side+'_joint',type='revolute');el(joint,'parent','chassis');el(joint,'child',name)
        axis=el(joint,'axis');el(axis,'xyz','0 0 1');limit=el(axis,'limit');el(limit,'lower',-1e16);el(limit,'upper',1e16)
    for x in [-.135,.14]:
        link=el(model,'link',name='caster_'+str(x));el(link,'pose',f'{x} 0 -.055 0 0 0');inertial(link,.1,[.09,.09,.09])
        primitive(link,'sphere',[.045],'0 0 0 0 0 0','0.2 0.2 0.2 1')
        # Low-friction support balls are a rigid-body approximation to swivel casters.
        for f in link.findall('.//friction/*/*'):f.text='.001'
        joint=el(model,'joint',name='caster_joint_'+str(x),type='fixed');el(joint,'parent','chassis');el(joint,'child',link.get('name'))
    plugin=el(model,'plugin',filename='gz-sim-diff-drive-system',name='gz::sim::systems::DiffDrive')
    for key,value in {'left_joint':'left_joint','right_joint':'right_joint','wheel_separation':.36,'wheel_radius':.1,
                      'topic':'/rescue/cmd_vel','odom_topic':'/rescue/odometry','odom_publish_frequency':30,
                      'max_linear_acceleration':.5,'max_linear_velocity':.35,'max_angular_velocity':1.2}.items():el(plugin,key,value)
    plugin=el(model,'plugin',filename='gz-sim-joint-state-publisher-system',name='gz::sim::systems::JointStatePublisher')
    el(plugin,'topic','/rescue/joints')
    el(plugin,'update_rate',50);el(plugin,'joint_name','lift_joint');el(plugin,'joint_name','reach_joint')
    return model


def pickup_plugin():
    # Load only at pickup: a startup fixed joint can lock the DART lift tree.
    plugin=E.Element('plugin',filename='gz-sim-detachable-joint-system',name='gz::sim::systems::DetachableJoint')
    for key,value in {'parent_link':'pickup_carriage','child_model':'rescue_package','child_link':'package','initial_attach':'true',
                      'attach_topic':'/rescue/attach','detach_topic':'/rescue/detach','output_topic':'/rescue/coupler_state'}.items():el(plugin,key,value)
    return plugin


def room_model(meshes, output, hidden, name, appearance=None):
    model=E.Element('model',name=name);el(model,'static','true');link=el(model,'link',name='room')
    output.mkdir(parents=True,exist_ok=True)
    for index,(part,mesh) in enumerate(meshes.items()):
        uri=f'mission-meshes/{name}-{index}.stl';(output.parent/uri).write_bytes(trimesh.exchange.stl.export_stl(mesh))
        hide=part.startswith(tuple(hidden)) and '.debris.' not in part
        for kind in ['collision'] if hide else ['collision','visual']:
            item=el(link,kind,name=f'{kind}_{index}');el(el(el(item,'geometry'),'mesh'),'uri',uri)
            if kind=='visual':
                state=(appearance or {}).get(part.split('__')[-1],{})
                char=max(state.get('char_fraction',0),state.get('scorch_fraction',0))
                gray=.72*(1-.88*min(1,char))
                mat=el(item,'material');el(mat,'ambient',f'{gray*.83} {gray*.83} {gray*.83} 1');el(mat,'diffuse',f'{gray} {gray} {gray} 1')
    return model


def build_mission(source:Path, output:Path, factor=1., acceleration=.8, reuse=None, debris_span=2.8,
                  *,hazard='earthquake',duration=None,heat_power=1000000,water_level=1.,flow_speed=.6,
                  settle_s=12,require_wall_detour=False,outside_water_level=None,flow_direction=0,
                  fire_restraint=.1,fire_utilization=.25,playback=True,playback_seconds=40):
    from .workflow import SimulationRequest
    from .object_dynamics import prepare_scene,run_objects
    from .gazebo_aftermath import mission_source,fire_appearance,settle_aftermath
    source,output=source.resolve(),output.resolve()
    if source==output or source.is_relative_to(output) or output.is_relative_to(source):
        raise ValueError('Mission output must be separate from the source scan')
    output.mkdir(parents=True,exist_ok=True)
    source=mission_source(source,output)
    meshes,layout=enlarge(source,output/'source',factor)
    params=SimulationRequest(solver='rigid-objects',hazard=hazard,duration_s=duration if duration is not None else {'earthquake':8,'fire':300,'flood':20}[hazard],
                             steps=24,record_playback=playback,acceleration_g=acceleration,frequency_hz=.5,earthquake_motion_duration_s=2,
                             wall_debris_span_m=debris_span,fire_mode='material-fire' if hazard=='fire' else 'heating',
                             fire_restraint_ratio=fire_restraint,fire_cold_utilization=fire_utilization,
                             fire_source='floor',heat_power_w=heat_power,water_level_m=water_level,
                             flood_outside_level_m=water_level if outside_water_level is None else outside_water_level,
                             flood_flow_speed_m_s=flow_speed,flood_flow_direction_deg=flow_direction).model_dump()
    run=output/('earthquake-slabs' if hazard=='earthquake' else hazard+'-run')
    if reuse:
        preview=json.loads((reuse/'preview.json').read_text())
        summary=json.loads((reuse/'summary.json').read_text())
        if summary['parameters']!=params:raise ValueError('Saved aftermath parameters differ from this mission')
        if summary['layout_sha256']!=prepare_scene(output/'source',params)['layout_sha256']:raise ValueError('Aftermath does not match enlarged room')
        run=reuse.resolve()
    else:
        print(f'Solving {hazard} reference scenario...',flush=True)
        snapshot=prepare_scene(output/'source',params)
        summary=run_objects(output/'source',run,params,lambda p,m:print(p,m,flush=True),snapshot=snapshot)
        preview=json.loads((run/'preview.json').read_text())
    before={n:z_up(m) for n,m in meshes.items()};after=aftermath_meshes(meshes,preview)
    settling=None
    if hazard in {'fire','flood'} or playback:
        print('Settling loose objects after heat/water removal...',flush=True)
        after,settling=settle_aftermath(after,preview,output,settle_s,record_playback=playback)
    width,length=layout['dimensions']['width_m'],layout['dimensions']['length_m']
    bounds=[-width/2,-length/2,width/2,length/2]
    a,b=obstacles(before),obstacles(after);loaded_obstacles=obstacles(after,height=.6)
    wall_parts={n:m for n,m in after.items() if '.debris.' in n and 'wall' in n}
    wall_obstacles=obstacles(wall_parts)
    base,goal,patrol,rescue=choose_mission(bounds,a,b,wall_obstacles,loaded_obstacles,
        require_wall_detour=require_wall_detour,prefer_wall_detour=not require_wall_detour)
    blocking_parts=[name for name,mesh in wall_parts.items() if any(segment_intersects_polygon(x,y,p) for p in obstacles({name:mesh}) for x,y in zip(patrol,patrol[1:]))]
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:write_gazebo_export(z,output/'source',1.)
    with zipfile.ZipFile(buffer) as z:root=E.fromstring(z.read('world.sdf'))
    world=root.find('world');world.set('name','rescue_room')
    world.find('plugin/engine/filename').text='gz-physics-dartsim-plugin'
    el(el(world.find('physics'),'dart'),'collision_detector','ode')
    for item in world.iter():
        if item.text:item.text=item.text.replace('/world/spatialmind_room/','/world/rescue_room/')
    world.remove(world.find('model'))
    hidden=layout.get('hidden_geometry_prefixes',[])
    intact=room_model(before,output/'mission-meshes',hidden,'intact_room')
    appearance=fire_appearance(preview) if hazard=='fire' else None
    damaged=room_model(after,output/'mission-meshes',hidden,'aftermath_room',appearance)
    world.append(intact)
    after_root=E.Element('sdf',version='1.9');after_root.append(damaged);(output/'aftermath.sdf').write_bytes(xml(after_root))
    package=el(world,'model',name='rescue_package');el(package,'pose',f'{goal[0]} {goal[1]} .075 0 0 0')
    link=el(package,'link',name='package');inertial(link,.25,[.14,.14,.14]);primitive(link,'box',[.14,.14,.14],'0 0 0 0 0 0','0.95 0.6 0.08 1')
    for size in [[.11,.025,.002],[.025,.11,.002]]:
        primitive(link,'box',size,'0 0 .071 0 0 0','1 1 1 1',collision=False)
    marker=el(world,'model',name='rescue_base');el(marker,'static','true');el(marker,'pose',f'{base[0]} {base[1]} .003 0 0 0')
    primitive(el(marker,'link',name='marker'),'cylinder',[.4,.004],'0 0 0 0 0 0','0.2 0.6 0.3 1',collision=False)
    world.append(robot_model(base))
    # World pose stream gives simulator ground-truth localization, not inferred SLAM.
    (output/'mission.sdf').write_bytes(xml(root))
    specification={'schema':'spatialmind-rescue/v1','dimensions_m':layout['dimensions'],'bounds':bounds,
                   'base':base,'goal':goal,'before_obstacles':a,'after_obstacles':b,'normal_path':patrol,'rescue_path':rescue,
                   'robot_radius_m':.35,'carrying_radius_m':.35,'planning_margin_m':.05,'loaded_height_m':.6,'after_loaded_obstacles':loaded_obstacles,'resolution_m':.1,'source':str(source.resolve()),
                   'pickup_plugin_xml':''.join(E.tostring(child,encoding='unicode') for child in pickup_plugin()),
                   'hazard':hazard,'scenario':{'parameters':params,'solver':summary['solver_version'],'run':str(run),
                        'state':'extinguished' if hazard=='fire' else 'water removed' if hazard=='flood' else 'shaking ended',
                        'settling':settling,'material_response':appearance,
                        'thermal_structure':preview['frames'][-1].get('thermal_structure'),
                        'flood_structure':summary.get('flood_structure'),
                        'structural_failures':summary.get('failure_sequence',[]) if hazard=='earthquake' else summary.get('fire_structure' if hazard=='fire' else 'flood_structure',{}).get('events',[])},
                   'aftermath_parts':len(after),'resizing':layout['resizing'],
                   'avoidance_evidence':{'original_route_blocked_by_wall_debris':bool(blocking_parts),
                       'goal_selection':'Prefer actual wall-debris detours in a bounded 256-candidate search; otherwise use a reachable retrieval target without altering debris',
                       'original_route_intersects_wall_geometry':bool(blocking_parts),
                       'blocking_wall_parts':blocking_parts,
                       'unloaded_radius_m':.35,'planning_radius_m':.4,'wall_debris_obstacles':wall_obstacles,
                       'normal_length_m':sum(math.dist(x,y) for x,y in zip(patrol,patrol[1:])),
                       'rescue_length_m':sum(math.dist(x,y) for x,y in zip(rescue,rescue[1:])),
                       'wall_debris_parts':list(wall_parts),'all_aftermath_parts':list(after)},
                   'assumptions':['Scale status: '+str(layout.get('measurement_status')),
                    'Saved geometry retained at factor 1; furniture dimensions retained and envelope expanded only when explicitly requested',
                    'Navigation uses known Gazebo geometry and ground-truth poses; no onboard SLAM or lidar',
                    'Aftermath is a saved material-aware Rapier scenario; fire/flood then settle under gravity with heat/water forces removed. No native Gazebo disaster solver',
                    'Package pickup uses a range-gated fixed magnetic coupling, not a manipulator or person rescue']}
    if hazard=='earthquake':specification['earthquake']=specification['scenario']
    specification['source_provenance']={'schema':layout.get('schema'),'generator':layout.get('generator'),'source_model':layout.get('source_model'),
        'measurement_status':layout.get('measurement_status'),'geometry_sources':sorted({e.get('geometry_source','unspecified') for e in layout['entities']})}
    if playback:
        from .gazebo_playback import write_playback
        specification['playback']=write_playback(output,meshes,preview,params,hidden,settling,playback_seconds)
    specification['assumptions'].append('Mission package is an artificial retrieval target, not a claim that it survived the hazard')
    save(output/'mission.json',specification)
    return specification
