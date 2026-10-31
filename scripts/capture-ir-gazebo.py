"""Capture real Gazebo GUI frames in isolated copies of the saved IR missions.

Run with Ubuntu's Python. This uses Gazebo's screenshot service and preserves
the original mission results. The frame manifest records capture timing.
"""
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

ROOT = Path('/mnt/d/SpatialMind')
WORK = ROOT / 'tmp/ir-gazebo'


def service(name, message_type, request, timeout=5):
    return subprocess.run(['gz', 'service', '-s', name, '--reqtype', message_type,
        '--reptype', 'gz.msgs.Boolean', '--timeout', str(timeout * 1000), '--req', request],
        capture_output=True, text=True, timeout=timeout + 3)


def capture(hazard, close=False):
    dest = WORK / (hazard + '-close' if close else hazard)
    dest.mkdir(parents=True, exist_ok=True)
    mission = WORK / hazard / 'mission' if close else dest / 'mission'
    if not mission.exists():
        shutil.copytree(ROOT / 'exports/missions/hostel-enhanced' / hazard, mission)
    frames = dest / 'frames'
    frames.mkdir(exist_ok=True)
    os.environ['GZ_PARTITION'] = 'spatialmind-ir-recording-' + hazard
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    (mission / 'transport-partition.txt').write_text(os.environ['GZ_PARTITION'])
    pictures = Path.home() / '.gz/gui/pictures'
    pictures.mkdir(parents=True, exist_ok=True)
    manifest = []
    log = (dest / 'gazebo.log').open('w')
    controller_log = (dest / 'controller.log').open('w')
    sim = subprocess.Popen(['gz', 'sim', '-r', '-v', '2', str(mission / 'mission.sdf')],
        stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    controller = None
    try:
        deadline = time.monotonic() + 70
        while time.monotonic() < deadline:
            if sim.poll() is not None:
                raise RuntimeError('Gazebo exited; see ' + str(dest / 'gazebo.log'))
            services = subprocess.run(['gz', 'service', '-l'], capture_output=True,
                                     text=True, timeout=10).stdout
            if '/gui/screenshot' in services:
                break
            time.sleep(1)
        else:
            raise RuntimeError('Gazebo GUI screenshot service unavailable')
        time.sleep(3)
        # A fixed overview camera; no objects or physical scene are modified.
        x, y, z = (-.1, -1.0, 3.2) if close else (5.5, -7.7, 8.5)
        focus = (-1.95, 1.35, .15) if close else (0., 0., .5)
        yaw = math.atan2(focus[1]-y, focus[0]-x)
        pitch = math.atan2(z-focus[2], math.hypot(x-focus[0], y-focus[1]))
        cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
        cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
        service('/gui/move_to/pose', 'gz.msgs.GUICamera',
                f'pose {{position {{x: {x} y: {y} z: {z}}} orientation '
                f'{{w: {cp*cy} x: {-sp*sy} y: {sp*cy} z: {cp*sy}}}}}')
        mode = 'rescue' if close else 'all' if hazard == 'earthquake' else 'disaster'
        started = time.monotonic()
        controller = subprocess.Popen(['python3', str(ROOT / 'scripts/run-gazebo-mission.py'),
            str(mission), '--mode', mode], stdout=controller_log, stderr=subprocess.STDOUT)
        completed_at = None
        while time.monotonic() - started < 420:
            if sim.poll() is not None:
                raise RuntimeError('Gazebo closed during recording')
            known = set(pictures.glob('*.png'))
            shot_start = time.monotonic()
            result = service('/gui/screenshot', 'gz.msgs.StringMsg', 'data: ""')
            fresh = set()
            for _ in range(20):
                fresh = set(pictures.glob('*.png')) - known
                if fresh:
                    break
                time.sleep(.1)
            if fresh:
                source = max(fresh, key=lambda p: p.stat().st_mtime)
                time.sleep(.15)
                target = frames / f'{len(manifest):05}.png'
                shutil.copy2(source, target)
                try:
                    state = json.loads((mission / 'mission-result.json').read_text())
                    phase = state.get('phase', 'starting')
                except (OSError, json.JSONDecodeError):
                    phase = 'starting'
                manifest.append({'file': str(target.relative_to(dest)),
                    'time': shot_start - started, 'phase': phase})
                (dest / 'frames.json').write_text(json.dumps(manifest, indent=2))
            elif result.returncode:
                raise RuntimeError('Screenshot failed: ' + result.stderr[-300:])
            if controller.poll() is not None:
                if completed_at is None:
                    completed_at = time.monotonic()
                if time.monotonic() - completed_at > 3:
                    break
            time.sleep(max(0, 1 - (time.monotonic() - shot_start)))
        if controller.poll() is None:
            raise RuntimeError('Recording exceeded mission timeout')
        if controller.returncode:
            raise RuntimeError('Controller failed; see ' + str(dest / 'controller.log'))
        shutil.copy2(mission / 'mission-result.json', dest / 'recorded-result.json')
        print(hazard, 'captured', len(manifest), 'frames', flush=True)
    finally:
        if controller and controller.poll() is None:
            controller.terminate()
            try:
                controller.wait(timeout=6)
            except subprocess.TimeoutExpired:
                controller.kill()
        if sim.poll() is None:
            os.killpg(sim.pid, signal.SIGTERM)
            try:
                sim.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(sim.pid, signal.SIGKILL)
        log.close()
        controller_log.close()


if __name__ == '__main__':
    WORK.mkdir(parents=True, exist_ok=True)
    import sys
    import fcntl
    # The GUI's default picture directory is shared across transport partitions.
    # Serialize captures so a frame cannot be attributed to another open mission.
    recording_lock = (WORK / 'capture.lock').open('w')
    fcntl.flock(recording_lock, fcntl.LOCK_EX)
    for item in sys.argv[1:] or ['earthquake', 'fire', 'flood']:
        close = item.endswith('-close')
        item = item.removesuffix('-close')
        if item not in {'earthquake', 'fire', 'flood'}:
            raise ValueError(item)
        capture(item, close)
