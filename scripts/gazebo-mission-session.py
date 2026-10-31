"""Own one Gazebo-only mission session and stop its wheel controller on exit."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import time

parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--headless',action='store_true')
parser.add_argument('--mode',choices=['all','normal','disaster','aftermath','rescue'],default='all')
args=parser.parse_args();folder=args.folder.resolve()
lock=(folder/'session.lock').open('w')
try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:raise SystemExit('A rescue mission is already running in this folder')
os.environ['GZ_PARTITION']='spatialmind-rescue-'+hashlib.sha256(str(folder).encode()).hexdigest()[:10];os.environ['QT_QPA_PLATFORM']='xcb'
(folder/'transport-partition.txt').write_text(os.environ['GZ_PARTITION'])
command=['gz','sim','-r','-v','2',str(folder/'mission.sdf')]
if args.headless:command.insert(2,'-s')
log=(folder/'gazebo.log').open('w')
sim=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
controller=None
def stop(*_):
    if controller and controller.poll() is None:controller.terminate()
    if sim.poll() is None:
        try:os.killpg(sim.pid,signal.SIGTERM)
        except ProcessLookupError:pass
def interrupt(*_):
    stop();raise KeyboardInterrupt
for sig in [signal.SIGINT,signal.SIGTERM]:signal.signal(sig,interrupt)
try:
    time.sleep(3)
    if sim.poll() is not None:raise RuntimeError('Gazebo failed to start; see gazebo.log')
    controller=subprocess.Popen([sys.executable,str(Path(__file__).with_name('run-gazebo-mission.py')),str(folder),'--mode',args.mode])
    while sim.poll() is None and controller.poll() is None:time.sleep(.25)
    if sim.poll() is not None:
        stop();raise RuntimeError('Gazebo closed before the mission completed')
    code=controller.wait()
    if (folder/'mission-result.json').is_file():shutil.copyfile(folder/'mission-result.json',folder/f'mission-result-{args.mode}.json')
    print('Mission '+('complete' if code==0 else 'failed')+'. Results: '+str(folder/'mission-result.json'),flush=True)
    if args.headless:stop()
    else:
        print('Close the Gazebo window to end this session.',flush=True)
        sim.wait()
    sys.exit(code)
finally:
    stop()
    if controller:
        try:controller.wait(timeout=5)
        except subprocess.TimeoutExpired:controller.kill();controller.wait()
    try:sim.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:os.killpg(sim.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        sim.wait()
    log.close()
