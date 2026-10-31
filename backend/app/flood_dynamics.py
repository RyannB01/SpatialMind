"""Explicit water-content and wall-load reference assumptions, not inferred sealing."""
import math
import numpy as np
from .wall_cracks import WALL_PRIORS

VERSION='flood-reference-v2'
LIMITATION=('Prescribed inside/outside water levels and uniform current, selected by the original room footprint, not fluid CFD. Surrounding flat ground is assumed and sized for current travel plus buffer. Bottle sealing, '
            'backpack trapped air, towel wetting and release forces are reference assumptions. '
            'Wall loading uses inside-minus-outside hydrostatic pressure plus normal current '
            'drag on simply supported vertical strips; concealed reinforcement and joints are unknown. '
            'Gypsum/plaster wet-strength loss and wooden object absorption use disclosed reference time scales, not measured material tests. '
            'Water levels/current remain prescribed after walls fail; no drainage, waves, erosion or foundation scour.')


def wet_capacity(panel,params,times):
    """Integrate immersion of a panel over the prescribed linear flood hydrograph."""
    times=np.asarray(times,float);height=panel['size'][1]
    reference=params.get('water_reference_y_m') or 0
    bottom=panel['center'][1]-height/2-reference;top=bottom+height
    slope=max(params['water_level_m'],params.get('flood_outside_level_m',0))/params['duration_s']
    if slope>0:
        primitive=lambda t:(np.maximum(slope*t-bottom,0)**2-np.maximum(slope*t-top,0)**2)/(2*slope*height)
        exposure=np.maximum(0,primitive(times)-primitive(0))
    else:exposure=times*np.clip(-bottom/height,0,1)
    saturation=1-np.exp(-exposure/params.get('flood_wetting_time_s',600.))
    # These coefficients describe a homogeneous reference panel, not an unseen
    # masonry substrate behind a plaster surface label. No instant rust/rot.
    loss={'drywall':.8,'plaster':.6}.get(panel.get('material'),0) if params.get('flood_wet_strength',True) else 0
    return {'wet_exposure_s':exposure,'saturation':saturation,'residual_strength_ratio':1-loss*saturation}


def profile(entity,part,volume,hull_volume,bounds_volume):
    """Dry mass is separate; effective displacement includes temporary trapped air."""
    if entity in {'toiletries','bottle'}:
        return float(hull_volume), {'solid_volume_m3':float(hull_volume),'trapped_air_m3':0,
            'air_leak_time_s':90.,'water_absorption_kg':0.,'wetting_time_s':45.,
            'description':'Assumed closed bottle; full outer hull displaces water. Contents/sealing are unmeasured.'}
    if entity in {'backpack','suitcase'}:
        solid=min(.0003,bounds_volume*.05);air=min(.006,max(0,bounds_volume-solid))
        return solid+air, {'solid_volume_m3':solid,'trapped_air_m3':air,'air_leak_time_s':90.,
            'water_absorption_kg':1.5,'wetting_time_s':45.,
            'description':'Reference 6 L trapped air, 90 s leak time, up to 1.5 kg absorbed water; may float then sink.'}
    if entity=='book':
        solid=min(volume,bounds_volume*.85)
        return solid, {'solid_volume_m3':solid,'trapped_air_m3':0.,'air_leak_time_s':90.,
            'water_absorption_kg':1.,'wetting_time_s':30.,
            'description':'Estimated paper book: up to 1 kg reference water uptake over 30 s; sealing and contents are unknown.'}
    if part=='towel.cloth':
        solid=min(.0002,bounds_volume*.05);air=min(.002,max(0,bounds_volume-solid))
        return solid+air, {'solid_volume_m3':solid,'trapped_air_m3':air,'air_leak_time_s':12.,
            'water_absorption_kg':.9,'wetting_time_s':20.,
            'description':'Loose draped cloth: temporary trapped air leaks over 12 s; up to 0.9 kg water uptake. Rail stays attached.'}
    return volume,None


def failure_plan(panels,params):
    """120 Hz prescribed demand; each rectangular patch is a vertical beam strip."""
    if not params.get('wall_failure',True):return {}
    ticks=np.linspace(0,params['duration_s'],math.ceil(params['duration_s']*120)+1)
    fraction=ticks/params['duration_s'];reference=params.get('water_reference_y_m') or 0
    inside=reference+params['water_level_m']*fraction
    outside=reference+params.get('flood_outside_level_m',0)*fraction
    angle=math.radians(params.get('flood_flow_direction_deg',0))
    velocity=np.array([math.cos(angle),0,math.sin(angle)])*params.get('flood_flow_speed_m_s',0)
    result={}
    for panel in panels:
        material=panel.get('material','unknown')
        if material not in WALL_PRIORS or material in {'wood','metal'}:continue
        size=np.asarray(panel['size']);normal=int(np.argmin(size));height=size[1]
        if normal==1:continue
        y=np.linspace(0,height,65);world_y=panel['center'][1]-height/2+y
        pressure=1000*9.80665*(np.maximum(0,inside[:,None]-world_y)-np.maximum(0,outside[:,None]-world_y))
        # Current acts in its normal direction; signs follow the outward room face.
        outward=np.sign(panel['center'][normal]) or 1
        dynamic=.5*1000*velocity[normal]*abs(velocity[normal])*outward
        pressure+=dynamic*(inside[:,None]>world_y)
        # Simply supported strip: reaction and integrated distributed-load moment.
        dy=height/64
        integral=np.cumsum((pressure[:,1:]+pressure[:,:-1])*.5*dy,axis=1)
        first=np.cumsum((pressure[:,1:]*y[1:]+pressure[:,:-1]*y[:-1])*.5*dy,axis=1)
        reaction=(height*integral[:,-1]-first[:,-1])/height
        moment=reaction[:,None]*y[1:]-(y[1:]*integral-first)
        demand=6*np.max(np.abs(moment),axis=1)/size[normal]**2
        dry_strength=WALL_PRIORS[material][1]*params.get('wall_tensile_strength_pa',5e5)/5e5
        wet=wet_capacity(panel,params,ticks);strength=dry_strength*wet['residual_strength_ratio']
        hits=np.flatnonzero(demand>strength)
        if len(hits):
            i=int(hits[0]);result[panel['part']]={'time_s':float(ticks[i]),'stress_pa':float(demand[i]),
                'threshold_pa':float(strength[i]),'dry_strength_pa':dry_strength,
                **{name:float(values[i]) for name,values in wet.items()},
                'material':material,'mode':'flood pressure / wet-capacity vertical strip bending',
                'cause':'flood wall failure','normal_axis':normal,'pressure_sign':float(np.sign(pressure[i].sum())*outward),
                'net_force_n':float(abs(integral[i,-1])*size[0 if normal==2 else 2])}
    # A lintel over an opening cannot remain suspended after both adjoining
    # lower supports disappear. This is a stated connection dependency, not FEM.
    for _ in panels:
        changed=False
        for panel in panels:
            if panel['part'] in result or panel.get('material') not in WALL_PRIORS or panel.get('material') in {'wood','metal'}:continue
            normal=int(np.argmin(panel['size']));along=0 if normal==2 else 2
            bottom=panel['center'][1]-panel['size'][1]/2
            supports=[]
            for other in panels:
                if other is panel or other['part'].split('.')[1]!=panel['part'].split('.')[1]:continue
                low=other['center'][1]-other['size'][1]/2;high=other['center'][1]+other['size'][1]/2
                touching=abs(other['center'][along]-panel['center'][along])<=(other['size'][along]+panel['size'][along])/2+1e-5
                if low<bottom-1e-5 and high>=bottom-1e-5 and touching:supports.append(other['part'])
            if supports and all(key in result for key in supports):
                release=max((result[key] for key in supports),key=lambda r:r['time_s'])
                result[panel['part']]={**release,'mode':'flood loss of adjoining lower wall supports'};changed=True
        if not changed:break
    return result
