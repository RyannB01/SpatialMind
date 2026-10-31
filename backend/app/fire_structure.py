"""Prepare reference thermal failure candidates from the saved geometry, never scene IDs."""
import copy
import numpy as np
from .wall_failure import debris
from .wall_cracks import WALL_PRIORS
from .physics import PRIORS

LIMITATION=('Temperature-dependent residual capacity with assumed restraint, material curves and cold gravity utilization. '
            'Surface labels do not identify reinforcement, fasteners, concealed substrates or imposed building loads. '
            'Wall failure releases exact-volume reference prisms with a thermal bow; fixed assemblies release under '
            'thermal capacity or support loss. No validated building fire resistance, spalling or progressive building collapse prediction.')


def thermal_release_scene(snapshot,params):
    scene=copy.deepcopy(snapshot);panels={p['part']:p for p in snapshot['wall_panels']};bodies=[]
    materials=snapshot.get('part_materials',{})
    for body in scene['bodies']:
        if body['dynamic'] or body['key']=='floor':bodies.append(body);continue
        wall_parts=[name for name in body['parts'] if name in panels]
        if wall_parts and params.get('wall_failure',True):
            for collider in body['colliders']:
                panel=panels[collider['part']];material=panel['material']
                if material not in WALL_PRIORS:bodies.append({**body,'key':panel['part'],'parts':[panel['part']],
                                                              'colliders':[collider]});continue
                center=np.asarray(panel['center']);offset=np.asarray(body['center'])-center
                parent={**body,'key':panel['part'],'parts':[panel['part']],'center':center.tolist(),'size':panel['size'],
                        'colliders':[{**collider,'vertices':(np.asarray(collider['vertices']).reshape(-1,3)+offset).ravel().tolist()}]}
                normal=int(np.argmin(panel['size']));height=panel['size'][1];thickness=panel['size'][normal]
                modulus,strength,_=WALL_PRIORS[material]
                parent['fire_release']={'kind':'wall','material':material,'normal_axis':normal,
                    'height_m':height,'thickness_m':thickness,'young_pa':modulus,
                    'strength_pa':strength*params.get('wall_tensile_strength_pa',5e5)/5e5,
                    'restraint_ratio':params.get('fire_restraint_ratio',.1),'expansion_1_k':12e-6,
                    'density_kg_m3':PRIORS[material][0],'basis':panel.get('material_basis','surface label reference'),
                    'bow_sign':-float(np.sign(center[normal]) or 1)}
                bottom=center[1]-height/2;along=0 if normal==2 else 2
                lower=[]
                for other in panels.values():
                    if other['part']==panel['part'] or other['part'].split('.')[1]!=panel['part'].split('.')[1]:continue
                    oc,os=np.asarray(other['center']),np.asarray(other['size'])
                    if oc[1]-os[1]/2<bottom-1e-5 and oc[1]+os[1]/2>=bottom-1e-5 and abs(oc[along]-center[along])<=(os[along]+panel['size'][along])/2+1e-5:
                        lower.append(other['part'])
                parent['fire_release'].update(support_parts=lower,support_mode='all')
                parent['fire_fragments']=debris(panel,body,params.get('wall_debris_span_m',.85))
                bodies.append(parent)
            continue
        # A fixed assembly can fail itself or lose its wall attachment. Floor slabs
        # are never assigned an unsupported load-bearing building model.
        supported=body.get('wall_support')
        opening=any(name.startswith(('window.','door.')) for name in body['parts'])
        if not supported and not opening:bodies.append(body);continue
        mass=body['mass_kg'] or sum(c['volume_m3']*PRIORS.get(materials.get(c['part']),[1500])[0] for c in body['colliders'])
        released={**body,'key':body['key']+'::thermal-released','dynamic':True,'mass_kg':mass,
                  'released_from':body['key'],'mounting':'thermal capacity or support failure'}
        facades={name.split('.')[1] if name.startswith('window.') else 'front' for name in body['parts'] if name.startswith(('window.','door.'))}
        parent={**body,'fire_release':{'kind':'assembly','cold_utilization':params.get('fire_cold_utilization',.25),
                    'support_part':supported['part'] if supported else None,
                    'support_parts':[name for name in panels if name.split('.')[1] in facades]},'fire_fragments':[released]}
        bodies.append(parent)
    scene['bodies']=bodies
    count=sum(len(b.get('fire_fragments',[])) for b in bodies)
    if count>400:raise ValueError('Thermal wall release exceeds 400-piece reference budget')
    return scene
