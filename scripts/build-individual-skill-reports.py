"""Fill four individual reports using the supplied institutional template.

Preserve front-matter typography and placement. Chapters I-VII each start on a
separate page at the template's chapter-start coordinates. The resulting report
has 19 pages. Use only the supplied personal signatures and certificates.
"""
from __future__ import annotations
import io,json,re,textwrap,zipfile
from pathlib import Path
from xml.sax.saxutils import escape
import pypdfium2 as pdfium
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
TEMPLATE=Path(r'C:\Users\Ryann\Desktop\23CS2003_Skill_Based_Evaluation_Report_Template (1).pdf')
WORK=ROOT/'tmp/pdfs/skill-reports'
OUT=ROOT/'output/pdf/skill-based-reports'
TMP=Path(r'C:\Users\Ryann\AppData\Local\Temp')
CERTIFICATES={
 'URK24CS5010':TMP/'codex-clipboard-c1a1cd95-f573-45da-b302-fb9a29b801b1.png',
 'URK24CS5025':TMP/'codex-clipboard-ff24bc5c-de9e-46b6-983d-1a75502da1b9.png',
 'URK24CS5040':TMP/'codex-clipboard-449d24ee-4baf-4655-a949-222647f2a8ef.png',
 'URK24CS5059':TMP/'codex-clipboard-7d08e561-0c5f-472c-ae11-b505006f64fd.png',
}
SIGNATURES={
 'URK24CS5010':TMP/'codex-clipboard-de11904e-cd57-434c-b5db-8ad1005830ab.png',
 'URK24CS5025':Path(r'C:\Users\Ryann\Desktop\Details\RynSign.jpg'),
 'URK24CS5040':TMP/'codex-clipboard-2744fdd6-6f9c-44cb-ae58-a55b49bfe544.png',
 'URK24CS5059':TMP/'codex-clipboard-3d567d9b-0462-463e-b697-23d6d11dd60b.png',
}
ASSESSMENT_DATE='27 October 2026'
PAGE_SOURCES=list(range(9))+[9,9,10,11,11,12,12,13,14,15,16]
MEMBERS=[
 {'name':'Joel Libni','id':'URK24CS5010','role':'Technical support',
  'contribution':'My assigned contribution was technical support. I supported the team during the preparation and demonstration of SpatialMind. This report explains the common computer vision pipeline and its recorded output; the project idea and implementation were led by Ryann Binoy.',
  'reflection':'The technical-support role required understanding the connection between input quality, recognition evidence, structural output and the demonstration. A successful run does not by itself prove that its object labels, dimensions or disaster response are correct.'},
 {'name':'Ryann Binoy','id':'URK24CS5025','role':'Project idea and implementation',
  'contribution':'My assigned contribution was the project idea and implementation. I directed the concept of converting a room video into a defined structure and implemented the workflow with AI-assisted development. The report distinguishes learned recognition, geometric completion and scenario assumptions rather than presenting all output as confirmed measurement.',
  'reflection':'The implementation role highlighted the importance of protecting existing labels while estimating unresolved objects. A cleaner visual structure is useful, but it must retain the distinction between observed surfaces, estimated completion and assumed physical properties.'},
 {'name':'Karthick M','id':'URK24CS5040','role':'Documentation',
  'contribution':'My assigned contribution was documentation. I documented the project workflow, methods, implementation and recorded results. The report connects the explanation to the saved outputs and keeps limitations visible. The project idea and implementation were led by Ryann Binoy.',
  'reflection':'The documentation role required describing achieved capabilities without claiming unmeasured accuracy. Recorded counts and screenshots provide evidence of execution; they are different from classification accuracy, metric reconstruction error or validated disaster prediction.'},
 {'name':'Joshua Kumar','id':'URK24CS5059','role':'Presentation and planning',
  'contribution':'My assigned contribution was presentation and planning. I supported the organization of the project explanation and demonstration. The presentation covers input capture, recognition, automatic defined geometry and reference disaster playback. The project idea and implementation were led by Ryann Binoy.',
  'reflection':'The presentation and planning role required explaining the program in a clear sequence. The demonstration should show the actual defined structure and its changing state, while identifying estimates and reference assumptions instead of implying that every result is verified.'},
]
VIDEO_LINK='https://youtu.be/jq_Uv_gbA5M'  # Hosted demonstration link supplied by the user.
GITHUB='https://github.com/RyannB01/SpatialMind'
SHOTS=ROOT/'output/cv-authoring/screenshots'
SIM=ROOT/'tmp/cv-simulations'
W,H=595,841

ABSTRACT=('SpatialMind investigates how an ordinary phone recording can be converted into a defined room representation with visible material and object information. The chosen scenario is an indoor room captured from overlapping viewpoints. The program selects usable frames, registers camera views using COLMAP, and applies pretrained SegFormer material segmentation and YOLO instance segmentation. Calibrated projection and multi-view fusion connect image predictions with observed geometry. A geometric refinement stage fits the floor, wall directions, surface junctions, outlines and object assemblies before estimating uncertain object categories. Established detector identities are protected; estimation is applied only to unclassified objects, and unsupported identities remain unresolved. The recorded example used 30 selected frames and 22 registered views, producing 11 object assemblies with two retained detector tracks, seven estimates and two unclassified objects. A neutral browser viewer presents the defined structure without raw scan fragments. Material-aware fire, earthquake and flood reference scenarios demonstrate a possible downstream use of the representation. The work integrates learned vision with geometric reasoning and explicit uncertainty. The reported dimensions use a reference assumption, not a measured scale, and the demonstrated disaster responses are illustrative rather than validated safety predictions.')
assert 150<=len(ABSTRACT.split())<=250

def setup_fonts():
    for name,file in [('TNR','times.ttf'),('TNR-B','timesbd.ttf'),('TNR-I','timesi.ttf'),('Mono','consola.ttf')]:
        pdfmetrics.registerFont(TTFont(name,'C:/Windows/Fonts/'+file))

def clean_template():
    # Coordinates use top-left origin, matching the inspected template layout.
    regions={0:[(170,264,430,285)],1:[(65,70,528,151),(110,223,480,313)],
             2:[(148,336,450,399),(68,423,527,443)],7:[],8:[(65,98,528,187)]}
    # The template places several chapter markers together. The user explicitly
    # requires one chapter per page, retaining the first chapter's start style.
    for n in range(9,17):
        regions[n]=[(285,790,310,810)]
        if n<=12:regions[n].append((65,70,530,152))
    doc=pdfium.PdfDocument(str(TEMPLATE));removed={}
    for number,rects in regions.items():
        page=doc[number];count=0
        for obj in list(page.get_objects(max_depth=1)):
            if obj.type not in (1,2):continue
            left,bottom,right,top=obj.get_bounds();cx=(left+right)/2;cy=H-(bottom+top)/2
            if number==0 and obj.type==1 and 300<cy<350:
                # Make room for four names, keeping the original course fonts.
                obj.transform(pdfium.PdfMatrix(1,0,0,1,0,-63))
            if number==7 and obj.type==1 and 70<cy<95:
                obj.transform(pdfium.PdfMatrix(1,0,0,1,W/2-cx,0))
            if any(x0<=cx<=x1 and y0<=cy<=y1 for x0,y0,x1,y1 in rects):
                page.remove_obj(obj);obj.close();count+=1
        page.gen_content();page.close();removed[str(number+1)]=count
    dest=WORK/'clean-template.pdf';doc.save(str(dest));doc.close()
    (WORK/'placeholder-removal.json').write_text(json.dumps(removed,indent=2))
    return dest

class Overlay:
    def __init__(self,path):self.c=canvas.Canvas(str(path),pagesize=(W,H));self.extents=[]
    def text(self,text,x,top,size=12,font='TNR',center=False):
        self.c.setFillColorRGB(0,0,0);self.c.setFont(font,size)
        # Convert the inspected PDF text-box top using the actual font descent;
        # do not approximate the baseline with a fixed proportion of font size.
        y=H-top-size-pdfmetrics.getDescent(font,size)
        if center:self.c.drawCentredString(x,y,text)
        else:self.c.drawString(x,y,text)
    def para(self,text,top,size=12,leading=18,x=72,width=451,font='TNR',justify=True):
        style=ParagraphStyle('body',fontName=font,fontSize=size,leading=leading,alignment=4 if justify else 0)
        p=Paragraph(escape(text),style);_,height=p.wrap(width,1000)
        self.c.setFillColorRGB(0,0,0);p.drawOn(self.c,x,H-top-height-pdfmetrics.getDescent(font,size))
        self.extents.append((top,top+height));return top+height
    def heading(self,text,top):self.text(text,72,top,font='TNR-B');return top+23
    def image(self,path,x,top,width,height,crop=None):
        with Image.open(path) as im:
            iw,ih=im.size
            if crop:
                # PDF clipping only: retain the exact supplied image/strokes.
                l,t,r,b=crop;factor=min(width/(r-l),height/(b-t));dw=(r-l)*factor;dh=(b-t)*factor
                left=x+(width-dw)/2;bottom=H-top-(height+dh)/2
                self.c.saveState();clip=self.c.beginPath();clip.rect(left,bottom,dw,dh);self.c.clipPath(clip,stroke=0,fill=0)
                self.c.drawImage(ImageReader(im),left-l*factor,bottom-(ih-b)*factor,iw*factor,ih*factor,mask='auto');self.c.restoreState()
            else:
                factor=min(width/iw,height/ih);dw,dh=iw*factor,ih*factor
                self.c.drawImage(ImageReader(im),x+(width-dw)/2,H-top-(height+dh)/2,dw,dh,mask='auto')
    def code(self,text,top,size=12):
        self.c.setFont('TNR',size);self.c.setFillColorRGB(0,0,0)
        y=top
        for line in text.splitlines():
            for wrapped in textwrap.wrap(line,width=80,replace_whitespace=False,drop_whitespace=False) or ['']:
                self.text(wrapped,72,y,size,'TNR');y+=18
        return y
    def footer(self,number):self.text(str(number-1),297.65,794.5,12,'TNR',True)
    def chapter(self,number,title):
        self.text('CHAPTER '+number,297.65,74.1,14,'TNR-B',True)
        self.text(title,297.65,90.2,14,'TNR-B',True)
    def next(self):
        if self.extents and max(b for a,b in self.extents)>769:raise ValueError(self.extents)
        self.extents=[];self.c.showPage()

def overlay(member):
    path=WORK/(member['id']+'-overlay.pdf');o=Overlay(path)
    # 1: all four team members in the submitted-by field.
    for n,m in enumerate(MEMBERS):
        o.text(f"{m['name']} ({m['id']})",297.65,267.3+21*n,14,'TNR-B',True)
    o.next()
    # 2: title and all four team names occupy only the original field areas.
    for n,line in enumerate(['SpatialMind: Computer Vision-Based','Room Reconstruction and','Material-Aware Disaster Simulation']):
        o.text(line,297.65,74.7+27*n,18,'TNR-B',True)
    for n,m in enumerate(MEMBERS):o.text(f"{m['name']} ({m['id']})",297.65,227+21*n,16,'TNR-B',True)
    o.next()
    # 3: retain the teacher certificate, leaving assessment date/signature blank.
    for n,m in enumerate(MEMBERS):o.text(f"{m['name']} (Reg.No: {m['id']})",297.65,341.1+15*n,12,'TNR-B',True)
    o.text('Technology in Computer Science and Engineering (Artificial Intelligence) of',72,427.4)
    o.text(ASSESSMENT_DATE,265,508.6)
    o.next()
    # 4: supplied personal signature only; no added printed name/registration.
    crop=(270,510,1810,1170) if member['id']=='URK24CS5040' else None
    o.image(SIGNATURES[member['id']],426,411,97,45,crop=crop)
    o.next()
    # 5: original evaluation table and teacher fields, untouched.
    o.next()
    # 6: TOC uses the template's real page numbers, including shared chapter pages.
    entries=[('Bonafide Certificate','3'),('Declaration','4'),('Evaluation Report','5'),
             ('Course Completion Certificate','8'),('Abstract','9'),('Chapter 1: Introduction','10'),
             ('Chapter II: Background Work','11'),('Chapter 3: System Analysis and Requirements','12'),
             ('Chapter IV: Proposed Methodology','13'),('Chapter V: Implementation','14'),
             ('Chapter VI: Results and Discussion','15'),('Chapter VII: Conclusion','16'),
             ('References','17'),('Appendix A: Source Code','18'),
             ('Appendix B: Additional Output Screenshots','19'),('Appendix C: Repository and Demonstration','20')]
    o.text('CONTENTS',72,126,12,'TNR-B');o.text('PAGE',490,126,12,'TNR-B')
    for n,(title,page) in enumerate(entries):
        top=158+30*n;o.text(title,72,top);o.text(str(int(page)-(int(page)>7)),500,top)
    o.next()
    # 7: empty overlay placeholder; this source page is omitted when merging.
    o.next()
    # 8: each report receives that student's supplied certificate, unchanged.
    o.image(CERTIFICATES[member['id']],60,142,475,370)
    o.next()
    # 9: placeholder content is replaced at the original abstract field.
    o.para(ABSTRACT,170.1);o.next()
    # 10: Chapter I - standalone, with the template's chapter-start typography.
    o.chapter('1','INTRODUCTION');o.footer(10)
    y=o.heading('1.1 Motivation and scope',132)
    y=o.para('Room videos contain useful visual evidence but are difficult to inspect as a spatial model. SpatialMind aims to turn overlapping phone views into a defined room structure with useful material and object information. The selected indoor-room scenario supports inspection of boundaries, furniture assemblies and uncertain objects. Reference fire, earthquake and flood playback is a downstream demonstration of how the representation may be used.',y)+15
    y=o.heading('1.2 Project objectives',y)
    y=o.para('The objectives are to select usable frames, connect camera views, infer visible materials and object instances, fit structured room geometry automatically, and preserve the distinction between established labels and uncertain estimates. Estimation must operate only on unclassified objects. A clean output must not be presented as a complete or metrically verified reconstruction.',y)+15
    y=o.heading('1.3 Scope of this report',y)
    o.para('This report covers the SpatialMind computer vision workflow: phone-video input, learned material and object evidence, automatic defined geometry, protected estimation and recorded browser output. Disaster playback is included as a downstream use of the structure. Gazebo and robot navigation are outside this report. The work does not claim measured dimensions, complete hidden construction or validated safety prediction.',y)
    o.next()
    # 11: Chapter II - the original second marker now has its own chapter page.
    o.chapter('II','BACKGROUND WORK');o.footer(11)
    y=o.heading('2.1 Multi-view reconstruction',132)
    y=o.para('Structure-from-Motion estimates scene structure and camera poses from overlapping images [1]. Semantic segmentation assigns pixel classes, while instance segmentation distinguishes object regions [2,3]. SpatialMind combines pretrained recognition with calibrated multi-view projection and geometric fitting. It does not train SegFormer or YOLO from scratch. The local contribution is the integration, refinement, evidence protection and presentation of a defined structure.',y)+15
    y=o.heading('2.2 Semantic and instance segmentation',y)
    y=o.para('SegFormer combines a hierarchical transformer encoder with a lightweight segmentation decoder [2]. SpatialMind uses a pretrained material checkpoint to predict visible surface classes. YOLO instance segmentation supplies object masks, class labels and confidence scores [3]. Those image predictions must be associated across views; repeated detections in different frames are not automatically separate physical objects.',y)+15
    y=o.heading('2.3 Geometric refinement and the remaining gap',y)
    y=o.para('Raw reconstructed fragments are often noisy and incomplete. The program fits outlines and surface relationships into neutral assemblies while keeping unsupported identities unresolved. This improves inspectability without treating hidden geometry or guessed materials as observed facts. Detection, material appearance, geometric completion and assumed scenario properties remain distinct records.',y)+15
    y=o.heading('2.4 Existing model use',y)
    o.para('The project integrates pretrained SegFormer and YOLO models; it does not claim to train them from scratch. Their published benchmark results are not reported as SpatialMind accuracy. New material/object ground truth and measured geometry would be needed to evaluate this specific pipeline independently.',y)
    o.next()
    # 12: Chapter III.
    o.chapter('3','SYSTEM ANALYSIS AND REQUIREMENTS');o.footer(12)
    y=o.heading('3.1 Inputs and software requirements',132)
    y=o.para('Input: an overlapping phone video and, when available, a measured scale reference. The implementation uses Python/FastAPI services, COLMAP, pretrained SegFormer and YOLO models, and a Next.js/Three.js viewer. Local processing needs sufficient memory, disk space and access to the configured model checkpoints; acceleration depends on available hardware.',y)+13
    y=o.heading('3.2 Functional and quality requirements',y)
    y=o.para('The workflow must store source evidence, register views, project visible predictions, fit defined geometry and preserve established identities. Unclassified objects must retain geometry. Scenario properties must remain distinct from observed material labels. Orientation, camera framing, versioning and explicit scale provenance are needed to inspect the result.',y)+13
    y=o.heading('3.3 Team responsibilities',y)
    for m in MEMBERS:
        y=o.para(m['name']+' ('+m['id']+'): '+m['role']+'.',y,leading=18,justify=False)+3
    y=o.heading('3.4 Individual contribution - '+member['name'],y+9)
    o.para(member['contribution'],y)
    o.next()
    # 13: Chapter IV.
    o.chapter('IV','PROPOSED METHODOLOGY');o.footer(13)
    y=o.heading('4.1 Processing methodology',132)
    for text in [
        '1. Sample sharp, overlapping video frames; retain the original images as evidence.',
        '2. Match visual features and register calibrated camera views with COLMAP [1].',
        '3. Predict material pixels using SegFormer and object masks using YOLO [2,3].',
        '4. Project predictions through the cameras and fuse visible supporting views.',
        '5. Fit the floor, wall directions, surface junctions and object outlines into defined assemblies.',
        '6. Skip established identities; estimate a category only for unresolved objects with useful evidence.',
        '7. Save confidence, provenance and assumptions; present the defined structure and saved scenario states.',
    ]:y=o.para(text,y,leading=18,justify=False)+5
    y=o.heading('4.2 Evidence fusion and label protection',y+10)
    y=o.para('The demonstrated material pipeline rejects pixel confidence below 0.60 and requires at least two supporting visible views. Object inference uses a 0.50 detection threshold. A protected identity is checked before geometric category estimation. Existing identity, material and protected geometry are retained. Unresolved assemblies may receive a tentative category; an object with insufficient evidence remains unclassified while retaining defined geometry.',y)+15
    y=o.heading('4.3 Scale and physical interpretation',y)
    o.para('A measured reference should be used when available. In the recorded example, the program used an assumed camera-height reference, so the resulting dimensions are not measurements. Material observations and estimated-category properties are stored separately before they are used as simulation inputs. This prevents an assumed fuel or mass property from becoming an observed material claim.',y)
    o.next()
    # 14: Chapter V.
    o.chapter('V','IMPLEMENTATION');o.footer(14)
    y=o.heading('5.1 Software architecture',132)
    y=o.para('SpatialMind uses a Next.js frontend, a Three.js room viewer and Python/FastAPI services. The backend stores scan inputs, camera information, inference results, defined geometry and scenario outputs. Processing tasks are tracked so the interface can show progress and inspect a completed version. Source artifacts remain available rather than being overwritten by a cleaned presentation.',y)+15
    y=o.heading('5.2 Computer vision modules',y)
    y=o.para('reconstruction.py handles frame preparation and reconstruction. materials.py performs material inference and visible-view fusion. objects.py handles object masks and multi-view association. auto_structure.py and structural_completion.py fit the room frame, floor, walls, junctions and object outlines. object_refinement.py estimates unresolved categories, while object_identity.py preserves the distinction between established detector outputs, confirmations, estimates and unclassified geometry.',y)+15
    y=o.heading('5.3 Viewer and reference scenarios',y)
    y=o.para('The viewer loads neutral defined assemblies and exposes object and material evidence. It replays saved scenario poses and material states on those assemblies. Fire uses prescribed heat exposure and combustible-fuel assumptions. Earthquake playback uses selected acceleration and reference connection/wall response. Flood playback uses prescribed water levels, submerged-volume sampling, buoyancy, drag and reference failure rules. These are illustrative responses rather than a calibrated physical forecast.',y)+15
    y=o.heading('5.4 Recorded configuration',y)
    o.para('The recorded example uses automatic-structure-v4, the material checkpoint AllanK24/segformer-b5-finetuned-apple-dms-v2-run1 and yolo11s-seg.pt. The frontend presents the generated structure and saved 2D evidence; raw scan fragments are excluded from the demonstrated output. Appendix A includes a protected-identity source-code excerpt, and Appendix B contains achieved-output screenshots.',y)
    o.next()
    # 15: Chapter VI.
    o.chapter('VI','RESULTS AND DISCUSSION');o.footer(15)
    y=o.heading('6.1 Recorded example',132)
    o.para('The saved run selected 30 frames and registered 22 views in the chosen component. The defined output contains 11 object assemblies: two retained detector tracks, seven estimated categories and two unclassified objects. No human-confirmed classification is asserted. These counts describe execution, not classification accuracy.',y)
    o.image(SHOTS/'04-automatic-structure.jpg',142,294,310,214)
    o.text('Figure 1. Automatically generated defined room structure.',297.5,516,12,'TNR',True)
    y=o.heading('6.2 Discussion and limitations',549)
    y=o.para('The reference dimensions are 3.614 x 5.25 x 2.2 m, derived from an assumed camera-height reference rather than direct measurement. Detector errors, occlusion, missing boundaries and material ambiguity remain. No labeled test set or measured reconstruction error is reported. Reference scenarios show char, released parts and water-driven motion, but physical properties and connections are not validated.',y)+12
    y=o.heading('6.3 Interpretation of achieved output',y)
    o.para('The screenshots establish that the implemented workflow produced visible predictions, fitted assemblies and changing scenario states. They do not establish recognition accuracy or structural safety. A clean structure remains an estimated abstraction whose source evidence and assumptions must be inspected.',y)
    o.next()
    # 16: Chapter VII.
    o.chapter('VII','CONCLUSION');o.footer(16)
    y=o.heading('7.1 Conclusion',132)
    y=o.para('SpatialMind demonstrates an integrated computer vision workflow from a phone video to an inspectable defined structure. The program connects overlapping views, infers visible materials and object instances, and fits room and object geometry automatically. Established labels are protected, uncertain categories remain explicit, and unidentified objects retain geometry. The work combines learned recognition with geometric reasoning rather than treating a noisy reconstruction as a finished structural model.',y)+15
    y=o.heading('7.2 Team and individual contribution',y)
    y=o.para(member['contribution'],y)+15
    y=o.heading('7.3 Further evaluation',y)
    o.para('Future evaluation requires measured room dimensions, labeled material/object examples and an independently defined test procedure. Metrics should distinguish registration coverage, recognition accuracy, object association and geometric error. Validated disaster prediction additionally requires verified material properties, masses, supports, connections and calibrated hazard inputs. These requirements are future validation steps rather than completed results.',y)
    o.next()
    # 17: verified primary references, no borrowed benchmark numbers.
    o.footer(17)
    refs=[
        '[1] COLMAP. Tutorial: Structure-from-Motion and Multi-View Stereo. https://colmap.github.io/tutorial.html (accessed 26 October 2026).',
        '[2] E. Xie et al. SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers. NeurIPS, 2021. https://arxiv.org/abs/2105.15203.',
        '[3] Ultralytics. Instance Segmentation documentation. https://docs.ultralytics.com/tasks/segment/ (accessed 26 October 2026). The recorded project uses yolo11s-seg.pt.',
        '[4] SpatialMind project repository and local implementation. '+GITHUB+'. Local source modules, saved inference arrays and structural metadata are the implementation evidence; local changes may be newer than the remote repository.',
        '[5] Recorded project artifacts: source scan c88e25fd-35d5-4844-a4e7-31cb57e0f7a3 and structure ac8c8f7e-791e-4683-a407-192e15e4527c; generator automatic-structure-v4.',
    ]
    y=158
    for ref in refs:y=o.para(ref,y,justify=False)+19
    y=o.heading('Acknowledgement of tools and assistance',y+5)
    o.para('The work uses pretrained models and established reconstruction libraries. Codex assisted with software development and report preparation under user direction. The team allocation is stated in Section 3.3. Learned predictions, heuristic estimates and scenario assumptions are identified separately; none is represented as independent ground-truth validation.',y)
    o.next()
    # 18: actual local-source excerpts plus a concise algorithm description.
    o.footer(18)
    y=o.heading('A.1 Protected identity check',127)
    y=o.para('Excerpt from backend/app/object_refinement.py. Existing identities return before the estimation branch.',y,justify=False)+14
    src=(ROOT/'backend/app/object_refinement.py').read_text(encoding='utf-8').splitlines()
    a=next(i for i,l in enumerate(src) if l.startswith('def is_protected('))
    b=next(i for i,l in enumerate(src) if l.startswith('def recognition('))
    y=o.code('\n'.join([src[a],src[a+2]])+'\n\n'+'\n'.join(src[b:b+3]),y)+25
    y=o.heading('A.2 Logical algorithm summary',y)
    for t in ['INPUT: registered room observations and retained object evidence.',
              'FOR each fitted assembly: preserve its established identity, material and protected geometry; otherwise gather detector and shape evidence.',
              'IF evidence supports an estimate: store a tentative category with its basis. ELSE: retain the assembly as unclassified.',
              'OUTPUT: defined geometry with distinct detected, confirmed, estimated and unclassified records.']:
        y=o.para(t,y,leading=18,justify=False)+10
    y=o.heading('A.3 Source modules',y+5)
    o.para('reconstruction.py; materials.py; objects.py; auto_structure.py; structural_completion.py; object_refinement.py; object_identity.py. Full code belongs to the local SpatialMind repository; the excerpts above are not a replacement for its dependencies and configuration.',y,justify=False)
    o.next()
    # 19: only recorded defined structures and 2D predictions, never raw fragments.
    o.footer(19)
    figs=[(SHOTS/'07-material-evidence.png','Material segmentation evidence'),
          (SHOTS/'08-object-evidence.png','Object instance evidence'),
          (SIM/'fire-live-095.jpg','Fire reference response'),
          (SIM/'quake-step-060.jpg','Earthquake reference response'),
          (SIM/'flood-balanced-step-060.jpg','Flood: buoyancy and drift'),
          (SIM/'flood-live-023.jpg','Flood: stronger pressure/current')]
    for n,(p,label) in enumerate(figs):
        x=72+(n%2)*233;top=128+(n//2)*204;o.image(p,x,top,218,171)
        o.text('Figure '+str(n+2)+'. '+label,x,top+179,12)
    o.next()
    # 20: only the two fields present in the template. No added notes/biography.
    o.footer(20)
    o.text(GITHUB,225,127.2,12)
    o.c.linkURL(GITHUB,(225,H-140,523,H-125),relative=0,thickness=0)
    if VIDEO_LINK:
        o.text(VIDEO_LINK,225,141,12);o.c.linkURL(VIDEO_LINK,(225,H-154,523,H-140),relative=0,thickness=0)
    o.next();o.c.save();return path

def build():
    WORK.mkdir(exist_ok=True,parents=True);OUT.mkdir(exist_ok=True,parents=True);setup_fonts()
    base=clean_template();files=[]
    for m in MEMBERS:
        add=PdfReader(overlay(m));writer=PdfWriter()
        assert len(add.pages)==20
        for i,source_index in enumerate(PAGE_SOURCES):
            if i==6:continue  # Remove the blank page preceding the certificate.
            # Fresh source object: repeated chapter skeletons must never inherit
            # a previously merged chapter heading or paragraph.
            page=PdfReader(base).pages[source_index]
            page.merge_page(add.pages[i]);writer.add_page(page)
        writer.add_metadata({'/Title':'SpatialMind - Individual Skill Based Evaluation Report','/Author':m['name']+' ('+m['id']+')','/Subject':'24AI2002 Foundations of Computer Vision'})
        for title,i in [('Contents',5),('Certificate',7),('Abstract',8),('Introduction',9),('Background Work',10),('Requirements and Contribution',11),('Methodology',12),('Implementation',13),('Results and Discussion',14),('Conclusion',15),('References',16),('Source Code',17),('Output Screenshots',18),('Repository and Video',19)]:writer.add_outline_item(title,i-(i>6))
        file=OUT/(m['name'].replace(' ','_')+'_'+m['id']+'.pdf')
        with file.open('wb') as f:writer.write(f)
        check=PdfReader(file);assert len(check.pages)==19
        alltext='\n'.join(p.extract_text() or '' for p in check.pages)
        assert '<<' not in alltext and 'Packet Tracer' not in alltext and 'Font Size' not in alltext
        assert 'CERTIFICATE' in check.pages[6].extract_text()
        assert all(x['name'] in check.pages[0].extract_text() and x['id'] in check.pages[0].extract_text() for x in MEMBERS)
        assert all(x['id'] in check.pages[2].extract_text() for x in MEMBERS)
        assert ASSESSMENT_DATE in check.pages[2].extract_text()
        assert not any(x['id'] in check.pages[3].extract_text() for x in MEMBERS)
        assert len(check.pages[3].images)==1 and len(check.pages[6].images)==1
        for n in range(8,15):assert check.pages[n].extract_text().count('CHAPTER ')==1
        assert 'Evidence and verification notes' not in check.pages[18].extract_text()
        files.append(file);print('Created',file,flush=True)
    package=ROOT/'output/SpatialMind_Individual_Skill_Reports.zip'
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(f,f.name)
    with zipfile.ZipFile(package) as z:assert z.testzip() is None and len(z.namelist())==4
    print('Four-report ZIP verified:',package,flush=True)

if __name__=='__main__':build()
