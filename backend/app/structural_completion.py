"""Fit regularized structures from outlines first; semantic estimates come later.

No room-specific positions or object templates are used to find the geometry.
Hidden thickness/closure remains an explicit completion assumption.
"""
from __future__ import annotations

import copy
import math
import cv2
import numpy as np
from scipy.spatial import cKDTree

VERSION='outline-structure-v1'


def balanced(points,cell=.035):
    p=np.asarray(points,float);p=p[np.isfinite(p).all(axis=1)]
    if not len(p):return p
    cells,inverse=np.unique(np.floor(p/cell).astype(int),axis=0,return_inverse=True)
    count=np.bincount(inverse)
    return np.column_stack([np.bincount(inverse,weights=p[:,i])/count for i in range(3)])


def residual_points(points,frame,known):
    p=balanced(points);w,l,h=[frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    p=p[(p[:,1]>.10)&(p[:,1]<h-.04)&(np.abs(p[:,0])<w/2-.045)&(np.abs(p[:,2])<l/2-.045)]
    for obj in known:
        a,b=np.asarray(obj['bounds']);a=a.copy();b=b.copy()
        if obj['label']=='bed':
            a[1]=0
        fit=obj.get('oriented_fit')
        if fit:
            c=np.asarray(fit['center']);yaw=fit['yaw_radians'];s=np.asarray(fit['size'])
            q=p-c;co,si=math.cos(yaw),math.sin(yaw)
            x=co*q[:,0]-si*q[:,2];z=si*q[:,0]+co*q[:,2]
            inside=(np.abs(x)<s[0]/2+.04)&(np.abs(z)<s[2]/2+.04)&(p[:,1]>a[1]-.04)&(p[:,1]<b[1]+.04)
        else:inside=np.all((p>=a-.04)&(p<=b+.04),axis=1)
        p=p[~inside]
    if len(p)>5:
        distances=cKDTree(p).query(p,k=5)[0][:,-1]
        p=p[distances<.16]
    return p


def plane_patches(points,frame):
    """Deterministic robust planes, split at gaps before any extent completion."""
    from .auto_structure import spatial_clusters
    p=np.asarray(points);remaining=np.arange(len(p));patches=[];rng=np.random.default_rng(51)
    w,l,h=[frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    for _ in range(24):
        if len(remaining)<70:break
        sample=p[remaining]
        if len(sample)>18000:sample=sample[rng.choice(len(sample),18000,replace=False)]
        best=None;score=0
        # Axis votes help thin low-texture furniture faces as well as room planes.
        candidates=[]
        for axis in range(3):
            bins=np.floor(sample[:,axis]/.035).astype(int);u,c=np.unique(bins,return_counts=True)
            for k in np.argsort(c)[-3:]:
                normal=np.eye(3)[axis];candidates.append((normal,(u[k]+.5)*.035))
        for _ in range(100):
            a,b,c=sample[rng.choice(len(sample),3,replace=False)];n=np.cross(b-a,c-a);length=np.linalg.norm(n)
            if length<1e-7:continue
            n/=length
            if not (abs(n[1])>.94 or abs(n[1])<.18):continue
            candidates.append((n,n@a))
        for n,d in candidates:
            hits=np.abs(sample@n-d)<.025
            if hits.sum()>score:score=int(hits.sum());best=(n,d)
        if score<65:break
        n,d=best;ids=remaining[np.abs(p[remaining]@n-d)<.025]
        q=p[ids];center=q.mean(0);_,_,basis=np.linalg.svd(q-center,full_matrices=False);n=basis[-1]
        if abs(n[1])>.94:n=np.array([0.,1.,0.])
        elif abs(n[1])<.18:n[1]=0;n/=np.linalg.norm(n)
        else:
            remaining=remaining[~np.isin(remaining,ids)];continue
        d=float(np.median(q@n));ids=remaining[np.abs(p[remaining]@n-d)<.03]
        remaining=remaining[~np.isin(remaining,ids)]
        for group in spatial_clusters(p[ids],.09):
            selected=ids[group]
            if len(selected)<45:continue
            q=p[selected];low,high=np.quantile(q,[.01,.99],axis=0);span=high-low
            if abs(n[1])>.9:
                if min(span[[0,2]])<.13:continue
                if np.median(q[:,1])<.16 or np.prod(span[[0,2]])>w*l*.45:continue
                tangent=np.array([1.,0.,0.]);vertical=False
            else:
                tangent=np.cross([0,1,0],n);tangent/=np.linalg.norm(tangent);vertical=True
                extent=np.quantile(q@tangent,.99)-np.quantile(q@tangent,.01)
                if min(span[1],extent)<.15:continue
                # Broad outer surfaces are room envelope, never furniture panels.
                near_edge=abs(np.median(q[:,0]))>w/2-.28 or abs(np.median(q[:,2]))>l/2-.28
                if near_edge and span[1]>h*.6 and extent>min(w,l)*.55:continue
            patches.append({'points':q,'ids':selected,'normal':n,'vertical':vertical})
    return patches,remaining


def panel(patch):
    """Fit an oriented rectangular panel to a robust observed silhouette."""
    p=patch['points'];n=patch['normal']
    if patch['vertical']:
        tangent=np.cross([0,1,0],n);tangent/=np.linalg.norm(tangent)
        u=p@tangent;v=p[:,1];d=float(np.median(p@n))
        a,b=np.quantile(np.column_stack([u,v]),[.015,.985],axis=0)
        center=tangent*(a[0]+b[0])/2+np.array([0,(a[1]+b[1])/2,0])+n*d
        size=[b[0]-a[0],b[1]-a[1],.035]
        yaw=math.atan2(-tangent[2],tangent[0])
        coverage=outline_coverage(np.column_stack([u,v]),a,b)
    else:
        xy=p[:,[0,2]].astype(np.float32);(_, _),(sx,sz),angle=cv2.minAreaRect(xy)
        yaw=-math.radians(angle);co,si=math.cos(yaw),math.sin(yaw)
        axes=np.array([[co,-si],[si,co]])
        local=xy@axes;a,b=np.quantile(local,[.015,.985],axis=0)
        cx,cz=((a+b)/2)@axes.T;center=np.array([cx,np.median(p[:,1]),cz])
        size=[b[0]-a[0],.035,b[1]-a[1]];coverage=outline_coverage(local,a,b)
    return {'center':center.tolist(),'size':np.maximum(size,.025).tolist(),'yaw_radians':yaw,
            'kind':'vertical panel' if patch['vertical'] else 'horizontal surface',
            'outline_coverage':coverage,'source_points':len(p)}


def outline_coverage(p,a,b):
    size=np.maximum(b-a,.025);cells=np.floor((p-a)/size*12).astype(int)
    cells=cells[np.all((cells>=0)&(cells<12),axis=1)]
    return float(len(np.unique(cells,axis=0))/144)


def part_bounds(part):
    c,s=np.asarray(part['center']),np.asarray(part['size']);yaw=part.get('yaw_radians',0)
    co,si=abs(math.cos(yaw)),abs(math.sin(yaw));extent=np.array([co*s[0]+si*s[2],s[1],si*s[0]+co*s[2]])
    return c-extent/2,c+extent/2


def assemble(patches):
    """Join touching perpendicular/parallel pieces with bounded assembly size."""
    parent=list(range(len(patches)));members={i:[i] for i in parent}
    def root(i):
        while parent[i]!=i:i=parent[i]
        return i
    edges=[]
    for i,a in enumerate(patches):
        for j,b in enumerate(patches[:i]):
            # A supported junction can span a small scan gap, not an empty aisle.
            distance=float(cKDTree(a['points']).query(b['points'])[0].min())
            if distance<.14:edges.append((distance,i,j))
    for _,i,j in sorted(edges):
        a,b=root(i),root(j)
        if a==b:continue
        joined=members[a]+members[b];q=np.concatenate([patches[k]['points'] for k in joined])
        extent=np.ptp(q,axis=0)
        if max(extent[[0,2]])>3 or np.prod(np.maximum(extent,.03))>5:continue
        parent[b]=a;members[a]=joined
    return [g for k,g in members.items() if root(k)==k]


def close_supported_frame(parts,points):
    """Complete a hollow prism only with broad upright AND depth observations.

    The fitted envelope supplies the dimensions; no semantic furniture template
    or fixed room position supplies its size, height, or orientation.
    """
    upright=[p for p in parts if p['kind']=='vertical panel' and p['outline_coverage']>.4
             and p['size'][0]>.7 and p['size'][1]>.8]
    horizontal=[p for p in parts if p['kind']=='horizontal surface' and min(np.asarray(p['size'])[[0,2]])>.2]
    if not upright or not horizontal:return parts,False
    dominant=max(upright,key=lambda a:a['size'][0]*a['size'][1]);yaw=dominant['yaw_radians']
    co,si=math.cos(yaw),math.sin(yaw)
    rotation=np.array([[co,0,si],[0,1,0],[-si,0,co]])
    q=np.asarray(points)@rotation;low,high=np.quantile(q,[.015,.985],axis=0);size=high-low
    low[1]=min(a['center'][1]-a['size'][1]/2 for a in upright)
    high[1]=max(a['center'][1]+a['size'][1]/2 for a in upright)
    if low[1]<.22:low[1]=0
    size=high-low
    if size[1]<1.15 or min(size[[0,2]])<.23 or max(size[[0,2]])>3:return parts,False
    thickness=.035;result=[]
    for axis in range(3):
        for side in (-1,1):
            c=(low+high)/2;c[axis]=(low[axis]+thickness/2) if side<0 else high[axis]-thickness/2
            s=size.copy();s[axis]=thickness
            result.append({'center':(c@rotation.T).tolist(),'size':s.tolist(),'yaw_radians':yaw,
                           'kind':'estimated hollow envelope panel','source_points':0,
                           'basis':'closure from observed upright outline and supported depth extents'})
    # Keep independently observed internal horizontal divisions without filling cavities.
    for p in horizontal:
        if low[1]+.09<p['center'][1]<high[1]-.09:result.append(p)
    return result,True


def merge_patches(patches):
    """Merge repeated near-coplanar observations, rather than duplicating shelves."""
    merged=[]
    for p in sorted(patches,key=lambda a:len(a['points']),reverse=True):
        for old in merged:
            if abs(old['normal']@p['normal'])<.985:continue
            gap=abs(float(np.median(p['points']@old['normal'])-np.median(old['points']@old['normal'])))
            if gap>.085:continue
            a,b=np.quantile(old['points'],[.02,.98],axis=0);x,y=np.quantile(p['points'],[.02,.98],axis=0)
            dimensions=[0,2] if not old['vertical'] else [1,int(np.argmax(np.ptp(old['points'][:,[0,2]],axis=0)))*2]
            overlap=np.prod(np.maximum(0,np.minimum(b,y)[dimensions]-np.maximum(a,x)[dimensions]))
            denominator=min(np.prod((b-a)[dimensions]),np.prod((y-x)[dimensions]))
            if overlap<.35*max(denominator,1e-8):continue
            old['points']=np.vstack([old['points'],p['points']]);old['ids']=np.unique(np.r_[old['ids'],p['ids']]);break
        else:merged.append(copy.deepcopy(p))
    return merged


def separate_levels(groups,patches):
    """Separate touching low furniture at distinct supported surface levels."""
    result=[]
    for group in groups:
        p=np.concatenate([patches[k]['points'] for k in group])
        horizontal=[k for k in group if not patches[k]['vertical']]
        if np.ptp(p[:,1])>1.15 or len(horizontal)<2:result.append(group);continue
        levels=[]
        for k in sorted(horizontal,key=lambda i:np.median(patches[i]['points'][:,1])):
            y=float(np.median(patches[k]['points'][:,1]))
            if levels and abs(y-levels[-1][0])<.17:levels[-1][1].append(k)
            else:levels.append([y,[k]])
        if len(levels)<2:result.append(group);continue
        subgroups=[level[1] for level in levels]
        for k in group:
            if k in horizontal:continue
            distances=[min(cKDTree(patches[j]['points']).query(patches[k]['points'])[0].mean() for j in g) for g in subgroups]
            subgroups[int(np.argmin(distances))].append(k)
        result.extend(subgroups)
    return result


def fit_structure(points,frame,known):
    """Geometry first: planes, outlines, junctions, then bounded regularization."""
    from .auto_structure import spatial_clusters
    p=residual_points(points,frame,known);patches,unused=plane_patches(p,frame);patches=merge_patches(patches);result=[]
    for group in separate_levels(assemble(patches),patches):
        selected=[patches[i] for i in group];q=np.concatenate([a['points'] for a in selected])
        parts=[panel(a) for a in selected]
        # Avoid filling large unsupported gaps in an L-shaped or sparse outline.
        parts=[a for a in parts if a['outline_coverage']>=.16]
        if not parts:continue
        low,high=np.quantile(q,[.01,.99],axis=0);extent=high-low
        vertical=[a for a in parts if a['kind']=='vertical panel'];horizontal=[a for a in parts if a['kind']=='horizontal surface']
        parts,closed_frame=close_supported_frame(parts,q)
        shape='panel assembly'
        if closed_frame:
            shape='storage frame'
        elif vertical and horizontal and extent[1]>1.15 and min(extent[[0,2]])>.22:
            shape='storage frame'
        elif vertical and horizontal and .3<extent[1]<1.4 and max(extent[[0,2]])<1.2:
            shape='seat frame'
        elif horizontal and not vertical:shape='raised surface'
        elif vertical and extent[1]>1:shape='upright panel'
        # Only a supported horizontal surface justifies estimated floor supports.
        supports=sorted(horizontal,key=lambda p:p['size'][0]*p['size'][2],reverse=True)[:1]
        for top in supports if extent[1]<1.15 and shape!='storage frame' else []:
            c,s=np.asarray(top['center']),np.asarray(top['size'])
            if .28<c[1]<1.1 and min(s[[0,2]])>.25 and max(s[[0,2]])<1.7 and top['outline_coverage']>.35:
                co,si=math.cos(top['yaw_radians']),math.sin(top['yaw_radians'])
                for x in (-1,1):
                    for z in (-1,1):
                        dx=x*(s[0]/2-.035);dz=z*(s[2]/2-.035)
                        parts.append({'center':[c[0]+co*dx+si*dz,c[1]/2,c[2]-si*dx+co*dz],
                                      'size':[.045,c[1],.045],'yaw_radians':top['yaw_radians'],
                                      'kind':'estimated floor support','source_points':0})
                shape='seat frame' if vertical and max(s[[0,2]])<1.2 else 'table frame'
        bounds=[part_bounds(a) for a in parts]
        low=np.min([a for a,b in bounds],axis=0);high=np.max([b for a,b in bounds],axis=0)
        result.append(make_spec(parts,low,high,len(q),shape))
    # Compact disconnected outlines are regularized as solids, never raw triangles.
    for group in spatial_clusters(p[unused],.09) if len(unused) else []:
        q=p[unused[group]]
        if len(q)<40:continue
        low,high=np.quantile(q,[.025,.975],axis=0);size=high-low
        if min(size)<.08 or max(size)>1.15 or np.prod(size)>.65:continue
        # Dense occupied outline, not a few distant points spanning an empty box.
        occupancy=len(balanced(q,.08))*.08**3/max(1e-9,np.prod(size))
        if occupancy<.12:continue
        center=(low+high)/2
        result.append(make_spec([{'center':center.tolist(),'size':size.tolist(),'yaw_radians':0.,
                                  'kind':'outline-fitted solid','source_points':len(q)}],low,high,len(q),'compact solid'))
    fitted=reject_overlaps(result,known,frame)
    return fitted,{'version':VERSION,'input_voxels':len(p),'plane_patches':len(patches),
                                        'fitted_assemblies':len(fitted),'order':'geometry, then semantic estimation',
                                        'assumptions':'35 mm panels and 45 mm floor supports where a raised horizontal outline supports them; hidden geometry is estimated'}


def make_spec(parts,low,high,count,shape):
    return {'label':'unclassified assembly','material':'unknown','confidence':None,'views':[],
            'bounds':[low.tolist(),high.tolist()],'structured_parts':parts,
            'components':[[a.tolist(),b.tolist()] for a,b in map(part_bounds,parts)],
            'shape_family':shape,'support_points':count,'dynamic':False,'estimation_origin':'geometry',
            'geometry_validation':{'valid':True,'basis':'regularized observed outlines and supported plane junctions; hidden thickness/supports assumed'},
            'evidence':'geometry-first outline, extent and junction fitting; semantic label estimated afterwards'}


def reject_overlaps(specs,known,frame):
    from .auto_structure import subtract_box
    result=[]
    w,l,h=[frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    room_low=np.array([-w/2+.05,0,-l/2+.05]);room_high=np.array([w/2-.05,h,l/2-.05])
    for spec in sorted(specs,key=lambda a:a['support_points'],reverse=True):
        parts=[]
        for part in spec['structured_parts']:
            # Axis-aligned subtraction preserves empty space around protected objects.
            a,b=part_bounds(part);pieces=[(np.maximum(a,room_low),np.minimum(b,room_high))]
            pieces=[(x,y) for x,y in pieces if np.min(y-x)>.018]
            for old in known:
                x,y=np.asarray(old.get('rendered_bounds',old['bounds']))
                if old['label'] in {'bed','couch','chair','dining table'}:x=x.copy();x[1]=0
                pieces=[p for box in pieces for p in subtract_box(box,(x-.012,y+.012))]
            if len(pieces)==1 and np.allclose(pieces[0],[a,b]):parts.append(part)
            else:
                for x,y in pieces:
                    parts.append({**part,'center':((x+y)/2).tolist(),'size':(y-x).tolist(),'yaw_radians':0.,'kind':part['kind']+' clipped around protected geometry'})
        if not parts:continue
        spec=copy.deepcopy(spec);spec['structured_parts']=parts
        bounds=[part_bounds(a) for a in parts];spec['components']=[[a.tolist(),b.tolist()] for a,b in bounds]
        spec['bounds']=[np.min([a for a,b in bounds],axis=0).tolist(),np.max([b for a,b in bounds],axis=0).tolist()]
        result.append(spec)
    return result
