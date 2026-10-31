"""Revise the four CV reports to the faculty's chapter outline.

Retain the approved template front matter and supplied signatures/certificates.
Regenerate the contents and body using the template's Times New Roman sizes.
"""
from pathlib import Path
import importlib.util
import io
import json
import zipfile

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('report_base', ROOT/'scripts/build-individual-skill-reports.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
OUT = base.OUT
WORK = ROOT/'tmp/pdfs/faculty-revision'
ARCH = ROOT/'docs/report-assets/proposed-architecture.png'
CHECKLIST = {
    '1': ['1.1 Background', '1.2 Problem Statement', '1.3 Motivation', '1.4 Objectives', '1.5 Chapter wise summary'],
    '2': ['2.1 Introduction', '2.2 Review of Existing Systems', '2.3 Research Gaps'],
    '3': ['3.1 Existing System', '3.2 Proposed System', '3.3 Functional Requirements', '3.4 Non-Functional Requirements', '3.5 Hardware and Software Requirements'],
    '4': ['4.1 System Architecture', '4.2 Block Diagram', '4.3 System Workflow', '4.4 Algorithms Used', '4.5 Methodology'],
    '5': ['5.1 Development Environment', '5.2 Dataset or Input Description', '5.3 Module Description', '5.4 Implementation Steps', '5.5 Code Explanation'],
    '6': ['6.1 Experimental Setup', '6.2 Output Screenshots', '6.3 Results Obtained', '6.4 Performance Evaluation', '6.5 Discussion of Results'],
    '7': ['7.1 Conclusion', '7.2 Future work'],
}
CONTENTS = [
    ('Bonafide Certificate', 3), ('Declaration', 4), ('Evaluation Report', 5),
    ('Course Completion Certificate', 7), ('Abstract', 8),
    ('Chapter 1: Introduction', 9), ('Chapter 2: Literature Review', 10),
    ('Chapter 3: System Analysis and Requirements', 11),
    ('Chapter 4: System Design and Methodology', 12),
    ('Chapter 5: Implementation', 15), ('Chapter 6: Results and Discussion', 17),
    ('Chapter 7: Conclusion and Future Scope', 19), ('References', 20),
    ('Appendix A: Source Code', 21), ('Appendix B: Additional Output Screenshots', 22),
    ('Appendix C: GitHub Repository Link', 23), ('Appendix D: Video Demonstration Link', 24),
]


def section(o, title, text, y):
    y = o.heading(title, y)
    return o.para(text, y) + 12


def finish(o, page):
    o.footer(page+1)  # Base helper subtracts one; print actual revised page number.
    o.next()


def continuation(o, title):
    o.text(title, 297.5, 74.1, 14, 'TNR-B', True)
    o.text('(continued)', 297.5, 94, 12, 'TNR', True)


def block(o, text, x, top, width=451, height=36):
    o.c.setStrokeColorRGB(0, 0, 0)
    o.c.setLineWidth(.7)
    o.c.rect(x, base.H-top-height, width, height, fill=0, stroke=1)
    o.text(text, x+width/2, top+10, 12, 'TNR', True)


def arrow(o, x, top, bottom):
    o.c.line(x, base.H-top, x, base.H-bottom)
    o.c.line(x, base.H-bottom, x-3, base.H-bottom+5)
    o.c.line(x, base.H-bottom, x+3, base.H-bottom+5)


def make_body():
    path = WORK/'body.pdf'
    o = base.Overlay(path)
    o.chapter('1', 'INTRODUCTION')
    y = section(o, '1.1 Background',
        'An ordinary phone video records the appearance of an indoor space, but its frames do not directly provide an organised room model. Computer vision can recover camera motion and visible geometry, recognise objects and infer surface materials. These outputs can support spatial inspection and downstream scenario visualisation.', 132)
    y = section(o, '1.2 Problem Statement',
        'The problem is to convert overlapping room-video views into a defined three-dimensional structure with object and material information. Noisy fragments, occlusion, repeated detections and uncertain labels must be handled without presenting guessed geometry or identities as confirmed observations.', y)
    y = section(o, '1.3 Motivation',
        'A structured representation is easier to inspect and use than disconnected scan fragments. Associating materials and objects with geometry also enables illustrative fire, earthquake and flood scenarios. Affordable phone capture motivates the workflow, while uncertainty must remain visible.', y)
    y = o.heading('1.4 Objectives', y)
    for t in [
        '1. Select usable overlapping frames and reconstruct calibrated views.',
        '2. Infer visible materials and object instances using pretrained models.',
        '3. Automatically fit room boundaries and defined object assemblies.',
        '4. Estimate only unclassified objects while protecting existing labels.',
        '5. Display and export the structure and demonstrate reference scenarios.',
    ]:
        y = o.para(t, y, justify=False)+3
    section(o, '1.5 Chapter wise summary',
        'Chapter 2 reviews related systems and gaps. Chapter 3 states the analysis and requirements. Chapter 4 presents the architecture and methods. Chapter 5 describes implementation. Chapter 6 reports outputs and evaluation. Chapter 7 concludes the work and identifies future improvements.', y+9)
    finish(o, 9)

    o.chapter('2', 'LITERATURE REVIEW')
    y = section(o, '2.1 Introduction',
        'The project combines image-based reconstruction, semantic segmentation and instance segmentation. These methods address different parts of the pipeline; their outputs require geometric association and uncertainty handling before forming an inspectable room structure.', 132)
    y = o.heading('2.2 Review of Existing Systems', y)
    for t in [
        'COLMAP [1] recovers camera poses and sparse geometry through Structure-from-Motion, followed by dense Multi-View Stereo. It provides observed geometry, but does not by itself identify furniture, assign material semantics or complete an editable room structure. Poor overlap and weak texture limit reconstruction.',
        'SegFormer [2] uses a hierarchical transformer encoder and a lightweight decoder for semantic segmentation. It supplies pixel-level class predictions. A single image mask does not establish three-dimensional placement, complete object identity or concealed construction.',
        'Ultralytics instance segmentation [3] returns object masks, labels and confidence scores. SpatialMind uses YOLO11s-seg for this stage. Its recognised categories and visible image evidence constrain detection; separate frame detections still require association to avoid counting one physical object repeatedly.',
        'The DMS-finetuned SegFormer checkpoint [4] predicts visual material categories. It supplies the pretrained material model used here, but appearance alone does not measure strength, mass, hidden layers or fire resistance. Its model-card benchmark cannot be treated as accuracy on the scanned room.',
    ]:
        y = o.para(t, y)+10
    section(o, '2.3 Research Gaps',
        'The remaining integration gap is to link image predictions with visible reconstructed surfaces, fit useful room and object geometry, and preserve existing identities while estimating unresolved objects. Missing views, absolute scale, uncertain materials and independent room-level validation remain challenges. SpatialMind addresses representation and provenance, not full structural verification.', y+2)
    finish(o, 10)

    o.chapter('3', 'SYSTEM ANALYSIS AND REQUIREMENTS')
    y = section(o, '3.1 Existing System',
        'A reconstruction-only workflow produces points or surface fragments. Separate image detectors provide labels without a consistent room representation. Users must interpret incomplete geometry and repeated detections, and uncertain identities can be confused with confirmed objects.', 132)
    y = section(o, '3.2 Proposed System',
        'SpatialMind connects reconstruction with material and instance segmentation, projects visible predictions across calibrated views, and automatically fits neutral room and object assemblies. Existing identities are protected. Only unresolved assemblies receive evidence-based estimates; unsupported categories remain unclassified.', y)
    y = section(o, '3.3 Functional Requirements',
        'Accept room videos, retain source frames, track reconstruction jobs, infer materials and objects, associate evidence across views, fit defined structures, preserve identity provenance, and save rebuilds as new versions. The interface must support inspection, material labels, exports and reference disaster playback.', y)
    y = section(o, '3.4 Non-Functional Requirements',
        'Keep source evidence and processing metadata traceable. Provide clear progress and failure messages, preserve established labels during refinement, and separate observations from assumptions. Retain private scan data locally and disclose scale and validation limits. Processing time depends on capture quality, model size and hardware.', y)
    section(o, '3.5 Hardware and Software Requirements',
        'Hardware: a phone camera and a PC with sufficient memory and disk space for video, model weights and reconstruction. The local setup uses an NVIDIA RTX 2050 for available acceleration; this is the development configuration, not a measured minimum. Software: Windows, Python, FastAPI, OpenCV, COLMAP, PyTorch, Transformers, Ultralytics, NumPy/SciPy, trimesh, Node.js, Next.js, React, TypeScript, Three.js and a modern browser.', y)
    finish(o, 11)

    o.chapter('4', 'SYSTEM DESIGN AND METHODOLOGY')
    y = o.heading('4.1 System Architecture', 132)
    o.para('Figure 1 presents the proposed architecture supplied for the project. It connects data capture, reconstruction, material labelling, disaster response and output services. The implemented computer vision path is detailed in the block diagram on the following page.', y)
    o.image(ARCH, 48, 232, 499, 333)
    o.text('Figure 1. Proposed architecture of the SpatialMind system.', 297.5, 578, 12, 'TNR', True)
    o.para('Implementation scope: the demonstrated input is RGB video, reconstructed using COLMAP. SegFormer and YOLO provide pretrained image predictions; the program then fuses views and fits defined structures. LiDAR/IMU phone capture, general-purpose training and all engine integrations shown in the proposal are not demonstrated by this CV report. Disaster outputs are reference scenarios, not validated building-safety predictions.', 618)
    finish(o, 12)

    continuation(o, 'SYSTEM DESIGN AND METHODOLOGY')
    o.heading('4.2 Block Diagram', 132)
    for i, text in enumerate([
        'Phone RGB video and retained source evidence',
        'Frame selection, contrast preparation and capture checks',
        'COLMAP: camera registration and observed 3D reconstruction',
        'SegFormer material masks + YOLO object instance masks',
        'Visible-view projection and multi-view evidence fusion',
        'Room / object fitting and protected category estimation',
        'Neutral structure, labels, browser scenarios and export',
    ]):
        top = 165+i*53
        block(o, text, 72, top)
        if i<6: arrow(o, 297.5, top+36, top+53)
    o.text('Figure 2. Implemented computer vision processing pipeline.', 297.5, 536, 12, 'TNR', True)
    section(o, '4.3 System Workflow',
        'The phone uploads a video to the PC. A tracked processing job selects frames and reconstructs camera views. Learned masks are projected only onto supported visible surfaces. The program fits room boundaries and object assemblies, preserves recognised identities, and estimates remaining categories where evidence permits. Saved geometry and provenance are loaded by the viewer; rebuilding creates a new version and scenarios use the resulting assemblies.', 580)
    finish(o, 13)

    continuation(o, 'SYSTEM DESIGN AND METHODOLOGY')
    y = o.heading('4.4 Algorithms Used', 132)
    for t in [
        'Frame preparation: OpenCV selects usable video frames, applies local luminance contrast correction and gentle sharpening, and compares ORB trackability. Untouched paired images remain available for dense reconstruction. Static capture and inadequate camera baseline are checked.',
        'Reconstruction: COLMAP extracts SIFT features, matches views, estimates camera poses and triangulates sparse points. Multi-View Stereo recovers dense observations. Unsupported or isolated geometry is filtered before structural fitting.',
        'Recognition and fusion: SegFormer predicts material pixels and YOLO11s-seg predicts instance masks. Camera calibration projects supported predictions to observed surfaces. Visibility tests and agreement across views reduce inconsistent assignments.',
        'Geometry and identity refinement: robust room directions, junctions, dimensions and outlines guide fitted assemblies. The protected-identity check runs before estimation. Unknown objects receive a tentative category only when the available shape and recognition evidence supports it.',
    ]:
        y = o.para(t, y)+11
    y = o.heading('4.5 Methodology', y+2)
    o.para('The workflow separates observed evidence, geometric completion and scenario assumptions. In the demonstrated configuration, material pixels require confidence of at least 0.60, with at least two visible supporting views and 65% agreement for fused labels. Object inference uses a 0.50 detection threshold. These thresholds reject uncertain assignments; they are not accuracy scores. Pretrained models are used rather than trained from scratch. The defined model is visually neutral, while object/material metadata remains available. A measured scale reference is preferred; camera-height-based dimensions are explicitly assumptions.', y)
    finish(o, 14)

    o.chapter('5', 'IMPLEMENTATION')
    y = section(o, '5.1 Development Environment',
        'The application uses a Python/FastAPI backend and a Next.js/React frontend written in TypeScript. OpenCV and COLMAP handle video and reconstruction. PyTorch/Transformers load SegFormer; Ultralytics loads YOLO. NumPy, SciPy and trimesh support geometry processing, and Three.js renders saved GLB structures. SQLite stores workflow state. The local PC uses Windows and NVIDIA acceleration where available.', 132)
    y = section(o, '5.2 Dataset or Input Description',
        'The main input is an overlapping indoor-room phone video. The recorded report example selected 30 frames and registered 22 views. The material checkpoint is AllanK24/segformer-b5-finetuned-apple-dms-v2-run1; the object checkpoint is yolo11s-seg.pt. A separate five-image public DMS-v2 validation subset, with lossless annotation masks, was used for a limited material-segmentation check. It is not room-level ground truth.', y)
    y = o.heading('5.3 Module Description', y)
    for t in [
        'reconstruction.py: frame preparation, capture checks, camera registration and observed reconstruction.',
        'materials.py and objects.py: material/instance inference, camera-based projection and cross-view association.',
        'auto_structure.py and structural_completion.py: room alignment, floor/wall fitting and defined object geometry.',
        'object_refinement.py and object_identity.py: protected identities, category estimation and provenance.',
        'Frontend viewer and lab: neutral geometry, material inspection, rebuild versions and recorded reference scenario states.',
    ]:
        y = o.para(t, y, justify=False)+10
    finish(o, 15)

    continuation(o, 'IMPLEMENTATION')
    y = o.heading('5.4 Implementation Steps', 132)
    for t in [
        '1. Save the uploaded video and create a processing job.',
        '2. Select usable frames, retain their originals and check capture motion.',
        '3. Reconstruct calibrated camera views and supported geometry.',
        '4. Infer material masks and object instances using the saved checkpoints.',
        '5. Fuse visible evidence and fit room and object assemblies automatically.',
        '6. Preserve existing identities; estimate only otherwise unclassified objects.',
        '7. Save the generated structure, metadata and version; load the browser viewer.',
        '8. Run reference scenarios and export geometry with its associated labels.',
    ]:
        y = o.para(t, y, justify=False)+6
    y = section(o, '5.5 Code Explanation',
        'The refinement branch first calls is_protected(entity). When an established identity is present, recognition returns without replacing it. For an unresolved entity, the code collects detector and shape evidence before recording an estimate. If no suitable estimate is supported, the defined object remains unclassified. This ordering prevents later heuristic guesses from overwriting existing labels.', y+8)
    o.para('The viewer reads saved structures and metadata rather than assigning labels from appearance at display time. Scenario properties for estimated categories are stored separately from observed material labels. Appendix A provides the identity-protection source excerpt and processing pseudocode; the complete source is linked in Appendix C.', y)
    finish(o, 16)

    o.chapter('6', 'RESULTS AND DISCUSSION')
    y = section(o, '6.1 Experimental Setup',
        'The recorded CV example uses source scan c88e25fd-35d5-4844-a4e7-31cb57e0f7a3 and automatically generated structure ac8c8f7e-791e-4683-a407-192e15e4527c. Its saved generator is automatic-structure-v4. The PC processes the video and renders the output in the browser. The evaluation includes recorded registration/object counts and a separate small public material test.', 132)
    o.heading('6.2 Output Screenshots', y)
    o.image(base.SHOTS/'04-automatic-structure.jpg', 72, y+35, 451, 320)
    o.text('Figure 3. Automatically generated neutral room structure.', 297.5, y+369, 12, 'TNR', True)
    o.para('The output consists of defined room boundaries and object assemblies. The original detection, estimated category and unknown states remain distinguishable. Additional material/object evidence and browser disaster outputs appear in Appendix B.', y+402)
    finish(o, 17)

    continuation(o, 'RESULTS AND DISCUSSION')
    y = section(o, '6.3 Results Obtained',
        'The selected reconstruction component registered 22 of 30 selected views (73.33%). The output contains 11 object assemblies: two retained detector tracks, seven estimated categories and two unclassified objects. No human-confirmed classification is asserted. The displayed 3.614 x 5.25 x 2.2 m dimensions use a camera-height reference assumption, not measured room dimensions.', 132)
    y = o.heading('6.4 Performance Evaluation', y)
    y = o.para('A saved test on five images from the first DMS-v2 validation shard obtained the following material-segmentation results at confidence threshold 0.60 [5]:', y)+10
    for t in ['Pixel accuracy: 77.26%.', 'Mean IoU over supported material classes: 47.21%.', 'Prediction coverage: 87.62%.']:
        y = o.para(t, y, justify=False)+3
    y = o.para('Unsupported truth classes were excluded; low-confidence predictions remained unknown. The saved evaluation includes a confusion matrix and per-class IoU. This small public subset is not an independent room, object-detection, reconstruction or drywall benchmark. Registration rate and prediction coverage are not classification accuracy. No independently labelled room-object test or measured geometric-error result is available.', y+9)+12
    section(o, '6.5 Discussion of Results',
        'The outputs demonstrate integration of reconstruction, image recognition and automatic geometric fitting. Explicit estimates make uncertain objects inspectable without claiming confirmation. Occlusion, weak texture, detector category limits and missing views still affect the result. Browser scenarios demonstrate a downstream application, but unmeasured material properties, connections and scale prevent interpreting them as validated safety forecasts. Broader labelled testing and measured geometry are required before generalising the results.', y)
    finish(o, 18)

    o.chapter('7', 'CONCLUSION AND FUTURE SCOPE')
    y = section(o, '7.1 Conclusion',
        'SpatialMind implements a computer vision workflow that converts overlapping phone video into an inspectable defined room representation. Camera reconstruction, pretrained material and object inference, multi-view association and automatic geometric fitting are integrated in one program. Established identities are protected, estimates are applied to unresolved objects, and unsupported objects retain defined geometry. The browser displays the result with provenance and supports reference disaster scenarios as a downstream demonstration.', 132)
    section(o, '7.2 Future work',
        'Future work includes labelled room datasets, measured scale and geometric-error evaluation, better multi-room and opening reconstruction, stronger handling of occlusion, and recognition of categories absent from the current detector. Native depth/IMU capture could improve geometric evidence. Additional material testing and independently verified structural properties, masses, connections and hazard inputs would be necessary for calibrated disaster prediction. These improvements require validation rather than visual refinement alone.', y)
    finish(o, 19)

    o.text('REFERENCES', 297.5, 74.1, 12, 'TNR-B', True)
    refs = [
        '[1] COLMAP, "Tutorial: Structure-from-Motion and Multi-View Stereo." [Online]. Available: https://colmap.github.io/tutorial.html. Accessed: Oct. 27, 2026.',
        '[2] E. Xie, W. Wang, Z. Yu, A. Anandkumar, J. M. Alvarez, and P. Luo, "SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers," in Advances in Neural Information Processing Systems, 2021. [Online]. Available: https://arxiv.org/abs/2105.15203.',
        '[3] Ultralytics, "Instance Segmentation." [Online]. Available: https://docs.ultralytics.com/tasks/segment/. Accessed: Oct. 27, 2026. The recorded project uses YOLO11s-seg.',
        '[4] AllanK24, "segformer-b5-finetuned-apple-dms-v2-run1," Hugging Face model card. [Online]. Available: https://huggingface.co/AllanK24/segformer-b5-finetuned-apple-dms-v2-run1. Accessed: Oct. 27, 2026.',
        '[5] SpatialMind, "Public material validation results," local evaluation artifact, data/materials/public-validation/evaluation.json, five-image DMS-v2 subset, 2026.',
        '[6] SpatialMind, project source repository. [Online]. Available: '+base.GITHUB+'. The report also uses saved local reconstruction and structure artifacts; local changes may be newer than the remote repository.',
    ]
    y=132
    for ref in refs: y=o.para(ref,y,justify=False)+16
    finish(o,20)

    o.text('Appendix A: Source Code', 72, 74.1, 12, 'TNR-B')
    y=o.heading('A.1 Protected identity check',132)
    y=o.para('Excerpt from backend/app/object_refinement.py. Existing identities return before the category-estimation branch.',y)+12
    src=(ROOT/'backend/app/object_refinement.py').read_text(encoding='utf-8').splitlines()
    a=next(i for i,l in enumerate(src) if l.startswith('def is_protected('))
    b=next(i for i,l in enumerate(src) if l.startswith('def recognition('))
    y=o.code('\n'.join([src[a],src[a+2]])+'\n\n'+'\n'.join(src[b:b+3]),y)+18
    y=o.heading('A.2 Processing pseudocode',y)
    for t in [
        'INPUT: overlapping room video and available scale reference.',
        'SELECT usable frames; CHECK motion; RECONSTRUCT camera views.',
        'PREDICT material and object masks; FUSE visible supporting views.',
        'FIT room boundaries and defined object assemblies.',
        'FOR each assembly: IF identity is protected, PRESERVE it.',
        'ELSE estimate a category only when evidence supports it; otherwise retain an unclassified assembly.',
        'SAVE geometry, labels, confidence and assumptions as a version.',
        'DISPLAY the defined structure; EXPORT metadata and geometry.',
    ]: y=o.para(t,y,justify=False)+5
    finish(o,21)

    o.text('Appendix B: Additional Output Screenshots',72,74.1,12,'TNR-B')
    figs=[(base.SHOTS/'07-material-evidence.png','Material evidence'),
          (base.SHOTS/'08-object-evidence.png','Object instances'),
          (base.SIM/'fire-live-095.jpg','Fire reference response'),
          (base.SIM/'quake-step-060.jpg','Earthquake response'),
          (base.SIM/'flood-balanced-step-060.jpg','Flood buoyancy and drift'),
          (base.SIM/'flood-live-023.jpg','Flood pressure/current')]
    for n,(p,label) in enumerate(figs):
        x=72+(n%2)*233;top=128+(n//2)*204
        o.image(p,x,top,218,171)
        o.text('Figure '+str(n+4)+'. '+label,x,top+179,12)
    finish(o,22)

    for page,letter,title,url in [(23,'C','GitHub Repository Link',base.GITHUB),(24,'D','Video Demonstration Link',base.VIDEO_LINK)]:
        o.text('Appendix '+letter+': '+title,72,74.1,12,'TNR-B')
        o.text(url,72,132,12)
        o.c.linkURL(url,(72,base.H-148,523,base.H-130),relative=0,thickness=0)
        finish(o,page)
    o.c.save()
    return path


def make_contents():
    o=base.Overlay(WORK/'contents.pdf')
    o.text('CONTENTS',72,126,12,'TNR-B');o.text('PAGE',490,126,12,'TNR-B')
    for n,(title,page) in enumerate(CONTENTS):
        o.text(title,72,158+30*n,12);o.text(str(page),500,158+30*n,12)
    o.next();o.c.save()
    return WORK/'contents.pdf'


def build():
    WORK.mkdir(parents=True,exist_ok=True);base.setup_fonts()
    body=PdfReader(make_body());toc=PdfReader(make_contents())
    assert len(body.pages)==16
    files=[]
    audit={}
    for member in base.MEMBERS:
        file=OUT/(member['name'].replace(' ','_')+'_'+member['id']+'.pdf')
        # Read into memory so replacing a deliverable cannot invalidate its source.
        original=PdfReader(io.BytesIO(file.read_bytes()))
        # The earlier removal of the blank certificate page left an old abstract
        # footer. Replace that single text object, retaining all body placement.
        abstract_writer=PdfWriter();abstract_writer.add_page(original.pages[7])
        abstract_source=WORK/'abstract-source.pdf'
        with abstract_source.open('wb') as f:abstract_writer.write(f)
        abstract_doc=pdfium.PdfDocument(str(abstract_source));abstract_page=abstract_doc[0]
        for obj in list(abstract_page.get_objects(max_depth=1)):
            if obj.type==1:
                left,bottom,right,top=obj.get_bounds()
                if 280 < (left+right)/2 < 315 and bottom<55:
                    abstract_page.remove_obj(obj);obj.close()
        abstract_page.gen_content();abstract_page.close()
        abstract_doc.save(str(WORK/'abstract-clean.pdf'));abstract_doc.close()
        footer=base.Overlay(WORK/'abstract-footer.pdf');footer.footer(9);footer.next();footer.c.save()
        writer=PdfWriter()
        for n in range(8):
            if n==5:
                page=PdfReader(base.TEMPLATE).pages[5]
                page.merge_page(toc.pages[0]);writer.add_page(page)
            elif n==7:
                page=PdfReader(WORK/'abstract-clean.pdf').pages[0]
                page.merge_page(PdfReader(WORK/'abstract-footer.pdf').pages[0]);writer.add_page(page)
            else:writer.add_page(original.pages[n])
        for page in body.pages:writer.add_page(page)
        writer.add_metadata({'/Title':'SpatialMind - Individual Skill Based Evaluation Report','/Author':member['name']+' ('+member['id']+')','/Subject':'24AI2002 Foundations of Computer Vision'})
        for title,page in CONTENTS:writer.add_outline_item(title,page-1)
        with file.open('wb') as f:writer.write(f)
        check=PdfReader(file);assert len(check.pages)==24
        text='\n'.join(p.extract_text() or '' for p in check.pages)
        for headings in CHECKLIST.values():
            for heading in headings:assert heading in text,heading
        for forbidden in ['Team responsibilities','Individual contribution','Team and individual contribution','Acknowledgement of tools and assistance','<<','Packet Tracer']:
            assert forbidden not in text,forbidden
        assert len(check.pages[11].images)==1
        assert len(check.pages[3].images)==1 and len(check.pages[6].images)==1
        assert 'CERTIFICATE' in check.pages[6].extract_text()
        assert base.GITHUB in check.pages[22].extract_text()
        assert base.VIDEO_LINK in check.pages[23].extract_text()
        # Front matter retained exactly except the revised contents.
        for n in [0,1,2,3,4,6]:
            assert check.pages[n].extract_text()==original.pages[n].extract_text()
        for n in [8,9,10,11,14,16,18]:
            assert check.pages[n].extract_text().count('CHAPTER ')==1
        audit[member['id']]={'pages':24,'all_required_headings':True,'architecture_included':True,'front_matter_preserved':True,'removed_team_sections':True}
        files.append(file);print('Revised',file,flush=True)
    package=ROOT/'output/SpatialMind_Individual_Skill_Reports_Faculty_Revised.zip'
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(f,f.name)
    with zipfile.ZipFile(package) as z:assert z.testzip() is None
    (ROOT/'output/SpatialMind_Individual_Skill_Reports.zip').write_bytes(package.read_bytes())
    (WORK/'validation.json').write_text(json.dumps(audit,indent=2))
    doc=pdfium.PdfDocument(str(files[1]))
    for i in range(len(doc)):
        doc[i].render(scale=1.4).to_pil().save(WORK/f'page-{i+1:02}.png')
    print(package,flush=True)


if __name__=='__main__':build()
