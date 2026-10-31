"""Build the CV-only submission from recorded local outputs (no Gazebo or raw scan views)."""
from __future__ import annotations
import argparse, hashlib, html, json, shutil, subprocess, textwrap, wave, zipfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/cv-authoring'
COMP = OUT / 'composition'
SRC = 'c88e25fd-35d5-4844-a4e7-31cb57e0f7a3'
DST = 'ac8c8f7e-791e-4683-a407-192e15e4527c'
MODEL = ROOT / 'backend/models' / SRC
RUN = ROOT / 'backend/runs' / SRC
FFMPEG = ROOT / 'tmp/cv-tools/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
INK, PANEL, GOLD, WHITE, MUTED = '#332b27', '#4b4039', '#e5bd86', '#faf7f2', '#dfd5cb'

PSEUDO_A = '''ALGORITHM 1: CAPTURE, RECONSTRUCT AND LABEL VISIBLE EVIDENCE
INPUT: room video V; optional measured reference R
OUTPUT: registered views C; observed geometry G; evidence E

1  Divide V into time windows; score candidate sharpness.
2  Keep sharp overlapping frames; reject unusable motion.
3  Compare original/clarified tracking features (ORB).
4  Use clarification only when it improves tracking evidence.
5  Match features; estimate calibrated camera poses with COLMAP.
6  Select the strongest connected reconstruction component.
7  Recover observed 3D surfaces from registered views.
8  Align the frame using camera trajectory and image-up checks.
9  Record view coverage; retain uncertainty and scale provenance.
10 FOR each sampled registered material view I:
       P, confidence = pretrained_SegFormer(I)
       Keep pixels with confidence >= 0.60; others = UNKNOWN.
11 FOR each registered object view I:
       D = pretrained_YOLO_instance_segmentation(I)
       Keep detections with score >= 0.50; ignore people.
12 Project masks through calibrated cameras onto visible G.
13 Fuse material votes: require >= 2 supporting views and
       sufficient weighted agreement; else retain UNKNOWN.
14 Associate same-class object masks by shared 3D support.
15 Reject tracks with too few views or observed surface faces;
       never merge two detections from the same image as one.
16 Save predictions, confidence, source views and versions.
NOTE: detector predictions are not human confirmations.'''

PSEUDO_B = '''ALGORITHM 2: DEFINED STRUCTURE, THEN SAFE ESTIMATION
INPUT: observed geometry G; evidence E; prior identities P
OUTPUT: defined structure S; separate identity groups

1  Fit robust floor and dominant perpendicular wall directions.
2  Use measured scale R when available; otherwise record the
       camera-height reference assumption (not measured scale).
3  Fit a neutral floor and room boundary planes.
4  Protect established object identities, materials and geometry.
5  Remove their supported regions from residual observations.
6  Balance residual points using a voxel grid.
7  Detect planar patches and join compatible surface junctions.
8  Separate disconnected outlines and distinct height levels.
9  Fit panel/solid assemblies using spans, dimensions, coverage
       and orientation; do not bridge unsupported outline gaps.
10 Add hidden thickness/supports only as explicit assumptions.
11 FOR each object assembly A:
       IF A has an established identity:
           Copy protected identity/material/geometry unchanged.
           CONTINUE
       Gather multi-view detector evidence for A.
       Compare shape, aspect ratios, height and room context.
       IF combined evidence supports a tentative category:
           Store ESTIMATED(category, evidence, assumptions).
       ELSE:
           Keep defined geometry; identity = UNCLASSIFIED.
12 Keep original detections, human confirmations, estimates
       and unclassified identities distinguishable in metadata.
13 Validate protected records and geometry envelopes.
14 Save a new structure version with source links; display S.
NOTE: heuristic scores are not calibrated probabilities.'''

SCENES = [
 dict(id='intro',title='From a phone scan to a defined room',kicker='SPATIALMIND / COMPUTER VISION',image='04-automatic-structure.jpg',
      bullets=['Video input','Learned surface and object evidence','Automatic structure and safe estimation'],
      voice='This is the computer vision part of Spatial Mind. The aim is to turn a phone recording into a defined, inspectable room structure. This demonstration uses saved results produced by the program. It shows the input, the recognition logic, the structure, and the remaining uncertainty.'),
 dict(id='capture',title='Capture overlapping views',kicker='01 / INPUT AND PREPROCESSING',image='02-input-frames.png',
      bullets=['Select sharp frames across time','Check overlap and tracking features','30 selected frames in this example'],
      voice='The input is a phone video of the room. The program samples frames across time, prefers sharp images, and checks that neighboring views share visual features. It can clarify tracking images when feature evidence improves. In this recorded run, thirty frames were selected. Original images remain available as evidence.'),
 dict(id='registration',title='Connect the views in 3D',kicker='02 / MULTI-VIEW GEOMETRY',image='02-input-frames.png',
      bullets=['Feature matches establish camera poses','22 of 30 views registered in the selected component','Coverage is evidence, not an accuracy score'],
      voice='Feature matching connects repeated visual points between frames. COLMAP estimates camera poses and the observed three dimensional geometry. The selected connected component registered twenty two of the thirty frames. Camera coverage is recorded so that a weak scan is not presented as a complete measurement. Unseen regions still require estimated completion.'),
 dict(id='materials',title='Predict visible surface materials',kicker='03 / LEARNED MATERIAL SEGMENTATION',image='07-material-evidence.png',
      bullets=['Pretrained SegFormer predicts pixel classes','Confidence threshold: 0.60','At least two visible views must support a 3D label'],
      voice='A pretrained SegFormer model predicts material classes for pixels in calibrated images. Low confidence pixels remain unknown. The predictions are projected onto visible three dimensional surfaces and combined across views. At least two supporting views are required. These labels describe visible appearance; they do not reveal concealed construction or guarantee the true material.'),
 dict(id='objects',title='Recognize objects across views',kicker='04 / INSTANCE SEGMENTATION',image='08-object-evidence.png',
      bullets=['YOLO instance masks separate image detections','Shared 3D support associates observations','Two retained bed tracks; predictions may be wrong'],
      voice='YOLO instance segmentation identifies separate object regions in the images. The program associates detections using shared three dimensional support, rather than treating every image detection as a new physical object. This example retained two bed tracks after multi view filtering. They are original detector predictions, not human confirmed identities, and classification mistakes remain possible.'),
 dict(id='structure',title='Fit outlines before estimating names',kicker='05 / AUTOMATIC DEFINED STRUCTURE',image='04-automatic-structure.jpg',
      bullets=['Fit floor and dominant wall directions','Group junctions, spans and distinct levels','Regularize supported outlines into defined assemblies'],
      voice='The structural algorithm fits the floor and dominant wall directions. It groups residual surface patches by junctions, spans, orientation, and height, then regularizes their outlines into defined assemblies. The program fits geometry before estimating object names. The displayed structure is generated automatically. Hidden thickness, missing boundaries, and some supports remain explicit reference assumptions.'),
 dict(id='identity',title='Estimate only what is unclassified',kicker='06 / IDENTITY PROTECTION',image='05-object-identities.jpg',
      bullets=['Established labels are skipped by estimation','7 estimated categories remain tentative','2 unclassified objects keep defined geometry'],
      voice='Estimation runs only on objects without an established identity. Existing labels, materials, and protected geometry are preserved. Shape, dimensions, context, and weaker detector evidence can support a tentative category. In this result there are two retained detections, seven estimates, and two unclassified objects. An object without a reliable name still keeps its defined geometric representation.'),
 dict(id='result',title='Inspect the achieved output',kicker='07 / OUTPUT AND LIMITATIONS',image='09-defined-structure-top.jpg',
      bullets=['11 object assemblies plus room boundaries','Neutral objects; no decorative texture required','Reference dimensions are not measured room dimensions'],
      voice='The achieved output contains eleven object assemblies plus the room boundaries. The neutral display emphasizes shape and separation. The example uses reference dimensions of about three point six by five point three by two point two meters. These come from assumptions, not a measured survey. A clean appearance does not establish exact geometry, correct identities, or structural safety.'),
 dict(id='logic',title='The program logic',kicker='08 / PSEUDOCODE',image='10-program-logic.png',
      bullets=['Capture and register evidence','Predict and fuse visible labels','Fit structure; protect labels; estimate unknowns'],
      voice='The pseudocode follows the same order as the implementation. First capture and register the evidence. Next predict material and object masks and fuse visible observations. Then fit the structure, protect established records, and estimate only unclassified objects. Versioned outputs preserve the evidence chain. This submission includes the pseudocode, actual output screenshots, and this video explanation.'),
]

def jread(p): return json.loads(p.read_text(encoding='utf-8'))
def font(n,b=False): return ImageFont.truetype('C:/Windows/Fonts/'+('calibrib.ttf' if b else 'calibri.ttf'),n)
def wrap_draw(d,xy,text,width,size=30,fill=WHITE,bold=False,spacing=8):
    x,y=xy; f=font(size,bold); line=''
    for word in text.split():
        test=(line+' '+word).strip()
        if d.textlength(test,font=f)>width and line:
            d.text((x,y),line,font=f,fill=fill); y+=size+spacing; line=word
        else: line=test
    if line: d.text((x,y),line,font=f,fill=fill); y+=size+spacing
    return y

def prepare():
    for p in [OUT,OUT/'screenshots',COMP/'assets',COMP/'compositions',OUT/'evidence']:
        p.mkdir(parents=True,exist_ok=True)
    mat=jread(MODEL/'materials/manifest.json'); obj=jread(MODEL/'objects/manifest.json')
    recon=jread(MODEL/'reconstruction.json'); layout=jread(ROOT/'backend/models'/DST/'room-layout.json')
    evidence={'source_model_id':SRC,'structure_model_id':DST,'generator':layout['generator'],
              'selected_frames':recon['frame_count'],'registered_views':recon['capture_evidence']['registered_views'],
              'object_refinement':layout['refinement'],'reference_dimensions':layout['dimensions'],
              'material_checkpoint':mat['checkpoint'],'object_checkpoint':obj['checkpoint'],
              'source_material_counts':mat['counts'],'source_material_known_fraction':mat['known_fraction'],
              'warning':'Prediction coverage is not accuracy. Dimensions are unmeasured. No human confirmation asserted.',
              'presentation_scope':'CV only; defined structures, 2D evidence and identities. No raw mesh views or Gazebo.'}
    (OUT/'evidence/provenance.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    (OUT/'pseudocode.txt').write_text('SPATIALMIND: COMPUTER VISION IMPLEMENTATION\n\n'+PSEUDO_A+'\n\n'+PSEUDO_B+'\n',encoding='utf-8')
    # Render actual selected original images with captions; no generated visual evidence.
    sheet=Image.new('RGB',(1600,1000),INK); d=ImageDraw.Draw(sheet)
    d.text((70,45),'Phone capture: selected original frames',font=font(46,True),fill=WHITE)
    for n,frame in enumerate(['frame_0004.jpg','frame_0011.jpg','frame_0019.jpg']):
        im=Image.open(RUN/'source-images'/frame).convert('RGB'); im.thumbnail((435,770))
        x=75+n*510; sheet.paste(im,(x,135)); d.text((x,925),frame,font=font(28),fill=GOLD)
    sheet.save(OUT/'screenshots/02-input-frames.png')
    # Stored calibrated image and original per-pixel inference outputs.
    frame='frame_0013'; im=Image.open(RUN/'dense/images'/f'{frame}.jpg').convert('RGB')
    labels=np.load(MODEL/mat['artifact_dir']/f'{frame}.npz')['labels']
    conf=np.load(MODEL/mat['artifact_dir']/f'{frame}.npz')['confidence']
    assert labels.shape==(im.height,im.width)
    rgb=np.array(mat['colors'],dtype=np.uint8)[labels]
    rgb[conf<mat['pixel_threshold']]=mat['colors'][0]
    overlay=Image.blend(im,Image.fromarray(rgb),.53)
    instances=np.load(MODEL/obj['artifact_dir']/f'{frame}.npz')['instances']
    objarr=np.array(im).copy(); palette=np.array([[93,193,169],[229,189,134],[216,174,186],[62,142,227]])
    for k in np.unique(instances):
        if k: objarr[instances==k]=(objarr[instances==k]*.45+palette[(int(k)-1)%4]*.55).astype('uint8')
    objim=Image.fromarray(objarr); dd=ImageDraw.Draw(objim)
    detections=jread(MODEL/obj['artifact_dir']/'detections.json')
    for det in detections:
        if det['view']==f'{frame}.jpg':
            x0,y0,x1,y1=det['box']; dd.rectangle((x0,y0,x1,y1),outline=GOLD,width=3)
            label=f"{det['label']}  {det['confidence']:.2f}"
            dd.rectangle((x0,max(0,y0-27),min(im.width,x0+260),y0),fill=INK)
            dd.text((x0+4,max(0,y0-26)),label,font=font(21,True),fill=WHITE)
    for filename,title,second,caption in [
        ('07-material-evidence.png','Material segmentation: saved model output',overlay,'Pixel predictions, not verified ground truth. Confidence below 0.60 is unknown.'),
        ('08-object-evidence.png','Object segmentation: saved model output',objim,'Image detections are predictions; multi-view filtering decides retained 3D tracks.')]:
        canvas=Image.new('RGB',(1600,1040),INK); dc=ImageDraw.Draw(canvas)
        dc.text((65,35),title,font=font(43,True),fill=WHITE)
        for x,src,tag in [(220,im,'Calibrated source image'),(900,second,'Stored predictions')]:
            copy=src.copy(); copy.thumbnail((440,780)); canvas.paste(copy,(x,110)); dc.text((x,910),tag,font=font(30,True),fill=GOLD)
        wrap_draw(dc,(70,971),caption,1460,27,MUTED)
        canvas.save(OUT/'screenshots'/filename)
    logic=Image.new('RGB',(1600,960),INK); dl=ImageDraw.Draw(logic)
    dl.text((75,55),'Evidence -> geometry -> safe estimation',font=font(48,True),fill=WHITE)
    steps=[('1','Phone video','Sharp frames + overlap'),('2','Multi-view registration','Camera poses + observed geometry'),('3','Learned labels','SegFormer materials + YOLO objects'),('4','Defined structure','Planes + junctions + outlines'),('5','Protected estimation','Skip labelled objects; estimate unknowns')]
    for n,(num,title,sub) in enumerate(steps):
        y=165+n*145
        dl.rounded_rectangle((80,y,1520,y+120),radius=16,fill=PANEL)
        dl.text((110,y+23),num,font=font(56,True),fill=GOLD)
        dl.text((210,y+13),title,font=font(38,True),fill=WHITE)
        dl.text((210,y+66),sub,font=font(30),fill=MUTED)
    logic.save(OUT/'screenshots/10-program-logic.png')
    (OUT/'scenes.json').write_text(json.dumps(SCENES,indent=2),encoding='utf-8')
    for s in SCENES:
        (COMP/'assets'/f"{s['id']}.txt").write_text(s['voice'],encoding='utf-8')
    (OUT/'narration-script.txt').write_text('\n\n'.join(f"{n+1}. {s['title']}\n{s['voice']}" for n,s in enumerate(SCENES)),encoding='utf-8')
    subprocess.run([str(FFMPEG),'-y','-ss','8','-i',str(ROOT/'backend/uploads'/f'{SRC}.webm'),'-t','28','-an','-c:v','libx264','-crf','20','-pix_fmt','yuv420p',str(COMP/'assets/phone-input.mp4')],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    print('Prepared CV-only figures, pseudocode, evidence and narration text.')

def composition():
    scenes=jread(OUT/'scenes.json'); cursor=0
    assets=COMP/'assets'
    for s in scenes:
        with wave.open(str(assets/f"{s['id']}.wav"),'rb') as w:
            seconds=w.getnframes()/w.getframerate()
        dur=round(seconds+2.4,2); s.update(start=cursor,duration=dur,voice_duration=seconds)
        cursor=round(cursor+dur,2)
    # These two planning artifacts precede every composition authoring pass.
    (OUT/'brag-plan.md').write_text('# SpatialMind academic CV walkthrough\n\nAdapted from Brag for an educational explanation; academic scope overrides its short promo default.\n\nApp: SpatialMind. Grounded claim: automatically generated neutral structure and separate identities. Hook: show the resulting defined structure first. Actual visuals: captured UI, phone input, stored 2D inference results. Length: narration-driven. Tone: polished and explanatory. Audio: local synthetic narration, intentionally no music/SFX. Caption: Computer vision implementation. Entry/action/result: video -> registered evidence -> learned labels -> defined structure -> protected estimation.\n\nLOOK: #332b27 ground, #4b4039 panel, #e5bd86 accent, #faf7f2 text; local Calibri 400/700, titles 61px, body 37px.\n\n## Storyboard\n'+'\n'.join(f"{s['start']:.2f}s + {s['duration']:.2f}s: {s['title']} ({s['image']})" for s in scenes)+'\n\n## Voiceover script\n'+(OUT/'narration-script.txt').read_text(encoding='utf-8')+'\n\nNo raw mesh views, Gazebo or disaster scenarios. No simulated processing progress.\n',encoding='utf-8')
    (OUT/'composition-brief.md').write_text(f'# Hyperframes composition brief\n\nObjective: academic explanation of CV program, logic and actual output.\nFormat: 1920 x 1080; {cursor:.2f}s. One editable sub-composition per storyboard scene.\nLOOK: ground {INK}; text {WHITE}; accent {GOLD}; local Calibri 400/700; titles 61px, body 37px, margins 130px.\nEvidence: local phone video, stored per-pixel predictions, actual SpatialMind defined-structure screenshots.\nMotion: brief seek-safe entrances, then deliberate reading holds.\nAudio: local Kokoro narration. Music/SFX intentionally omitted for academic clarity.\nAvoid: raw scan views, Gazebo, fabricated live progress, unsupported accuracy claims.\nStoryboard and narration: brag-plan.md.\n',encoding='utf-8')
    cursor=0
    for p in (OUT/'screenshots').iterdir():
        if p.suffix.lower() in ['.png','.jpg']: shutil.copy2(p,assets/p.name)
    # Use bundled GSAP, never a remote dependency at render time.
    matches=list((ROOT/'tmp/npm-cache/_npx').glob('*/node_modules/gsap/dist/gsap.min.js'))
    matches+=list((COMP/'node_modules').glob('gsap/dist/gsap.min.js'))
    if not matches: matches=list((ROOT/'frontend/node_modules').glob('gsap/dist/gsap.min.js'))
    if not matches: raise FileNotFoundError('Install local gsap before composition build')
    shutil.copy2(matches[0],assets/'gsap.min.js')
    for name in ['calibri.ttf','calibrib.ttf']:
        shutil.copy2(Path('C:/Windows/Fonts')/name,assets/name)
    hosts=[]; audio=[]; captions=[]; rubric=[]
    for i,s in enumerate(scenes):
        voice=assets/f"{s['id']}.wav"
        with wave.open(str(voice),'rb') as w: seconds=w.getnframes()/w.getframerate()
        dur=round(seconds+2.4,2); s.update(start=cursor,duration=dur,voice_duration=seconds)
        sid=s['id']; esc=html.escape
        bullets=''.join(f'<li>{esc(t)}</li>' for t in s['bullets'])
        visual=(f'<video id="{sid}-visual" class="visual clip" data-start="0" data-duration="{dur}" data-track-index="3" muted src="assets/phone-input.mp4"></video>' if sid=='capture' else f'<img id="{sid}-visual" class="visual" src="assets/{s["image"]}" alt="{esc(s["title"])}">')
        scene=f'''<template><style>
@font-face{{font-family:Calibri;src:url('assets/calibri.ttf');font-weight:400}}
@font-face{{font-family:Calibri;src:url('assets/calibrib.ttf');font-weight:700}}
#root{{position:absolute;inset:0;background:{INK};font-family:Calibri;color:{WHITE};overflow:hidden}}
.head{{position:absolute;left:130px;top:95px;width:1660px}}
.kicker{{font-size:29px;color:{GOLD};letter-spacing:3px}}
h1{{font-size:61px;margin:18px 0 0;font-weight:700;line-height:1.1}}
.visual{{position:absolute;left:130px;top:305px;width:920px;height:620px;object-fit:contain;background:{INK}}}
.notes{{position:absolute;left:1120px;top:335px;width:630px;font-size:37px;line-height:1.27}}
ul{{margin:0;padding-left:34px}} li{{padding-left:8px;margin-bottom:38px}}
.footer{{position:absolute;left:130px;bottom:78px;color:{MUTED};font-size:28px}}
.page{{position:absolute;right:155px;bottom:78px;font-size:28px;color:{GOLD}}}
</style><div id="root" data-composition-id="{sid}" data-width="1920" data-height="1080">
<div id="{sid}-head" class="head"><div class="kicker">{esc(s['kicker'])}</div><h1>{esc(s['title'])}</h1></div>
{visual}
<div id="{sid}-notes" class="notes" data-hold="true"><ul>{bullets}</ul></div>
<div class="footer">Computer vision implementation · actual saved outputs · synthetic narration</div><div class="page">{i+1:02d} / {len(scenes):02d}</div>
</div><script>
const tl=gsap.timeline({{paused:true}});
tl.fromTo('#{sid}-head',{{opacity:{1 if sid=='intro' else 0}}},{{opacity:1,duration:.45,ease:'power2.out'}},.08);
tl.fromTo('#{sid}-visual',{{opacity:{1 if sid=='intro' else 0},x:{0 if sid=='intro' else -38}}},{{opacity:1,x:0,duration:.65,ease:'power4.out'}},.22);
tl.fromTo('#{sid}-notes li',{{opacity:0,y:18}},{{opacity:1,y:0,duration:.55,stagger:.8,ease:'power3.out'}},.7);
window.__timelines['{sid}']=tl;
</script></template>'''
        (COMP/'compositions'/f'{sid}.html').write_text(scene,encoding='utf-8')
        hosts.append(f'<div id="{sid}" class="clip" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" data-start="{cursor}" data-duration="{dur}" data-track-index="1" data-track-kind="graphics" data-width="1920" data-height="1080"></div>')
        audio.append(f'<audio id="voice-{sid}" class="clip" data-start="{cursor+.65:.2f}" data-duration="{seconds:.4f}" data-track-index="2" data-volume="1" src="assets/{sid}.wav"></audio>')
        # Sentence captions timed by text length within each separately rendered narration.
        sentences=[x.strip()+'.' for x in s['voice'].split('.') if x.strip()]
        total=sum(len(x.split()) for x in sentences); t=cursor+.65
        for sentence in sentences:
            dt=seconds*len(sentence.split())/total
            captions.append((t,t+dt,sentence)); t+=dt
        rubric.append(f"{cursor:.2f}-{cursor+dur:.2f}s | {s['title']} | {s['image']} | narration then a short reading hold")
        cursor=round(cursor+dur,2)
    (OUT/'scenes.json').write_text(json.dumps(scenes,indent=2),encoding='utf-8')
    def stamp(t):
        ms=round(t*1000); return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    (OUT/'SpatialMind_CV_Explanation.srt').write_text('\n\n'.join(f'{i+1}\n{stamp(a)} --> {stamp(b)}\n{txt}' for i,(a,b,txt) in enumerate(captions))+'\n',encoding='utf-8')
    root=f'''<!doctype html><html lang="en" data-composition-variables='[{{"id":"color-ground","type":"color","label":"Background","default":"{INK}"}},{{"id":"color-accent","type":"color","label":"Accent","default":"{GOLD}"}}]'><head><meta charset="utf-8"><script src="assets/gsap.min.js"></script><style>*{{box-sizing:border-box}}html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:{INK}}}.clip{{position:absolute;inset:0}}#root{{width:1920px;height:1080px}} </style></head><body><div id="root" data-composition-id="main" data-start="0" data-duration="{cursor}" data-width="1920" data-height="1080">{''.join(hosts)}{''.join(audio)}</div><script>window.__timelines=window.__timelines||{{}};window.__timelines.main=gsap.timeline({{paused:true}});</script></body></html>'''
    (COMP/'index.html').write_text(root,encoding='utf-8')
    (OUT/'brag-plan.md').write_text('# SpatialMind academic CV walkthrough\n\nAdapted from Brag for an educational explanation; academic scope overrides its short promo default.\n\n## Planning rubric\n1. App: SpatialMind, local room-video computer vision.\n2. Grounded claim: automatically generated neutral structure and separated identities.\n3. Hook: show the resulting defined structure first.\n4. Actual visuals: captured SpatialMind UI and saved 2D inference results.\n5. Length: narration-driven, approximately 3-4 minutes.\n6. Tone: polished, explanatory, measured.\n7. Audio: local synthetic narration; intentionally no music or SFX to prioritize explanation.\n8. Caption: Computer vision implementation.\n9. Entry/action/result: video -> registered evidence -> labels -> defined structure -> protected estimation.\n\n## Storyboard\n'+'\n'.join(rubric)+'\n\n## Voiceover script\n'+(OUT/'narration-script.txt').read_text(encoding='utf-8')+'\n\nNo raw mesh views, Gazebo or disaster scenarios appear. No live processing progress is recreated.\n',encoding='utf-8')
    (OUT/'composition-brief.md').write_text(f'# Hyperframes composition brief\n\nObjective: explain the CV program, logic and actual output for academic submission.\nOutput: 1920 x 1080, {cursor:.2f} seconds, narrated MP4.\nSource: local original phone frames, recorded inference arrays, live UI captures of defined structures.\nLOOK: ground {INK}; panel {PANEL}; text {WHITE}; accent {GOLD}; Calibri 400/700 (local font); titles 61px; body 37px; margins 130px.\nBANNED: raw mesh views, Gazebo, fabricated progress, decorative generic graphics, claims of measured accuracy.\nMotion: short seek-safe entrances; readable deliberate holds.\nAudio: local Kokoro narration when available; otherwise disclosed local Windows synthetic voice. No music/SFX intentionally, for spoken academic clarity.\nPlan: brag-plan.md. Each scene is editable in compositions/.\n',encoding='utf-8')
    print(f'Composition: {len(scenes)} scenes, {cursor:.2f}s')

def voice():
    # Same Kokoro assets/voice as Hyperframes TTS; bounded threads avoid oversubscription.
    import onnxruntime as ort
    from kokoro_onnx import Kokoro
    import soundfile as sf
    cache=Path.home()/'.cache/hyperframes/tts'
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    session=ort.InferenceSession(str(cache/'models/kokoro-v1.0.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    model=Kokoro.from_session(session,str(cache/'voices/voices-v1.0.bin'))
    for s in jread(OUT/'scenes.json'):
        path=COMP/'assets'/f"{s['id']}.wav"
        if path.exists() and path.stat().st_size>10000:continue
        samples,rate=model.create(s['voice'],voice='af_heart',speed=.96,lang='en-us')
        sf.write(str(path),samples,rate)
        print(s['id'],round(len(samples)/rate,2),flush=True)

def document():
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.utils import ImageReader
    pdfmetrics.registerFont(TTFont('Calibri','C:/Windows/Fonts/calibri.ttf'))
    pdfmetrics.registerFont(TTFont('Calibri-Bold','C:/Windows/Fonts/calibrib.ttf'))
    pdfmetrics.registerFont(TTFont('Consolas','C:/Windows/Fonts/consola.ttf'))
    out=OUT/'SpatialMind_CV_Submission.pdf'; out.parent.mkdir(exist_ok=True,parents=True)
    c=canvas.Canvas(str(out),pagesize=(842,595)); c.setTitle('SpatialMind - Computer Vision Implementation'); c.setAuthor('SpatialMind project')
    page=0
    def text(x,y,txt,size=12,bold=False,color=INK):
        c.setFillColor(HexColor(color)); c.setFont('Calibri-Bold' if bold else 'Calibri',size); c.drawString(x,y,txt)
    def para(x,y,txt,w=740,size=13,color=INK):
        words=txt.split(); line=''; leading=size*1.32
        for word in words:
            test=(line+' '+word).strip()
            if pdfmetrics.stringWidth(test,'Calibri',size)>w and line:
                text(x,y,line,size,color=color);y-=leading;line=word
            else:line=test
        if line:text(x,y,line,size,color=color);y-=leading
        return y
    def start(title,sub):
        nonlocal page
        page+=1;c.setFillColor(HexColor('#faf7f2'));c.rect(0,0,842,595,fill=1,stroke=0)
        c.setFillColor(HexColor(INK));c.rect(0,505,842,90,fill=1,stroke=0)
        text(42,558,'SPATIALMIND  /  COMPUTER VISION IMPLEMENTATION',10,True,GOLD)
        text(42,525,title,25,True,WHITE);text(42,483,sub,12,color=PANEL)
        text(42,23,'CV submission | actual saved outputs | 25 October 2026',9,color=PANEL)
        text(774,23,f'{page:02d}',11,True)
    def image(name,x,y,w,h):
        p=OUT/'screenshots'/name; im=Image.open(p); iw,ih=im.size;r=min(w/iw,h/ih);dw,dh=iw*r,ih*r
        c.drawImage(ImageReader(im),x+(w-dw)/2,y+(h-dh)/2,width=dw,height=dh)
    def code(block,x=43,y=451,size=10.25):
        c.setFont('Consolas',size);c.setFillColor(HexColor(INK))
        for line in block.splitlines():c.drawString(x,y,line);y-=12.05
    start('Video to defined room structure','Pseudocode, achieved-output screenshots and explanation guide')
    para(44,451,'Motivation: turn an ordinary phone recording into an inspectable room representation with useful object and visible-material information. The project combines learned vision with geometric fitting; uncertain results remain explicit.',740,15)
    image('04-automatic-structure.jpg',43,82,365,278)
    text(439,386,'What the implementation does',17,True)
    y=354
    for t in ['Selects usable overlapping video frames.','Registers camera views and observed geometry.','Predicts materials with SegFormer and objects with YOLO.','Fits neutral room boundaries and object assemblies.','Estimates only objects without established identities.']:
        y=para(439,y,'- '+t,355,13)-9
    para(439,114,'Scope: SpatialMind computer vision only. The visuals show defined structures and 2D evidence. No raw scan models, Gazebo or disaster demonstrations are included.',355,12)
    c.showPage()
    start('Methodology and input evidence','Actual selected original images from the recorded phone scan')
    image('02-input-frames.png',42,83,475,370)
    text(548,438,'Processing order',17,True)
    y=406
    for t in ['Sharpness and temporal sampling','Overlap and feature matching','Calibrated multi-view registration','Material and instance masks','Visible-view label fusion','Plane / outline structure fitting','Protected object estimation']:
        y=para(548,y,t,246,13)-11
    para(44,61,'Recorded run: 30 selected frames; 22 registered views in the selected component. Camera coverage supports provisional interpretation, not a measured reconstruction-accuracy claim.',750,11)
    c.showPage()
    start('Pseudocode - evidence and recognition','Algorithm 1: logical summary of the implemented pipeline')
    code(PSEUDO_A,size=10.0)
    c.showPage()
    start('Pseudocode - defined structure and estimation','Algorithm 2: protected labels are excluded from estimation')
    code(PSEUDO_B,size=10.0)
    c.showPage()
    start('Achieved output: learned 2D predictions','Visualizations use the saved calibrated image and inference arrays')
    image('07-material-evidence.png',35,187,385,280)
    image('08-object-evidence.png',425,187,385,280)
    text(43,166,'Material logic',15,True);text(436,166,'Object logic',15,True)
    para(43,142,'SegFormer classifies visible surface pixels. Confidence below 0.60 remains unknown. Multi-view fusion requires at least two visible supporting views. Plaster is kept separate from drywall.',354,12)
    para(436,142,'YOLO masks are associated across views using shared 3D support. Two retained bed tracks are original model predictions. Repeated detections across images are not physical-object counts.',354,12)
    para(43,65,'These are predictions, not ground truth. The models were pretrained; this project does not claim to have trained these networks from scratch.',750,11)
    c.showPage()
    start('Achieved output: defined structure','Automatic output; no manual placement of this demonstration room')
    image('04-automatic-structure.jpg',42,112,368,340)
    image('09-defined-structure-top.jpg',432,112,368,340)
    para(43,83,'11 object assemblies plus floor and room boundaries. Geometry uses outlines, spans, junctions and distinct levels before semantic estimation. Unknown identities retain defined geometry.',750,12)
    para(43,49,'Reference dimensions: 3.614 x 5.25 x 2.2 m. Camera height, missing boundaries, panel thickness and some supports are assumptions; dimensions are not measured.',750,10.5)
    c.showPage()
    start('Identity separation and honest limitations','Original detector outputs, estimates and unclassified objects remain distinct')
    image('05-object-identities.jpg',43,72,365,380)
    text(443,439,'Saved identity groups',17,True)
    y=409
    for t in ['2 retained original detector tracks','7 estimated object categories','2 unclassified object assemblies','0 human confirmations asserted in this example']:
        y=para(443,y,t,350,13)-12
    text(443,265,'What has not been established',17,True)
    para(443,236,'A clean structure is an estimated abstraction. The scan does not prove exact dimensions, complete room coverage, hidden construction, true materials or classification accuracy. Heuristic scores are not calibrated probabilities.',352,13)
    para(443,124,'Material-label coverage is not accuracy. New completed surfaces stay unknown unless supported by evidence. The source surface coverage must not be transferred to completed geometry as a confidence score.',352,12)
    c.showPage()
    start('Implementation and evidence trail','Code modules and local artifacts used to verify this explanation')
    rows=[('reconstruction.py','Frame selection, tracking preparation, COLMAP and camera coverage'),('materials.py','Pretrained SegFormer and visible-view material fusion'),('objects.py','YOLO instance masks and multi-view object association'),('auto_structure.py','Room frame, scale provenance and automatic structure generation'),('structural_completion.py','Voxel balancing, planes, junctions and outline assemblies'),('object_refinement.py','Protected identities and estimation for unclassified objects'),('object-identities.tsx / room-viewer.tsx','Separate identity groups and interactive structural viewer')]
    y=446
    for name,desc in rows:
        text(43,y,name,12,True); y=para(295,y,desc,500,12)-17
    y=para(43,174,'Evidence: source scan '+SRC+'; generated structure '+DST+'. Generator: automatic-structure-v4. Model manifests and layout metadata are summarized in evidence/provenance.json.',750,11)
    para(43,y-9,'Dependencies/models: COLMAP; SegFormer checkpoint AllanK24/segformer-b5-finetuned-apple-dms-v2-run1; YOLO checkpoint yolo11s-seg.pt; Three.js viewer. Video presentation adapts Brag and Hyperframes, with local synthetic narration.',750,11)
    text(43,71,'References',12,True)
    text(43,53,'Project README and backend source; github.com/latent-spaces/brag; github.com/heygen-com/hyperframes',10)
    c.showPage();c.save()
    print(out)

def finish():
    """Composite native input footage over the optimized Hyperframes background."""
    scenes=jread(OUT/'scenes.json'); capture=next(s for s in scenes if s['id']=='capture')
    start=capture['start']; end=start+capture['duration']; duration=scenes[-1]['start']+scenes[-1]['duration']
    poster=OUT/'SpatialMind_CV_Poster.jpg'
    Image.open(ROOT/'tmp/cv-video-review/frame-00-at-5s.png').convert('RGB').save(poster,quality=94)
    # This delivers the same phone footage and scene timing as the editable composition;
    # only static backgrounds were deduplicated by the local renderer.
    filt=(f'[1:v]scale=920:620:force_original_aspect_ratio=decrease,'
          f'pad=920:620:(ow-iw)/2:(oh-ih)/2:color=0x332b27,setsar=1,'
          f'setpts=PTS-STARTPTS+{start}/TB[phone];'
          f'[0:v][phone]overlay=130:305:enable=\'gte(t,{start})*lt(t,{end})\':eof_action=pass[withphone];'
          f'[withphone][3:v]overlay=0:0:enable=\'eq(n,0)\':eof_action=pass[v]')
    final=OUT/'SpatialMind_CV_Explanation.mp4'
    cmd=[str(ROOT/'tmp/cv-media/bin/ffmpeg.exe'),'-y','-i',str(ROOT/'tmp/SpatialMind_CV_background.mp4'),
         '-i',str(COMP/'assets/phone-input.mp4'),'-i',str(OUT/'SpatialMind_CV_Explanation.srt'),
         '-i',str(poster),'-filter_complex',filt,'-map','[v]','-map','0:a:0','-map','2:s:0',
         '-t',str(duration),'-r','30','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',
         '-c:a','copy','-c:s','mov_text','-metadata:s:s:0','language=eng','-metadata:s:s:0','title=English explanation',
         '-metadata','title=SpatialMind - Computer Vision Implementation','-movflags','+faststart',str(final)]
    with (ROOT/'data/verification/cv-submission-video-finalize.log').open('w',encoding='utf-8') as log:
        subprocess.run(cmd,check=True,stdout=log,stderr=log)
    probe=subprocess.run([str(ROOT/'tmp/cv-media/bin/ffprobe.exe'),'-v','error','-show_streams','-show_format','-of','json',str(final)],capture_output=True,text=True,check=True)
    metadata=json.loads(probe.stdout); (OUT/'evidence/video-metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    streams=metadata['streams'];video=next(s for s in streams if s['codec_type']=='video')
    assert (video['width'],video['height'])==(1920,1080)
    assert abs(float(metadata['format']['duration'])-duration)<.12
    assert any(s['codec_type']=='audio' for s in streams)
    assert any(s['codec_type']=='subtitle' for s in streams)
    assert all('mesh' not in p.name.lower() for p in (OUT/'screenshots').iterdir())
    package()

def package():
    targets=['SpatialMind_CV_Explanation.mp4','SpatialMind_CV_Explanation.srt','SpatialMind_CV_Poster.jpg',
             'SpatialMind_CV_Submission.pdf','pseudocode.txt','narration-script.txt','START-HERE.txt',
             'brag-plan.md','composition-brief.md']
    paths=[OUT/p for p in targets]
    paths+=sorted((OUT/'screenshots').glob('*'))+sorted((OUT/'evidence').glob('*'))
    assert all(p.is_file() and p.stat().st_size>0 for p in paths)
    manifest={str(p.relative_to(OUT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    sums=OUT/'SHA256SUMS.json';sums.write_text(json.dumps(manifest,indent=2),encoding='utf-8');paths.append(sums)
    zip_path=OUT/'SpatialMind_CV_Authoring.zip'
    with zipfile.ZipFile(zip_path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as archive:
        for p in paths:archive.write(p,'SpatialMind_CV_Submission/'+str(p.relative_to(OUT)).replace('\\','/'))
    with zipfile.ZipFile(zip_path) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist())==len(paths)
    print(f'Validated {len(paths)} files; submission package: {zip_path}',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['prepare','voice','composition','document','finish','package']);args=ap.parse_args()
    {'prepare':prepare,'voice':voice,'composition':composition,'document':document,'finish':finish,'package':package}[args.stage]()
