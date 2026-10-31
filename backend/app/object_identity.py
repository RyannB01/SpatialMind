"""Keep observed identities separate from optional estimated interpretations.

Presentation is derived for legacy files without editing saved scans. New
structural versions persist the same fields. A detector label is an observation,
not a declaration of human-verified ground truth.
"""
from __future__ import annotations

import copy


def has_established_identity(spec):
    """Only unresolved geometry is eligible for estimation, never labelled CV records."""
    rec=spec.get('recognition') or {}
    if spec.get('confirmed') is True or rec.get('status') in {'confirmed','supported','detected'}:return True
    known=spec.get('label') not in {None,'','unknown','unclassified','unclassified assembly'}
    return bool(known and (spec.get('detected_identity') or spec.get('estimation_origin')=='strong-views' or
                           spec.get('evidence')=='multi-view segmentation projected onto observed 3D faces'))


def retained_recognition(spec,recognition=None):
    """Retain the established name, suppressing hypotheses from older versions."""
    rec=copy.deepcopy(recognition or spec.get('recognition') or {})
    if rec.get('status') in {'confirmed','supported','detected'}:
        rec['alternatives']=[]
        return rec
    label=(spec.get('detected_identity') or {}).get('label',spec['label'])
    return {'status':'confirmed' if spec.get('confirmed') else 'detected','category':label,
            'display_label':label.replace('_',' ').title(),'alternatives':[],
            'basis':'Existing detector label retained; estimation runs only on unlabelled or unclassified objects'}


def identity_fields(entity):
    evidence=entity.get('evidence')
    spec=evidence if isinstance(evidence,dict) else {}
    rec=entity.get('recognition') or spec.get('recognition') or {}
    detection=copy.deepcopy(entity.get('detection') or spec.get('detected_identity'))
    strong=(spec.get('estimation_origin')=='strong-views' or
            spec.get('evidence')=='multi-view segmentation projected onto observed 3D faces')
    if detection is None and strong:
        detection={'label':spec['label'],'confidence':spec.get('confidence'),'views':spec.get('views',[]),
                   'source_instance_id':spec.get('source_instance_id'),'basis':'Original strong multi-view detector observation'}
    confirmed=entity.get('confirmed') is True or spec.get('confirmed') is True or rec.get('status')=='confirmed'
    if confirmed:group='confirmed'
    elif detection is not None or rec.get('status') in {'supported','detected'}:group='detected'
    elif rec.get('status')=='tentative':group='estimated'
    elif rec:group='unclassified'
    else:group='structure'
    primary=entity['label']
    if detection is not None and not confirmed:
        number=spec.get('display_index')
        if number is None:
            suffix=entity['key'].rsplit('_',1)[-1]
            if suffix.isdigit():number=int(suffix)
        # Preserve the detector's original class; the estimate never supplies
        # this name, even when it has a larger score or a different category.
        primary=detection['label'].replace('_',' ').title()+(f' {number}' if number is not None else '')
    estimate=copy.deepcopy(rec) if group=='estimated' and rec.get('status')=='tentative' else None
    return {'identity':{'group':group,'primary_label':primary,
                        'classification_supported':rec.get('status') in {'supported','confirmed'},
                        'human_confirmed':confirmed},
            'detection':detection,'estimation':estimate}


def present_layout(layout):
    """Return a view with distinct records, leaving the saved layout untouched."""
    if layout is None:return None
    result=copy.deepcopy(layout)
    if result.get('generator'):
        result['limitation']=result.get('limitation','').replace(
            'unknown materials have no assigned fuel',
            'unknown materials receive fuel only through disclosed estimated-category scenario assumptions')
        if isinstance(result.get('refinement'),dict):
            result['refinement']['limitation']=result['refinement'].get('limitation','').replace(
                'Geometry-only estimates stay fixed reference obstacles.',
                'Usable estimated categories receive separately disclosed scenario behaviour; unresolved objects stay fixed.')
    from .estimated_behavior import estimated_behavior
    for entity in result['entities']:
        entity.update(identity_fields(entity))
        entity['label']=entity['identity']['primary_label']
        if entity['identity']['group'] in {'confirmed','detected'}:
            spec=entity.get('evidence') if isinstance(entity.get('evidence'),dict) else {}
            spec={**spec,'label':(entity.get('detection') or {}).get('label',entity['label'])}
            entity['recognition']=retained_recognition(spec,entity.get('recognition'))
        entity['estimated_behavior']=estimated_behavior(entity)
    return result
