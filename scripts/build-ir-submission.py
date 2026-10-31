"""Build the full SpatialMind + Gazebo academic submission from local evidence.

Stages: voice (system Python with tmp/cv-tools); documents/video/package/verify
(bundled workspace Python). The existing CV video is retained as the first part.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/ir-submission'
COMPONENTS = ROOT / 'output/ir-authoring/components'
WORK = ROOT / 'tmp/ir-authoring'
CAP = ROOT / 'tmp/ir-gazebo'
SOURCE = ROOT / 'output/cv-submission/SpatialMind_CV_Explanation.mp4'
FF = ROOT / 'tmp/cv-media/bin/ffmpeg.exe'
FP = ROOT / 'tmp/cv-media/bin/ffprobe.exe'
INK, PANEL, GOLD, WHITE, MUTED = '#332b27', '#4b4039', '#e5bd86', '#faf7f2', '#dfd5cb'

SCENES = [
 dict(id='bridge', title='SpatialMind + Gazebo', label='12 / THE COMPLETE IR WORKFLOW',
      shot='data/verification/gazebo-room-final.png',
      bullets=['Phone video → defined room → reference disasters',
               'Gazebo adds a wheeled robot, route planning, pickup and delivery.',
               'Gazebo footage uses the saved, video-reviewed hostel proxy.'],
      voice='The Intelligent Robotics implementation combines the Spatial Mind pipeline you have just seen with Gazebo robot simulation. Spatial Mind reconstructs and labels the room, creates defined geometry, and computes reference disaster states. Gazebo adds a wheeled robot that navigates the intact room and retrieves a marked package after the disaster. The recorded Gazebo suite uses the earlier video reviewed hostel proxy, with reference dimensions. It is a separate saved example, not the exact automatic reconstruction shown in the first part.'),
 dict(id='quake', title='Patrol, earthquake and aftermath', label='13 / ACTUAL GAZEBO OUTPUT', hazard='earthquake',
      phases=['normal_patrol', 'return_before_disaster', 'disaster_playback', 'disaster_complete'],
      bullets=['Patrol to the target and return to base.',
               'Replay the computed earthquake and settling sequence.',
               'Restore full debris collisions before rescue navigation.'],
      voice='The full mission starts with a normal patrol to the target and a return to base. The earthquake then changes the room and leaves fallen panels and furniture parts. This hazard animation replays recorded Spatial Mind physics states in Gazebo. The robot stays parked during the event. After the replay, the program removes the visual replay models and restores the settled collision geometry. Navigation begins only after that transition succeeds. The footage here is sampled from a fresh Gazebo run and condensed to fit the explanation.'),
 dict(id='route', title='A* planning around real debris', label='14 / ROBOT LOGIC', map=True,
      bullets=['0.10 m grid; 0.35 m robot radius + 0.05 m planning margin.',
               'Eight-neighbour A* avoids blocked cells and diagonal corner cuts.',
               'Straight-line smoothing keeps only collision-free segments.'],
      voice='The planner builds a two dimensional grid from the known simulator geometry, using convex obstacle outlines across the robot height. It reserves clearance for the robot and a planning margin. Eight neighbour A star searches for a route, while disallowing diagonal corner cuts. The path is shortened only where the connecting segment remains clear. In this earthquake example, a fallen wall slab blocks the original direct route and the rescue path goes around it. The diagram is a visualization of saved route data. Localization comes from Gazebo pose feedback, not onboard SLAM.'),
 dict(id='pickup', title='Approach, lift, carry and deliver', label='15 / CLOSED-LOOP ROBOT CONTROL', hazard='earthquake', capture='earthquake-close', crop='crop=iw*0.7:ih*0.52:iw*0.2:ih*0.32,',
      phases=['rescue_approach', 'lifting_package', 'retracting_package', 'package_attached', 'placing_package', 'package_delivered'],
      bullets=['Follow waypoints using linear and angular velocity commands.',
               'Check an approach, confirm coupling, then lift and retract.',
               'Return with loaded clearance; lower, release and verify delivery.'],
      voice='The controller uses fresh robot poses to follow each waypoint with wheel velocity commands. It checks the stopping corridor and turns in place when heading error is large. Near the package, it searches for a reachable pickup bearing and a clear return route. Gazebo confirms the detachable joint before the robot lifts and retracts the package into its carrying envelope. The loaded robot returns to base, extends the carriage, lowers the package and releases it. Stale feedback, blocked paths, lost cargo or a timeout stop the mission instead of reporting success.'),
 dict(id='fire', title='Fire: material response to aftermath', label='16 / ACTUAL GAZEBO OUTPUT', hazard='fire', trim_start=70,
      phases=['disaster_playback', 'disaster_complete', 'aftermath_ready'],
      bullets=['External heat drives recorded fuel and thermal response.',
               'Wood consumption and plastic softening are recorded; metal is not fuel.',
               'The saved full fire mission also completed package delivery.'],
      voice='The same workflow supports fire. This strong reference scenario applies an external heat source. Combustible material can lose fuel, plastic can soften, and weakened supports can release parts. Metal is not treated as fuel. The flames are a visual representation of the recorded event, not a computational fluid or smoke model. Once the aftermath collisions are restored, the robot can plan a retrieval route. The saved full fire run delivered the package, although its selected route did not demonstrate a fallen wall detour.'),
 dict(id='flood', title='Flood: water, motion and debris', label='17 / ACTUAL GAZEBO OUTPUT', hazard='flood', trim_start=48, crop='crop=iw*0.9:ih*0.62:iw*0.05:ih*0.3,',
      phases=['disaster_playback', 'disaster_complete', 'aftermath_ready'],
      bullets=['Reference water levels and current drive buoyancy, drag and pressure.',
               'Keep transported and fallen parts in the saved aftermath.',
               'Retrieval occurs in the settled aftermath, after hazard playback.'],
      voice='The flood scenario changes water level and current, applying buoyancy, drag and pressure differences to the defined components. Released parts move and settle, and the retained debris becomes the robot obstacle map. The fresh capture shows the Gazebo flood playback and its aftermath. The previously audited full flood mission also delivered its package. As with fire, that route did not establish a wall detour. This is retrieval in a restored aftermath, not a test of a robot surviving active flooding or entering an active fire.'),
 dict(id='results', title='Achieved output and submission', label='18 / VERIFIED SAVED RESULTS', results=True,
      bullets=['Three audited hazard missions delivered their packages.',
               '5,758 robot pose samples; 60 replay pose checks.',
               'Included: full pseudocode, output screenshots and extended video.'],
      voice='The saved suite audit reports successful package delivery for earthquake, fire and flood, with final package distances of about zero point two metres from base. It checked five thousand seven hundred and fifty eight robot poses and sixty live replay poses. Only the earthquake route demonstrated the selected wall detour. The complete submission contains the end to end pseudocode, actual output screenshots, and this extended explanation. The results demonstrate the implemented simulator workflow. Real world accuracy would still require measured scale, verified materials, calibrated hazards and physical robot testing.'),
]

EXTRA_ALGORITHMS = [
'''ALGORITHM 4: EXPORT THE ROOM AND BUILD A GAZEBO MISSION
INPUT: a saved room export S; hazard H; reference scenario Q
OUTPUT: mission world, replay timeline, collision maps and targets

1  Load S and retain its source and scale provenance.
2  If explicitly requested, apply the horizontal scale factor;
       record resized dimensions rather than calling them measured.
3  Build the selected earthquake, fire or flood reference response.
4  Save adaptive event samples, poses and material/effect metadata.
5  Save the settled aftermath with every retained collision part.
6  Clip obstacle mesh outlines over unloaded and loaded robot height.
7  Build intact, aftermath and loaded-clearance obstacle maps.
8  Choose a reachable base, target and pickup/return configuration.
9  Prefer a target whose intact path crosses fallen wall geometry
       and whose aftermath path safely detours around that geometry.
10 If none is found in the bounded search, use another reachable
       target and record that a wall detour was NOT demonstrated.
11 If no valid mission exists, fail; never move debris to make a route.
12 Export mission.sdf, aftermath.sdf, mission.json and playback.json.

Runtime sequence:
13 Start an isolated Gazebo transport partition for this mission.
14 Perform normal patrol and return to base when mode = ALL.
15 Replay recorded hazard/settling states while the robot is parked.
16 Remove replay entities and restore all aftermath collision meshes.
17 Verify the scene transition before enabling rescue navigation.

NOTE: hazard animation is recorded physics replay. Native Gazebo
      collision navigation begins in the restored aftermath.
      The recorded suite uses an earlier video-reviewed room proxy.
''',
'''ALGORITHM 5: CLEARANCE-AWARE A* ROUTE PLANNING
INPUT: bounds B; convex obstacle outlines O; start P; goal G
OUTPUT: a collision-checked waypoint route, or FAILURE

1  Set resolution = 0.10 m.
2  Use robot/carrying radius from the mission configuration.
3  Add the planning margin (0.05 m in the saved example).
4  Mark each grid cell blocked when its centre is too close to
       a boundary or to an obstacle polygon.
5  Convert P and G to cells. Fail if either cell is blocked.
6  Push the start cell into a min-priority queue.
7  Set cost[start] = 0; parent[start] = NONE.
8  WHILE the queue is not empty:
       Pop the cell with lowest f = g + Euclidean heuristic.
       Skip entries whose g is larger than the best recorded cost.
       IF cell = goal: reconstruct the parent chain; break.
       FOR each of eight neighbouring cells:
           Reject out-of-bounds or blocked cells.
           For diagonal moves, reject either blocked side neighbour.
           candidate = cost[cell] + Euclidean step length.
           If candidate improves the neighbour's cost:
               Update cost and parent; push with f = candidate + h.
9  If no chain reaches the goal, return FAILURE.
10 Convert the chain back to world coordinates.
11 Remove intermediate points only where a sampled straight segment
       stays outside inflated obstacles and boundary clearance.
12 Return the checked waypoint route.

NOTE: known simulator geometry is the map. This is not lidar mapping
      or onboard SLAM. Saved example robot radius = 0.35 m.
''',
'''ALGORITHM 6: FEEDBACK CONTROL, PICKUP AND DELIVERY
INPUT: mission maps, robot pose feedback, package and joint feedback
OUTPUT: stopped robot with verified delivered package, or FAILURE

1  Subscribe to robot/package poses, carriage joints and coupler state.
2  FOR each navigation leg:
       Plan a clearance-aware A* route from the current pose.
       Require fresh feedback, ground contact and a clear position.
       Compute heading error to the next waypoint.
       Set angular speed to clipped 2.2 * heading error.
       Set forward speed from distance and nonnegative cos(error).
       If abs(error) > 0.6 rad, turn in place.
       Check the predicted one-second corridor; stop forward motion
           if any sampled position is not clear.
       Publish linear/angular wheel velocity; log actual feedback.
       Advance a waypoint only when the next segment remains clear.
       Fail on stale feedback, no progress, unsafe cargo or timeout.
3  At the package, evaluate 24 approach bearings.
4  Keep approaches with reachable unloaded and loaded return paths.
5  Select the shortest valid approach; align within coupling reach.
6  Load the detachable-joint coupler; require Gazebo confirmation.
7  Lift the package to 0.40 m using position feedback.
8  Retract the reach joint to -0.32 m using joint feedback.
9  Navigate to base using loaded-height obstacle outlines and radius.
10 Require the carried package to stay inside its checked envelope.
11 Stop at base and verify package proximity.
12 Extend the carriage; lower the package to 0.075 m.
13 Request detachment; require the coupler to report release.
14 Save actual robot/package poses and success = TRUE.
15 On any failure, stop wheel/lift/reach commands and save the error.

NOTE: pickup is simulated mechanical coupling, not a learned grasp.
      The object is a marked package, not a human rescue subject.
''',
'''ALGORITHM 7: VERIFY AND REPORT THE ACHIEVED OUTPUT
INPUT: saved mission configuration, pose trace and replay results
OUTPUT: an evidence-backed report of success and limitations

1  Require the mission to end with package_delivered and success.
2  Require the package to be released at the end of delivery.
3  Measure package distance from the base using recorded poses.
4  For each recorded robot pose, select its intact/aftermath/loaded
       obstacle map and check footprint clearance.
5  Check connecting navigation segments as well as sampled points.
6  Confirm the aftermath retains its expected collision parts.
7  Inspect recorded replay pose checks and collision restoration.
8  Independently record whether the original route was blocked by
       actual fallen wall geometry and the rescue route avoided it.
9  Report delivery separately from wall-detour evidence.
10 Save the audit, actual output screenshots and narrated explanation.

Recorded suite audit:
Hazard       Robot poses   Collision parts   Wall debris   Delivered
Earthquake          977                98            34         YES
Fire              2703                94            26         YES
Flood             2078                98            34         YES
Total             5758

Final base distances: 0.202 m / 0.200 m / 0.201 m respectively.
Only the earthquake target demonstrates a wall-slab detour.
The suite also contains 60 live replay pose checks.

Scope: reference geometry/materials/hazards; simulator localization;
recorded hazard replay; no event-time robot collision/exposure test.
These outputs do not establish real-world reconstruction accuracy,
disaster prediction accuracy or physical robot reliability.
'''
]


def run(args, cwd=None):
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True, cwd=cwd)
    if p.returncode:
        raise RuntimeError(p.stderr[-5000:])
    return p.stdout


def probe(path):
    return json.loads(run([FP, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', path]))


def voice():
    sys.path.insert(0, str(ROOT / 'tmp/cv-tools'))
    import onnxruntime as ort
    import soundfile as sf
    from kokoro_onnx import Kokoro
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    cache = Path.home() / '.cache/hyperframes/tts'
    session = ort.InferenceSession(str(cache / 'models/kokoro-v1.0.onnx'),
        sess_options=options, providers=['CPUExecutionProvider'])
    model = Kokoro.from_session(session, str(cache / 'voices/voices-v1.0.bin'))
    for scene in SCENES:
        audio, rate = model.create(scene['voice'], voice='af_heart', speed=1.0, lang='en-us')
        path = WORK / (scene['id'] + '.wav')
        sf.write(path, audio, rate)
        with wave.open(str(path), 'rb') as wav:
            scene['duration'] = math.ceil((wav.getnframes() / wav.getframerate() + 1.5) * 30) / 30
        print(scene['id'], scene['duration'], flush=True)
    (WORK / 'scenes.json').write_text(json.dumps(SCENES, indent=2), encoding='utf-8')


def font(size, bold=False):
    from PIL import ImageFont
    return ImageFont.truetype('C:/Windows/Fonts/' + ('calibrib.ttf' if bold else 'calibri.ttf'), size)


def wrap(draw, text, x, y, width, size=30, bold=False, color=WHITE):
    f = font(size, bold)
    for paragraph in text.split('\n'):
        line = ''
        for word in paragraph.split():
            candidate = (line + ' ' + word).strip()
            if draw.textlength(candidate, font=f) > width and line:
                draw.text((x, y), line, font=f, fill=color)
                y += size * 1.25
                line = word
            else:
                line = candidate
        if line:
            draw.text((x, y), line, font=f, fill=color)
            y += size * 1.25
    return y


def route_map():
    from PIL import Image, ImageDraw
    mission = json.loads((ROOT / 'exports/missions/hostel-enhanced/earthquake/mission.json').read_text())
    im = Image.new('RGB', (1100, 880), '#f6f2eb')
    d = ImageDraw.Draw(im)
    a, b, c, e = mission['bounds']
    scale = 85
    def pt(q): return (550 + q[0] * scale, 420 - q[1] * scale)
    for polygon in mission['after_obstacles']:
        d.polygon([pt(p) for p in polygon], fill='#c1b7ab', outline='#8a7f71')
    # Keep out-of-room debris from painting over the title and legend.
    d.rectangle((0,0,1100,85),fill='#f6f2eb')
    d.rectangle((0,760,1100,880),fill='#f6f2eb')
    d.text((35, 20), 'Earthquake route comparison', font=font(34, True), fill=INK)
    d.rectangle((pt([a,e]),pt([c,b])),outline=INK,width=3)
    d.line([pt(p) for p in mission['normal_path']], fill='#c64a3b', width=7)
    d.line([pt(p) for p in mission['rescue_path']], fill='#176d8a', width=7)
    for label, key, color in [('BASE', 'base', '#237443'), ('TARGET', 'goal', '#c88614')]:
        x,y=pt(mission[key]);d.ellipse((x-12,y-12,x+12,y+12),fill=color)
        d.text((x+15,y-22),label,font=font(23,True),fill=INK)
    d.line((45,780,100,780),fill='#c64a3b',width=7)
    d.text((115,762),'Intact direct path',font=font(25),fill=INK)
    d.line((590,780,645,780),fill='#176d8a',width=7)
    d.text((660,762),'Aftermath detour',font=font(25),fill=INK)
    d.text((45,830),'Saved planning data visualization / known geometry / not a camera image',font=font(22),fill=INK)
    im.save(WORK / 'route-map.png')


def results_image():
    from PIL import Image, ImageDraw
    im=Image.new('RGB',(1100,880),PANEL);d=ImageDraw.Draw(im)
    wrap(d,'Three completed retrieval missions',45,45,1010,42,True)
    audit=json.loads((ROOT/'data/verification/gazebo-enhanced-suite-audit.json').read_text())
    y=150
    for name,entry in audit['hazards'].items():
        wrap(d,name.title()+' / DELIVERED',45,y,1010,36,True,GOLD)
        wrap(d,f"{entry['actual_robot_pose_samples']:,} robot poses  |  {entry['delivery_distance_m']:.3f} m from base",45,y+55,1010,32)
        wrap(d,f"{entry['collidable_parts']} collision parts retained  |  wall detour: {'YES' if entry['wall_detour_demonstrated'] else 'NO'}",45,y+100,1010,28)
        y+=200
    wrap(d,'Saved suite audit / reference scenarios / earlier full missions',45,795,1010,23,color=MUTED)
    im.save(WORK/'results.png')


def selected_frames(scene):
    if 'hazard' not in scene:
        name='route-map.png' if scene.get('map') else 'results.png' if scene.get('results') else None
        return [(WORK/name if name else ROOT/scene['shot'],scene['duration'])]
    base=CAP/scene.get('capture',scene['hazard'])
    rows=json.loads((base/'frames.json').read_text())
    rows=[r for r in rows if r['phase'] in scene['phases'] and r['time']>=scene.get('trim_start',0)]
    if not rows:
        raise RuntimeError('No actual captures for '+scene['id'])
    spans=[]
    for i,row in enumerate(rows):
        seconds=rows[i+1]['time']-row['time'] if i+1<len(rows) else 1.
        spans.append(max(.1,seconds))
    total=sum(spans)
    return [(base/r['file'],sec/total*scene['duration']) for r,sec in zip(rows,spans)]


def stamp(seconds):
    ms=round(seconds*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'


def video(prefix_only=False):
    from PIL import Image,ImageDraw
    route_map();results_image()
    scenes=[{**saved, **next(s for s in SCENES if s['id']==saved['id'])}
            for saved in json.loads((WORK/'scenes.json').read_text())]
    if prefix_only:
        scenes=scenes[:3]
    duration=float(probe(SOURCE)['format']['duration'])
    # Copy the original encoded video/audio packets; a fresh continuous subtitle
    # track and chapter table are added after concatenation.
    original=WORK/'original-av.mp4'
    run([FF,'-y','-i',SOURCE,'-map','0:v:0','-map','0:a:0','-c','copy',original])
    run([FF,'-y','-i',SOURCE,'-map','0:s:0',WORK/'original.srt'])
    original_srt=(WORK/'original.srt').read_text(encoding='utf-8-sig').strip()
    cues=[original_srt]
    n=max(int(v) for v in re.findall(r'(?:^|\n\n)(\d+)\n',original_srt))+1
    offset=duration;clips=[original];chapters=[(0,duration,'SpatialMind: reconstruction and disasters')]
    for scene in scenes:
        sid=scene['id'];length=scene['duration']
        bg=Image.new('RGB',(1920,1080),INK);d=ImageDraw.Draw(bg)
        d.text((60,34),scene['label'],font=font(25,True),fill=GOLD)
        d.text((60,80),scene['title'],font=font(52,True),fill=WHITE)
        d.rounded_rectangle((50,170,1170,910),20,fill=PANEL)
        y=210
        for i,line in enumerate(scene['bullets']):
            d.text((1220,y),f'0{i+1}',font=font(25,True),fill=GOLD);y+=39
            y=wrap(d,line,1220,y,620,30)+35
        label='Actual Gazebo captures / time condensed' if 'hazard' in scene else 'Saved route data visualization' if scene.get('map') else 'Saved audit results' if scene.get('results') else 'Actual saved Gazebo screenshot'
        wrap(d,label,1220,810,610,24,color=MUTED)
        d.text((60,1032),'SpatialMind + Gazebo / reference scenarios / synthetic narration',font=font(22),fill=MUTED)
        bg.save(WORK/(sid+'-background.png'))
        frames=selected_frames(scene)
        manifest=['ffconcat version 1.0']
        for path,sec in frames:
            manifest += ["file '"+path.as_posix()+"'",f'duration {sec:.6f}']
        manifest += ["file '"+frames[-1][0].as_posix()+"'"]
        (WORK/(sid+'.ffconcat')).write_text('\n'.join(manifest),encoding='utf-8')
        sentences=re.split(r'(?<=[.!?])\s+',scene['voice'])
        total=sum(len(s) for s in sentences);t=.25;ass=[]
        def ast(v):
            cs=round(v*100);h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);s,cs=divmod(cs,100)
            return f'{h}:{m:02}:{s:02}.{cs:02}'
        for sentence in sentences:
            end=min(length-.5,t+(length-1)*len(sentence)/total)
            cues.append(f'{n}\n{stamp(offset+t)} --> {stamp(offset+end)}\n{sentence}')
            ass.append(f'Dialogue: 0,{ast(t)},{ast(end)},Default,,0,0,0,,{sentence}')
            n+=1;t=end
        header='[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: Default,Calibri,30,&H00FFFFFF,&H00FFFFFF,&H00272B33,&H00272B33,0,0,0,0,100,100,0,0,1,2,0,2,100,100,83,1\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n'
        (WORK/(sid+'.ass')).write_text(header+'\n'.join(ass),encoding='utf-8')
        clip=WORK/(sid+'.mp4')
        filters=f"[1:v]{scene.get('crop','')}scale=1100:720:force_original_aspect_ratio=decrease,pad=1100:720:(ow-iw)/2:(oh-ih)/2:color={PANEL}[shot];[0:v][shot]overlay=60:180,ass={sid}.ass[v];[2:a]apad[a]"
        command=[FF,'-y','-loop','1','-framerate','30','-i',WORK/(sid+'-background.png'),'-safe','0','-f','concat','-i',WORK/(sid+'.ffconcat'),'-i',WORK/(sid+'.wav'),'-filter_complex_threads','1','-filter_complex',filters,'-map','[v]','-map','[a]','-t',str(length),'-r','30','-c:v','libx264','-threads','2','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-video_track_timescale','15360','-movflags','+faststart',clip]
        digest=hashlib.sha256(json.dumps(scene,sort_keys=True).encode())
        for path,_ in frames:
            digest.update(path.read_bytes())
        digest.update((WORK/(sid+'.wav')).read_bytes())
        digest.update((WORK/(sid+'-background.png')).read_bytes())
        digest.update((WORK/(sid+'.ass')).read_bytes())
        fingerprint=WORK/(sid+'.render-fingerprint')
        if not (clip.exists() and fingerprint.exists() and fingerprint.read_text()==digest.hexdigest()):
            run(command,cwd=WORK)
            fingerprint.write_text(digest.hexdigest())
        print('Rendered',sid,flush=True)
        clips.append(clip);chapters.append((offset,offset+length,scene['title']));offset+=length
    if prefix_only:
        return
    (WORK/'combined.srt').write_text('\n\n'.join(cues)+'\n',encoding='utf-8')
    (WORK/'concat.txt').write_text('\n'.join("file '"+p.as_posix()+"'" for p in clips),encoding='utf-8')
    metadata=[';FFMETADATA1','title=SpatialMind + Gazebo - Intelligent Robotics','comment=Existing SpatialMind video followed by real sampled Gazebo captures, route data and saved results. Synthetic narration.']
    for start,end,title in chapters:
        metadata += ['[CHAPTER]','TIMEBASE=1/1000',f'START={round(start*1000)}',f'END={round(end*1000)}','title='+title]
    (WORK/'chapters.txt').write_text('\n'.join(metadata),encoding='utf-8')
    run([FF,'-y','-safe','0','-f','concat','-i',WORK/'concat.txt','-i',WORK/'combined.srt','-i',WORK/'chapters.txt','-map','0:v','-map','0:a','-map','1:0','-map_metadata','2','-map_chapters','2','-c:v','copy','-c:a','copy','-c:s','mov_text','-metadata:s:s:0','language=eng','-movflags','+faststart',OUT/'SpatialMind_IR_Explanation.mp4'])
    (WORK/'timeline.json').write_text(json.dumps({'source_duration':duration,'duration':offset,'chapters':chapters},indent=2))
    (WORK/'narration.txt').write_text('\n\n'.join(s['title']+'\n'+s['voice'] for s in scenes),encoding='utf-8')
    print('Combined duration',offset,flush=True)


def documents():
    from PIL import Image
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    from xml.sax.saxutils import escape
    pdfmetrics.registerFont(TTFont('Body','C:/Windows/Fonts/calibri.ttf'))
    pdfmetrics.registerFont(TTFont('Bold','C:/Windows/Fonts/calibrib.ttf'))
    pdfmetrics.registerFont(TTFont('Mono','C:/Windows/Fonts/consola.ttf'))
    route_map();results_image()
    def text(c,x,y,s,size=12,font='Body',color=INK):
        c.setFillColor(HexColor(color));c.setFont(font,size);c.drawString(x,y,s)
    def para(c,x,y,s,width=240,size=12):
        p=Paragraph(escape(s),ParagraphStyle('p',fontName='Body',fontSize=size,leading=size*1.35,textColor=HexColor(INK)))
        _,h=p.wrap(width,900);p.drawOn(c,x,y-h);return y-h
    def picture(c,path,x,y,w,h):
        with Image.open(path) as im:
            iw,ih=im.size
        factor=min(w/iw,h/ih);dw,dh=iw*factor,ih*factor
        c.drawImage(str(path),x+(w-dw)/2,y+(h-dh)/2,dw,dh)
    source=(ROOT/'output/cv-authoring/delivered-components/pseudocode.txt').read_text(encoding='utf-8')
    chunks=re.split(r'(?=ALGORITHM \d:)',source)[1:]+EXTRA_ALGORITHMS
    COMPONENTS.mkdir(parents=True,exist_ok=True)
    pseudo=COMPONENTS/'SpatialMind_IR_Pseudocode.pdf'
    c=canvas.Canvas(str(pseudo),pagesize=(595.28,841.89))
    c.setTitle('SpatialMind + Gazebo: Full IR Pseudocode')
    for i,chunk in enumerate(chunks):
        text(c,40,800,'SPATIALMIND + GAZEBO',11,'Bold')
        text(c,40,775,'Intelligent Robotics / pseudocode',22,'Bold')
        lines=chunk.strip().splitlines()
        y=733
        for j,line in enumerate(lines):
            if len(line)>74:
                raise ValueError('Pseudocode line too long: '+line)
            text(c,40,y,line,10.5,'Mono');y-=17
        if y<84:raise ValueError('Pseudocode page overflow')
        text(c,40,48,f'Full pipeline: perception → simulation → planning → control → verification',9)
        text(c,520,48,f'{i+1} / {len(chunks)}',9)
        c.showPage()
    c.save()
    (WORK/'pseudocode.txt').write_text('SPATIALMIND + GAZEBO / FULL IR IMPLEMENTATION\n\n'+'\n\n'.join(chunks),encoding='utf-8')
    # Choose screenshots from the actual capture manifest, not simulated art.
    def actual(hazard,phases,index=.5):
        base=CAP/hazard;rows=json.loads((base/'frames.json').read_text())
        chosen=[r for r in rows if r['phase'] in phases]
        if not chosen:raise ValueError((hazard,phases))
        return base/chosen[min(len(chosen)-1,int((len(chosen)-1)*index))]['file']
    shots=ROOT/'output/cv-authoring/screenshots'
    def spatialmind_last(manifest):
        base=ROOT/'tmp/cv-simulations'
        return base/json.loads((base/manifest).read_text())[-1]['file']
    pages=[
      ('From phone video to a defined room',shots/'04-automatic-structure.jpg',[
       ('Working of the program','SpatialMind selects overlapping frames, registers views with COLMAP, and fuses material and object predictions onto observed surfaces. Geometric fitting produces a defined room structure.'),
       ('Recorded output','The CV example selected 30 frames, registered 22 views and produced 11 object assemblies: two retained detector tracks, seven estimates and two unclassified objects.'),
       ('Source','Existing SpatialMind screenshot. Camera-height scale and hidden supports are assumptions unless measured evidence is supplied.')]),
      ('Material and object inference evidence',shots/'07-material-evidence.png',[
       ('Logic','SegFormer predicts material masks. YOLO predicts object instances. Calibrated camera projection and multi-view agreement link image evidence to geometry.'),
       ('Output','Material masks, confidence and supporting views are retained. Established identities are protected; uncertain estimates remain distinguishable from detections.'),
       ('Interpretation','This screenshot shows achieved inference output. No measured classification accuracy is claimed.')]),
      ('Object identities and defined structure',shots/'05-object-identities.jpg',[
       ('Logic','Floor and wall fitting establish a room frame. Residual geometry is split into outlines and assemblies before uncertain object categories are estimated.'),
       ('Output','The interface separates established detections, estimates and unclassified geometry. The original MP4 explains the reconstruction and the SpatialMind fire, earthquake and flood scenarios.'),
       ('Full IR scope','Gazebo adds motion planning and physical package retrieval to this perception-and-simulation workflow.')]),
      ('SpatialMind: fire output',spatialmind_last('fire-recording.json'),[
       ('Reference input','A 180 s fire scenario with 600 kW imposed floor exposure, as explained in the existing video.'),
       ('Program logic','Combustible parts consume fuel and char. Thermal weakening can release supports. Noncombustible metal does not become fuel.'),
       ('Achieved output','Actual saved SpatialMind viewer state with flames, changed components and material response. These computed reference states are distinct from the separate strong Gazebo suite.')]),
      ('SpatialMind: earthquake output',spatialmind_last('quake-recording.json'),[
       ('Reference input','A 12 s run with the M9 reference preset and 1.5 g imposed acceleration.'),
       ('Program logic','Ground motion, contacts, restraints and reference wall response govern motion, connection release and the final state.'),
       ('Achieved output','Actual saved SpatialMind viewer state. Magnitude alone does not determine local shaking; structural period and other physical parameters remain assumptions.')]),
      ('SpatialMind: flood output',spatialmind_last('flood-recording.json'),[
       ('Reference input','The stronger shown case uses 1.2 m inside water, 0.6 m outside water and 0.8 m/s current. The existing video also includes a gentler equal-level case.'),
       ('Program logic','Submerged volume, mass, buoyancy, current drag and pressure difference determine motion and possible wall failure.'),
       ('Achieved output','Actual saved viewer state with released and transported parts. The program reports debris outside the room instead of treating those parts as deleted.')]),
      ('Gazebo: earthquake and collision aftermath',actual('earthquake',['rescue_approach'],.1),[
       ('Working','Normal patrol returns to base before recorded earthquake/settling playback. The program then restores native Gazebo collisions for the settled debris.'),
       ('Output','Fresh Gazebo capture from the saved enhanced earthquake mission. The retained obstacles constrain the subsequent robot route.'),
       ('Scene provenance','The Gazebo suite uses an earlier video-reviewed hostel proxy, 6.4 × 7.2 × 2.75 reference metres. It is not the exact automatic CV example shown earlier in this report.')]),
      ('Route planning: original path versus detour',WORK/'route-map.png',[
       ('Logic','A* searches an inflated 0.10 m grid. The saved robot radius is 0.35 m with a 0.05 m planning margin. Diagonal corner cutting is rejected.'),
       ('Output','The direct intact path is blocked by fallen wall geometry. The aftermath path bends around it. This is a visualization of saved mission paths, not a Gazebo screenshot.'),
       ('Localization','The controller uses Gazebo ground-truth pose feedback and known geometry, not lidar or SLAM.')]),
      ('Gazebo: package pickup and delivery',actual('earthquake-close',['package_delivered'],.5),[
       ('Logic','Approach a reachable bearing, confirm the coupler, lift, retract, follow the loaded-clearance route, then lower and release at base.'),
       ('Output','Fresh recorded delivery state. Wheel, carriage and package feedback drive the control loop; a blocked route or stale feedback produces a failure instead of teleporting the robot.'),
       ('What is retrieved','The target is a marked package attached through a simulated detachable joint. It is not a person or a learned grasping demonstration.')]),
      ('Gazebo: fire event and material response',ROOT/'data/verification/gazebo-enhanced-fire-event-final.png',[
       ('Logic','The reference external fire heats components. Combustibles can lose fuel; thermal weakening and plastic softening can change the final structure.'),
       ('Output','Actual saved Gazebo fire-event screenshot. The video also includes fresh fire playback captures. The full audited fire mission delivered its package.'),
       ('Evidence boundary','Metal does not consume fuel. The fire route did not demonstrate a wall detour. The animation replays recorded states; no CFD or robot exposure test is claimed.')]),
      ('Gazebo: flood event and debris',actual('flood',['disaster_playback'],.72),[
       ('Logic','Prescribed water levels and current produce buoyancy, drag and pressure differences. Released and transported parts remain in the aftermath geometry.'),
       ('Output','Fresh Gazebo flood capture. The saved full mission retained 98 collision parts, including 34 wall-debris parts, and delivered its package.'),
       ('Execution scope','Robot retrieval uses the restored settled aftermath. The run does not establish robot survival in active floodwater or demonstrate a flood wall detour.')]),
      ('Achieved results across all three hazards',WORK/'results.png',[
       ('Saved suite audit','Earthquake: 977 robot poses, 0.202 m delivery error. Fire: 2,703 poses, 0.200 m. Flood: 2,078 poses, 0.201 m. All three passed the saved navigation and delivery checks.'),
       ('Checks','5,758 actual robot poses, connecting navigation segments and 60 live replay pose checks. Only the earthquake target demonstrates the selected wall-slab detour.'),
       ('Deliverables','Full pseudocode, this output screenshot report, and the existing narrated MP4 extended with Gazebo. Reference dimensions, materials and hazards limit real-world conclusions.')]),
    ]
    report=COMPONENTS/'SpatialMind_IR_Output_Screenshots.pdf'
    c=canvas.Canvas(str(report),pagesize=(841.89,595.28))
    c.setTitle('SpatialMind + Gazebo: IR Output Screenshots')
    source_records=[]
    for i,(title,path,blocks) in enumerate(pages):
        text(c,35,562,'SPATIALMIND + GAZEBO / INTELLIGENT ROBOTICS',10,'Bold')
        text(c,35,529,title,23,'Bold')
        c.setFillColor(HexColor('#eee9e2'));c.rect(30,86,495,415,fill=1,stroke=0)
        picture(c,path,36,92,483,403)
        y=496
        for heading,body in blocks:
            text(c,550,y,heading,13,'Bold');y-=12
            y=para(c,550,y,body,255,12)-23
        if y<70:raise ValueError('Screenshot page overflow: '+title)
        text(c,35,55,'Actual program output; diagrams and audit summaries are explicitly labelled.',9)
        text(c,35,37,'Prepared 27 October 2026 / Reference simulation and synthetic video narration',9)
        text(c,765,37,f'{i+1} / {len(pages)}',9)
        c.showPage()
        source_records.append({'page':i+1,'title':title,'source':str(path.relative_to(ROOT))})
    c.save()
    (WORK/'screenshot-sources.json').write_text(json.dumps(source_records,indent=2))
    for path in [pseudo,report]:
        dest=ROOT/'output/pdf'/path.name;shutil.copy2(path,dest)
        print(path,flush=True)


def combine():
    """Create the CV-style report: contents, screenshots, then pseudocode."""
    import io
    from PIL import Image
    from pypdf import PdfReader,PdfWriter
    import pypdfium2 as pdfium
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.colors import HexColor
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle
    pdfmetrics.registerFont(TTFont('IRBody','C:/Windows/Fonts/calibri.ttf'))
    pdfmetrics.registerFont(TTFont('IRBold','C:/Windows/Fonts/calibrib.ttf'))
    pdfmetrics.registerFont(TTFont('IRCode','C:/Windows/Fonts/consola.ttf'))
    work=ROOT/'tmp/pdfs/ir-combined';work.mkdir(parents=True,exist_ok=True)
    pseudo=(WORK/'pseudocode.txt').read_text(encoding='utf-8')
    blocks=re.split(r'(?=ALGORITHM \d:)',pseudo)[1:]
    assert len(blocks)==7
    shots=PdfReader(COMPONENTS/'SpatialMind_IR_Output_Screenshots.pdf')
    assert len(shots.pages)==12
    total=1+len(shots.pages)+len(blocks)
    new=work/'cover-and-pseudocode.pdf'
    c=canvas.Canvas(str(new),pagesize=(841.89,595.28))
    def text(x,y,value,size=12,bold=False,color=INK):
        c.setFillColor(HexColor(color));c.setFont('IRBold' if bold else 'IRBody',size);c.drawString(x,y,value)
    def para(x,y,value,width=750,size=12):
        p=Paragraph(value,ParagraphStyle('ir',fontName='IRBody',fontSize=size,leading=size*1.3,textColor=HexColor(INK)))
        _,h=p.wrap(width,500);p.drawOn(c,x,y-h);return y-h
    def start(title,subtitle,page):
        c.setFillColor(HexColor(WHITE));c.rect(0,0,842,596,fill=1,stroke=0)
        c.setFillColor(HexColor(INK));c.rect(0,505,842,91,fill=1,stroke=0)
        text(42,560,'SPATIALMIND + GAZEBO / INTELLIGENT ROBOTICS',10,True,GOLD)
        text(42,524,title,25,True,WHITE);text(42,481,subtitle,12)
        text(42,22,'Perception, reference disasters, planning and robot package retrieval',9)
        text(758,22,f'{page:02d} / {total}',10,True)
    start('Intelligent Robotics Implementation',
          'Written report: pseudocode, achieved-output screenshots and program logic.',1)
    pic=ROOT/'tmp/ir-gazebo/earthquake-close/frames/00045.png'
    with Image.open(pic) as im:iw,ih=im.size
    scale=min(365/iw,248/ih)
    c.drawImage(str(pic),42+(365-iw*scale)/2,208+(248-ih*scale)/2,iw*scale,ih*scale)
    text(438,438,'Contents',18,True)
    contents=[('Room, materials and object identities','2-4'),
              ('SpatialMind disaster outputs','5-7'),
              ('Gazebo, routes, pickup and delivery','8-10'),
              ('Gazebo fire, flood and verified results','11-13'),
              ('Pseudocode: seven algorithms','14-20')]
    for i,(title,pages) in enumerate(contents):
        text(438,405-i*29,title,12);text(755,405-i*29,pages,12,True)
    para(438,248,'The complete SpatialMind + Gazebo workflow: reconstruction, defined geometry, reference hazards, A* navigation and feedback-controlled package retrieval.',355,12)
    c.setFillColor(HexColor('#ead9bd'));c.roundRect(42,105,758,80,10,fill=1,stroke=0)
    text(64,158,'Video explanation - separate assignment attachment',16,True)
    text(64,136,'9:59 / English narration and captions / Gazebo section begins at 5:55',12)
    text(64,116,'Upload SpatialMind_IR_Explanation.mp4 alongside this PDF in the same assignment.',11)
    para(42,84,'The pseudocode and screenshots are combined in this report. The full narrated video is supplied separately as an MP4. Scenario assumptions and the distinction between saved hazard replay and robot collision navigation are documented in the report.',750,11)
    c.showPage()
    subtitles=['Capture, camera registration and visible material/object evidence',
        'Defined geometry first; estimates preserve established identities',
        'Material-aware reference disasters and saved-state playback',
        'Room export, target selection and Gazebo scene transitions',
        'Clearance-aware A* search and collision-checked path smoothing',
        'Robot feedback control, mechanical coupling and verified delivery',
        'Pose traces, retained collision geometry and achieved output']
    for i,block in enumerate(blocks):
        start(f'Pseudocode / Algorithm {i+1}',subtitles[i],14+i)
        c.setFont('IRCode',10);c.setFillColor(HexColor(INK));y=451
        for line in block.strip().splitlines():
            assert pdfmetrics.stringWidth(line,'IRCode',10)<755
            c.drawString(43,y,line);y-=11.5
        assert y>43
        c.showPage()
    c.save()
    pages=PdfReader(new);writer=PdfWriter();writer.add_page(pages.pages[0])
    for i,page in enumerate(shots.pages):
        overlay_bytes=io.BytesIO();overlay=canvas.Canvas(overlay_bytes,pagesize=(841.89,595.28))
        overlay.setFillColor(HexColor('#ffffff'));overlay.rect(750,27,68,23,fill=1,stroke=0)
        overlay.setFillColor(HexColor(INK));overlay.setFont('IRBold',10)
        overlay.drawString(758,37,f'{i+2:02d} / {total}');overlay.save();overlay_bytes.seek(0)
        page.merge_page(PdfReader(overlay_bytes).pages[0]);writer.add_page(page)
    for page in pages.pages[1:]:writer.add_page(page)
    writer.add_outline_item('Contents and video attachment',0)
    sources=json.loads((WORK/'screenshot-sources.json').read_text())
    for i,row in enumerate(sources):writer.add_outline_item(row['title'],i+1)
    for i,title in enumerate(subtitles):writer.add_outline_item(f'Algorithm {i+1}: {title}',i+13)
    writer.page_mode='/UseOutlines'
    writer.add_metadata({'/Title':'SpatialMind + Gazebo - Intelligent Robotics Report',
        '/Subject':'Combined pseudocode and achieved-output screenshots; narrated video supplied separately',
        '/Author':'SpatialMind project'})
    final=ROOT/'output/pdf/SpatialMind_IR_Report.pdf'
    with final.open('wb') as f:writer.write(f)
    check=PdfReader(final);assert len(check.pages)==total and not list(check.attachments)
    assert all(p.extract_text().strip() for p in check.pages)
    assert all(abs(float(p.mediabox.width)-841.89)<.1 for p in check.pages)
    shutil.copy2(final,OUT/final.name)
    # Preserve the earlier standalone files outside the upload folder.
    archived=ROOT/'output/ir-authoring/previous-separate-submission'
    archived.mkdir(parents=True,exist_ok=True)
    for name in ['SpatialMind_IR_Pseudocode.pdf','SpatialMind_IR_Output_Screenshots.pdf']:
        src=OUT/name;dest=archived/name
        assert src.resolve().is_relative_to((ROOT/'output').resolve())
        assert dest.resolve().is_relative_to((ROOT/'output').resolve())
        if src.exists():
            if dest.exists():raise RuntimeError('Archive already exists; preserve and inspect '+str(dest))
            src.rename(dest)
    doc=pdfium.PdfDocument(str(final));thumbs=[]
    for i in range(len(doc)):
        im=doc[i].render(scale=1.3).to_pil();im.save(work/f'page-{i+1:02}.png')
        im.thumbnail((420,298));thumbs.append(im)
    for start in range(0,total,10):
        sheet=Image.new('RGB',(420*2,310*5),'#ddd')
        for j,im in enumerate(thumbs[start:start+10]):sheet.paste(im,((j%2)*420,(j//2)*310))
        sheet.save(work/f'review-{start//10+1}.png')
    report={'pages':total,'screenshot_pages':12,'pseudocode_algorithms':7,'embedded_attachments':0,
        'all_landscape':True,'video_sha256':hashlib.sha256((OUT/'SpatialMind_IR_Explanation.mp4').read_bytes()).hexdigest()}
    (work/'verification.json').write_text(json.dumps(report,indent=2))
    print('Created combined report:',final,report,flush=True)


def package():
    files=['SpatialMind_IR_Report.pdf','SpatialMind_IR_Explanation.mp4']
    archive=ROOT/'output/SpatialMind_IR_Submission.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for name in files:
            assert (OUT/name).stat().st_size>0
            z.write(OUT/name,name)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and z.namelist()==files
    hashes={name:hashlib.sha256((OUT/name).read_bytes()).hexdigest() for name in files}
    hashes['source_mp4']=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    (WORK/'SHA256SUMS.json').write_text(json.dumps(hashes,indent=2))
    assert sorted(p.name for p in OUT.iterdir())==sorted(files)
    print('Verified report-and-video package:',archive,flush=True)


def verify():
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    from PIL import Image,ImageDraw
    evidence={}
    for name in ['SpatialMind_IR_Report.pdf']:
        path=OUT/name;reader=PdfReader(path)
        evidence[name]={'pages':len(reader.pages),'all_pages_have_text':all(p.extract_text().strip() for p in reader.pages)}
        assert evidence[name]['all_pages_have_text']
        doc=pdfium.PdfDocument(str(path));thumbs=[]
        for i in range(len(doc)):
            im=doc[i].render(scale=1.4).to_pil();im.save(WORK/(path.stem+f'-{i+1:02}.png'))
            im.thumbnail((420,580));thumbs.append(im)
        sheet=Image.new('RGB',(420*3,610*math.ceil(len(thumbs)/3)),'#ccc')
        for i,im in enumerate(thumbs):sheet.paste(im,((i%3)*420,(i//3)*610))
        sheet.save(WORK/(path.stem+'-contact.png'))
    path=OUT/'SpatialMind_IR_Explanation.mp4'
    if path.exists():
        meta=probe(path);evidence['video']={'duration':meta['format']['duration'],'streams':[{k:s.get(k) for k in ['codec_type','codec_name','width','height','sample_rate']} for s in meta['streams']]}
        run([FF,'-v','error','-i',path,'-f','null','-'])
        # Verify that the first section retains every source video packet.
        def packets(p):
            return json.loads(run([FP,'-v','error','-select_streams','v:0','-show_packets','-show_data_hash','sha256','-show_entries','packet=data_hash','-of','json',p]))['packets']
        before=packets(SOURCE);after=packets(path)
        assert before==after[:len(before)]
        evidence['original_video_packets_preserved']=len(before)
    (WORK/'verification.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps(evidence),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['voice','video','documents','combine','package','verify'])
    parser.add_argument('--prefix-only',action='store_true',help='Render the first three added video scenes without assembling the final film')
    args=parser.parse_args();OUT.mkdir(parents=True,exist_ok=True);WORK.mkdir(parents=True,exist_ok=True)
    if args.stage=='video':video(args.prefix_only)
    else:globals()[args.stage]()
