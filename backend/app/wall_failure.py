"""Explicit reference panel release and convex debris; not inferred construction."""
import copy
import math
import numpy as np
import trimesh
from .wall_cracks import WALL_PRIORS
from .physics import PRIORS
from . import flood_dynamics

VERSION='wall-panel-release-v4'
LIMITATION=('Assumed homogeneous wall panels: in-plane release at 1.8 times the surface tensile '
            'prior with a connected crack, or out-of-plane fixed-end strip bending above that prior. '
            'Released triangular prisms lose all cohesion and collide under gravity and shaking. '
            'Surrounding ground is assumed at floor height, extending at least 50 m or current speed times duration plus a 20 m buffer. '
            'Mounted cupboard, shelf, mirror and towel rail release when their assumed nearest wall patch fails; fastener strengths are unmeasured. '
            'No reinforcement, measured connections, roof loads or validated collapse prediction.')


def assign_wall_supports(bodies,panels):
    """Reference support dependency, not a detected or measured fastener."""
    for body in bodies:
        estimated_fixture=(body.get('estimated_behavior') or {}).get('category')=='wall fixture'
        if not panels or (not estimated_fixture and body.get('support_entity',body['key']) not in {'cupboard','shelf','mirror','towel'}):continue
        anchor=np.asarray(body['center'],float).copy()
        if body['key']=='cupboard':anchor[1]+=body['size'][1]*.35
        candidates=[]
        for panel in panels:
            center,size=np.asarray(panel['center']),np.asarray(panel['size'])
            point=np.clip(anchor,center-size/2,center+size/2)
            candidates.append((float(np.linalg.norm(point-anchor)),panel['part'],point))
        distance,part,point=min(candidates,key=lambda item:(item[0],item[1]))
        body['wall_support']={'part':part,'anchor_m':point.tolist(),'distance_m':distance,
                              'basis':'nearest modeled wall patch; assumed attachment',
                              'floor_supported':body['key']=='cupboard'}
        body['mounting']='secured to modeled wall until support loss'


def failure_plan(panels,params,times,cracks):
    if params['hazard']=='flood':return flood_dynamics.failure_plan(panels,params)
    if params['hazard']!='earthquake' or not params.get('wall_failure',True):return {}
    times=np.asarray(times,float);facades={};plan={}
    for panel in panels:facades.setdefault('.'.join(panel['part'].split('.')[:2]),[]).append(panel)
    for facade,patches in facades.items():
        materials={p.get('material','unknown') for p in patches}
        if len(materials)!=1:continue
        material=next(iter(materials))
        if material not in WALL_PRIORS or material in {'metal','wood'}:continue
        strength=WALL_PRIORS[material][1]*params.get('wall_tensile_strength_pa',5e5)/5e5
        normal=int(np.argmin(patches[0]['size']))
        if normal==2:
            ids=[i for i,path in enumerate(cracks['paths']) if path['part']==facade]
            if not ids:continue
            demand=np.max(cracks['stress_pa'][:,ids],axis=1)
            connected=np.max(cracks['growth'][:,ids],axis=1)>.15
            hits=np.flatnonzero((demand>1.8*strength)&connected)
            if not len(hits):continue
            time=float(times[hits[0]]);stress=float(demand[hits[0]]);limit=1.8*strength
            mode='in-plane connected cracking'
        else:
            height=max(p['center'][1]+p['size'][1]/2 for p in patches)-min(p['center'][1]-p['size'][1]/2 for p in patches)
            thickness=min(p['size'][normal] for p in patches)
            ticks=np.linspace(0,params['duration_s'],math.ceil(params['duration_s']*120)+1)
            # Fixed-end uniform inertial strip: M=q*H^2/12, stress=6*M/t^2.
            demand=.5*PRIORS[material][0]*params['acceleration_g']*9.80665*np.abs(np.sin(2*np.pi*params['frequency_hz']*ticks))*height**2/thickness
            hits=np.flatnonzero(demand>strength)
            if not len(hits):continue
            time=float(ticks[hits[0]]);stress=float(demand[hits[0]]);limit=strength
            mode='out-of-plane fixed-end strip bending'
        for panel in patches:
            plan[panel['part']]={'time_s':time,'stress_pa':stress,'threshold_pa':limit,'material':material,'mode':mode}
    return plan


def debris(panel,parent,span_m=.85):
    """Exact-volume triangular prisms partition each explicit rectangular panel."""
    center,size=np.asarray(panel['center']),np.asarray(panel['size']);normal=int(np.argmin(size));along=0 if normal==2 else 2
    if not np.isfinite(span_m) or span_m<=0:raise ValueError('Wall fragment span must be positive')
    nx=max(1,math.ceil(size[along]/span_m));ny=max(1,math.ceil(size[1]/span_m));parts=[]
    for x in range(nx):
        for y in range(ny):
            # Shared diagonals alternate; no random velocities or explosive impulses.
            a=center[along]-size[along]/2+x*size[along]/nx;b=a+size[along]/nx
            c=center[1]-size[1]/2+y*size[1]/ny;d=c+size[1]/ny
            corners=[(a,c),(b,c),(b,d),(a,d)]
            triangles=[(0,1,2),(0,2,3)] if (x+y)%2==0 else [(0,1,3),(1,2,3)]
            for triangle in triangles:
                vertices=[]
                for z in (-.5,.5):
                    for index in triangle:
                        v=center.copy();v[along],v[1]=corners[index];v[normal]+=z*size[normal];vertices.append(v)
                mesh=trimesh.convex.convex_hull(np.asarray(vertices));origin=mesh.bounds.mean(0);local=mesh.vertices-origin
                key=f"{panel['part']}.debris.{len(parts)}";volume=float(mesh.volume)
                parts.append({'key':key,'label':parent['label']+' debris','parts':[key],'fragment_of':parent['key'],
                              'wall_debris':True,'wall_part':panel['part'],'material':panel['material'],
                              'render_vertices':local.tolist(),'render_faces':mesh.faces.tolist(),
                              'dynamic':True,'center':origin.tolist(),'size':mesh.extents.tolist(),
                              'mass_kg':volume*PRIORS[panel['material']][0],'displaced_volume_m3':volume,
                              'friction':parent['friction'],'heat_capacity_j_kg_k':1000,'break_impulse_ns':0,
                              'mounting':'released reference wall panel',
                              'colliders':[{'part':key,'vertices':local.ravel().tolist(),'volume_m3':volume}]})
    return parts


def release_scene(snapshot,params,times,cracks):
    scene=copy.deepcopy(snapshot);plan=failure_plan(snapshot['wall_panels'],params,times,cracks)
    panels={p['part']:p for p in snapshot['wall_panels']};bodies=[]
    for body in scene['bodies']:
        support=body.get('wall_support')
        if support and support['part'] in plan:
            release=plan[support['part']]
            fallen={**body,'key':body['key']+'::released-support','dynamic':True,
                    'released_from':body['key'],'support_part':support['part'],
                    'label':body['label']+' (support lost)','mounting':'wall support lost'}
            if body.get('fragments'):
                fallen['fragments']=[{**part,'released_from':body['key'],'support_part':support['part'],
                                      'mounting':'wall support lost; assembly joint detached'} for part in body['fragments']]
            bodies.append({**body,'wall_release':{**release,'mode':'mounted object support lost with wall',
                                                 'cause':'wall support loss','support_part':support['part']},
                           'wall_fragments':[fallen]})
            continue
        if body['key'] in {'back_window','left_window'} or (body['key']=='door' and params['hazard']=='flood'):
            facade='wall.'+('front' if body['key']=='door' else body['key'].split('_')[0])+'.'
            support=[v for part,v in plan.items() if part.startswith(facade)]
            if support:
                release=min(support,key=lambda v:v['time_s'])
                materials=snapshot.get('part_materials',{})
                mass=sum(c['volume_m3']*PRIORS.get(materials.get(c['part']),[1500])[0] for c in body['colliders'])
                fallen={**body,'key':body['key']+'::released-window','dynamic':True,'mass_kg':mass,
                        'fragment_of':body['key'],'label':body['label']+' released frame',
                        'mounting':'wall support lost','break_impulse_ns':0}
                if params['hazard']=='flood':
                    fallen['displaced_volume_m3']=sum(c['volume_m3'] for c in body['colliders'])
                    fallen['buoyancy_components']=[{**sample,'displaced_volume_m3':c['volume_m3']} for sample,c in zip(body['buoyancy_components'],body['colliders'])]
                bodies.append({**body,'wall_release':{**release,'mode':'window support lost with wall'},'wall_fragments':[fallen]})
                continue
        if not any(part in plan for part in body['parts']):bodies.append(body);continue
        for collider in body['colliders']:
            part=collider['part'];panel=panels[part];center=np.asarray(panel['center'])
            relative=np.asarray(collider['vertices']).reshape(-1,3)+np.asarray(body['center'])-center
            parent={**body,'key':part,'parts':[part],'center':center.tolist(),'size':panel['size'],
                    'colliders':[{**collider,'vertices':relative.ravel().tolist()}]}
            if part in plan:
                parent['wall_release']=plan[part];parent['wall_fragments']=debris(panel,body,params.get('wall_debris_span_m',.85))
                if params['hazard']=='flood':
                    for piece in parent['wall_fragments']:
                        axis=plan[part]['normal_axis'];piece['flood_pressure_axis']=axis
                        piece['flood_outward_sign']=-1 if part.split('.')[1] in {'left','back'} else 1
            bodies.append(parent)
    if sum(len(b.get('wall_fragments',[])) for b in bodies)>400:raise ValueError('Wall debris exceeds 400-piece reference budget')
    # A collapsed room no longer contains debris. Supply explicit surrounding
    # reference ground instead of allowing pieces to disappear into an abyss.
    floor=next((b for b in bodies if b['key']=='floor'),None)
    if (plan or params['hazard']=='flood' or (params['hazard']=='fire' and params.get('wall_failure',True))) and floor:
        cx,cy,cz=floor['center'];width,depth=floor['size'][0],floor['size'][2]
        top=cy+floor['size'][1]/2
        extent=max(50.,params.get('flood_flow_speed_m_s',0)*params['duration_s']+20.) if params['hazard']=='flood' else 50.
        scene['environment']={'ground_extent_m':extent,'basis':'assumed flat ground beyond the scanned room; current travel distance plus buffer'}
        rings=[([cx-width/2-extent/2,top-.1,cz],[extent,.2,depth+2*extent]),
               ([cx+width/2+extent/2,top-.1,cz],[extent,.2,depth+2*extent]),
               ([cx,top-.1,cz-depth/2-extent/2],[width,.2,extent]),
               ([cx,top-.1,cz+depth/2+extent/2],[width,.2,extent])]
        for i,(center,size) in enumerate(rings):
            vertices=(np.array([[x,y,z] for x in [-.5,.5] for y in [-.5,.5] for z in [-.5,.5]])*size).ravel().tolist()
            key=f'reference-ground-{i}'
            bodies.append({'key':key,'label':'Surrounding reference ground','parts':[key],'center':center,'size':size,
                           'dynamic':False,'mass_kg':0,'friction':floor['friction'],'displaced_volume_m3':0,
                           'heat_capacity_j_kg_k':1000,'mounting':'assumed surrounding ground',
                           'colliders':[{'part':key,'vertices':vertices,'volume_m3':float(np.prod(size))}]})
    scene['bodies']=bodies
    return scene
