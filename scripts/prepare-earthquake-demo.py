"""Place a slightly farther rescue target using unchanged earthquake geometry."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.gazebo_navigation import Grid


def prepare(source, output, extra_distance=1.0):
    source, output = source.resolve(), output.resolve()
    if output.exists():
        raise ValueError('Presentation mission already exists; use another output folder to avoid overwriting a running mission.')
    spec = json.loads((source/'mission.json').read_text())
    base, old_goal = spec['base'], spec['goal']
    radius = spec['robot_radius_m'] + spec['planning_margin_m']
    before = Grid(spec['bounds'], spec['before_obstacles'], radius=radius)
    after = Grid(spec['bounds'], spec['after_obstacles'], radius=radius)
    loaded = Grid(spec['bounds'], spec['after_loaded_obstacles'], radius=spec['carrying_radius_m']+spec['planning_margin_m'])
    pickup = Grid(spec['bounds'], spec['after_loaded_obstacles'], radius=.45)
    walls = Grid(spec['bounds'], spec.get('avoidance_evidence',{}).get('wall_debris_obstacles',[]), radius=radius)
    desired = math.dist(base, old_goal) + extra_distance
    heading = math.atan2(old_goal[1]-base[1], old_goal[0]-base[0])
    candidates = []
    for i in range(after.nx):
        for j in range(after.ny):
            goal = after.point((i,j))
            distance = math.dist(base, goal)
            if not desired-.2 <= distance <= desired+.4 or not pickup.clear(goal):
                continue
            normal, route = before.path(base, goal), after.path(base, goal)
            if not normal or not route:
                continue
            blocked = any(not walls.segment(a,b) for a,b in zip(normal, normal[1:]))
            # Keep the fallen-wall obstacle challenge, rather than relocating debris.
            if spec.get('avoidance_evidence',{}).get('original_route_blocked_by_wall_debris') and not blocked:
                continue
            approaches = []
            for k in range(24):
                angle = k*math.tau/24
                point = [goal[0]-.32*math.cos(angle), goal[1]-.32*math.sin(angle)]
                if pickup.clear(point) and after.path(base,point) and loaded.path(point,base):
                    approaches.append(point)
            if not approaches:
                continue
            angle = math.atan2(goal[1]-base[1],goal[0]-base[0])
            turn = abs(math.atan2(math.sin(angle-heading),math.cos(angle-heading)))
            candidates.append((abs(distance-desired)+.08*turn, goal, normal, route, blocked))
    if not candidates:
        raise ValueError('No slightly farther target has a safe approach and loaded return through the retained damage.')
    _, goal, normal, route, blocked = min(candidates, key=lambda x:x[0])
    output.mkdir(parents=True)
    for name in ['mission.sdf','aftermath.sdf','playback.json','playback-assets.zip','settling.json']:
        if (source/name).exists(): shutil.copy2(source/name,output/name)
    shutil.copytree(source/'mission-meshes',output/'mission-meshes')
    tree = ET.parse(output/'mission.sdf')
    package = next(m for m in tree.getroot().find('world').findall('model') if m.get('name')=='rescue_package')
    values = package.find('pose').text.split()
    values[:2] = [str(x) for x in goal]
    package.find('pose').text = ' '.join(values)
    tree.write(output/'mission.sdf',encoding='unicode')
    spec['goal'], spec['normal_path'], spec['rescue_path'] = goal, normal, route
    spec['source_avoidance_evidence'] = spec.get('avoidance_evidence',{})
    spec['avoidance_evidence'] = {**spec.get('avoidance_evidence',{}),
        'original_route_blocked_by_wall_debris':blocked,
        'goal_rechecked':True}
    spec['presentation_goal'] = {'original':old_goal,'selected':goal,
        'original_distance_m':math.dist(base,old_goal),'distance_m':math.dist(base,goal),
        'selection':'Free-space candidates with safe pickup and loaded return; original wall debris preserved',
        'geometry_source':str(source)}
    (output/'mission.json').write_text(json.dumps(spec,indent=2))
    (output/'build-status.json').write_text(json.dumps({'ready':True,'state':'ready'}))
    for path in (source/'mission-meshes').iterdir():
        assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256((output/'mission-meshes'/path.name).read_bytes()).digest()
    assert (source/'aftermath.sdf').read_bytes()==(output/'aftermath.sdf').read_bytes()
    print(json.dumps(spec['presentation_goal'],indent=2),flush=True)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=root/'exports/missions/hostel-enhanced/earthquake')
    parser.add_argument('--output',type=Path,default=root/'exports/missions/hostel-presentation/earthquake')
    parser.add_argument('--extra-distance',type=float,default=1.)
    args=parser.parse_args()
    prepare(args.source,args.output,args.extra_distance)
