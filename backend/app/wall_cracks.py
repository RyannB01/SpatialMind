"""Stress-guided traces on plane-stress walls with explicit openings."""
import math
import numpy as np
from scipy import sparse
from .solid_fem import Newmark
from .wall_membrane import solve_wall, trace_crack
VERSION='wall-membrane-reference-v3'
LIMITATION='Linear in-plane 2D wall reference with proxy openings, material-dependent illustrative stiffness/strength, 0.2 Poisson ratio, assumed story period and 8% damping. Surface appearance does not establish concealed wall construction. Surface traces only; no stiffness degradation, debris, collider cutting or validated building fracture. Unknown and mixed walls are omitted.'
# Young modulus, tensile strength, surface appearance. These are scenario priors.
WALL_PRIORS={'plaster':(2e9,5e5,'brittle'),'drywall':(2e9,3.5e5,'seam'),
             'concrete':(25e9,2e6,'brittle'),'wood':(8e9,8e6,'split'),
             'metal':(200e9,200e6,'ductile'),'glass':(70e9,30e6,'brittle')}

def compute_cracks(panels,params,times,meters_per_unit):
    times=np.asarray(times,float)
    empty={'paths':[],'frames':[[] for _ in times],'events':[], 'stress_pa':np.zeros((len(times),0)), 'growth':np.zeros((len(times),0)), 'version':VERSION,'limitation':LIMITATION}
    if not params.get('wall_cracking',True) or params['hazard']!='earthquake' or not panels:return empty
    strength_factor=params.get('wall_tensile_strength_pa',500000.)/500000.
    ticks=np.linspace(0,params['duration_s'],max(2,math.ceil(params['duration_s']*120)+1))
    omega=2*np.pi/params.get('wall_story_period_s',.1)
    stepper=Newmark(sparse.csr_matrix([[omega**2]]),np.ones(1),np.zeros(1,bool),ticks[1],2*.08*omega)
    drift=np.zeros(len(ticks))
    for i,t in enumerate(ticks[1:],1):
        drift[i]=stepper.step(np.array([-params['acceleration_g']*9.80665*np.sin(2*np.pi*params['frequency_hz']*t)]))[0]
    paths=[];stresses=[];growth=[];events=[];facades={}
    for panel in panels:facades.setdefault('.'.join(panel['part'].split('.')[:2]),[]).append(panel)
    for facade,patches in facades.items():
        materials={p.get('material','unknown') for p in patches}
        if len(materials)!=1:continue
        material=next(iter(materials))
        if material not in WALL_PRIORS:continue
        modulus,reference_strength,style=WALL_PRIORS[material]
        # Ductile metal panels do not receive brittle wall fracture marks.
        if style=='ductile':continue
        strength=reference_strength*strength_factor
        wall=solve_wall(patches,young=modulus)
        if wall['along']!=0:continue
        for sign in (1,-1):
            coefficients=np.maximum(0,wall['eigen'][:,1] if sign>0 else -wall['eigen'][:,0])
            signed=np.maximum(0,sign*drift);peak=np.maximum.accumulate(signed)
            for seed in wall['corners']:
                incident=np.flatnonzero(np.any(wall['triangles']==seed,axis=1));candidates=[]
                for triangle in incident:
                    points,owners=trace_crack(wall,seed,int(triangle),sign)
                    if len(points)>1:candidates.append((np.linalg.norm(np.diff(points,axis=0),axis=1).sum(),points,owners))
                if not candidates:continue
                length,points,owners=max(candidates,key=lambda c:(coefficients[c[2][0]],c[0]))
                if length<.12:continue
                local=coefficients[owners];lengths=np.linalg.norm(np.diff(points,axis=0),axis=1)
                demand=peak[:,None]*local[None,:]
                connected=np.logical_and.accumulate(demand>strength,axis=1)
                progress=connected@lengths/length
                distance=np.r_[0,np.cumsum(lengths)];samples=np.linspace(0,length,41)
                xy=np.column_stack([np.interp(samples,distance,points[:,axis]) for axis in (0,1)])
                xyz=np.zeros((len(xy),3));xyz[:,wall['along']]=xy[:,0];xyz[:,1]=xy[:,1];xyz[:,wall['normal']]=wall['plane']
                crack_id=f'{facade}:{seed}:{sign}'
                paths.append({'id':crack_id,'part':facade,'material':material,'style':style,'points':(xyz/meters_per_unit).tolist(),'strength_pa':strength,'height_m':float(np.ptp(wall['nodes'][:,1])),'modulus_pa':modulus})
                stresses.append(np.interp(times,ticks,peak*local[0]));growth.append(np.interp(times,ticks,progress))
                crossed=np.flatnonzero(signed*local[0]>strength)
                if len(crossed):events.append({'wall':facade,'crack':crack_id,'time_s':float(ticks[crossed[0]]),'stress_pa':float(signed[crossed[0]]*local[0]),'threshold_pa':strength})
    stress=np.array(stresses).T if stresses else empty['stress_pa'];damage=np.array(growth).T if growth else empty['growth']
    frames=[[{'id':path['id'],'progress':float(damage[step,i]),'stress_pa':float(stress[step,i]),'opening_m':float(max(0,stress[step,i]-path['strength_pa'])/path['modulus_pa']*path['height_m'])} for i,path in enumerate(paths) if damage[step,i]>0] for step in range(len(times))]
    return {'paths':paths,'frames':frames,'events':sorted(events,key=lambda e:e['time_s']),'stress_pa':stress,'growth':damage,'version':VERSION,'limitation':LIMITATION}
