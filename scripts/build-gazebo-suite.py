"""Build all three Gazebo hazard missions from one unchanged structured export."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.gazebo_scenarios import PRESETS
from backend.app.gazebo_aftermath import mission_source
from backend.app.gazebo_mission import build_mission,save


def build(source,output,severity='strong',factor=1.,playback_seconds=40):
    source,output=source.resolve(),output.resolve()
    if source==output or source.is_relative_to(output) or output.is_relative_to(source):raise ValueError('Suite output must be separate from the source export')
    if (output/'suite.json').exists():raise ValueError('Choose a new suite output folder; existing suites are not overwritten')
    output.mkdir(parents=True,exist_ok=True)
    original=source;source=mission_source(source,output)
    suite={'schema':'spatialmind-gazebo-suite/v1','source':str(original),'severity':severity,'ready':False,
           'horizontal_factor':factor,'missions':{},'basis':'Reference presets, not measured local disaster predictions'}
    save(output/'suite.json',suite)
    for hazard in ['earthquake','fire','flood']:
        folder=output/hazard;folder.mkdir(exist_ok=True)
        save(folder/'build-status.json',{'ready':False,'state':'building'})
        try:
            print('BUILD '+hazard,flush=True)
            spec=build_mission(source,folder,factor=factor,hazard=hazard,settle_s=30,
                               playback_seconds=playback_seconds,**PRESETS[severity][hazard])
            save(folder/'build-status.json',{'ready':True,'state':'ready'})
            suite['missions'][hazard]={'ready':True,'folder':hazard,'parts':spec['aftermath_parts'],'playback':spec['playback'],
                                       'parameters':spec['scenario']['parameters']}
        except Exception as exc:
            save(folder/'build-status.json',{'ready':False,'state':'failed','error':str(exc)})
            suite['missions'][hazard]={'ready':False,'folder':hazard,'error':str(exc)}
            print(hazard+' failed: '+str(exc),flush=True)
        save(output/'suite.json',suite)
    suite['ready']=all(m['ready'] for m in suite['missions'].values());save(output/'suite.json',suite)
    return suite


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--severity',choices=list(PRESETS),default='strong');p.add_argument('--horizontal-factor',type=float,default=1.)
    p.add_argument('--playback-seconds',type=float,default=40)
    args=p.parse_args();result=build(args.source,args.output,args.severity,args.horizontal_factor,args.playback_seconds)
    print(json.dumps(result,indent=2));raise SystemExit(0 if result['ready'] else 1)
