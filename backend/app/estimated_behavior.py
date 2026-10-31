"""Scenario-only class assumptions for unresolved objects with a usable estimate.

These do not edit recognition, observed materials, geometry, or saved physics.
"""
from __future__ import annotations

import numpy as np

VERSION='estimated-behavior-v1'
# kg, bulk density kg/m3 for displacement, heat capacity, optional unknown-material fallback.
PROFILES={
    'bed':(55,600,1300,'fabric'), 'couch':(35,500,1300,'fabric'),
    'seating':(20,600,1300,'fabric'), 'chair':(5,700,1500,None),
    'table':(12,600,1300,'wood'), 'storage unit':(35,600,1300,'wood'),
    'shelf':(4,600,1300,'wood'), 'raised surface':(4,600,1300,None),
    'upright panel':(8,800,1000,None), 'upright assembly':(15,800,1000,None),
    'suitcase':(3,1100,1500,'plastic'), 'backpack':(3,1100,1400,'fabric'),
    'book':(.5,650,1400,'paper'), 'laptop':(2,2000,900,None),
    'tv':(8,2000,900,None), 'bottle':(.3,1100,2000,'plastic'),
    'container':(.5,1100,1500,None), 'towel':(.3,1200,1400,'fabric'),
    'pillow':(1,300,1400,'fabric'), 'mirror':(5,2500,800,'glass'),
    'wall fixture':(1,1800,1000,None),
}
ALIASES={'dining table':'table','desk':'table','cupboard':'storage unit',
         'media/storage unit':'storage unit','cabinet':'storage unit',
         'television':'tv','toiletries':'bottle'}


def estimated_behavior(entity,size=None):
    """Never use alternatives, a key prefix, or an estimate on an established identity."""
    from .object_identity import identity_fields
    fields=identity_fields(entity)
    if fields['identity']['group']!='estimated':return None
    rec=fields['estimation'];category=rec.get('category','').lower()
    score=rec.get('score')
    if score is not None and (not np.isfinite(score) or score<.4):return None
    category=ALIASES.get(category,category)
    if category not in PROFILES:return None
    if size is None:
        bounds=np.asarray(entity.get('observed_bounds',[]),float)
        if bounds.shape!=(2,3):return None
        size=bounds[1]-bounds[0]
    size=np.asarray(size,float)
    if size.shape!=(3,) or not np.isfinite(size).all() or np.any(size<=0):return None
    mass,density,cp,material=PROFILES[category]
    observed=set(entity.get('materials',[]))
    # A uniform observed material also constrains displacement/heat capacity.
    # Mixed/partial assignments do not establish a bulk composition.
    known_material=next(iter(observed)) if len(observed)==1 and 'unknown' not in observed else None
    if known_material:
        from .physics import PRIORS
        if known_material in PRIORS:density,cp=PRIORS[known_material][0],PRIORS[known_material][4]
    volume=float(np.prod(size))
    # Do not fit a full-size furniture mass into a tiny partial observation.
    mass=float(np.clip(min(mass,volume*density),.005,1000))
    displacement=min(mass/density,volume*.85)
    water_category=category
    if category in {'book','towel','backpack'} and known_material in {'metal','glass','plastic','concrete','stone','tile','brick'}:
        water_category=None
    return {'version':VERSION,'category':category,'water_category':water_category,'identity_status':'estimated',
            'material_prior':material,
            'physics':{'dynamic':category!='wall fixture','mass_kg':mass,'displaced_volume_m3':displacement,
                       'heat_capacity_j_kg_k':cp,
                       'break_impulse_ns':{'bed':40.,'couch':35.,'table':12.,'storage unit':20.,'laptop':3.}.get(category,0.),
                       'mounting':'assumed wall attachment for estimated fixture' if category=='wall fixture' else 'assumed free estimated object; attachment unverified',
                       'source':'estimated category scenario prior; not measured'},
            'basis':f'Scenario assumptions for estimated {category}; observed material takes precedence',
            'limitation':'Mass, contents, mounting and material fallback are assumptions. Existing parts may separate; a single observed surface has no invented internal fractures.'}
