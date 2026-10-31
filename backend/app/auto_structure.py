"""Automatic, evidence-linked neutral room abstractions; no room-specific coordinates.

The original photogrammetry is preserved. Completed boxes, camera-height scale,
and furniture templates are explicit simulation assumptions, not recovered solids.
"""
from __future__ import annotations

import hashlib
import copy
import json
import math
import os
from pathlib import Path

import numpy as np
import trimesh
from scipy.cluster.hierarchy import fclusterdata
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .layout import extract_planes
from .materials import CLASSES, COLORS, CHECKPOINT, REVISION, mesh_fingerprint, registered_views
from .room_proxy import panel_box
from .storage import write_json

VERSION = "automatic-structure-v4"
LIMITATION = ("Automatically fitted single-room abstraction. Camera height, wall completion, "
              "thickness and furniture templates are reference assumptions. Openings and "
              "unseen rooms are not resolved. Object classes and visible materials can be "
              "misclassified; unknown materials receive fuel only through disclosed estimated-category scenario assumptions. Dimensions and "
              "physical properties are unmeasured; scenarios are illustrative.")
FLOOR_OBJECTS = {"chair", "couch", "bed", "dining table"}
MASS = {"chair": 6., "couch": 45., "bed": 55., "dining table": 25.,
        "tv": 10., "laptop": 2., "bottle": .3, "potted plant": 5.}


def fit_frame(points, camera_centers, *, height_m=1.55, metric_scale=None, planes=None):
    """Fit dominant wall yaw, robust floor and camera-height reference scale."""
    points = np.asarray(points, float)
    camera_centers = np.asarray(camera_centers, float)
    if len(points) < 100 or len(camera_centers) < 3 or not np.isfinite(points).all() or not np.isfinite(camera_centers).all():
        raise ValueError("A surface and at least three tracked cameras are required")
    planes = planes if planes is not None else extract_planes(points, max_planes=12)[0]
    floor = float(np.quantile(points[:, 1], .025))
    # A table or sofa seat cannot become the floor when substantial geometry lies below it.
    floor_candidates = [p for p in planes if abs(p['normal'][1]) > .94
                        and p['center'][1] <= floor + .035 * np.diff(np.quantile(points[:, 1],[.02,.98]))[0]]
    if floor_candidates:
        floor = float(max(floor_candidates, key=lambda p: p['support'])['center'][1])
    camera_height = float(np.median(camera_centers[:, 1]) - floor)
    if camera_height <= 0:
        raise ValueError("Tracked cameras do not lie above a supported floor estimate")
    scale = float(metric_scale if metric_scale is not None else height_m / camera_height)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Invalid room scale")
    walls = [p for p in planes if abs(p['normal'][1]) < .2]
    yaw = 0.
    if walls:
        # Fourfold mean treats perpendicular/opposite walls as the same Manhattan frame.
        angles = np.array([math.atan2(p['normal'][2], p['normal'][0]) for p in walls])
        weights = np.array([p['support'] for p in walls])
        yaw = math.atan2(np.sum(weights * np.sin(4 * angles)), np.sum(weights * np.cos(4 * angles))) / 4
    rotation = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0],
                         [-math.sin(yaw), 0, math.cos(yaw)]])
    aligned = points @ rotation.T
    low, high = np.quantile(aligned, [.025, .975], axis=0)
    origin = np.array([(low[0] + high[0]) / 2, floor, (low[2] + high[2]) / 2])
    transform = np.eye(4)
    transform[:3, :3] = rotation * scale
    transform[:3, 3] = -origin * scale
    size = (high - low) * scale
    width, length = float(size[0]), float(size[2])
    # Ceiling is often absent from a phone pan. Keep that fallback explicit.
    wall_tops = [max(np.asarray(p['outline'])[:, 1]) for p in walls]
    estimated_height = (float(np.quantile(wall_tops, .8)) - floor) * scale if wall_tops else 2.75
    height = float(np.clip(estimated_height, 2.2, 4.5))
    if not (1.5 <= width <= 20 and 1.5 <= length <= 20):
        raise ValueError("Room fit is implausible; calibrate the scan or improve camera coverage")
    return {"transform": transform.tolist(), "dimensions": {"width_m": round(width, 3),
            "length_m": round(length, 3), "height_m": round(height, 3)},
            "meters_per_source_unit": scale, "scale_source": "existing calibration" if metric_scale else "assumed 1.55 m camera height",
            "floor_source_y": floor, "wall_plane_supports": [p['support'] for p in walls],
            "ceiling_source": "observed vertical patch tops with 2.2–4.5 m reference bounds" if walls else "assumed 2.75 m ceiling",
            "yaw_radians": yaw}


def transform_points(points, transform):
    transform = np.asarray(transform)
    return np.asarray(points) @ transform[:3, :3].T + transform[:3, 3]


def floor_detections(detections, cameras, source_to_world, frame):
    """Ground-contact hypotheses from calibrated box-bottom rays, fused across views.

    Image-only classes are not put at arbitrary locations. Only floor-standing
    classes with multiple tracked viewpoints and a camera baseline are completed.
    """
    by_name = {c.name: c for c in cameras}
    combined = np.asarray(frame['transform']) @ np.asarray(source_to_world)
    dimensions = frame['dimensions']; observations = []
    for d in detections:
        c = by_name.get(d['view'])
        if c is None or d['label'] not in FLOOR_OBJECTS:
            continue
        x1, y1, x2, y2 = d['box']
        center = transform_points([-c.R.T @ c.t], combined)[0]
        ray = combined[:3, :3] @ c.R.T @ np.linalg.solve(c.K, [(x1+x2)/2, y2, 1])
        if ray[1] >= -1e-6:
            continue
        distance = -center[1] / ray[1]
        foot = center + distance * ray
        if distance <= 0 or abs(foot[0]) > dimensions['width_m']/2 or abs(foot[2]) > dimensions['length_m']/2:
            continue
        top_ray = combined[:3, :3] @ c.R.T @ np.linalg.solve(c.K, [(x1+x2)/2, y1, 1])
        t = np.dot(foot[[0,2]]-center[[0,2]], top_ray[[0,2]]) / max(1e-10, np.dot(top_ray[[0,2]], top_ray[[0,2]]))
        h = float(center[1]+t*top_ray[1])
        if not .3 < h < 2.2:
            continue
        observations.append({'label': d['label'], 'foot': foot, 'height': h, 'view': c.name,
                             'camera': center, 'confidence': d['confidence']})
    result = []
    for label in sorted({d['label'] for d in observations}):
        group = [d for d in observations if d['label'] == label]
        if len(group) < 2:
            continue
        clusters = fclusterdata(np.array([d['foot'][[0,2]] for d in group]), .45, criterion='distance', method='complete')
        for cluster in np.unique(clusters):
            track = [d for d, k in zip(group, clusters) if k == cluster]
            positions = np.array([d['camera'] for d in track])
            if len({d['view'] for d in track}) < 2 or np.linalg.norm(np.ptp(positions, axis=0)) < .12:
                continue
            foot = np.median([d['foot'] for d in track], axis=0)
            height = float(np.median([d['height'] for d in track]))
            result.append({'label': label, 'foot': foot.tolist(), 'height': height,
                           'views': sorted({d['view'] for d in track}), 'confidence': float(np.mean([d['confidence'] for d in track]))})
    return result


def object_specs(mesh, face_instances, manifest, frame, ground_tracks=(), material_labels=None):
    """Complete detected objects with neutral templates driven by their own bounds."""
    vertices = transform_points(mesh.vertices, frame['transform'])
    result = []
    for obj in manifest['objects']:
        faces = np.flatnonzero(face_instances == obj['id'])
        if len(faces) < 20 or len(obj['views']) < 2:
            continue
        p = vertices[np.unique(mesh.faces[faces])]
        low, high = np.quantile(p, [.025, .975], axis=0)
        low[1] = max(0, low[1]); high[1] = max(low[1]+.04, high[1])
        if np.min(high-low) < .015:
            high = np.maximum(high, low+.025)
        material = 'unknown'
        material_support = None
        if material_labels is not None:
            counts = np.bincount(material_labels[faces], minlength=len(CLASSES))
            known=int(counts[1:].sum());winner=int(counts[1:].argmax())+1
            material_support={'known_surface_fraction':known/len(faces),'majority_known_fraction':float(counts[winner]/max(1,known)),
                              'basis':'partial observed surface appearance; does not identify concealed construction'}
            if known/len(faces)>=.25 and counts[winner]/max(1,known)>=.85:
                material = CLASSES[winner]
                if material=='fabric' and obj['label'] in {'bed','couch','chair'}:
                    # Upholstery can separate the seat from a nearby table/floor
                    # accidentally included in an instance's fragmented surface.
                    supported=faces[material_labels[faces]==winner]
                    p=vertices[np.unique(mesh.faces[supported])]
                    refined_low,refined_high=np.quantile(p,[.025,.975],axis=0)
                    candidate_low=np.maximum(low,refined_low-.035);candidate_high=np.minimum(high,refined_high+.035)
                    footprint=(candidate_high-candidate_low)[[0,2]]
                    # A small upholstery patch is material evidence, not the
                    # footprint of an entire bed or seat.
                    if min(footprint)>.3 and max(footprint)>(1.2 if obj['label']=='bed' else .5):
                        low,high=candidate_low,candidate_high
        template={}
        if obj['label'] in {'bed','couch','chair'}:
            upper=p[p[:,1]>=np.quantile(p[:,1],.75)]
            span=np.ptp(upper[:,[0,2]],axis=0);full=np.maximum(.01,(high-low)[[0,2]])
            short=int(np.argmin(span/full));long=1-short
            if span[short]<full[short]*.65 and span[long]>full[long]*.6:
                axis=[0,2][short]
                template={'back_axis':axis,'back_sign':1 if np.median(upper[:,axis])>(low[axis]+high[axis])/2 else -1,
                          'basis':'elongated upper observed surface; approximate back support'}
        result.append({'label': obj['label'], 'bounds': [low.tolist(), high.tolist()],
                       'source_instance_id':obj['id'],
                       'detected_identity':{'label':obj['label'],'confidence':obj['confidence'],'views':obj['views'],
                                            'source_instance_id':obj['id'],'basis':'Original strong multi-view detector observation'},
                       'views': obj['views'], 'material': material, 'confidence': obj['confidence'],
                       'evidence': 'multi-view segmentation projected onto observed 3D faces','material_support':material_support,
                       'template':template})
    for track in ground_tracks:
        # Occluded large-furniture feet yield unreliable box-bottom rays.
        if track['label']!='chair' or len(track['views'])<3:continue
        foot = np.array(track['foot'])
        # Suppress ray completions overlapping an already supported instance.
        if any(o['label'] == track['label'] and np.all(foot[[0,2]] >= np.array(o['bounds'])[0,[0,2]]-.3)
               and np.all(foot[[0,2]] <= np.array(o['bounds'])[1,[0,2]]+.3) for o in result):
            continue
        width, depth = {'chair': (.48,.5), 'bed': (1.,1.9), 'couch': (1.8,.75), 'dining table': (1.2,.75)}[track['label']]
        size = np.array([width,track['height'],depth]);low = foot - [width/2,0,depth/2]
        result.append({'label':track['label'],'bounds':[low.tolist(),(low+size).tolist()],
                       'material':'unknown','views':track['views'],'confidence':track['confidence'],
                       'evidence':'multi-view calibrated floor-contact rays; reference furniture dimensions'})
    return result


def spatial_clusters(points,cell=.09):
    """Connected occupied voxels; bounded neighbor search, avoiding dense O(N²)."""
    voxels,inverse=np.unique(np.floor(np.asarray(points)/cell).astype(int),axis=0,return_inverse=True)
    if not len(voxels):return []
    pairs=cKDTree(voxels).query_pairs(1.8,output_type='ndarray')
    graph=coo_matrix((np.ones(len(pairs)),(pairs[:,0],pairs[:,1])),shape=(len(voxels),len(voxels))).tocsr()
    _,groups=connected_components(graph,directed=False)
    labels=groups[inverse]
    return [np.flatnonzero(labels==k) for k in np.unique(labels)]


def cloud_objects(points,cameras,source_to_world,frame,artifact,detections,*,max_points=180000):
    """Fuse instance masks onto dense observed points with coarse depth visibility.

    Photogrammetry may retain chair/table points that meshing dropped. Two
    agreeing views are required per point; a depth buffer excludes surfaces
    behind the furniture before its shape is completed.
    """
    points=np.asarray(points)[np.linspace(0,len(points)-1,min(len(points),max_points)).astype(int)]
    names=sorted({d['label'] for d in detections if d['label']!='person'})
    votes=np.zeros((len(points),len(names)),np.uint8);seen=np.zeros(len(points),np.uint32)
    raw=transform_points(points,np.linalg.inv(source_to_world))
    for view,camera in enumerate(cameras[:32]):
        path=artifact/(Path(camera.name).stem+'.npz')
        if not path.exists():continue
        mask=np.load(path)['instances'];items=[d for d in detections if d['view']==camera.name]
        local=raw@camera.R.T+camera.t;z=local[:,2]
        projected=local@camera.K.T
        uv=np.rint(projected[:,:2]/np.maximum(z[:,None],1e-10)).astype(np.int64)
        valid=(z>1e-6)&(uv[:,0]>=0)&(uv[:,0]<camera.width)&(uv[:,1]>=0)&(uv[:,1]<camera.height)
        ids=np.flatnonzero(valid)
        if not len(ids):continue
        x,y=uv[ids].T;cells=(y//4)*math.ceil(camera.width/4)+(x//4)
        depth=np.full(math.ceil(camera.height/4)*math.ceil(camera.width/4),np.inf)
        np.minimum.at(depth,cells,z[ids])
        visible=z[ids]<=depth[cells]+np.maximum(.02*z[ids],.025/frame['meters_per_source_unit'])
        ids=ids[visible];x,y=uv[ids].T;values=mask[y,x]
        for k,d in enumerate(items,1):
            if d['label'] not in names:continue
            take=ids[values==k]
            votes[take,names.index(d['label'])]+=1;seen[take]|=np.uint32(1<<view)
    if not names:return []
    winner=votes.argmax(1);best=votes.max(1);total=votes.sum(1)
    world=transform_points(points,frame['transform']);result=[]
    for label_id,label in enumerate(names):
        keep=np.flatnonzero((winner==label_id)&(best>=2)&(best>=total*.65))
        if len(keep)<40:continue
        for group in spatial_clusters(world[keep]):
            ids=keep[group]
            if len(ids)<40:continue
            p=world[ids];low,high=np.quantile(p,[.025,.975],axis=0)
            if np.sum(high-low>.08)<2:continue
            high=np.maximum(high,low+.025);low[1]=max(0,low[1])
            if high[1]<=low[1]:continue
            bits=int(np.bitwise_or.reduce(seen[ids]));views=[c.name for i,c in enumerate(cameras[:32]) if bits&(1<<i)]
            result.append({'label':label,'bounds':[low.tolist(),high.tolist()],'views':views,
                           'confidence':float(np.mean(best[ids]/np.maximum(1,total[ids]))),'material':'unknown',
                           'evidence':'depth-tested dense points with agreeing instance masks in at least two calibrated views',
                           'support_points':len(ids)})
    return result


def merge_specs(mesh_specs,cloud_specs):
    result=list(mesh_specs)
    for obj in sorted(cloud_specs,key=lambda o:o['support_points'],reverse=True):
        low,high=np.asarray(obj['bounds']);size=high-low
        family=lambda label:'seating' if label in {'bed','couch'} else label
        overlaps=False
        for old in result:
            if family(old['label'])!=family(obj['label']):continue
            a,b=np.asarray(old['bounds']);intersection=np.maximum(0,np.minimum(high,b)-np.maximum(low,a))
            overlap=np.prod(intersection)/max(1e-9,min(np.prod(size),np.prod(b-a)))
            if overlap>.15 or np.linalg.norm(((a+b-low-high)/2)[[0,2]])<.35:
                overlaps=True;break
        if not overlaps:result.append(obj)
    return result


def residual_specs(points,frame,specs):
    """Retain compact unclassified interior assemblies instead of deleting them.

    Large boundary/floor patches are excluded. No object name, fuel or mounting
    is guessed from a surviving cluster: it remains a fixed reference obstacle.
    """
    p=transform_points(np.asarray(points)[::max(1,len(points)//160000)],frame['transform'])
    w,l,h=[frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    keep=(np.abs(p[:,0])<w/2-.14)&(np.abs(p[:,2])<l/2-.14)&(p[:,1]>.12)&(p[:,1]<h-.2)
    for spec in specs:
        low,high=np.asarray(spec['bounds'])
        keep&=~np.all((p>=low-.08)&(p<=high+.08),axis=1)
    p=p[keep];result=[]
    for ids in sorted(spatial_clusters(p,.1),key=len,reverse=True)[:20]:
        if len(ids)<160:continue
        low,high=np.quantile(p[ids],[.025,.975],axis=0);size=high-low
        if np.min(size)<.1 or np.sum(size>.25)<2 or size[0]*size[2]>w*l*.22 or np.prod(size)>3:
            continue
        if low[1]<.4:low[1]=0
        # A cluster's bounding box can bridge gaps even after its points were
        # masked. Do not create an obstacle through completed floor furniture.
        conflict=False
        for spec in specs:
            if spec['label'] not in FLOOR_OBJECTS:continue
            a,b=np.array(spec['bounds']);a[1]=0
            intersection=np.maximum(0,np.minimum(high,b)-np.maximum(low,a))
            if np.prod(intersection)>.02*min(np.prod(high-low),np.prod(b-a)):
                conflict=True;break
        if conflict:continue
        pieces=[(low.copy(),high.copy())]
        for spec in specs:
            a,b=np.array(spec['bounds']);a-=.025;b+=.025
            pieces=[piece for box in pieces for piece in subtract_box(box,(a,b))]
        if not pieces:continue
        result.append({'label':'unclassified assembly','bounds':[low.tolist(),high.tolist()],
                       'components':[[a.tolist(),b.tolist()] for a,b in pieces],
                       'material':'unknown','views':[],'confidence':None,'dynamic':False,
                       'evidence':'compact residual multi-view stereo surface cluster; fixed reference obstacle, no semantic identification',
                       'support_points':len(ids)})
    return result


def subtract_box(box,cut):
    """Disjoint regular panels around a known instance, avoiding filled cavities."""
    low,high=[np.array(v,float).copy() for v in box];a,b=[np.array(v,float) for v in cut]
    lo=np.maximum(low,a);hi=np.minimum(high,b)
    if np.any(hi<=lo):return [(low,high)]
    result=[]
    for axis in range(3):
        if low[axis]<lo[axis]:
            edge=high.copy();edge[axis]=lo[axis];result.append((low.copy(),edge));low[axis]=lo[axis]
        if high[axis]>hi[axis]:
            edge=low.copy();edge[axis]=hi[axis];result.append((edge,high.copy()));high[axis]=hi[axis]
    return [(a,b) for a,b in result if np.min(b-a)>=.025 and np.prod(b-a)>=.0002]


def build_geometry(frame, specs):
    """Create separate closed panels and assemblies; never reuse a saved room template."""
    from .object_refinement import is_protected
    w,l,h = [frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    parts = []; entities = {}; solid_boxes = []
    def add(name,key,center,size,material='unknown',movable=False,physics=None,evidence=None,geometry=None):
        size=np.maximum(np.asarray(size,float),.018);center=np.asarray(center,float)
        mesh=panel_box(size) if geometry is None else geometry.copy()
        if geometry is None:mesh.apply_translation(center)
        mesh.visual.face_colors=[190,190,190,255]
        parts.append((name,key,material,mesh))
        entity=entities.setdefault(key,{'key':key,'label':key.replace('_',' ').title(),'parts':[],
                                      'movable':movable,'materials':set(),'physics':physics or {},'evidence':evidence})
        entity['parts'].append(name);entity['materials'].add(material)
        if name.startswith('wall.') or name=='floor.slab':
            solid_boxes.append({'name':name,'center':center.tolist(),'size':size.tolist(),'material':material,
                                'source':'automatically completed reference panel'})
    add('floor.slab','floor',[0,-.06,0],[w,.12,l],frame.get('surface_materials',{}).get('floor','unknown'))
    for side,center,size in [('back',[0,h/2,-l/2],[w,h,.08]),('front',[0,h/2,l/2],[w,h,.08]),
                             ('left',[-w/2,h/2,0],[.08,h,l]),('right',[w/2,h/2,0],[.08,h,l])]:
        add('wall.'+side+'.panel',side+'_wall',center,size,frame.get('surface_materials',{}).get(side,'unknown'),
            evidence='dominant wall-aligned enclosure; missing extents completed')
        boxes=solid_boxes[-1];boxes['reference_material']='plaster'
        boxes['reference_material_basis']='unverified brittle panel reference when surface class is unknown; no substrate detection'
    reserved={s['key'] for s in specs if s.get('key')}
    for i,spec in enumerate(specs,1):
        label=spec['label'];key=spec.get('key')
        number=spec.get('display_index',i)
        if key is None:
            key=label.replace(' ','_')+'_'+str(number)
            while key in reserved or key in entities:
                number+=1;key=label.replace(' ','_')+'_'+str(number)
        if key in entities:raise ValueError('Duplicate object identity in structural refinement')
        spec['key']=key;spec['display_index']=number
        if spec.get('structured_parts') and not is_protected(spec):
            for index,part in enumerate(spec['structured_parts']):
                mesh=panel_box(part['size']);mesh.apply_transform(trimesh.transformations.rotation_matrix(part.get('yaw_radians',0),[0,1,0]))
                mesh.apply_translation(part['center'])
                add(f'{key}.structure-{index}',key,[0,0,0],[1,1,1],spec['material'],False,
                    {'dynamic':False,'mass_kg':0,'mounting':'unclassified fitted structure; reference until category estimated',
                     'source':'geometry-first regularized outline with assumed panel thickness'},spec,geometry=mesh)
            entities[key].update(label=spec.get('display_label',label.title())+' '+str(number),
                                 recognition=spec.get('recognition'),refinement=spec.get('refinement'))
            continue
        if is_protected(spec) and spec.get('geometry_snapshot'):
            for part in spec['geometry_snapshot']:
                mesh=trimesh.Trimesh(vertices=part['vertices'],faces=part['faces'],process=False)
                add(part['name'],key,[0,0,0],[1,1,1],part['material'],spec.get('dynamic',False),spec.get('physics'),spec,geometry=mesh)
            entities[key].update(label=spec.get('display_label',label.title())+' '+str(number),
                                 recognition=spec.get('recognition'),refinement=spec.get('refinement'),protection=spec.get('protection'))
            continue
        if spec.get('observed_mesh'):
            from .instance_geometry import thicken_surface
            observed=spec['observed_mesh'];mesh=trimesh.Trimesh(vertices=observed['vertices'],faces=observed['faces'],process=False)
            mesh=thicken_surface(mesh)
            add(key+'.observed',key,[0,0,0],[1,1,1],spec['material'],False,
                {'dynamic':False,'mass_kg':0,'mounting':'unresolved observed surface; fixed reference',
                 'source':'observed surface with assumed 12 mm collision skin'},spec,geometry=mesh)
            entities[key].update(label=spec.get('display_label',label.title())+' '+str(number),
                                 recognition=spec.get('recognition'),refinement=spec.get('refinement'),protection=spec.get('protection'))
            continue
        low,high=np.asarray(spec['bounds']);size=high-low
        if label in FLOOR_OBJECTS:low[1]=0
        # Clip completed furniture to the inferred envelope, preserving the observed position.
        low=np.maximum(low,[-w/2+.06,0,-l/2+.06]);high=np.minimum(high,[w/2-.06,h,l/2-.06])
        if np.min(high-low)<.02:continue
        oriented=spec.get('oriented_fit')
        if oriented:
            c,s=np.array(oriented['center']),np.array(oriented['size'])
            low[[0,2]]=c[[0,2]]-s[[0,2]]/2;high[[0,2]]=c[[0,2]]+s[[0,2]]/2
        size=high-low;cx,cy,cz=(low+high)/2; sx,sy,sz=size
        dynamic=spec.get('dynamic',True)
        mass=MASS.get(label,10.) if dynamic else 0.;volume=min(mass/600,float(np.prod(size))*.25)
        physics={'dynamic':dynamic,'mass_kg':mass,'displaced_volume_m3':volume,'heat_capacity_j_kg_k':1300,
                 'break_impulse_ns':{'bed':40.,'couch':35.,'dining table':20.}.get(label,0.),
                 'mounting':'assumed free object; mounting not inferred' if dynamic else 'unclassified fixed reference obstacle',
                 'source':'explicit class reference prior, not measured'}
        if is_protected(spec) and spec.get('physics') is not None:
            physics=copy.deepcopy(spec['physics']);dynamic=bool(physics.get('dynamic',dynamic))
        def component(tag,c,s,mat=None):
            add(f'{key}.{tag}',key,c,s,mat or spec['material'],dynamic,physics,spec)
            if oriented:
                parts[-1][3].apply_transform(trimesh.transformations.rotation_matrix(oriented['yaw_radians'],[0,1,0],[cx,cy,cz]))
        if label in {'chair','dining table','bed','couch'}:
            # Generic class geometry, scaled and placed by this scan's evidence.
            back=spec.get('template',{})
            has_back=label in {'chair','couch'} or 'back_axis' in back
            seat_y=back.get('surface_y',low[1]+sy*(.46 if label=='chair' else .55 if has_back else .85))
            thickness=min(.12,sy*.18)
            if label=='bed' and 'surface_y' in back:
                thickness=back.get('mattress_thickness',thickness)
                seat_y=back['surface_y']-thickness/2
            component('surface',[cx,seat_y,cz],[sx,thickness,sz])
            leg_h=max(.04,seat_y-thickness/2-low[1]);leg_w=min(.065,sx*.12,sz*.12)
            for a in [-1,1]:
                for b in [-1,1]:
                    component(f'leg{a}.{b}',[cx+a*(sx/2-leg_w),low[1]+leg_h/2,cz+b*(sz/2-leg_w)],
                              [leg_w,leg_h,leg_w],'unknown')
            if has_back:
                axis=back.get('back_axis',0 if sx<sz else 2)
                sign=back.get('back_sign',1 if (cx if axis==0 else cz)>0 else -1)
                center=[cx,(seat_y+high[1])/2,cz];center[axis]=(high[axis]-.045) if sign>0 else (low[axis]+.045)
                back_size=[sx,max(.06,high[1]-seat_y),sz];back_size[axis]=.09
                component('back',center,back_size)
        elif spec.get('components'):
            for index,(a,b) in enumerate(spec['components']):
                a=np.maximum(a,low);b=np.minimum(b,high)
                if np.min(b-a)>=.025:component('panel'+str(index),(a+b)/2,b-a)
        else:
            component('body',[cx,cy,cz],size)
        if key in entities:
            entities[key]['label']=spec.get('display_label',label.title())+' '+str(number)
            entities[key]['recognition']=spec.get('recognition')
            entities[key]['refinement']=spec.get('refinement')
            entities[key]['protection']=spec.get('protection')
    return parts,entities,solid_boxes


def save_structure(output, source, frame, specs, progress,*,observed_context=None):
    parts,entities,boxes=build_geometry(frame,specs)
    output.mkdir(parents=True,exist_ok=True);material_dir=output/'materials';material_dir.mkdir(exist_ok=True)
    scene=trimesh.Scene();colored=trimesh.Scene();labels=[];face_entities=[];cursor=0
    for name,key,material,mesh in parts:
        ident=list(entities).index(key)+1
        scene.add_geometry(mesh,node_name=name,geom_name=name+'.geometry')
        part=mesh.copy();label=CLASSES.index(material)
        part.visual.face_colors=COLORS[label]+[255]
        part.metadata={'material_label':material,'entity':key,'source_face_indices':list(range(cursor,cursor+len(mesh.faces)))}
        colored.add_geometry(part,node_name=name,geom_name=name+'.geometry')
        labels.extend([label]*len(mesh.faces));face_entities.extend([ident]*len(mesh.faces));cursor+=len(mesh.faces)
    mesh=trimesh.util.concatenate([p[3] for p in parts]);mesh.export(output/'mesh.ply')
    mesh=trimesh.load(output/'mesh.ply',force='mesh',process=False);fingerprint=mesh_fingerprint(mesh)
    mesh.export(output/'mesh.obj');trimesh.points.PointCloud(mesh.vertices).export(output/'point-cloud.ply')
    if observed_context is not None and len(observed_context):
        context=trimesh.points.PointCloud(observed_context,colors=np.tile([145,145,145,255],(len(observed_context),1)))
        context.metadata={'role':'observed context only; not a simulated solid','neutral_observed_context':True}
        scene.add_geometry(context,node_name='observed-context.points',geom_name='observed-context.geometry')
    scene.export(output/'model.glb');colored.export(material_dir/'labeled.glb')
    labels=np.asarray(labels,np.uint8);face_entities=np.asarray(face_entities,np.uint16)
    np.savez_compressed(output/'room-entities.npz',entities=face_entities)
    np.savez_compressed(material_dir/'faces.npz',labels=labels,confidence=(labels!=0).astype(float),observations=np.zeros(len(labels),np.uint16))
    write_json(material_dir/'manifest.json',{'checkpoint':'source multi-view material predictions','revision':VERSION,'device':'none',
               'classes':CLASSES,'colors':COLORS,'mesh_sha256':fingerprint,'labels_sha256':hashlib.sha256(labels.tobytes()).hexdigest(),
               'faces':len(labels),'views':0,'known_fraction':float(np.mean(labels!=0)),
               'counts':{name:int(np.sum(labels==i)) for i,name in enumerate(CLASSES)},'limitation':LIMITATION})
    values=[]
    for i,(key,entity) in enumerate(entities.items(),1):
        points=np.concatenate([p[3].vertices for p in parts if p[1]==key])
        values.append({**entity,'id':i,'materials':sorted(entity['materials']),
                       'observed_bounds':[points.min(0).tolist(),points.max(0).tolist()],
                       'geometry_source':'automatic regularized completion; see entity evidence'})
    from .object_identity import present_layout
    layout={'schema':'spatialmind-room-proxy/v1','generator':VERSION,'source_model':source,'dimensions':frame['dimensions'],
            'refinement':frame.get('refinement'),'observation_layer':observed_context is not None,
            'structural_completion':frame.get('structural_completion'),
            'entities':values,'entity_offsets':{},'solid_boxes':boxes,'recommended_support_band_m':.16,
            'hidden_geometry_prefixes':['wall.front','wall.right'],
            'measurement_status':frame['scale_source'],'placement_source':'automatic calibrated 3D detections and floor-contact rays',
            'mesh_sha256':fingerprint,'fitting':frame,'limitation':LIMITATION}
    layout=present_layout(layout)
    from .instance_geometry import geometry_check
    layout['geometry_validation']=geometry_check(layout)
    write_json(output/'room-layout.json',layout)
    write_json(output/'calibration.json',{'meters_per_unit':1.,'mesh_sha256':fingerprint,
               'source':frame['scale_source'],'measurement_status':'measured' if frame['scale_source']=='existing calibration' else 'assumed'})
    write_json(output/'reconstruction.json',{'representation':'surface-mesh','quality':VERSION,'source_model':source,
               'geometry_source':'automatic neutral structural abstraction','mesh_faces':len(mesh.faces),'mesh_vertices':len(mesh.vertices),
               'spatial_frame':{'applied':True,'source':'automatic wall-aligned Y-up reference frame','source_to_world':np.eye(4).tolist()},
               'capture_evidence':{'analysis_recommended':False,'guidance':LIMITATION}})
    progress(100,'Automatic structural model ready for reference scenarios' if layout['geometry_validation']['passed'] else
             'Structural geometry is incomplete; repair is required before object scenarios')
    return {'model_id':output.name,'room_layout':layout,'mesh_faces':len(mesh.faces)}


def protected_baseline(previous,source,fingerprint,calibration):
    """Load authoritative objects from a completed version of this exact capture.

    Freeze its coordinate frame too: copying world-space boxes into a refitted
    frame would silently move even a locked object. Stale evidence fails closed.
    """
    from .object_refinement import is_protected
    if previous is None or not (previous/'automatic-structure.json').is_file():return None,[]
    saved=json.loads((previous/'automatic-structure.json').read_text())
    layout=json.loads((previous/'room-layout.json').read_text())
    protected=[]
    entities={e['key']:e for e in layout['entities']}
    scene=None
    for i,spec in enumerate(saved['object_evidence'],1):
        key=spec.get('key',spec['label'].replace(' ','_')+'_'+str(i))
        entity=entities.get(key)
        if entity is None:continue  # An unrendered candidate is not a confirmed body.
        spec=copy.deepcopy(spec)
        if entity.get('recognition') is not None:spec['recognition']=entity['recognition']
        if entity.get('confirmed') is True:spec['confirmed']=True
        if not is_protected(spec):continue
        spec.update(key=key,display_index=spec.get('display_index',i),physics=copy.deepcopy(entity['physics']),
                    dynamic=entity['movable'],rendered_bounds=entity['observed_bounds'])
        if scene is None:scene=trimesh.load(previous/'materials/labeled.glb',force='scene',process=False)
        snapshot=[]
        for name in entity['parts']:
            if name not in scene.graph.nodes_geometry:raise ValueError('Protected object part is missing; review before rebuilding')
            matrix,geometry=scene.graph[name];mesh=scene.geometry[geometry].copy();mesh.apply_transform(matrix)
            material=mesh.metadata.get('material_label')
            if material not in CLASSES:raise ValueError('Protected part has no material provenance; review before rebuilding')
            snapshot.append({'name':name,'vertices':mesh.vertices.tolist(),'faces':mesh.faces.tolist(),'material':material})
        if not snapshot:raise ValueError('Protected object has no saved parts; review before rebuilding')
        spec['geometry_snapshot']=snapshot
        protected.append(spec)
    if not protected:return None,[]
    if saved.get('source_model')!=source.name or layout.get('source_model')!=source.name or saved.get('source_mesh_sha256')!=fingerprint:
        raise ValueError('Protected objects belong to different source geometry; review before rebuilding')
    frame=saved['fitting']
    expected='existing calibration' if calibration else 'assumed 1.55 m camera height'
    if frame['scale_source']!=expected or (calibration and not np.isclose(frame['meters_per_source_unit'],calibration['meters_per_unit'],rtol=1e-9,atol=0)):
        raise ValueError('Scale changed since objects were protected; review their placement before rebuilding')
    return copy.deepcopy(frame),protected


def generate_structure(source:Path,run:Path,output:Path,progress,*,checkpoint:Path,material_cache:Path,previous:Path|None=None,repair_geometry=False):
    """General pipeline used by both new captures and the existing-scan action."""
    from .objects import label_objects
    from .materials import label_model
    metadata=json.loads((source/'reconstruction.json').read_text())
    if metadata.get('geometry_quality')=='sparse-preview' or not metadata.get('capture_evidence',{}).get('analysis_recommended'):
        raise ValueError('This capture needs more tracked surface coverage before automatic structure fitting')
    mesh=trimesh.load(source/'mesh.ply',force='mesh',process=False);fingerprint=mesh_fingerprint(mesh)
    obj_path=source/'objects/manifest.json'
    obj=json.loads(obj_path.read_text()) if obj_path.exists() else None
    if not obj or obj.get('mesh_sha256')!=fingerprint:
        obj=label_objects(source,run,checkpoint,lambda n,m:progress(int(n*.4),m),max_views=24)
    progress(42,'Fitting floor, wall directions and object locations from tracked views')
    cloud=trimesh.load(source/'point-cloud.ply')
    cameras,source_to_world,_=registered_views(source,run)
    centers=transform_points([-c.R.T@c.t for c in cameras],source_to_world)
    calibration=json.loads((source/'calibration.json').read_text()) if (source/'calibration.json').exists() else {}
    if calibration and calibration.get('mesh_sha256')!=fingerprint:
        raise ValueError('Source calibration no longer matches this scan; recalibrate before fitting structure')
    frame,protected=protected_baseline(previous,source,fingerprint,calibration)
    if frame is None:frame=fit_frame(cloud.vertices,centers,metric_scale=calibration.get('meters_per_unit'))
    artifact=(source/obj['artifact_dir']).resolve()
    if not artifact.is_relative_to(source.resolve()):raise ValueError('Invalid object artifact path')
    instances=np.load(artifact/'faces.npz')['instances']
    detections=json.loads((artifact/'detections.json').read_text())
    ground_tracks=floor_detections(detections,cameras,source_to_world,frame)
    materials_path=source/'materials/manifest.json'; material=None;material_error=None
    existing=json.loads(materials_path.read_text()) if materials_path.exists() else {}
    if existing.get('mesh_sha256')!=fingerprint:
        try:
            existing=label_model(source,run,material_cache,lambda n,m:progress(48+int(n*.35),m),max_views=8,
                                 checkpoint=os.getenv('SPATIALMIND_MATERIAL_MODEL',CHECKPOINT),
                                 revision=os.getenv('SPATIALMIND_MATERIAL_REVISION',REVISION))
        except Exception as error:
            material_error=str(error);existing={}
    if existing:
        path=(source/existing.get('artifact_dir','materials')).resolve()
        if not path.is_relative_to(source.resolve()):raise ValueError('Invalid material artifact path')
        material=np.load(path/'faces.npz')['labels']
    frame['surface_materials']={}
    if material is not None:
        centers=transform_points(mesh.triangles_center,frame['transform'])
        normals=mesh.face_normals@np.asarray(frame['transform'])[:3,:3].T
        normals/=np.maximum(1e-10,np.linalg.norm(normals,axis=1,keepdims=True))
        w,l=[frame['dimensions'][k] for k in ('width_m','length_m')]
        upright=centers[:,1]>.4
        candidates={'floor':(np.abs(centers[:,1])<.15)&(np.abs(normals[:,1])>.7),
                    'left':(np.abs(centers[:,0]+w/2)<.3)&upright&(np.abs(normals[:,0])>.8),
                    'right':(np.abs(centers[:,0]-w/2)<.3)&upright&(np.abs(normals[:,0])>.8),
                    'back':(np.abs(centers[:,2]+l/2)<.3)&upright&(np.abs(normals[:,2])>.8),
                    'front':(np.abs(centers[:,2]-l/2)<.3)&upright&(np.abs(normals[:,2])>.8)}
        for side,mask in candidates.items():
            ids=material[mask & (instances==0)]
            if len(ids)>=20:
                counts=np.bincount(ids,minlength=len(CLASSES));known=int(counts[1:].sum());winner=int(counts[1:].argmax())+1
                if known/len(ids)>=.25 and counts[winner]/max(1,known)>=.85:frame['surface_materials'][side]=CLASSES[winner]
    specs=object_specs(mesh,instances,obj,frame,ground_tracks,material)
    from .instance_geometry import dense_instance_tracks,reconcile_geometry,expand_envelope
    progress(84,'Tracking separate object instances and fitting their observed surfaces')
    tracks,world_points=dense_instance_tracks(cloud.vertices,cameras,source_to_world,frame,artifact,detections)
    specs=reconcile_geometry(specs,tracks)
    if repair_geometry:
        for old in protected:
            match=next((s for s in specs if s.get('source_instance_id')==old.get('source_instance_id') and s['label']==old['label']),None)
            if not match or not match.get('geometry_validation',{}).get('valid'):continue
            for field in ('bounds','oriented_fit','template','geometry_validation','geometry_evidence'):
                if field in match:old[field]=copy.deepcopy(match[field])
            old.pop('geometry_snapshot',None);old.pop('rendered_bounds',None)
            old['geometry_repaired']=True
    # Normal refinement retains saved geometry. A requested repair uses only
    # newly validated geometry while preserving identities, materials and physics.
    effective=protected if protected else specs
    frame=expand_envelope(frame,effective,world_points)
    from .structural_completion import fit_structure
    fitted_shapes,completion=fit_structure(world_points,frame,effective)
    specs.extend(fitted_shapes)
    frame['structural_completion']=completion
    # A weaker pass retains tentative evidence without replacing the strong
    # observed-object manifest used by the raw-scan inspector.
    weak_path=source/'objects/tentative-manifest.json';weak_error=None
    weak=json.loads(weak_path.read_text()) if weak_path.exists() else None
    checkpoint_hash=hashlib.sha256(checkpoint.read_bytes()).hexdigest() if checkpoint.is_file() else None
    if not weak or weak.get('mesh_sha256')!=fingerprint or weak.get('checkpoint_sha256')!=checkpoint_hash:
        try:
            weak=label_objects(source,run,checkpoint,lambda n,m:progress(80+int(n*.06),'Tentative evidence: '+m),
                               threshold=.25,max_views=24,publish=False)
            write_json(weak_path,weak)
        except Exception as error:
            weak_error=str(error);weak=obj
    weak_artifact=(source/weak['artifact_dir']).resolve()
    if not weak_artifact.is_relative_to(source.resolve()):raise ValueError('Invalid tentative artifact path')
    weak_detections=json.loads((weak_artifact/'detections.json').read_text())
    from .object_refinement import refine_objects
    specs,refinement=refine_objects(specs,cloud.vertices,cameras,source_to_world,frame,weak_artifact,weak_detections,progress,protected_specs=protected,retain_observations=True,geometry_first=True)
    refinement['protected_from_model']=previous.name if protected else None
    refinement['weak_evidence_error']=weak_error
    frame['refinement']={key:value for key,value in refinement.items() if key!='objects'}
    progress(90,'Building separate neutral wall panels and furniture assemblies')
    # The structured artifact contains fitted solids only. Raw evidence remains
    # available through the original scan, never mixed into scenario geometry.
    result=save_structure(output,source.name,frame,specs,progress)
    write_json(output/'automatic-structure.json',{'version':VERSION,'source_model':source.name,
               'refinement':refinement,
               'source_mesh_sha256':fingerprint,'fitting':frame,'object_evidence':specs,
               'source_material_checkpoint':existing.get('checkpoint'),'source_material_revision':existing.get('revision'),
               'material_error':material_error,'limitation':LIMITATION})
    return result
