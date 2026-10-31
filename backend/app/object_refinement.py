"""Evidence-scored object hypotheses and bounded geometric refinement.

Scores are explanatory heuristics, not calibrated probabilities. An inferred
category never supplies an observed material, real mounting, or measured physical property.
"""
from __future__ import annotations

import copy
import math
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree
from .object_identity import has_established_identity, retained_recognition

VERSION='object-refinement-v3'
LIMITATION=('Tentative categories combine detector evidence with geometric and context rules; '
            'scores are not calibrated probabilities. Hidden geometry, support, materials and '
            'construction remain uncertain. Estimated categories use separately disclosed scenario behavior assumptions.')


def is_protected(spec):
    """An established detector label or explicit confirmation is never estimated."""
    return has_established_identity(spec)


def conflicts_with_protected(spec,existing):
    """Reject competing volumes, including tiny weak masks inside a known object.

    Contact alone is allowed, so an object resting on a known surface is not
    removed. Residual assemblies are checked panel by panel, allowing cavities.
    """
    for old in existing:
        if not is_protected(old):continue
        if spec.get('observed_mesh'):
            points=np.asarray(spec['observed_mesh']['vertices']);a,b=np.asarray(old['bounds'])
            if np.mean(np.all((points>=a)&(points<=b),axis=1))>.1:return True
            continue
        if spec.get('source_instance_id') is not None and spec.get('source_instance_id')==old.get('source_instance_id'):
            return True
        for a,b in spec.get('components',[spec['bounds']]):
            a,b=np.asarray(a),np.asarray(b)
            for x,y in old.get('components',[old['bounds']]):
                x,y=np.asarray(x),np.asarray(y)
                overlap=np.prod(np.maximum(0,np.minimum(b,y)-np.maximum(a,x)))
                if overlap>max(1e-7,.1*min(np.prod(b-a),np.prod(y-x))):return True
    return False


def transform(points,matrix):
    matrix=np.asarray(matrix)
    return np.asarray(points)@matrix[:3,:3].T+matrix[:3,3]


def point_evidence(points,cameras,source_to_world,frame,artifact,detections,limit=120000):
    """Depth-test weak instance masks against observed stereo points in each view."""
    points=np.asarray(points)[np.linspace(0,len(points)-1,min(len(points),limit)).astype(int)]
    names=sorted({d['label'] for d in detections if d['label']!='person'})
    weights=np.zeros((len(points),len(names)),np.float32)
    counts=np.zeros(weights.shape,np.uint8);views=np.zeros(weights.shape,np.uint32)
    raw=transform(points,np.linalg.inv(source_to_world));lookup={name:i for i,name in enumerate(names)}
    for view,camera in enumerate(cameras[:32]):
        path=artifact/(Path(camera.name).stem+'.npz')
        if not path.exists():continue
        with np.load(path) as data:mask=data['instances']
        local=raw@camera.R.T+camera.t;depth=local[:,2];pixels=local@camera.K.T
        uv=np.rint(pixels[:,:2]/np.maximum(1e-9,depth[:,None])).astype(np.int64)
        ids=np.flatnonzero((depth>0)&(uv[:,0]>=0)&(uv[:,0]<camera.width)&(uv[:,1]>=0)&(uv[:,1]<camera.height))
        if not len(ids):continue
        x,y=uv[ids].T;cells=(y//4)*math.ceil(camera.width/4)+x//4
        z=np.full(math.ceil(camera.width/4)*math.ceil(camera.height/4),np.inf)
        np.minimum.at(z,cells,depth[ids])
        visible=depth[ids]<=z[cells]+np.maximum(.02*depth[ids],.025/frame['meters_per_source_unit'])
        ids=ids[visible];x,y=uv[ids].T;instances=mask[y,x]
        for k,d in enumerate([d for d in detections if d['view']==camera.name],1):
            if d['label'] not in lookup:continue
            take=ids[instances==k];label=lookup[d['label']]
            weights[take,label]+=d['confidence'];counts[take,label]+=1;views[take,label]|=np.uint32(1<<view)
    return {'points':transform(points,frame['transform']),'names':names,'weights':weights,'counts':counts,'views':views,
            'camera_names':[c.name for c in cameras[:32]]}


def local_points(evidence,bounds,label=None):
    low,high=np.asarray(bounds);p=evidence['points']
    ids=np.flatnonzero(np.all((p>=low-.04)&(p<=high+.04),axis=1))
    family={'bed','couch','chair'} if label in {'bed','couch','chair'} else {label}
    columns=[i for i,name in enumerate(evidence['names']) if name in family]
    if columns and len(ids):
        confirmed=np.max(evidence['counts'][np.ix_(ids,columns)],axis=1)>=2
        if confirmed.sum()>=35:ids=ids[confirmed]
    return ids


def refine_box(points,bounds):
    """Denoise and fit horizontal rotation; reject fits that shrink away evidence."""
    p=np.asarray(points,float);low,high=np.array(bounds,float)
    original=(high-low)[[0,2]];report={'support_points':len(p),'before_bounds':[low.tolist(),high.tolist()],
                                    'yaw_deg':0.,'changes':[]}
    if len(p)<35:
        return {'bounds':[low.tolist(),high.tolist()]},dict(report,reason='Too few supported points; kept previous geometry')
    if len(p)>5000:p=p[np.linspace(0,len(p)-1,5000).astype(int)]
    distances=cKDTree(p).query(p,k=min(7,len(p)))[0][:,-1]
    filtered=p[distances<=max(.025,float(np.quantile(distances,.97)))]
    if len(filtered)<35:filtered=p
    removed=len(p)-len(filtered);p=filtered
    if removed:report['changes'].append('Removed isolated surface points')
    horizontal=p[:,[0,2]];hull=cv2.convexHull(horizontal.astype(np.float32))
    (_, _),(a,b),angle=cv2.minAreaRect(hull)
    candidate=math.radians(angle)
    candidate=(candidate+math.pi/4)%(math.pi/2)-math.pi/4
    candidates=[0.,candidate]
    best=None
    for yaw in candidates:
        rotation=np.array([[math.cos(yaw),math.sin(yaw)],[-math.sin(yaw),math.cos(yaw)]])
        q=horizontal@rotation.T;l,h=np.quantile(q,[.015,.985],axis=0);l-=.025;h+=.025
        inside=np.mean(np.all((q>=l)&(q<=h),axis=1));area=float(np.prod(h-l))
        score=area*(1+max(0,.94-inside)*10)
        if best is None or score<best[0]:best=(score,yaw,rotation,l,h,inside)
    _,yaw,rotation,l,h,inside=best
    # Partial observations may not justify shrinking a complete furniture extent.
    ratio=np.prod(h-l)/max(1e-9,np.prod(original))
    if abs(yaw)<math.radians(3) or not (.4<ratio<.92) or inside<.94:
        yaw=0.;rotation=np.eye(2);l=low[[0,2]];h=high[[0,2]]
    else:report['changes'].append('Fitted horizontal orientation to observed surfaces')
    center=(l+h)/2@rotation
    size=h-l
    vertical=np.array([low[1],high[1]])
    corners=np.array([[x,z] for x in [l[0],h[0]] for z in [l[1],h[1]]])@rotation
    refined_low=np.array([corners[:,0].min(),vertical[0],corners[:,1].min()])
    refined_high=np.array([corners[:,0].max(),vertical[1],corners[:,1].max()])
    result={'bounds':[refined_low.tolist(),refined_high.tolist()]}
    if yaw:
        result['oriented_fit']={'center':[float(center[0]),float(vertical.mean()),float(center[1])],
                                'size':[float(size[0]),float(np.diff(vertical)[0]),float(size[1])],
                                'yaw_radians':-float(yaw)}
    report.update(after_bounds=result['bounds'],yaw_deg=-float(math.degrees(yaw)),
                  footprint_before_m2=float(np.prod(original)),footprint_after_m2=float(np.prod(size)))
    return result,report


def shape_hypotheses(spec,dimensions):
    """Broad functional categories from dimensions, back support and room context."""
    low,high=np.asarray(spec['bounds']);sx,sy,sz=high-low;long=max(sx,sz);short=max(.01,min(sx,sz))
    aspect=long/short;results={}
    def offer(name,score,reason):results[name]={'label':name,'score':score,'reasons':[reason]}
    if spec.get('material')=='fabric' or spec['label'] in {'bed','couch','chair'}:
        if .3<sy<1.5 and long>.35:
            offer('chair',.58 if long<1.1 else .3,'Upholstered or detected seating-sized surface')
            offer('couch',.65 if long>1.1 else .48,'Raised upholstered surface with furniture proportions')
            offer('bed',.6 if long>1.3 and short>.65 else .34,'Elongated low furniture footprint')
            if 'back_axis' in spec.get('template',{}):
                axis=spec['template']['back_axis'];long_axis=0 if sx>=sz else 2
                if axis!=long_axis:
                    offer('couch',.88 if long>1.1 else .6,'Observed upper strip runs along the long side, consistent with seating back support')
                    results['bed']['score']=.38
    if .28<sy<1.1 and long>.55 and short>.3:
        offer('table',.58,'Low broad footprint; a tabletop interpretation needs planar support')
    if sy<.16 and long>.4 and short>.22 and .3<(low[1]+high[1])/2<1.5:
        offer('shelf',.65,'Raised horizontal surface; supports have not been identified')
        offer('table',.45,'Possible tabletop, but legs are unresolved')
    near_wall=min(dimensions['width_m']/2-abs((low[0]+high[0])/2),dimensions['length_m']/2-abs((low[2]+high[2])/2))<.6
    if sy>1.05 and long>.4 and short<.85:
        offer('storage unit',.64 if near_wall else .52,'Tall shallow assembly near a boundary' if near_wall else 'Tall shallow interior assembly')
        offer('upright panel',.61,'Observed geometry may be a panel rather than a complete cabinet')
    if spec.get('estimation_origin')=='geometry' and 'tv' in spec.get('context_labels',[]):
        offer('media/storage unit',.78,'Residual upright structure surrounds an independently detected display')
    if spec.get('estimation_origin')!='geometry' and long>.35 and short<.22 and .25<sy<1.4:
        offer('tv',.68,'Thin upright rectangular surface; display identity needs image agreement')
    if long<.3 and .08<sy<.6 and aspect<2.5:
        offer('container',.5,'Compact upright shape; contents and material are unknown')
    family=spec.get('shape_family')
    if family=='storage frame':offer('storage unit',.84,'Fitted tall assembly of joined upright and horizontal outlines; label follows geometry')
    elif family=='seat frame':offer('chair',.8,'Fitted raised surface and upright back/support outline; estimated seating family')
    elif family=='table frame':offer('table',.82,'Fitted horizontal outline with estimated floor supports; category estimated after fitting')
    elif family=='raised surface':offer('raised surface',.7,'Observed horizontal outline regularized as a supported surface')
    elif family=='upright panel':offer('upright panel',.7,'Fitted upright outline; contents and function remain unresolved')
    elif family=='compact solid':
        wall_gap=min(dimensions['width_m']/2-abs((low[0]+high[0])/2),dimensions['length_m']/2-abs((low[2]+high[2])/2))
        if low[1]>.8 and wall_gap<.18 and min(sx,sz)<.22:
            offer('wall fixture',.8,'Small elevated solid beside a room boundary; fixture interpretation uses fitted size and wall proximity')
        else:offer('container',.56,'Compact connected silhouette fitted before semantic estimation')
    return results


def recognition(spec,evidence,ids,dimensions):
    if is_protected(spec):
        return retained_recognition(spec)
    geometry=shape_hypotheses(spec,dimensions);candidates={}
    for i,label in enumerate(evidence['names']):
        if spec.get('estimation_origin')=='geometry':continue
        if not len(ids):continue
        counts=evidence['counts'][ids,i];hits=counts>=2
        if hits.sum()<15:continue
        bits=int(np.bitwise_or.reduce(evidence['views'][ids[hits],i]));view_count=bits.bit_count()
        if view_count<2:continue
        confidence=float(evidence['weights'][ids[hits],i].sum()/max(1,int(counts[hits].sum())))
        if not np.isfinite(confidence) or not .25<=confidence<=1:continue
        coverage=float(hits.mean());view_factor=min(1,view_count/3)
        if coverage<.2:continue
        score=confidence*view_factor*(.75+.25*min(1,coverage/.5))
        candidates[label]={'label':label,'image_score':score,'view_count':view_count,'reasons':[f'Visible mask evidence in {view_count} tracked views']}
    original=spec['label'];original_confidence=float(spec.get('confidence') or 0)
    if spec.get('estimation_origin','strong-views')=='strong-views' and original not in {'unclassified assembly','upright panel','storage unit','table','shelf'} and len(spec.get('views',[]))>=2:
        base=candidates.setdefault(original,{'label':original,'image_score':0.,'view_count':len(spec['views']),'reasons':[]})
        base['image_score']=max(base['image_score'],original_confidence*.85)
    for label in set(geometry)|set(candidates):
        c=candidates.setdefault(label,{'label':label,'image_score':0.,'view_count':0,'reasons':[]})
        g=geometry.get(label)
        c['score']=round(float(.72*c['image_score']+.28*g['score'] if g and c['image_score'] else c['image_score'] if c['image_score'] else g['score']*.72),3)
        if g:c['reasons'].extend(g['reasons'])
    ordered=sorted(candidates.values(),key=lambda c:c['score'],reverse=True)[:4]
    if not ordered:return {'status':'unclassified','category':'unclassified assembly','display_label':'Unclassified object','alternatives':[],
                           'basis':'No stable category has enough observed evidence','score_kind':'heuristic evidence score; not probability'}
    best=ordered[0];margin=best['score']-(ordered[1]['score'] if len(ordered)>1 else 0)
    if best['score']<.4:
        return {'status':'unclassified','category':'unclassified assembly','display_label':'Unclassified object',
                'alternatives':ordered,'basis':'Evidence too weak for a useful category estimate',
                'score_kind':'heuristic evidence score; not probability'}
    supported=(spec.get('estimation_origin','strong-views')=='strong-views' and original_confidence>=.5
               and best['label']==original and best['view_count']>=3 and best['image_score']>=.62 and best['score']>=.65 and margin>=.12)
    shape_best=max(geometry.values(),key=lambda g:g['score']) if geometry else None
    conflict=bool(shape_best and shape_best['score']>=.82 and shape_best['label']!=best['label']
                  and shape_best['label'] in {'bed','couch','chair'} and best['label'] in {'bed','couch','chair'})
    if conflict:
        supported=False
        best['reasons'].append('Image identity and observed back-support shape disagree')
    seating_ambiguity=(best['label'] in {'bed','couch','chair'} and original_confidence<.85
                       and any(g['label'] in {'bed','couch','chair'} and g['label']!=best['label'] and g['score']>=.45 for g in geometry.values()))
    if seating_ambiguity:
        supported=False
        best['reasons'].append('Similar seating shapes remain plausible; a broad family label is retained')
    category=best['label'];display=category.title() if supported else 'Likely '+category
    if not supported and category in {'bed','couch','chair'}:
        category='seating';display='Likely seating / daybed' if max(np.diff(np.asarray(spec['bounds']),axis=0)[0,[0,2]])>1.1 else 'Likely seat / chair'
    if spec.get('estimation_origin')=='geometry' and original=='shelf':
        category='raised surface';display='Likely table / shelf surface'
    elif not supported and margin<.08 and category in {'storage unit','upright panel'}:
        category='upright assembly';display='Likely upright panel / storage'
    elif not supported and margin<.08 and category not in {'bed','couch','chair','seating'}:
        return {'status':'unclassified','category':'unclassified assembly','display_label':'Unclassified object',
                'alternatives':ordered,'basis':'Competing categories are too close; identity left unresolved',
                'score_kind':'heuristic evidence score; not probability'}
    return {'status':'supported' if supported else 'tentative','category':category,'display_label':display,
            'score':best['score'],'alternatives':ordered,'basis':'Image and shape cues disagree; identity remains tentative' if conflict else 'Depth-tested multi-view detections plus geometry and context rules',
            'score_kind':'heuristic evidence score; not probability'}


def weak_specs(evidence,frame,existing):
    """New objects need repeated 3D evidence; one weak image never creates a body."""
    from .auto_structure import spatial_clusters,merge_specs
    proposals=[]
    if not evidence['names']:return proposals
    for column,label in enumerate(evidence['names']):
        ids=np.flatnonzero(evidence['counts'][:,column]>=2)
        if len(ids)<40:continue
        for group in spatial_clusters(evidence['points'][ids],.1):
            selected=ids[group]
            if len(selected)<40:continue
            low,high=np.quantile(evidence['points'][selected],[.025,.975],axis=0)
            size=high-low
            if np.sum(size>.09)<2 or np.prod(np.maximum(size,.025))>4:continue
            long,short=max(size[0],size[2]),min(size[0],size[2])
            if label in {'bed','couch'} and (long<.7 or short<.35 or size[1]<.25):continue
            if label=='chair' and (long<.3 or short<.22 or size[1]<.3):continue
            if label=='dining table' and (long<.55 or short<.3):continue
            low[1]=max(0,low[1]);high=np.maximum(high,low+.025)
            if high[1]>frame['dimensions']['height_m'] or high[1]<=low[1]:continue
            if low[0]<-frame['dimensions']['width_m']/2+.04 or high[0]>frame['dimensions']['width_m']/2-.04 or low[2]<-frame['dimensions']['length_m']/2+.04 or high[2]>frame['dimensions']['length_m']/2-.04:continue
            weights=evidence['weights'][selected,column].sum();counts=evidence['counts'][selected,column].sum()
            confidence=float(weights/max(1,counts));bits=int(np.bitwise_or.reduce(evidence['views'][selected,column]))
            if not np.isfinite(confidence) or not .25<=confidence<=1:continue
            views=[name for i,name in enumerate(evidence['camera_names']) if bits&(1<<i)]
            if len(views)<2:continue
            duplicate=False
            for old in existing:
                a,b=np.asarray(old['bounds']);intersection=np.maximum(0,np.minimum(high,b)-np.maximum(low,a))
                volumes=[np.prod(high-low),np.prod(b-a)]
                comparable=min(volumes)/max(1e-9,max(volumes))>.1
                same_family=label in {'bed','couch','chair'} and old['label'] in {'bed','couch','chair'}
                if (comparable or same_family) and np.prod(intersection)>.45*max(1e-9,min(volumes)):
                    duplicate=True;break
            if duplicate or conflicts_with_protected({'bounds':[low,high]},existing):continue
            proposals.append({'label':label,'bounds':[low.tolist(),high.tolist()],'views':views,
                              'estimation_origin':'weak-views',
                              'confidence':confidence,'material':'unknown','dynamic':False,'support_points':len(selected),
                              'evidence':'Repeated weak instance masks on depth-tested stereo points; tentative fixed reference object'})
    merged=merge_specs(existing,sorted(proposals,key=lambda p:p['support_points'],reverse=True)[:16])
    return merged[len(existing):]


def geometry_proposals(evidence,frame,existing):
    """Split residual planes into connected patches before completing any shape."""
    from .layout import extract_planes
    from .auto_structure import spatial_clusters
    p=evidence['points'];w,l,h=[frame['dimensions'][k] for k in ('width_m','length_m','height_m')]
    keep=(np.abs(p[:,0])<w/2-.16)&(np.abs(p[:,2])<l/2-.16)&(p[:,1]>.2)&(p[:,1]<h-.15)
    for spec in existing:
        a,b=np.asarray(spec['bounds']);keep&=~np.all((p>=a-.04)&(p<=b+.04),axis=1)
    p=p[keep]
    if len(p)<160:return []
    planes,_=extract_planes(p,max_planes=7);proposals=[]
    for plane in planes:
        axis=int(np.argmax(np.abs(plane['normal'])))
        if abs(plane['normal'][axis])<.92 or plane['support']<160:continue
        observed=np.asarray(plane['_points'])
        for indices in spatial_clusters(observed,.085):
            if len(indices)<120:continue
            q=observed[indices];a,b=np.quantile(q,[.025,.975],axis=0);context=[]
            if axis==1:
                footprint=(b-a)[[0,2]]
                if not .3<(a[1]+b[1])/2<1.3 or min(footprint)<.22 or not .18<np.prod(footprint)<min(2.,w*l*.2):continue
                label='shelf';a[1]=plane['center'][1]-.025;b[1]=plane['center'][1]+.025
            else:
                along=2 if axis==0 else 0
                if b[1]-a[1]<.65 or b[along]-a[along]<.4:continue
                label='storage unit';a[axis]=plane['center'][axis]-.06;b[axis]=plane['center'][axis]+.06
                if a[1]<.3:a[1]=0  # Reference floor-contact completion, not a detected mount.
                for obj in existing:
                    if obj['label']!='tv':continue
                    low,high=np.asarray(obj['bounds'])
                    if abs((low[axis]+high[axis])/2-plane['center'][axis])<.4 and np.all(high[[1,along]]>=a[[1,along]]) and np.all(low[[1,along]]<=b[[1,along]]):
                        a[axis]=min(a[axis],low[axis]-.04);b[axis]=max(b[axis],high[axis]+.04);context.append('tv')
            if np.min(b-a)<.025 or np.prod(b-a)>3:continue
            merged=False
            for old in proposals:
                if old['label']!=label or old['axis']!=axis:continue
                x,y=np.asarray(old['bounds']);other=[i for i in range(3) if i!=axis]
                overlap=np.prod(np.maximum(0,np.minimum(b,y)[other]-np.maximum(a,x)[other]))
                fraction=overlap/max(1e-9,min(np.prod((b-a)[other]),np.prod((y-x)[other])))
                if abs((a[axis]+b[axis]-x[axis]-y[axis])/2)<.18 and fraction>.45:
                    old['bounds']=[np.minimum(a,x).tolist(),np.maximum(b,y).tolist()]
                    old['support_points']+=len(q);old['context_labels']=sorted(set(old['context_labels']+context));merged=True;break
            if not merged:proposals.append({'label':label,'bounds':[a.tolist(),b.tolist()],'axis':axis,'support_points':len(q),'context_labels':context})
    result=[]
    for proposal in proposals:
        pieces=complete_panels(proposal,existing+result)
        if not pieces:continue
        result.append({**proposal,'components':[[x.tolist(),y.tolist()] for x,y in pieces],
                       'material':'unknown','confidence':None,'views':[],'dynamic':False,'estimation_origin':'geometry',
                       'evidence':'Connected observed residual planar patch; estimated family and thickness, fixed reference obstacle'})
    return result[:7]


def complete_panels(proposal,objects):
    """Keep the observed display visible through an estimated storage aperture."""
    from .auto_structure import subtract_box
    a,b=np.asarray(proposal['bounds']);pieces=[(a.copy(),b.copy())]
    for obj in objects:
        low,high=np.asarray(obj['bounds']);low=low-.03;high=high+.03
        if proposal['label']=='storage unit' and obj['label']=='tv':
            axis=proposal['axis'];low[axis]=a[axis]-.03;high[axis]=b[axis]+.03
        pieces=[piece for box in pieces for piece in subtract_box(box,(low,high))]
    return pieces


def refine_objects(specs,points,cameras,source_to_world,frame,artifact,detections,progress=lambda *a:None,*,protected_specs=(),retain_observations=False,geometry_first=False):
    progress(87,'Combining weak object evidence across calibrated views')
    evidence=point_evidence(points,cameras,source_to_world,frame,artifact,detections)
    result=copy.deepcopy(specs)
    protected=copy.deepcopy([s for s in protected_specs if is_protected(s)])
    for spec in result:
        if is_protected(spec) and (spec.get('recognition') or spec.get('confirmed') or spec.get('key')) and not conflicts_with_protected(spec,protected) and not any(spec.get('key') is not None and spec.get('key')==p.get('key') for p in protected):
            protected.append(copy.deepcopy(spec))
    limits=np.array([frame['dimensions']['width_m']/2-.06,frame['dimensions']['height_m'],frame['dimensions']['length_m']/2-.06])
    minimum=np.array([-limits[0],0,-limits[2]])
    result=[o for o in result if np.min(np.minimum(o['bounds'][1],limits)-np.maximum(o['bounds'][0],minimum))>.02]
    for obj in result:
        source=obj.get('evidence','')
        obj.setdefault('estimation_origin','strong-views' if source=='multi-view segmentation projected onto observed 3D faces' else 'geometry' if obj.get('components') else 'cloud-support')
    for spec in protected:
        bounds=np.asarray(spec.get('rendered_bounds',spec['bounds']))
        if bounds.shape!=(2,3) or not np.isfinite(bounds).all() or np.any(bounds[1]<=bounds[0]):
            raise ValueError('Protected object has invalid geometry; review it before refinement')
        if np.any(bounds[0]<minimum-.001) or np.any(bounds[1]>limits+.001):
            raise ValueError('Protected object no longer fits this room; review the frame before refinement')
    result=[s for s in result if not conflicts_with_protected(s,protected)]
    # Keep the original slots and keys when migrating older structural versions.
    for spec in protected:
        slot=max(0,int(spec.get('display_index',len(result)+1))-1)
        result.insert(min(slot,len(result)),spec)
    added=[] if geometry_first else weak_specs(evidence,frame,result);result.extend(added)
    geometry=[] if retain_observations else [g for g in geometry_proposals(evidence,frame,result) if not conflicts_with_protected(g,result)]
    result.extend(geometry)
    report={'version':VERSION,'added_from_weak_views':len(added),'added_from_geometry':len(geometry),
            'objects':[],'protected':0,'limitation':LIMITATION}
    progress(89,'Estimating unclassified geometry; retaining labelled objects')
    for spec in result:
        if is_protected(spec):
            spec['protection']={'locked':True,'basis':'confirmed' if spec.get('confirmed') or (spec.get('recognition') or {}).get('status')=='confirmed' else 'existing detector label',
                                'policy':'Estimates cannot change identity, material, geometry or physics'}
            report['protected']+=1
            report['objects'].append({'original_label':spec['label'],'recognition':recognition(spec,evidence,np.array([],int),frame['dimensions']),
                                     'protection':spec['protection'],'refinement':spec.get('refinement')})
            spec['recognition']=report['objects'][-1]['recognition']
            spec['display_label']=spec['recognition']['display_label']
            continue
        ids=local_points(evidence,spec['bounds'],spec['label'])
        if spec.get('components') and len(ids):
            p=evidence['points'][ids];inside=np.zeros(len(ids),bool)
            for a,b in spec['components']:inside|=np.all((p>=np.asarray(a)-.005)&(p<=np.asarray(b)+.005),axis=1)
            ids=ids[inside]
        rec=recognition(spec,evidence,ids,frame['dimensions'])
        if spec.get('components') or spec.get('observed_mesh'):
            refinement={'support_points':len(ids),'changes':['Preserved separate residual panels and object cavities'],'yaw_deg':0.}
            if spec.get('structured_parts'):refinement['changes']=['Fitted outline, dimensions and plane junctions before estimating category; retained structured parts']
        else:
            fit,refinement=refine_box(evidence['points'][ids],spec['bounds'])
            collision=False
            if fit.get('oriented_fit'):
                a,b=np.asarray(fit['bounds']);old_a,old_b=np.asarray(spec['bounds'])
                for other in result:
                    if other is spec:continue
                    for x,y in other.get('components',[other['bounds']]):
                        x,y=np.asarray(x),np.asarray(y)
                        before=np.prod(np.maximum(0,np.minimum(old_b,y)-np.maximum(old_a,x)))
                        after=np.prod(np.maximum(0,np.minimum(b,y)-np.maximum(a,x)))
                        if after>before+max(.001,.03*min(np.prod(b-a),np.prod(y-x))):collision=True
            # Only adopt rotations supported by points and wholly inside this room.
            a,b=np.asarray(fit['bounds'])
            if not collision and a[0]>=-frame['dimensions']['width_m']/2+.04 and b[0]<=frame['dimensions']['width_m']/2-.04 and a[2]>=-frame['dimensions']['length_m']/2+.04 and b[2]<=frame['dimensions']['length_m']/2-.04:
                spec.update(fit)
            else:
                refinement['changes'].append('Kept previous footprint to avoid a new collision' if collision else 'Kept previous footprint near the room boundary')
                refinement['yaw_deg']=0.
                refinement['after_bounds']=spec['bounds']
                if 'footprint_before_m2' in refinement:refinement['footprint_after_m2']=refinement['footprint_before_m2']
        spec['recognition']=rec;spec['refinement']=refinement;spec['display_label']=rec['display_label']
        if is_protected(spec):
            spec['protection']={'locked':True,'basis':'supported detection',
                                'policy':'Estimates cannot change identity, material, geometry or physics'}
            report['protected']+=1
        report['objects'].append({'original_label':spec['label'],'recognition':rec,'refinement':refinement})
    report['supported']=sum(o['recognition']['status'] in {'supported','confirmed'} for o in result)
    report['detected']=sum(o['recognition']['status']=='detected' for o in result)
    report['tentative']=sum(o['recognition']['status']=='tentative' for o in result)
    report['unclassified']=sum(o['recognition']['status']=='unclassified' for o in result)
    return result,report
