"""Append recorded SpatialMind disaster outputs and deliver only the three requested files.

The source captures are real viewer states. This edits presentation media; it does
not place room objects, change material evidence, or run a reconstruction.
"""
from __future__ import annotations
import argparse, json, math, re, shutil, subprocess, wave, zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'tmp/cv-simulations'
OLD = ROOT / 'output/cv-authoring'
OUT = ROOT / 'output/cv-submission'
FF = ROOT / 'tmp/cv-media/bin/ffmpeg.exe'
FP = ROOT / 'tmp/cv-media/bin/ffprobe.exe'
INK, PANEL, GOLD, WHITE, MUTED = '#332b27', '#4b4039', '#e5bd86', '#faf7f2', '#dfd5cb'

SCENES = [
 dict(id='fire', title='Fire: fuel, heating and strength loss', kicker='08 / SPATIALMIND DISASTER SCENARIOS',
      recording='fire-recording.json', timing='recorded playback',
      bullets=['180 s reference scenario / 600 kW imposed floor exposure',
               'Combustible parts consume fuel and char; heated connections can weaken.',
               'Metal is not fuel. Estimated wood remains a disclosed scenario assumption.'],
      voice='The defined room also drives disaster scenarios inside Spatial Mind. This fire run applies heat across the floor and plays back three minutes of computed response. Combustible parts char and lose fuel, while thermal strength loss can release supports. Metal does not become fuel. Unknown surfaces stay unknown; category based material assumptions are separate from observed labels. These are illustrative scenarios, not validated fire predictions.'),
 dict(id='quake', title='Earthquake: motion and released parts', kicker='09 / SPATIALMIND DISASTER SCENARIOS',
      recording='quake-recording.json', timing='sampled computed timeline',
      bullets=['12 s run / M9 reference preset / 1.5 g input',
               'Contacts, constraints, breakage and wall-panel response affect the final poses.',
               'Magnitude alone does not determine local shaking; the structural period is assumed.'],
      voice='The earthquake run applies ground acceleration to the same defined objects and walls. Contact forces, restraints, breakable connections, and the assumed wall response change the result over time. The display shows movement and released parts, rather than only a damage overlay. This magnitude nine reference preset uses one point five g of acceleration. Magnitude alone does not determine local shaking, and the wall period is an assumption.'),
 dict(id='flood', title='Flood: rising water and object transport', kicker='10 / SPATIALMIND DISASTER SCENARIOS',
      recording='flood-balanced-recording.json', timing='sampled computed timeline',
      bullets=['30 s run / 1.2 m water / 0.2 m/s current',
               'Submerged volume, estimated mass, buoyancy, drag and contacts govern motion.',
               'Equal inside/outside levels remove the net hydrostatic wall-pressure difference.'],
      voice='Flood water rises from the floor. The program samples submerged volume through the height of each component, then applies buoyancy, drag, gravity, and contact response. This run uses one point two metres of water and a gentle current. Equal water levels inside and outside remove the hydrostatic pressure difference. Object mass, trapped air, and wet material properties remain reference assumptions.'),
 dict(id='flood-force', title='Flood aftermath: pressure and failure', kicker='11 / SPATIALMIND DISASTER SCENARIOS',
      recording='flood-recording.json', timing='recorded playback',
      bullets=['1.2 m inside / 0.6 m outside / 0.8 m/s current',
               'Greater pressure difference and flow release panels and carry debris outside.',
               'This is a rigid-body reference model, not a fluid or building-safety validation.'],
      voice='A second flood run raises the pressure difference and current. Wall panels and furniture parts can release, and the flow transports debris beyond the room. The viewer reports those transported pieces instead of treating them as deleted objects. Together, these scenarios demonstrate how the computer vision structure becomes a simulation input. Accurate real world prediction would still need measured dimensions, verified materials, connections, and validated hazard models.'),
]

PSEUDO_C = '''ALGORITHM 3: MATERIAL-AWARE REFERENCE SCENARIO AND PLAYBACK
INPUT: defined structure S; hazard H; time-varying scenario inputs Q
OUTPUT: saved object poses, material responses and event timeline

1  Build rigid bodies and contacts from the defined assemblies.
2  Preserve observed labels and protected object identities.
3  Resolve scenario properties from supported material labels;
       keep any estimated-category fallback explicitly assumed.
4  Record scale, mass, thickness, restraint and hazard assumptions.
5  FOR each solver time step t:
       IF H is FIRE:
           Apply the specified heat source; integrate heating.
           Consume combustible fuel and update char/deformation.
           Reduce remaining support strength; release failed supports.
           Noncombustible metal does not become fuel.
       IF H is EARTHQUAKE:
           Apply the selected ground acceleration history.
           Evaluate reference wall response and connection loads.
           Release failed joints / wall panels where enabled.
       IF H is FLOOD:
           Raise water to the prescribed level.
           Sample submerged volume across component layers.
           Apply buoyancy, current drag and wet-property changes.
           Evaluate inside-minus-outside pressure and wall loads.
       Integrate gravity, contacts and released-body motion.
       Save poses, material state, events and transported bodies.
6  Replay saved states on the defined structure in SpatialMind.
7  Distinguish observed labels from all scenario assumptions.
NOTE: this is an illustrative rigid-body/reference model, not CFD,
      a measured disaster forecast or a structural safety assessment.
'''

def run(args):
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if p.returncode: raise RuntimeError(p.stderr[-5000:])
    return p.stdout

def font(size, bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/'+('calibrib.ttf' if bold else 'calibri.ttf'),size)

def wrapped(draw, xy, text, width, size=30, color=WHITE, bold=False, leading=1.28):
    x,y=xy; f=font(size,bold); line=''
    for word in text.split():
        trial=(line+' '+word).strip()
        if draw.textlength(trial,font=f)>width and line:
            draw.text((x,y),line,font=f,fill=color);y+=size*leading;line=word
        else:line=trial
    if line:draw.text((x,y),line,font=f,fill=color);y+=size*leading
    return y

def archive():
    # Verify both absolute paths before moving a directory on Windows.
    for path in (OLD,OUT):
        if not path.resolve().is_relative_to((ROOT/'output').resolve()): raise ValueError(path)
    if not OLD.exists():
        if not (OUT/'composition').exists(): raise RuntimeError('Original authoring folder is missing')
        OUT.rename(OLD)
    OUT.mkdir(parents=True,exist_ok=True)

def voice():
    import onnxruntime as ort
    import soundfile as sf
    from kokoro_onnx import Kokoro
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    cache=Path.home()/'.cache/hyperframes/tts'
    session=ort.InferenceSession(str(cache/'models/kokoro-v1.0.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    model=Kokoro.from_session(session,str(cache/'voices/voices-v1.0.bin'))
    for s in SCENES:
        p=WORK/(s['id']+'.wav')
        if not p.exists():
            audio,rate=model.create(s['voice'],voice='af_heart',speed=.96,lang='en-us')
            sf.write(p,audio,rate)
        with wave.open(str(p),'rb') as w:s['duration']=w.getnframes()/w.getframerate()+1.5
        print(s['id'],round(s['duration'],2),flush=True)
    (WORK/'revision-scenes.json').write_text(json.dumps(SCENES,indent=2),encoding='utf-8')

def stamp(seconds):
    ms=round(seconds*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def video():
    scenes=json.loads((WORK/'revision-scenes.json').read_text())
    base=float(json.loads(run([FP,'-v','error','-show_entries','format=duration','-of','json',OLD/'SpatialMind_CV_Explanation.mp4']))['format']['duration'])
    existing=(OLD/'SpatialMind_CV_Explanation.srt').read_text(encoding='utf-8').strip()
    cues=[existing+'\n'];number=int(re.findall(r'(?:^|\n\n)(\d+)\n',existing)[-1])+1
    offset=base
    for idx,s in enumerate(scenes):
        duration=math.ceil(s['duration']*30)/30;s['duration']=duration;s['start']=offset
        bg=Image.new('RGB',(1920,1080),INK);d=ImageDraw.Draw(bg)
        d.text((65,45),s['kicker'],font=font(25,True),fill=GOLD)
        d.text((65,93),s['title'],font=font(56,True),fill=WHITE)
        d.rounded_rectangle((55,195,1160,935),radius=20,fill=PANEL)
        y=230
        for j,t in enumerate(s['bullets']):
            d.text((1220,y),f'0{j+1}',font=font(25,True),fill=GOLD);y+=43
            y=wrapped(d,(1220,y),t,610,size=30)+42
        wrapped(d,(1220,823),'ACTUAL SPATIALMIND OUTPUT\n'+s['timing'],610,size=23,color=MUTED)
        d.text((65,1038),'Reference scenarios / assumed physical properties / synthetic narration',font=font(22),fill=MUTED)
        bg.save(WORK/(s['id']+'-background.png'))
        data=json.loads((WORK/s['recording']).read_text())
        # Preserve the recorded time order. Stretch playback to fit narration,
        # holding the beginning and end; do not synthesize object motion.
        end=data[-1]['time'];moving=duration-3.0;entries=[]
        for n,row in enumerate(data):
            nexttime=data[n+1]['time'] if n+1<len(data) else end
            delta=(nexttime-row['time'])/end*moving
            if n==0:delta+=1.5
            if n==len(data)-1:delta+=1.5
            entries.extend(["file '"+str((WORK/row['file']).resolve()).replace('\\','/')+"'",f'duration {max(delta,.001):.6f}'])
        entries.append("file '"+str((WORK/data[-1]['file']).resolve()).replace('\\','/')+"'")
        listing=WORK/(s['id']+'.ffconcat');listing.write_text('ffconcat version 1.0\n'+'\n'.join(entries),encoding='utf-8')
        local=[];ass_events=[];t=0.25
        sentences=re.split(r'(?<=[.!?])\s+',s['voice']);weight=sum(len(x.split()) for x in sentences)
        for sentence in sentences:
            finish=t+(duration-1.5)*len(sentence.split())/weight
            local.append(f'{len(local)+1}\n{stamp(t)} --> {stamp(finish)}\n{sentence}\n')
            def astamp(value):
                cs=round(value*100);h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);sec,cs=divmod(cs,100)
                return f'{h}:{m:02}:{sec:02}.{cs:02}'
            ass_events.append(f'Dialogue: 0,{astamp(t)},{astamp(finish)},Default,,0,0,0,,{sentence}')
            cues.append(f'{number}\n{stamp(offset+t)} --> {stamp(offset+finish)}\n{sentence}\n')
            number+=1;t=finish
        (WORK/(s['id']+'.srt')).write_text('\n'.join(local),encoding='utf-8')
        (WORK/(s['id']+'.ass')).write_text('[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 0\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Calibri,34,&H00F2F7FA,&H00FFFFFF,&H00272B33,&H00272B33,0,0,0,0,100,100,0,0,3,1,0,2,90,90,70,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'+'\n'.join(ass_events),encoding='utf-8')
        # All browser imagery originates from cua_repl screenshots. Only framing,
        # captions and playback rate are edited here.
        sub=(s['id']+'.ass')
        filters=(f'[1:v]scale=1100:736:force_original_aspect_ratio=decrease,setsar=1[room];'
                 f'[0:v][room]overlay=x=55+(1105-overlay_w)/2:y=197+(736-overlay_h)/2:shortest=1,'
                 f'ass={sub}[v];'
                 f'[2:a]apad[a]')
        clip=WORK/(s['id']+'-clip.mp4')
        if not clip.exists():
            cmd=[FF,'-y','-threads','2','-loop','1','-framerate','30','-i',WORK/(s['id']+'-background.png'),'-safe','0','-f','concat','-i',listing,'-i',WORK/(s['id']+'.wav'),'-filter_complex_threads','1','-filter_complex',filters,'-map','[v]','-map','[a]','-t',str(duration),'-r','30','-c:v','libx264','-threads','2','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-movflags','+faststart',clip]
            p=subprocess.run([str(a) for a in cmd],cwd=WORK,stdout=subprocess.DEVNULL,stderr=(WORK/(s['id']+'-encode.log')).open('w'))
            if p.returncode:raise RuntimeError((WORK/(s['id']+'-encode.log')).read_text()[-3000:])
        offset+=duration;print('encoded',s['id'],flush=True)
    # Re-encode the existing film once for consistent stream parameters at joins.
    normalized=WORK/'cv-original-normalized.mp4'
    if not normalized.exists():
        run([FF,'-y','-i',OLD/'SpatialMind_CV_Explanation.mp4','-map','0:v:0','-map','0:a:0','-r','30','-c:v','libx264','-threads','2','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','2','-b:a','160k',normalized])
    parts=[normalized]+[WORK/(s['id']+'-clip.mp4') for s in scenes]
    listing=WORK/'complete.ffconcat';listing.write_text('ffconcat version 1.0\n'+'\n'.join("file '"+str(p).replace('\\','/')+"'" for p in parts))
    srt=WORK/'complete.srt';srt.write_text('\n'.join(cues),encoding='utf-8')
    run([FF,'-y','-safe','0','-f','concat','-i',listing,'-i',srt,'-map','0:v','-map','0:a','-map','1:s','-c','copy','-c:s','mov_text','-metadata:s:s:0','language=eng','-metadata:s:s:0','title=English explanation','-movflags','+faststart',OUT/'SpatialMind_CV_Explanation.mp4'])
    (WORK/'final-scenes.json').write_text(json.dumps(scenes,indent=2),encoding='utf-8')
    print('final seconds',offset,flush=True)

def document():
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.utils import ImageReader
    pdfmetrics.registerFont(TTFont('Calibri','C:/Windows/Fonts/calibri.ttf'))
    pdfmetrics.registerFont(TTFont('Calibri-Bold','C:/Windows/Fonts/calibrib.ttf'))
    path=ROOT/'output/pdf/SpatialMind_CV_Submission.pdf'
    path.parent.mkdir(exist_ok=True,parents=True)
    c=canvas.Canvas(str(path),pagesize=(842,595));c.setTitle('SpatialMind - CV and Scenario Output');page=0
    def txt(x,y,t,size=12,b=False,color=INK):
        c.setFillColor(HexColor(color));c.setFont('Calibri-Bold' if b else 'Calibri',size);c.drawString(x,y,t)
    def para(x,y,t,w=746,size=12):
        line=''
        for word in t.split():
            test=(line+' '+word).strip()
            if pdfmetrics.stringWidth(test,'Calibri',size)>w and line:txt(x,y,line,size);y-=size*1.3;line=word
            else:line=test
        if line:txt(x,y,line,size);y-=size*1.3
        return y
    def start(title,sub):
        nonlocal page
        page+=1;c.setFillColor(HexColor(WHITE));c.rect(0,0,842,595,fill=1,stroke=0)
        c.setFillColor(HexColor(INK));c.rect(0,505,842,90,fill=1,stroke=0)
        txt(42,561,'SPATIALMIND / COMPUTER VISION AND ACHIEVED OUTPUT',10,True,GOLD)
        txt(42,525,title,25,True,WHITE);txt(42,482,sub,12)
        txt(42,22,'Actual program output / 25 October 2026 / SpatialMind only',9)
        txt(782,22,f'{page:02d}',10,True)
    def img(path,x,y,w,h):
        im=Image.open(path);iw,ih=im.size;r=min(w/iw,h/ih)
        c.drawImage(ImageReader(im),x+(w-iw*r)/2,y+(h-ih*r)/2,iw*r,ih*r)
    shots=OLD/'screenshots'
    start('From a phone video to a defined structure','Motivation: make a room inspectable and useful as an input to reference scenarios.')
    img(shots/'02-input-frames.png',40,157,365,290);img(shots/'04-automatic-structure.jpg',430,157,370,290)
    txt(43,137,'Input: overlapping phone frames',14,True);txt(433,137,'Output: automatically fitted structure',14,True)
    para(43,111,'30 selected frames; 22 registered views. Feature matching and calibrated camera poses connect the images. Floor planes, wall directions, junctions and object outlines are fitted before uncertain object categories are estimated.',746,12)
    para(43,58,'11 object assemblies plus room boundaries. Reference dimensions 3.614 x 5.25 x 2.2 m use assumed camera height; unseen geometry and dimensions are not measured.',746,10.5)
    c.showPage()
    start('Recognition and protected estimation','Learned image evidence is kept distinct from estimated identity and scenario properties.')
    img(shots/'07-material-evidence.png',40,196,365,263);img(shots/'08-object-evidence.png',430,196,370,263)
    txt(43,179,'Visible materials: pretrained SegFormer',14,True);txt(433,179,'Object instances: pretrained YOLO',14,True)
    para(43,154,'Material pixels require confidence >= 0.60. Visible-view fusion requires at least two supporting views. Low evidence remains unknown; visible appearance does not reveal hidden construction.',355,12)
    para(433,154,'Retained detections use score >= 0.50 and shared 3D support. This example retains 2 detector tracks, 7 estimated categories and 2 unclassified objects; no human confirmation is asserted.',355,12)
    para(43,68,'The estimation pass skips established labels and protected geometry. Unclassified objects keep defined geometry. Heuristic scores are not calibrated probabilities, and pretrained predictions may be incorrect.',746,11)
    c.showPage()
    for title,sub,before,after,left,right,note in [
        ('Fire: exposure, burning and thermal weakening','180 s saved run / 600 kW imposed floor-wide exposure',
         'fire-00.jpg','fire-live-095.jpg','Initial imposed exposure','End: charred and released components',
         'Heating, finite combustible fuel, char and residual capacity affect material state and support release. Noncombustible metal is not fuel. Estimated wood properties are disclosed scenario assumptions; not every detached part is caused by heat.'),
        ('Earthquake: movement and breakage','12 s saved run / M9 reference preset / 1.5 g acceleration / 0.3 s assumed wall period',
         'quake-step-000.jpg','quake-step-060.jpg','Initial defined room','End: released parts on the floor',
         'Ground motion, gravity, contacts, joints and reference wall failure produce saved poses. Two wall-cracking events are recorded; some walls remain standing. Early contact impulses also release parts. Magnitude alone cannot determine local shaking.'),
        ('Flood: buoyancy and pressure-driven aftermath','Two saved 30 s cases with prescribed water levels and currents',
         'flood-balanced-step-060.jpg','flood-live-023.jpg','1.2 m inside/outside / 0.2 m/s','1.2 m inside, 0.6 m outside / 0.8 m/s',
         'Layered submerged-volume sampling drives buoyancy and drag. A higher pressure difference and current release panels and transport debris beyond the room. The viewer reports transported pieces. Mass, trapped air, restraints and wet properties are assumed.'),
    ]:
        start(title,sub);img(WORK/before,42,119,365,337);img(WORK/after,432,119,365,337)
        txt(43,101,left,13,True);txt(433,101,right,13,True)
        para(43,79,note,746,11);c.showPage()
    start('Implementation, scope and submission','Three deliverables: narrated video, pseudocode, and this screenshot report.')
    rows=[('CV pipeline','reconstruction.py, materials.py, objects.py'),('Defined structure','auto_structure.py, structural_completion.py, object_refinement.py'),('Hazard responses','object_dynamics.py, fire_structure.py, flood_dynamics.py, wall_failure.py'),('Playback','Saved preview states displayed on defined geometry in room-viewer.tsx')]
    y=440
    for a,b in rows:txt(43,y,a,15,True);y=para(230,y,b,566,13)-26
    y=para(43,235,'Scope and limitations: this submission shows SpatialMind only, with defined structures and 2D inference evidence. No raw scan model views or Gazebo are in the film. The hazard model is an illustrative rigid-body/reference model, not CFD or validated structural safety analysis. Real predictions require measured scale, verified materials and connections, and calibrated hazard inputs.',746,13)
    para(43,y-15,'Presentation: Brag storyboard guidance was adapted; the full Brag workflow was not run. The original CV section uses Hyperframes and FFmpeg. Real viewer captures were appended with FFmpeg. Narration is synthetic. Internal authoring and source evidence are separate from the three-file submission.',746,12)
    para(43,65,'Models: pretrained SegFormer (AllanK24/segformer-b5-finetuned-apple-dms-v2-run1), YOLO11s-seg. Geometry: COLMAP. Source structure: ac8c8f7e-791e-4683-a407-192e15e4527c.',746,10)
    c.showPage();c.save();shutil.copy2(path,OUT/path.name)
    (OUT/'pseudocode.txt').write_text((OLD/'pseudocode.txt').read_text(encoding='utf-8').rstrip()+'\n\n'+PSEUDO_C,encoding='utf-8')
    print(path,flush=True)

def package():
    names=['SpatialMind_CV_Explanation.mp4','pseudocode.txt','SpatialMind_CV_Submission.pdf']
    if sorted(p.name for p in OUT.iterdir())!=sorted(names):raise RuntimeError('Submission folder must contain exactly three files')
    for n in names:
        if (OUT/n).stat().st_size==0:raise RuntimeError(n)
    target=ROOT/'output/SpatialMind_CV_Submission.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for n in names:z.write(OUT/n,n)
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None and sorted(z.namelist())==sorted(names)
    print('Verified three-file ZIP:',target,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['archive','voice','video','document','package']);a=ap.parse_args()
    globals()[a.stage]()
