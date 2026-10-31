"""Standard-library pose interpolation shared with the isolated Gazebo player."""
import math


def slerp(a,b,t):
    dot=sum(x*y for x,y in zip(a,b))
    if dot<0:b=[-v for v in b];dot=-dot
    dot=max(-1.,min(1.,dot))
    if dot>.9995:q=[x+(y-x)*t for x,y in zip(a,b)]
    else:
        theta=math.acos(dot);s=math.sin(theta)
        q=[(math.sin((1-t)*theta)*x+math.sin(t*theta)*y)/s for x,y in zip(a,b)]
    length=math.sqrt(sum(v*v for v in q));return [v/length for v in q]


def interpolate_frame(a,b,time):
    fraction=max(0.,min(1.,(time-a['time_s'])/max(1e-12,b['time_s']-a['time_s'])))
    # Discrete births/fracture/material variants change only at their recorded
    # boundary, never cross-fade intact and broken objects into a false overlap.
    if fraction>=1:return b['poses']
    result={}
    for name,pose in a['poses'].items():
        other=b['poses'].get(name)
        result[name]=pose if other is None else [*[x+(y-x)*fraction for x,y in zip(pose[:3],other[:3])],*slerp(pose[3:],other[3:],fraction)]
    return result
