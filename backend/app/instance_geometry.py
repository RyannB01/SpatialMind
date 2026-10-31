"""Geometry from calibrated instance masks, without class-wide object merging.

Tracks may join across views but two instances visible in the same view can
never join. Shape fitting uses observed points; class names are not re-estimated.
"""
from __future__ import annotations

import math
import copy
from pathlib import Path

import cv2
import numpy as np


def group_instances(nodes):
    """Constrained maximum-overlap matching of mask-supported point sets."""
    if not nodes:return []
    parent=list(range(len(nodes)));views=[{n['view']} for n in nodes]
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    edges=[]
    for i,a in enumerate(nodes):
        for j in range(i):
            b=nodes[j]
            if a['label']!=b['label'] or a['view']==b['view']:continue
            count=len(np.intersect1d(a['ids'],b['ids'],assume_unique=True))
            containment=count/max(1,min(len(a['ids']),len(b['ids'])))
            dice=2*count/max(1,len(a['ids'])+len(b['ids']))
            if count>=30 and containment>=.38 and dice>=.20:edges.append((dice+.2*containment,i,j))
    for _,i,j in sorted(edges,reverse=True):
        a,b=root(i),root(j)
        if a==b or views[a]&views[b]:continue
        parent[b]=a;views[a]|=views[b]
    groups={}
    for i in range(len(nodes)):groups.setdefault(root(i),[]).append(i)
    return list(groups.values())


def dense_instance_tracks(points,cameras,source_to_world,frame,artifact,detections,max_points=180000):
    from .auto_structure import transform_points
    p=np.asarray(points)[np.linspace(0,len(points)-1,min(len(points),max_points)).astype(int)]
    raw=transform_points(p,np.linalg.inv(source_to_world));nodes=[]
    for camera in cameras:
        path=artifact/(Path(camera.name).stem+'.npz')
        if not path.exists():continue
        with np.load(path) as a:mask=a['instances']
        q=raw@camera.R.T+camera.t;depth=q[:,2];pixel=q@camera.K.T
        uv=np.rint(pixel[:,:2]/np.maximum(depth[:,None],1e-9)).astype(np.int64)
        ids=np.flatnonzero((depth>0)&(uv[:,0]>=0)&(uv[:,0]<camera.width)&(uv[:,1]>=0)&(uv[:,1]<camera.height))
        if not len(ids):continue
        x,y=uv[ids].T;cells=(y//4)*math.ceil(camera.width/4)+x//4
        z=np.full(math.ceil(camera.width/4)*math.ceil(camera.height/4),np.inf);np.minimum.at(z,cells,depth[ids])
        ids=ids[depth[ids]<=z[cells]+np.maximum(.02*depth[ids],.025/frame['meters_per_source_unit'])]
        x,y=uv[ids].T;instances=mask[y,x]
        for k,item in enumerate([d for d in detections if d['view']==camera.name],1):
            take=ids[instances==k]
            if item['label']=='person' or len(take)<40:continue
            nodes.append({'view':camera.name,'label':item['label'],'confidence':item['confidence'],'ids':np.sort(take)})
    groups=group_instances(nodes);groups=[g for g in groups if len(g)>=2]
    votes=np.zeros((len(p),len(groups)),np.uint8)
    for column,group in enumerate(groups):
        for node in group:votes[nodes[node]['ids'],column]+=1
    # A broad mask in an oblique view may cover both beds. Co-visible separate
    # masks supply negative evidence: repeated membership in B while A is also
    # visible excludes that point from A, irrespective of broad-mask vote count.
    by_view=[{nodes[i]['view']:i for i in group} for group in groups]
    allowed=np.ones(votes.shape,bool)
    for a in range(len(groups)):
        for b in range(len(groups)):
            if a==b or nodes[groups[a][0]]['label']!=nodes[groups[b][0]]['label']:continue
            common=by_view[a].keys()&by_view[b].keys()
            if len(common)<2:continue
            exclusions=np.zeros(len(p),np.uint8)
            for view in common:exclusions[nodes[by_view[b][view]]['ids']]+=1
            allowed[:,a]&=exclusions<2
    votes=np.where(allowed,votes,0)
    world=transform_points(p,frame['transform']);tracks=[]
    if not groups:return [],world
    winner=votes.argmax(1);best=votes.max(1)
    runner=np.partition(votes,-2,axis=1)[:,-2] if len(groups)>1 else np.zeros(len(p))
    for column,group in enumerate(groups):
        ids=np.flatnonzero((winner==column)&(best>=2)&(best>runner))
        if len(ids)<80:continue
        tracks.append({'label':nodes[group[0]]['label'],'points':world[ids],
                       'views':[nodes[i]['view'] for i in group],
                       'confidence':float(np.mean([nodes[i]['confidence'] for i in group])),
                       'support_points':len(ids)})
    return tracks,world


def fit_instance(track):
    """Fit a horizontal footprint and a measured surface height, not a tiny box."""
    p=track['points'];low,high=np.quantile(p,[.01,.99],axis=0)
    # Equal spatial weighting prevents highly textured bedding dominating edges.
    cells=np.floor(p/.025).astype(np.int64);_,indices=np.unique(cells,axis=0,return_index=True)
    sample=p[indices];surface_points=sample
    surface_plane=None
    if track['label'] in {'bed','couch','chair','dining table'}:
        from .layout import extract_planes
        planes,_=extract_planes(p,distance=.025,max_planes=6)
        candidates=[a for a in planes if abs(a['normal'][1])>.92 and a['support']>=100]
        if candidates:
            surface_plane=max(candidates,key=lambda a:a['support'])
            surface_points=surface_plane['_points']
    _,unique=np.unique(np.floor(surface_points/.025).astype(np.int64),axis=0,return_index=True)
    horizontal=surface_points[unique][:,[0,2]]
    rect=cv2.minAreaRect(horizontal.astype(np.float32));yaw=math.radians(rect[2])
    side=None
    if surface_plane:
        sides=[a for a in planes if abs(a['normal'][1])<.4 and a['support']>=100]
        if sides:
            side=max(sides,key=lambda a:np.linalg.norm(np.ptp(a['_points'][:,[0,2]],axis=0)))
            nx,_,nz=side['normal'];yaw=math.atan2(-nx,nz)
    rotation=np.array([[math.cos(yaw),math.sin(yaw)],[-math.sin(yaw),math.cos(yaw)]])
    q=horizontal@rotation.T;a,b=np.quantile(q,[.015,.985],axis=0);a-=.02;b+=.02
    if side:
        # A visible long side preserves the length of a partly occluded bed.
        # Its width still comes from the independently observed top plane.
        side_q=side['_points'][:,[0,2]]@rotation.T
        side_a,side_b=np.quantile(side_q[:,0],[.01,.99])
        a[0]=min(a[0],side_a-.02);b[0]=max(b[0],side_b+.02)
    center=(a+b)/2@rotation;size=b-a
    corners=np.array([[x,z] for x in [a[0],b[0]] for z in [a[1],b[1]]])@rotation
    # The modal horizontal layer locates the mattress/table surface; it does not
    # infer a material or hidden construction.
    bins=np.arange(low[1]-.02,high[1]+.04,.03)
    counts,edges=np.histogram(p[:,1],bins=bins if len(bins)>1 else 2)
    surface=float(surface_plane['center'][1] if surface_plane else np.mean(edges[np.argmax(counts):np.argmax(counts)+2]))
    bounds=[[float(corners[:,0].min()),max(0,float(low[1])),float(corners[:,1].min())],
            [float(corners[:,0].max()),float(high[1]),float(corners[:,1].max())]]
    coverage=float(np.mean(np.all((q>=a)&(q<=b),axis=1)))
    valid=len(track['views'])>=3 and coverage>=.90
    if track['label']=='bed':valid &= surface_plane is not None and min(size)>=.4 and max(size)>=1.2 and max(size)/min(size)<4.5
    template={'surface_y':surface}
    if track['label']=='bed' and side is not None:
        thickness=float(np.diff(np.quantile(side['_points'][:,1],[.1,.9]))[0])
        template.update(mattress_thickness=float(np.clip(thickness,.08,.25)),thickness_basis='visible side-surface vertical extent; reference scale')
    return {'bounds':bounds,'oriented_fit':{'center':[float(center[0]),float((low[1]+high[1])/2),float(center[1])],
                                           'size':[float(size[0]),float(high[1]-low[1]),float(size[1])],
                                           'yaw_radians':-yaw},
            'template':template,
            'geometry_validation':{'valid':bool(valid),'observed_points':len(p),'views':len(track['views']),
                                   'point_coverage':coverage,'footprint_size_m':size.tolist(),
                                   'horizontal_surface_support':surface_plane['support'] if surface_plane else 0,
                                   'basis':'separate calibrated instance track; observed surface footprint'}}


def reconcile_geometry(specs,tracks):
    """One-to-one geometry matching; never replace an established class name."""
    from scipy.optimize import linear_sum_assignment
    result=copy.deepcopy(specs);fits=[fit_instance(t) for t in tracks]
    for label in {s['label'] for s in result}:
        objects=[i for i,s in enumerate(result) if s['label']==label]
        candidates=[i for i,t in enumerate(tracks) if t['label']==label and fits[i]['geometry_validation']['valid']]
        if not candidates:continue
        cost=np.full((len(objects),len(candidates)),100.)
        for row,i in enumerate(objects):
            a,b=np.asarray(result[i]['bounds']);center=(a+b)/2
            for column,j in enumerate(candidates):
                x,y=np.asarray(fits[j]['bounds']);distance=np.linalg.norm(((x+y)/2-center)[[0,2]])
                intersection=np.prod(np.maximum(0,np.minimum(b,y)-np.maximum(a,x)))
                overlap=intersection/max(1e-8,min(np.prod(b-a),np.prod(y-x)))
                if distance<1.5:cost[row,column]=distance-overlap
        rows,columns=linear_sum_assignment(cost)
        for row,column in zip(rows,columns):
            if cost[row,column]>=100:continue
            i,j=objects[row],candidates[column];original=copy.deepcopy(result[i]['bounds'])
            result[i].update(copy.deepcopy(fits[j]))
            result[i]['geometry_evidence']={'previous_bounds':original,'views':tracks[j]['views'],
                                           'support_points':tracks[j]['support_points'],'method':'separate dense instance geometry'}
    return result


def expand_envelope(frame,specs,points=None):
    """Never clip validated observations just because texture-biased quantiles missed them."""
    frame=copy.deepcopy(frame);bounds=[]
    for s in specs:
        if s.get('geometry_validation',{}).get('valid'):bounds.extend(s['bounds'])
    if points is not None:
        p=np.asarray(points);p=p[(p[:,1]>-.12)&(p[:,1]<frame['dimensions']['height_m']+.15)]
        if len(p):
            _,indices=np.unique(np.floor(p/.04).astype(np.int64),axis=0,return_index=True)
            bounds.extend(np.quantile(p[indices],[.01,.99],axis=0).tolist())
    if bounds:
        values=np.asarray(bounds);extent=np.max(np.abs(values[:,[0,2]]),axis=0)+.10
        frame['dimensions']['width_m']=round(max(frame['dimensions']['width_m'],2*extent[0]),3)
        frame['dimensions']['length_m']=round(max(frame['dimensions']['length_m'],2*extent[1]),3)
        frame['envelope_source']='supported camera geometry, expanded to retain validated object surfaces'
    return frame


def observed_residuals(mesh,frame,specs,material_labels=None):
    """Retain unclassified observed shapes rather than replacing them with boxes."""
    import trimesh
    from .auto_structure import transform_points,spatial_clusters
    from .materials import CLASSES
    world=mesh.copy();world.vertices=transform_points(mesh.vertices,frame['transform'])
    centers=world.triangles_center;keep=np.ones(len(centers),bool)
    # Remove the reference floor and supported object volumes, leaving fine
    # chair, cabinet and frame surfaces in the same calibrated coordinate frame.
    keep &= centers[:,1]>.05
    for spec in specs:
        a,b=np.asarray(spec['bounds']);p=centers
        top=spec.get('template',{}).get('surface_y')
        if top is not None and spec['label']=='bed':b=b.copy();b[1]=top
        if spec.get('oriented_fit'):
            fit=spec['oriented_fit'];yaw=fit['yaw_radians'];c=np.asarray(fit['center']);size=np.asarray(fit['size'])
            rotation=trimesh.transformations.rotation_matrix(-yaw,[0,1,0])[:3,:3]
            q=(p-c)@rotation.T
            inside=(np.abs(q[:,0])<=size[0]/2+.035)&(np.abs(q[:,2])<=size[2]/2+.035)&(p[:,1]<=b[1]+.035)
        else:inside=np.all((p>=a-.035)&(p<=b+.035),axis=1)
        keep &= ~inside
    remaining=np.flatnonzero(keep);result=[]
    for group in sorted(spatial_clusters(centers[remaining],.07),key=len,reverse=True)[:40]:
        ids=remaining[group]
        if len(ids)<8:continue
        piece=world.submesh([ids],append=True,repair=False)
        low,high=piece.bounds;size=high-low
        if max(size)<.09 or size[0]*size[2]>frame['dimensions']['width_m']*frame['dimensions']['length_m']*.65:continue
        material='unknown'
        if material_labels is not None:
            counts=np.bincount(material_labels[ids],minlength=len(CLASSES));winner=int(counts.argmax())
            if winner and counts[winner]>=len(ids)*.75:material=CLASSES[winner]
        result.append({'label':'unclassified assembly','bounds':[low.tolist(),high.tolist()],
                       'observed_mesh':{'vertices':piece.vertices.tolist(),'faces':piece.faces.tolist()},
                       'material':material,'dynamic':False,'confidence':None,'views':[],'estimation_origin':'geometry',
                       'support_points':len(piece.vertices),'evidence':'original observed scan surface, not a completed box',
                       'geometry_validation':{'valid':True,'partial':True,'source_faces':len(ids),
                                              'basis':'source mesh retained; identity, hidden construction and mounting unresolved'}})
    return result


def thicken_surface(mesh,thickness=.012):
    """A disclosed thin collision skin avoids degenerate hulls on planar scans."""
    import trimesh
    n=len(mesh.vertices);normals=mesh.vertex_normals
    vertices=np.vstack([mesh.vertices+normals*thickness/2,mesh.vertices-normals*thickness/2])
    faces=[mesh.faces,mesh.faces[:,::-1]+n]
    edges=mesh.edges_sorted;unique,counts=np.unique(edges,axis=0,return_counts=True)
    boundary=unique[counts==1]
    if len(boundary):
        a,b=boundary.T;faces.extend([np.column_stack([a,b,b+n]),np.column_stack([a,b+n,a+n])])
    return trimesh.Trimesh(vertices=vertices,faces=np.concatenate(faces),process=False)


def geometry_check(layout):
    """A bed-sized label on a thin fragment must not enable object scenarios."""
    failures=[]
    if not layout.get('generator'):return {'passed':True,'failures':[],'basis':'explicit reference model'}
    for entity in layout['entities']:
        spec=entity.get('evidence') if isinstance(entity.get('evidence'),dict) else {}
        from .object_identity import has_established_identity
        if not entity.get('detection') and not has_established_identity(spec):continue
        label=(entity.get('detection') or spec.get('detected_identity') or {}).get('label',spec.get('label'))
        if label!='bed':continue
        fit=spec.get('oriented_fit');size=np.asarray(fit['size'] if fit else np.diff(entity['observed_bounds'],axis=0)[0])[[0,2]]
        validation=spec.get('geometry_validation')
        if min(size)<.4 or max(size)<1.2 or (validation is not None and not validation.get('valid')):
            failures.append({'key':entity['key'],'label':entity['label'],'reason':'Only a partial or implausible bed footprint was recovered'})
    return {'passed':not failures,'failures':failures,
            'basis':'object footprint and observed-geometry checks; not structural or metric validation'}
