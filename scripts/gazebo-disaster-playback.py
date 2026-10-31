"""Isolated transport client: play recorded hazard poses, then restore collisions."""
import argparse
import bisect
import json
import math
from pathlib import Path
from xml.etree import ElementTree as E
import signal
import shutil
import subprocess
import sys
import time
import tempfile
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.gazebo_replay_math import interpolate_frame
from gz.transport import Node
from gz.msgs.boolean_pb2 import Boolean
from gz.msgs.empty_pb2 import Empty
from gz.msgs.entity_pb2 import Entity
from gz.msgs.entity_factory_v_pb2 import EntityFactory_V
from gz.msgs.pose_v_pb2 import Pose_V
from gz.msgs.scene_pb2 import Scene


def observe(folder):
    """Keep transport callbacks in a separate process from synchronous requests."""
    node=Node();poses={};dirty=False
    def update(message):
        nonlocal dirty
        now=time.monotonic()
        for p in message.pose:
            if p.name.startswith('evt_'):
                poses[p.name]={'time':now,'pose':[p.position.x,p.position.y,p.position.z,
                    p.orientation.x,p.orientation.y,p.orientation.z,p.orientation.w]};dirty=True
    node.subscribe(Pose_V,'/world/rescue_room/pose/info',update)
    while True:
        if dirty:
            dirty=False;temporary=folder/'playback-feedback.tmp'
            temporary.write_text(json.dumps(dict(poses)));temporary.replace(folder/'playback-feedback.json')
        time.sleep(.03)


def play(folder,cache):
    spec=json.loads((folder/'playback.json').read_text());node=Node();active=set();trace=[];checks=[];complete=False
    def request(service,message,response=Boolean,boolean=True):
        ok,reply=node.request('/world/rescue_room/'+service,message,type(message),response,10000)
        if not ok:raise RuntimeError('Gazebo playback request failed: '+service)
        if boolean and hasattr(reply,'data') and not reply.data:raise RuntimeError('Gazebo playback request rejected: '+service)
        return reply
    def pose(message,values):
        message.position.x,message.position.y,message.position.z=values[:3]
        message.orientation.x,message.orientation.y,message.orientation.z,message.orientation.w=values[3:]
    def create(items):
        if not items:return
        def asset(path):return cache/path if path.startswith('playback-') else folder/path
        expected={E.parse(asset(path)).getroot().find('model').get('name') for path,_ in items}
        for offset in range(0,len(items),32):
            message=EntityFactory_V()
            for path,values in items[offset:offset+32]:
                item=message.data.add();item.sdf_filename=str(asset(path));item.allow_renaming=False
                if values:pose(item.pose,values)
            # Gazebo's blocking handler has a fixed short execution deadline.
            # Queue larger visual batches and verify the actual scene inventory.
            request('create_multiple',message)
        deadline=time.monotonic()+120
        last_loaded=-1
        while True:
            names=set(inventory());missing=expected-names
            if not missing:break
            if len(expected)>32 and len(expected)-len(missing)!=last_loaded:
                last_loaded=len(expected)-len(missing);write('loading',loaded=last_loaded,total=len(expected))
            if time.monotonic()>deadline:
                (folder/'playback-create-error.json').write_text(json.dumps({'missing':sorted(missing),'observed':sorted(names)}))
                raise RuntimeError(f'Gazebo did not finish creating {len(missing)} replay models; see playback-create-error.json')
            time.sleep(.1)
    def remove(names):
        for name in names:
            message=Entity(name=name,type=Entity.MODEL);request('remove',message,boolean=False)
    def inventory():return {m.name:m for m in request('scene/info',Empty(),Scene).model}
    def write(state,**extra):
        status={'state':state,'hazard':spec['hazard'],**extra};temporary=folder/'playback-status.tmp'
        temporary.write_text(json.dumps(status));temporary.replace(folder/'playback-status.json')
    try:
        create([(spec['floor_sdf'],None)])
        write('loading')
        frames=spec['frames'];times=[f['display_s'] for f in frames]
        hidden=[0,0,-1000,0,0,0,1]
        # Load variants once, outside the camera, so fractures do not stall
        # playback while SDF files and meshes are read from the host filesystem.
        create([(d['sdf'],hidden) for d in spec['definitions'].values()])
        remove(['intact_room'])
        start=time.monotonic();last_write=-1.;last_check=-1.;index=0
        while True:
            elapsed=min(spec['duration_display_s'],time.monotonic()-start)
            index=max(0,min(len(frames)-2,bisect.bisect_right(times,elapsed)-1))
            a,b=frames[index:index+2]
            poses={name:list(values) for name,values in interpolate_frame(
                {**a,'time_s':a['display_s']},{**b,'time_s':b['display_s']},elapsed).items()}
            for name,values in poses.items():
                if spec['definitions'][name]['role']=='schematic heat release':
                    # Qualitative flicker follows the saved heat source; it does
                    # not add fuel or change the computed material response.
                    phase=int(name[-6:],16)*.001
                    values[2]+=.015*math.sin(elapsed*13+phase)
                    angle=.12*math.sin(elapsed*8+phase)
                    values[3:]=[0,0,math.sin(angle/2),math.cos(angle/2)]
            desired=set(poses);updates={**{name:hidden for name in active-desired},**poses};active=desired
            message=Pose_V()
            for name,values in updates.items():
                if not name.startswith('evt_'):raise RuntimeError('Replay attempted to move a mission entity')
                item=message.pose.add();item.name=name;pose(item,values)
            sent=time.monotonic();request('set_pose_vector',message)
            fraction=max(0,min(1,(elapsed-a['display_s'])/max(1e-12,b['display_s']-a['display_s'])))
            model_time=a['time_s']+(b['time_s']-a['time_s'])*fraction
            trace.append({'display_s':elapsed,'model_time_s':model_time,'entities':len(active),'phase':a['phase']})
            if elapsed-last_check>2 and active:
                # Confirm a moving surface's actual Gazebo pose, not merely RPC acceptance.
                candidates=[n for n in active if spec['definitions'][n]['role']=='surface' and math.dist(poses[n][:3],[0,0,0])>.01]
                if candidates:
                    name=sorted(candidates)[int(elapsed)%len(candidates)];observed=None;error=math.inf;rotation_error=math.inf
                    for _ in range(80):
                        feedback=cache/'playback-feedback.json'
                        try:actual=json.loads(feedback.read_text()).get(name)
                        except (OSError,json.JSONDecodeError):actual=None
                        if actual and actual['time']>=sent-.03:
                            observed=actual['pose'][:3];error=math.dist(observed,poses[name][:3])
                            rotation_error=2*math.acos(min(1,abs(sum(a*b for a,b in zip(actual['pose'][3:],poses[name][3:])))))
                            if error<.025 and rotation_error<.08:break
                        time.sleep(.03)
                    if error>=.025 or rotation_error>=.08:raise RuntimeError(f'Gazebo replay pose did not apply: {name} ({error:.3f} m, {rotation_error:.3f} rad)')
                    checks.append({'entity':name,'expected':poses[name][:3],'observed':observed,'error_m':error,
                                   'orientation_error_rad':rotation_error})
                last_check=elapsed
            if elapsed-last_write>.5:
                write('playing',display_s=elapsed,model_time_s=model_time,phase=a['phase'],entities=len(active));last_write=elapsed
            if elapsed>=spec['duration_display_s']:break
            time.sleep(.06)
        complete=True
    finally:
        # Install all physical collision meshes before releasing the temporary floor.
        create([('aftermath.sdf',None)])
        remove(set(spec['definitions'])|{'event_floor','intact_room'})
        deadline=time.monotonic()+12
        while True:
            names=inventory()
            remaining=[n for n in names if n.startswith('evt_') or n in {'event_floor','intact_room'}]
            if not remaining and 'aftermath_room' in names:break
            if time.monotonic()>deadline:raise RuntimeError('Replay cleanup or aftermath collision restoration incomplete')
            time.sleep(.1)
        result={'complete':complete,'hazard':spec['hazard'],'samples_sent':len(trace),'actual_pose_checks':checks,
                'trace':trace,'aftermath_collisions_restored':True,'render_replay_only':True,
                'limitation':spec['limitation']}
        (folder/'playback-result.json').write_text(json.dumps(result,indent=2));write('complete' if complete else 'failed')
    if not checks:raise RuntimeError('No Gazebo replay poses were verified')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--observe',action='store_true');args=parser.parse_args()
    def interrupt(*_):raise KeyboardInterrupt
    if args.observe:observe(args.folder.resolve())
    else:
        for sig in [signal.SIGINT,signal.SIGTERM]:signal.signal(sig,interrupt)
        # Native Linux files avoid repeated cross-filesystem resource lookups and
        # NTFS replacement gaps in high-rate feedback snapshots.
        with tempfile.TemporaryDirectory(prefix='spatialmind-playback-') as directory:
            cache=Path(directory)
            manifest=json.loads((args.folder/'playback.json').read_text())
            if manifest.get('asset_bundle'):
                with zipfile.ZipFile(args.folder/manifest['asset_bundle']) as archive:
                    if any(not (cache/n).resolve().is_relative_to(cache) for n in archive.namelist()):raise ValueError('Unsafe replay archive path')
                    archive.extractall(cache)
            else:
                for name in ['playback-models','playback-meshes']:shutil.copytree(args.folder/name,cache/name)
            observer=subprocess.Popen([sys.executable,__file__,str(cache),'--observe'])
            try:play(args.folder.resolve(),cache)
            finally:
                observer.terminate()
                try:observer.wait(timeout=5)
                except subprocess.TimeoutExpired:observer.kill();observer.wait()
