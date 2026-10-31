"""Create a CV report; optionally embed the video for offline PDF readers.

Use the classroom stages for the upload version: report PDF plus separate MP4.
"""
from __future__ import annotations
import hashlib, io, json, re, shutil, zipfile
from pathlib import Path
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject,
                          NumberObject, TextStringObject)

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/cv-submission'
ARCHIVE=ROOT/'output/cv-authoring/delivered-components'
WORK=ROOT/'tmp/pdfs/cv-complete'
FINAL=ROOT/'output/pdf/SpatialMind_CV_Complete.pdf'
CLASSROOM=ROOT/'output/pdf/SpatialMind_CV_Report.pdf'
INK,WHITE,GOLD,PANEL='#332b27','#faf7f2','#e5bd86','#4b4039'

def source(name):
    for root in (OUT,ARCHIVE):
        if (root/name).exists():return root/name
    raise FileNotFoundError(name)

def build(classroom=False):
    WORK.mkdir(parents=True,exist_ok=True)
    pdfmetrics.registerFont(TTFont('Calibri','C:/Windows/Fonts/calibri.ttf'))
    pdfmetrics.registerFont(TTFont('Calibri-Bold','C:/Windows/Fonts/calibrib.ttf'))
    pdfmetrics.registerFont(TTFont('Consolas','C:/Windows/Fonts/consola.ttf'))
    path=WORK/('classroom-pages.pdf' if classroom else 'new-pages.pdf')
    c=canvas.Canvas(str(path),pagesize=(842,595))
    def txt(x,y,text,size=12,bold=False,color=INK):
        c.setFillColor(HexColor(color));c.setFont('Calibri-Bold' if bold else 'Calibri',size);c.drawString(x,y,text)
    def para(x,y,text,w=746,size=12):
        line=''
        for word in text.split():
            trial=(line+' '+word).strip()
            if pdfmetrics.stringWidth(trial,'Calibri',size)>w and line:
                txt(x,y,line,size);y-=size*1.3;line=word
            else:line=trial
        if line:txt(x,y,line,size);y-=size*1.3
        return y
    def start(title,sub,num):
        c.setFillColor(HexColor(WHITE));c.rect(0,0,842,595,fill=1,stroke=0)
        c.setFillColor(HexColor(INK));c.rect(0,505,842,90,fill=1,stroke=0)
        txt(42,560,'SPATIALMIND / COMPLETE COMPUTER VISION SUBMISSION',10,True,GOLD)
        txt(42,524,title,25,True,WHITE);txt(42,481,sub,12)
        txt(42,22,'Computer vision, defined structure and SpatialMind reference scenarios',9)
        txt(782,22,f'{num:02d}',10,True)
    def image(path,x,y,w,h):
        im=Image.open(path);iw,ih=im.size;scale=min(w/iw,h/ih)
        c.drawImage(ImageReader(im),x+(w-iw*scale)/2,y+(h-ih*scale)/2,iw*scale,ih*scale)

    start('Computer Vision Implementation',
          'Written report: pseudocode, achieved-output screenshots and implementation.' if classroom else
          'One document: pseudocode, achieved-output screenshots and the complete video.',1)
    image(ROOT/'output/cv-authoring/screenshots/04-automatic-structure.jpg',42,204,365,253)
    txt(438,434,'Contents',18,True)
    for y,title,page in [(400,'Input and defined structure','2'),(371,'Recognition and safe estimation','3'),(342,'Fire, earthquake and flood outputs','4-6'),(313,'Pseudocode: three algorithms','7-9'),(284,'Implementation and limitations','10')]:
        txt(438,y,title,13);txt(777,y,page,13,True)
    c.setFillColor(HexColor('#ead9bd'));c.roundRect(42,105,758,80,10,fill=1,stroke=0)
    txt(85,158,'Video explanation - separate assignment attachment' if classroom else 'Video explanation - embedded MP4',16,True)
    txt(85,136,'5:55 / English narration and captions / disaster demonstrations from 4:00',12)
    if classroom:
        txt(85,116,'Upload SpatialMind_CV_Explanation.mp4 alongside this PDF in the same assignment.',11)
        para(42,81,'The pseudocode and screenshots are combined in this report. The full narrated video is supplied separately so it can be opened as a video attachment; no embedded PDF video or external link is required.',746,11)
    else:
        txt(85,116,'Open the paperclip attachment, or use your PDF reader\'s Attachments panel.',11)
        para(42,81,'Save the attached MP4 and play it in a video player. Browser PDF previews may not expose file attachments. The video is stored inside this PDF, so it does not require an internet link.',746,11)
    c.showPage()

    pseudo=source('pseudocode.txt').read_text(encoding='utf-8-sig')
    blocks=re.split(r'(?=ALGORITHM \d:)',pseudo)[1:]
    assert len(blocks)==3
    subtitles=['Capture, camera registration and visible material/object evidence',
                'Defined geometry first; estimates never overwrite established identities',
                'Reference disaster response and saved state playback']
    for i,block in enumerate(blocks):
        start(f'Pseudocode / Algorithm {i+1}',subtitles[i],7+i)
        lines=block.strip().splitlines()
        c.setFillColor(HexColor(INK));c.setFont('Consolas',10)
        y=451
        for line in lines:
            if pdfmetrics.stringWidth(line,'Consolas',10)>755:raise ValueError('Pseudocode line is too wide')
            c.drawString(43,y,line);y-=11.5
        assert y>43
        c.showPage()

    start('Implementation and limits','Automatic program output, separate evidence and explicit scenario assumptions.',10)
    rows=[('CV pipeline','Frame selection, COLMAP registration, SegFormer materials and YOLO instances.'),
          ('Defined geometry','Floor/wall fitting, surface junctions, outlines, dimensions and object assemblies.'),
          ('Safe estimation','Preserve established records; estimate categories only for unclassified objects.'),
          ('Simulation input','Use defined assemblies and material properties; disclose estimated fallbacks.'),
          ('Scenario playback','Replay saved poses and material states from the reference rigid-body solver.')]
    y=438
    for name,desc in rows:
        txt(43,y,name,14,True);y=para(230,y,desc,565,12)-22
    y=para(43,219,'Observed material labels, original detector predictions and estimated categories are different kinds of evidence. Hidden construction, precise dimensions, masses and connections have not been measured. These reference scenarios do not establish real-world structural safety, disaster forecasts or CFD accuracy.',746,12)
    y=para(43,y-14,'The presentation shows SpatialMind only. Raw scan model views and Gazebo are excluded. Brag storyboard guidance was adapted; its complete workflow was not run. The original video section uses Hyperframes and FFmpeg, the appended viewer captures use FFmpeg, and narration is synthetic.',746,12)
    para(43,66,'Pretrained models: SegFormer (AllanK24/segformer-b5-finetuned-apple-dms-v2-run1), YOLO11s-seg. Demonstrated structure: ac8c8f7e-791e-4683-a407-192e15e4527c.',746,10)
    c.showPage();c.save()

    new=PdfReader(path);report=PdfReader(source('SpatialMind_CV_Submission.pdf'))
    writer=PdfWriter();writer.add_page(new.pages[0])
    # Preserve the five screenshot pages. Overlay only the page number so the
    # unified document has consecutive pagination; no output imagery is altered.
    for i,page in enumerate(report.pages[:5]):
        stream=io.BytesIO();overlay=canvas.Canvas(stream,pagesize=(842,595))
        overlay.setFillColor(HexColor(WHITE));overlay.rect(773,13,43,22,fill=1,stroke=0)
        overlay.setFillColor(HexColor(INK));overlay.setFont('Calibri-Bold',10);overlay.drawString(782,22,f'{i+2:02d}')
        overlay.save();stream.seek(0);page.merge_page(PdfReader(stream).pages[0]);writer.add_page(page)
    for page in new.pages[1:]:writer.add_page(page)
    video=source('SpatialMind_CV_Explanation.mp4');data=video.read_bytes()
    if not classroom:
        attachment=writer.add_attachment(video.name,data)
        attachment.description=TextStringObject('Complete 5:55 explanation with fire, earthquake and flood demonstrations; save and play the MP4.')
        attachment.subtype=NameObject('/video/mp4');attachment.size=NumberObject(len(data))
        spec=writer.root_object['/Names']['/EmbeddedFiles']['/Names'][1]
        writer.add_annotation(0,DictionaryObject({
            NameObject('/Type'):NameObject('/Annot'),NameObject('/Subtype'):NameObject('/FileAttachment'),
            NameObject('/Rect'):ArrayObject([FloatObject(x) for x in (52,140,76,164)]),
            NameObject('/FS'):spec,NameObject('/Name'):NameObject('/Paperclip'),
            NameObject('/Contents'):TextStringObject('Save and play the embedded SpatialMind video explanation (5:55).'),
            NameObject('/C'):ArrayObject([FloatObject(.24),FloatObject(.18),FloatObject(.12)]),
            NameObject('/F'):NumberObject(4),
        }))
    writer.add_metadata({'/Title':'SpatialMind - Computer Vision Report' if classroom else 'SpatialMind - Complete Computer Vision Submission','/Author':'SpatialMind project','/Subject':'Pseudocode and achieved output screenshots; video supplied separately' if classroom else 'Pseudocode, achieved output screenshots and an embedded video explanation'})
    writer.page_mode='/UseOutlines' if classroom else '/UseAttachments'
    for title,index in [('Contents and video',0),('Input and defined structure',1),('Recognition',2),('Fire',3),('Earthquake',4),('Flood',5),('Pseudocode - vision',6),('Pseudocode - defined structure',7),('Pseudocode - disasters',8),('Implementation and limits',9)]:writer.add_outline_item(title,index)
    final=CLASSROOM if classroom else FINAL
    final.parent.mkdir(parents=True,exist_ok=True)
    with final.open('wb') as f:writer.write(f)
    result=PdfReader(final)
    assert len(result.pages)==10
    if classroom:
        assert not list(result.attachments)
        assert 'separate assignment attachment' in result.pages[0].extract_text()
        print(f'Created {final}; 10 pages, no embedded attachments.')
    else:
        assert list(result.attachments)==[video.name]
        extracted=result.attachments[video.name][0]
        assert hashlib.sha256(extracted).digest()==hashlib.sha256(data).digest()
        (WORK/'attachment-verification.json').write_text(json.dumps({'pages':10,'video_bytes':len(data),'video_sha256':hashlib.sha256(data).hexdigest(),'embedded_copy_matches':True},indent=2))
        print(f'Created {final}; 10 pages, embedded video verified byte-for-byte.')

def build_classroom():
    build(classroom=True)

def deliver_classroom():
    assert CLASSROOM.is_file()
    for p in (OUT,ARCHIVE):
        assert p.resolve().is_relative_to((ROOT/'output').resolve())
    ARCHIVE.mkdir(exist_ok=True,parents=True)
    previous=OUT/FINAL.name
    if previous.exists():
        if (ARCHIVE/previous.name).exists():
            raise RuntimeError('Offline PDF already archived; inspect before moving')
        shutil.move(str(previous),str(ARCHIVE/previous.name))
    video=source('SpatialMind_CV_Explanation.mp4')
    if video.resolve()!=(OUT/video.name).resolve():
        shutil.copy2(video,OUT/video.name)
    shutil.copy2(CLASSROOM,OUT/CLASSROOM.name)
    names=sorted([video.name,CLASSROOM.name])
    assert sorted(p.name for p in OUT.iterdir())==names
    assert hashlib.sha256((OUT/video.name).read_bytes()).digest()==hashlib.sha256(video.read_bytes()).digest()
    target=ROOT/'output/SpatialMind_CV_Submission.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in names:z.write(OUT/name,name)
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None and sorted(z.namelist())==names
    print('Classroom upload: report PDF plus separate MP4. Both files verified.')

def deliver():
    assert FINAL.is_file()
    for p in (OUT,ARCHIVE):
        assert p.resolve().is_relative_to((ROOT/'output').resolve())
    ARCHIVE.mkdir(exist_ok=True,parents=True)
    for name in ('SpatialMind_CV_Explanation.mp4','pseudocode.txt','SpatialMind_CV_Submission.pdf'):
        src=OUT/name
        if src.exists():
            if (ARCHIVE/name).exists():
                assert hashlib.sha256(src.read_bytes()).digest()==hashlib.sha256((ARCHIVE/name).read_bytes()).digest()
                # Keep the duplicate source if there is a conflict; never discard
                # a different previous submission component.
                raise RuntimeError('Component was already archived; inspect before moving')
            shutil.move(str(src),str(ARCHIVE/name))
    shutil.copy2(FINAL,OUT/FINAL.name)
    assert [p.name for p in OUT.iterdir()]==[FINAL.name]
    target=ROOT/'output/SpatialMind_CV_Submission.zip'
    if target.exists() and not (ARCHIVE/'SpatialMind_CV_Components.zip').exists():
        shutil.copy2(target,ARCHIVE/'SpatialMind_CV_Components.zip')
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:z.write(FINAL,FINAL.name)
    with zipfile.ZipFile(target) as z:assert z.testzip() is None and z.namelist()==[FINAL.name]
    print('Submission folder and ZIP now contain only the complete PDF.')

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['build','deliver','build_classroom','deliver_classroom']);args=ap.parse_args()
    globals()[args.stage]()
