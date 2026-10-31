"""Explicit illustrative fire priors mapped from current semantic face labels."""
import hashlib
import json
import numpy as np
import trimesh
from .materials import CLASSES,mesh_fingerprint
from .physics import PRIORS
from .object_identity import identity_fields
from .estimated_behavior import estimated_behavior
VERSION='component-fire-v6'
# Ignition C, heat of combustion J/kg, surface HRR W/m2, combustible mass fraction.
FUELS={'wood':(320,16e6,120000,.85),'fabric':(260,18e6,160000,.9),'plastic':(350,25e6,200000,.9),
       'paper':(230,16e6,100000,.9)}
LIMITATION='Reduced component fire with assumed thermal masses, ignition, fuel and strength priors; direct exposure plus a single well-mixed hot-air reservoir, not combustion/smoke CFD. Tall wooden parts use up to six vertical thermal regions, allowing local ignition; surface scorch is an illustrative heat-exposure mark. Plastic compression illustrates softening, not resolved liquid flow or polymer chemistry. Only estimated categories with an explicit scenario material fallback receive assumed fuel on unknown parts; observed materials always take precedence. Mixed electronics have no guessed fuel. Reference residual-capacity and restrained thermal-gradient rules can release walls and mounted assemblies; concealed construction, reinforcement, spalling and building loads are not recovered or validated. Smoke layer is qualitative, not a toxicity or visibility forecast.'

def object_material_assignments(folder):
    """Current part assignments shared by the inspector and fire calculations."""
    layout=json.loads((folder/'room-layout.json').read_text())
    manifest=json.loads((folder/'materials/manifest.json').read_text())
    artifact=folder/manifest.get('artifact_dir','materials')
    if not artifact.resolve().is_relative_to(folder.resolve()):raise ValueError('Invalid material artifact path')
    labels=np.load(artifact/'faces.npz')['labels']
    labeled=trimesh.load(artifact/'labeled.glb',force='scene',process=False)
    mapped={}
    for node in labeled.graph.nodes_geometry:
        _,g=labeled.graph[node];indices=np.asarray(labeled.geometry[g].metadata.get('source_face_indices',[]),int)
        material='unknown'
        if len(indices) and np.all((indices>=0)&(indices<len(labels))):
            counts=np.bincount(labels[indices],minlength=len(CLASSES));winner=int(counts.argmax())
            if winner<len(CLASSES) and counts[winner]/len(indices)>=.65:material=CLASSES[winner]
        mapped[node]=material
    groups=[]
    for entity in layout['entities']:
        behavior=estimated_behavior(entity);parts=[]
        for name in entity['parts']:
            material=mapped.get(name,'unknown')
            fallback=behavior.get('material_prior') if behavior else None
            simulation_material=fallback if material=='unknown' and fallback else material
            parts.append({'part':name,'material':material,'combustible':material in FUELS,
                          'simulation_material':simulation_material,'simulation_combustible':simulation_material in FUELS,
                          'material_basis':'estimated category assumption; not observed' if simulation_material!=material else 'current surface assignment'})
        identity=identity_fields(entity)['identity']
        groups.append({'key':entity['key'],'label':identity['primary_label'],'identity_group':identity['group'],
                       'materials':sorted(set(p['material'] for p in parts)),'parts':parts,'estimated_behavior':behavior})
    return {'objects':groups,'basis':'Reviewed video surface appearance' if manifest.get('reference_scene') else 'Current multi-view CV surface labels',
            'limitation':'Surface assignments do not identify concealed layers, coatings or contents. Estimated categories may supply a separate scenario-only material for unknown parts; observed materials are never replaced.',
            'labels_sha256':hashlib.sha256(labels.tobytes()).hexdigest()}


def fire_snapshot(folder,geometries,bodies,scale):
    manifest=json.loads((folder/'materials/manifest.json').read_text())
    if manifest['mesh_sha256']!=mesh_fingerprint(trimesh.load(folder/'mesh.ply',force='mesh',process=False)):raise ValueError('Material geometry changed; relabel before fire')
    artifact=folder/manifest.get('artifact_dir','materials')
    if not artifact.resolve().is_relative_to(folder.resolve()):raise ValueError('Invalid fire material artifact path')
    labels=np.load(artifact/'faces.npz')['labels']
    assignments=object_material_assignments(folder)
    mapped={p['part']:p for obj in assignments['objects'] for p in obj['parts']}
    parts=[]
    for b in bodies:
        meshes=[geometries[name] for name in b['parts']]
        volumes=np.array([m.convex_hull.volume for m in meshes]);fractions=volumes/max(volumes.sum(),1e-12)
        for name,m,fraction in zip(b['parts'],meshes,fractions):
            assignment=mapped.get(name,{})
            observed=assignment.get('material','unknown');material=assignment.get('simulation_material',observed)
            prior=([650,1e7,1e6,.05,1400,200] if material=='paper' else PRIORS.get(material,[1000,1e9,1e6,.2,1000,500]));rho,_,_,k,cp,soft=prior
            mass=b['mass_kg']*fraction if b['dynamic'] else m.convex_hull.volume*rho
            area=float(m.area)
            if b.get('mounting')=='fixed envelope':
                normal=int(np.argmin(m.extents));area=float(np.prod(np.delete(m.extents,normal)))
            skin=min(mass,max(.005,area*.003*rho))
            ignition,energy,hrr,fuel=FUELS.get(material,(None,0,0,0))
            parts.append({'part':name,'body_key':b['key'],'material':material,'observed_material':observed,
                          'material_basis':assignment.get('material_basis','current surface assignment'),
                          'center':m.bounds.mean(0).tolist(),'size':m.extents.tolist(),
                          'ambient_boundary':b.get('mounting')=='fixed envelope',
                          'area_m2':area,'mass_kg':float(max(.005,mass)),'skin_mass_kg':float(max(.005,skin)),
                          'cp':cp,'conductivity':k,'degradation_c':soft,'ignition_c':ignition,
                          'vertical_zones':min(6,max(1,int(np.ceil(m.extents[1]/.4)))) if material=='wood' and m.extents[1]>.7 and b.get('mounting')!='fixed envelope' else 1,
                          'heat_of_combustion':energy,'hrr_w_m2':hrr,'fuel_fraction':fuel,
                          'source':assignment.get('material_basis','current face-label majority')+'; illustrative physical prior'})
    floor=next((p for p in parts if p['part']=='floor.slab'),None)
    height=max((p['center'][1]+p['size'][1]/2 for p in parts),default=0)-(floor['center'][1]+floor['size'][1]/2 if floor else 0)
    volume=floor['size'][0]*floor['size'][2]*max(0,height) if floor else 0
    return {'version':VERSION,'parts':parts,'thermal_resolution':'Up to six vertical zones on tall wooden parts; mass, exposed area and fuel are partitioned, not duplicated. Scorch is an illustrative heat-exposure mark.',
            'room_volume_m3':volume,'labels_sha256':hashlib.sha256(labels.tobytes()).hexdigest(),'manifest_sha256':hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest(),
            'source_sha256':hashlib.sha256(__import__('pathlib').Path(__file__).read_bytes()).hexdigest(),'limitation':LIMITATION}
