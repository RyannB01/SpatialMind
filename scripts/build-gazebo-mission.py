"""Build an enlarged reference room and robot rescue mission from saved geometry."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.gazebo_mission import build_mission

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--horizontal-factor',type=float,default=1.,help='Preserve exported dimensions by default; 2 doubles room width/length')
    parser.add_argument('--hazard',choices=['earthquake','fire','flood'],default='earthquake')
    parser.add_argument('--severity',choices=['mild','moderate','strong'],help='Reference preset; explicit hazard inputs take precedence')
    parser.add_argument('--duration-s',type=float)
    parser.add_argument('--heat-power-w',type=float,default=1000000)
    parser.add_argument('--fire-restraint-ratio',type=float,default=.1)
    parser.add_argument('--fire-cold-utilization',type=float,default=.25)
    parser.add_argument('--water-level-m',type=float,default=1.)
    parser.add_argument('--outside-water-level-m',type=float,help='Defaults to the inside water level; different levels produce pressure differences')
    parser.add_argument('--flow-speed-m-s',type=float,default=.6)
    parser.add_argument('--flow-direction-deg',type=float,default=0.)
    parser.add_argument('--settle-s',type=float,default=12.)
    parser.add_argument('--require-wall-detour',action='store_true',help='Require actual wall debris to obstruct the original route')
    parser.add_argument('--no-playback',action='store_true',help='Build an aftermath-only legacy mission')
    parser.add_argument('--playback-seconds',type=float,default=40.)
    parser.add_argument('--acceleration-g',type=float,default=.8)
    parser.add_argument('--aftermath',type=Path,help='Reuse a saved run made for this enlarged source')
    parser.add_argument('--wall-debris-span-m',type=float,default=2.8,help='Reference fracture span; larger slabs retain wall-sized obstacles')
    args=parser.parse_args()
    if args.severity:
        from backend.app.gazebo_scenarios import PRESETS
        explicit={s.split('=')[0] for s in sys.argv[1:] if s.startswith('--')}
        mapping={'acceleration':('acceleration_g','--acceleration-g'),'duration':('duration_s','--duration-s'),
                 'heat_power':('heat_power_w','--heat-power-w'),'water_level':('water_level_m','--water-level-m'),
                 'outside_water_level':('outside_water_level_m','--outside-water-level-m'),'flow_speed':('flow_speed_m_s','--flow-speed-m-s')}
        for key,value in PRESETS[args.severity][args.hazard].items():
            attr,flag=mapping[key]
            if flag not in explicit:setattr(args,attr,value)
    args.output.mkdir(parents=True,exist_ok=True);status=args.output/'build-status.json'
    status.write_text(json.dumps({'ready':False,'state':'building'}))
    try:
        if not 1<=args.settle_s<=120:raise ValueError('--settle-s must be between 1 and 120 seconds')
        result=build_mission(args.source,args.output,args.horizontal_factor,args.acceleration_g,args.aftermath,args.wall_debris_span_m,
                             hazard=args.hazard,duration=args.duration_s,heat_power=args.heat_power_w,water_level=args.water_level_m,
                             flow_speed=args.flow_speed_m_s,settle_s=args.settle_s,require_wall_detour=args.require_wall_detour,
                             outside_water_level=args.outside_water_level_m,flow_direction=args.flow_direction_deg,
                             fire_restraint=args.fire_restraint_ratio,fire_utilization=args.fire_cold_utilization,
                             playback=not args.no_playback,playback_seconds=args.playback_seconds)
    except Exception as exc:
        status.write_text(json.dumps({'ready':False,'state':'failed','error':str(exc)}));raise
    status.write_text(json.dumps({'ready':True,'state':'ready'}))
    print(json.dumps(result,indent=2))
