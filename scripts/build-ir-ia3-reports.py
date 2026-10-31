"""IR IA3 reports: retain institutional template pages, remove highlight fills.

The user-specified seven chapters replace the template's short content outline.
The original source template is never changed.
"""
from pathlib import Path
import ctypes, importlib.util, io, json, zipfile
import pypdfium2 as pdfium
import pypdfium2.raw as raw
from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image, ImageOps, ImageDraw

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('base',ROOT/'scripts/build-individual-skill-reports.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
TEMPLATE=Path(r'C:\Users\Ryann\Downloads\23AI2003_IR-IA3  fin1.pdf')
WORK=ROOT/'tmp/ir-ia3';OUT=ROOT/'output/ir-ia3'
VIDEO='https://youtu.be/xi9esgrVOmI'
GITHUB='https://github.com/RyannB01/SpatialMind'
FACULTY='Ms. Mary Shreya';DATE='28 October 2026 (FN)'
W,H=594.96,840.96
AUDIT=json.loads((ROOT/'data/verification/gazebo-enhanced-suite-audit.json').read_text())
CHAPTERS=[('1','INTRODUCTION',5),('2','LITERATURE REVIEW',6),('3','SYSTEM ANALYSIS AND REQUIREMENTS',7),('4','SYSTEM DESIGN AND METHODOLOGY',8),('5','IMPLEMENTATION',11),('6','RESULTS AND DISCUSSION',13),('7','CONCLUSION AND FUTURE SCOPE',15)]
CONTENTS=[('Abstract',3),*[(f'Chapter {n}: '+t.title(),p) for n,t,p in CHAPTERS],('References',16),('Appendix A: Source Code',17),('Appendix B: Additional Output Screenshots',19),('Appendix C: GitHub Repository Link',22),('Appendix D: Video Demonstration Link',23),('Evaluation Sheet',24)]
SHOTS={
 'structure':ROOT/'output/cv-authoring/screenshots/04-automatic-structure.jpg',
 'normal':ROOT/'data/verification/gazebo-room-final.png',
 'quake':ROOT/'tmp/ir-gazebo/earthquake/frames/00106.png',
 'fire':ROOT/'data/verification/gazebo-enhanced-fire-event-final.png',
 'flood':ROOT/'tmp/ir-gazebo/flood/frames/00065.png',
 'pickup':ROOT/'tmp/ir-gazebo/earthquake-close/frames/00094.png',
 'route':ROOT/'tmp/ir-authoring/route-map.png',
}
REFS=[
 '[1] COLMAP, "Tutorial: Structure-from-Motion and Multi-View Stereo." [Online]. Available: https://colmap.github.io/tutorial.html. Accessed: Oct. 27, 2026.',
 '[2] E. Xie et al., "SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers," in Advances in Neural Information Processing Systems, 2021. [Online]. Available: https://arxiv.org/abs/2105.15203.',
 '[3] Ultralytics, "Instance Segmentation." [Online]. Available: https://docs.ultralytics.com/tasks/segment/. Accessed: Oct. 27, 2026. SpatialMind uses YOLO11s-seg for object masks.',
 '[4] P. E. Hart, N. J. Nilsson, and B. Raphael, "A Formal Basis for the Heuristic Determination of Minimum Cost Paths," IEEE Transactions on Systems Science and Cybernetics, vol. 4, no. 2, pp. 100-107, 1968, doi: 10.1109/TSSC.1968.300136.',
 '[5] Gazebo, "Simulation Tutorials," Jetty documentation. [Online]. Available: https://gazebosim.org/docs/jetty/tutorials/. Accessed: Oct. 27, 2026.',
 '[6] SpatialMind, "Enhanced Gazebo suite audit," local execution evidence, data/verification/gazebo-enhanced-suite-audit.json, 2026. Source repository: '+GITHUB+'.',
]
ABSTRACT=('SpatialMind integrates computer vision with a Gazebo robot mission to study navigation in an indoor room before and after a reference disaster. Phone video is processed into calibrated views, visible material and object evidence, and a defined room representation. The saved geometry is exported into a reusable Gazebo world. Earthquake, fire and flood responses are computed as reference scenarios, recorded and replayed while the robot is parked. The settled aftermath is then restored with collision geometry before retrieval begins. A wheeled robot plans on a known obstacle map using eight-neighbour A*, follows waypoints through simulator pose feedback, and retrieves a marked package using a lift carriage and detachable coupling. Obstacle inflation, loaded clearance and feedback checks constrain motion. The saved three-hazard audit records package delivery in all three runs, 5,758 robot pose samples and 60 replay pose checks. Only the earthquake case demonstrates the selected fallen-wall detour. The Gazebo demonstration uses a video-reviewed hostel proxy, while the automatic CV example is a separate saved scan. Results demonstrate the implemented simulation workflow, not generalised rescue success, onboard SLAM, native fluid simulation or validated real-world disaster prediction.')


class Layout(base.Overlay):
    def para(self,text,top,**kwargs):
        kwargs.setdefault('x',63.72);kwargs.setdefault('width',467.52)
        return super().para(text,top,**kwargs)
    def heading(self,text,top):
        self.text(text,63.72,top,12,'TNR-B');return top+23
    def chapter(self,number,title):
        self.text('CHAPTER '+number,W/2,82,14,'TNR-B',True)
        self.text(title,W/2,102,14,'TNR-B',True)
    def footer(self,number):self.text(str(number),W/2,796,12,'TNR',True)


def section(o,title,text,y):return o.para(text,o.heading(title,y))+12
def end(o,n):o.footer(n);o.next()
def continued(o,title):
    o.text(title,W/2,82,14,'TNR-B',True);o.text('(continued)',W/2,102,12,'TNR',True)
def box(o,text,x,y,w,h=38):
    o.c.setLineWidth(.7);o.c.setStrokeColorRGB(0,0,0)
    o.c.rect(x,H-y-h,w,h,fill=0,stroke=1)
    o.text(text,x+w/2,y+11,12,'TNR',True)
def arrow(o,x,y1,y2):
    o.c.line(x,H-y1,x,H-y2)
    o.c.line(x,H-y2,x-3,H-y2+5);o.c.line(x,H-y2,x+3,H-y2+5)
def picture(o,key,top,height,caption):
    o.image(SHOTS[key],63.72,top,467.52,height)
    o.text(caption,W/2,top+height+8,12,'TNR',True)


def clean_template():
    doc=pdfium.PdfDocument(str(TEMPLATE));removed=0
    for i in range(len(doc)):
        pg=doc[i]
        for obj in list(pg.get_objects(max_depth=1)):
            drop=False
            if obj.type==2:
                vals=[ctypes.c_uint() for _ in range(4)]
                ok=raw.FPDFPageObj_GetFillColor(obj,*[ctypes.byref(v) for v in vals])
                r,g,b,a=[v.value for v in vals]
                drop=bool(ok and r>180 and g>180 and b<100)
                if drop:removed+=1
            if obj.type==1:
                l,b,r,t=obj.get_bounds();cy=H-(b+t)/2
                # Remove only fillable title/name fields and their font hints.
                if i==0 and 304<cy<325:drop=True
                if i==2 and ((85<cy<130) or (270<cy<294)):drop=True
                if i==3 and cy>155:drop=True
            if drop:pg.remove_obj(obj);obj.close()
        pg.gen_content();pg.close()
    clean=WORK/'clean-ir-template.pdf';doc.save(str(clean));doc.close()
    assert removed==3,removed
    return clean


def cover_overlays(member):
    o=Layout(WORK/(member['id']+'-front.pdf'))
    o.text(member['name']+' ('+member['id']+')',W/2,307.6,14.04,'Arial-B',True);o.next()
    for i,t in enumerate(['SpatialMind: Intelligent Room Modelling','and Post-Disaster Robotic Retrieval','Using Computer Vision and Gazebo']):
        o.text(t,W/2,91+27*i,18,'TNR-B',True)
    for i,m in enumerate(base.MEMBERS):o.text(m['name']+' ('+m['id']+')',W/2,273.8+24*i,16,'TNR-B',True)
    o.next()
    o.para(ABSTRACT,174);o.footer(3);o.next()
    o.text('TABLE OF CONTENTS',W/2,82,14,'TNR-B',True)
    o.text('CONTENTS',63.72,135,12,'TNR-B');o.text('PAGE',491,135,12,'TNR-B')
    for i,(title,page) in enumerate(CONTENTS):o.text(title,63.72,168+32*i);o.text(str(page),502,168+32*i)
    o.footer(4);o.next();o.c.save();return WORK/(member['id']+'-front.pdf')


def body(member):
    o=Layout(WORK/(member['id']+'-body.pdf'))
    o.chapter('1','INTRODUCTION')
    y=section(o,'1.1 Background','Indoor robot navigation depends on geometry, obstacle clearance and reliable feedback. Room videos can provide visual evidence, but raw reconstruction alone does not define a robot mission. SpatialMind connects room representation with Gazebo navigation and package retrieval in intact and changed environments.',146)
    y=section(o,'1.2 Problem Statement','The problem is to convert a saved room representation into a reusable simulated robot environment, preserve disaster debris as real obstacles, and retrieve a marked package after the scene changes. The system must distinguish recorded hazard playback from live collision-based robot operation.',y)
    y=section(o,'1.3 Motivation','A common room-to-robot workflow allows normal and aftermath navigation to be compared without manually arranging a new scene for each experiment. Material-aware reference changes create more informative obstacles than a static empty map and help demonstrate planning, control and retrieval logic.',y)
    y=o.heading('1.4 Objectives',y)
    for t in ['1. Build an inspectable room representation from visual evidence.','2. Export its geometry and metadata into reusable Gazebo missions.','3. Demonstrate earthquake, fire and flood reference aftermaths.','4. Plan collision-clear routes and control a wheeled robot.','5. Retrieve a marked package and verify the recorded outcome.']:
        y=o.para(t,y,justify=False)+3
    section(o,'1.5 Chapter wise summary','Chapter 2 reviews related work. Chapter 3 states system requirements. Chapter 4 presents architecture, algorithms and methodology. Chapter 5 explains implementation. Chapter 6 reports experiments and outputs. Chapter 7 concludes the work and identifies future scope.',y+8)
    end(o,5)

    o.chapter('2','LITERATURE REVIEW')
    y=section(o,'2.1 Introduction','The project combines visual reconstruction, learned scene interpretation, graph search and physics-based robot simulation. Each supplies a different capability; none alone completes the video-to-aftermath retrieval workflow.',146)
    y=o.heading('2.2 Review of Existing Systems',y)
    for t in [
        'COLMAP [1] estimates cameras and geometry from overlapping images. It supplies scene evidence, but does not assign a robot, retrieval target or persistent semantic object identities. Insufficient parallax and weak texture limit its reconstruction.',
        'SegFormer [2] predicts semantic pixels using transformer features and a lightweight decoder. It supports material interpretation but cannot infer verified mass, hidden construction or three-dimensional robot clearance from an image mask alone.',
        'YOLO instance segmentation [3] supplies object masks, class labels and confidence scores. Category coverage and occlusion restrict its detections; cross-view association is still needed to represent one physical object consistently.',
        'A* [4] searches a graph using accumulated cost and a heuristic. It supports efficient route planning, but depends on the chosen map and robot clearance representation. Its path does not itself provide wheel control or package manipulation.',
        'Gazebo [5] provides simulated worlds, robot dynamics and plugin-based control. It supports repeatable robot experiments, but requires suitable geometry, collision models and a controller. It does not automatically turn a room video into a validated disaster model.',
    ]:y=o.para(t,y)+9
    section(o,'2.3 Research Gaps','The integration gap is to preserve room semantics and geometry through export, retain aftermath debris, build usable clearance maps, and connect planning to closed-loop retrieval. Measured scale, onboard perception and real disaster validation remain separate unresolved needs.',y+2)
    end(o,6)

    o.chapter('3','SYSTEM ANALYSIS AND REQUIREMENTS')
    y=section(o,'3.1 Existing System','A scan-only workflow provides geometry without a robot mission. A manually arranged simulator scene can demonstrate navigation but does not establish a reusable conversion from captured rooms. Static obstacle layouts also fail to demonstrate how a changed room affects retrieval.',146)
    y=section(o,'3.2 Proposed System','SpatialMind creates and labels defined room geometry. A mission builder exports it, computes reference disaster states and retains collidable aftermath parts. Gazebo runs normal patrol, recorded hazard playback and live aftermath retrieval using a known-map planner and simulator feedback.',y)
    y=section(o,'3.3 Functional Requirements','Accept a saved generated structure or full export; retain provenance; build all three hazard missions; create intact and aftermath collision maps; select a reachable target; plan unloaded and loaded routes; control pickup and delivery; log results and stop on invalid feedback or route failure.',y)
    y=section(o,'3.4 Non-Functional Requirements','Keep source data and generated missions separate. Make scale assumptions, estimated labels and failure states explicit. Preserve debris instead of clearing a route artificially. Isolate simulator sessions and record repeatable parameters. Processing time depends on geometry, contacts, replay assets and hardware.',y)
    section(o,'3.5 Hardware and Software Requirements','The local configuration uses a camera phone, Windows PC and NVIDIA RTX 2050, with Ubuntu-24.04 under WSL2 for Gazebo Jetty / Sim 10. Software includes Python, FastAPI, OpenCV, COLMAP, PyTorch, Transformers, Ultralytics, NumPy, SciPy, trimesh, Next.js, React, TypeScript, Three.js, Rapier and Gazebo Transport. The controller uses Gazebo directly; ROS/ROS2 and SLAM are not required by this implementation.',y)
    end(o,7)

    o.chapter('4','SYSTEM DESIGN AND METHODOLOGY')
    y=o.heading('4.1 System Architecture',146)
    o.para('The architecture separates visual reconstruction, reference hazard computation and simulator robot execution. The robot is created only in Gazebo. Source geometry and scenario metadata connect the stages.',y)
    layers=[('PHONE / PC: RGB video and saved scene evidence',242),('SPATIALMIND: reconstruction, labels and defined geometry',306),('MISSION BUILDER: export, hazard states and collision maps',370),('GAZEBO: normal patrol and recorded hazard playback',434),('AFTERMATH: restored collisions, planning and retrieval',498)]
    for i,(t,top) in enumerate(layers):
        box(o,t,63.72,top,467.52,42)
        if i<len(layers)-1:arrow(o,W/2,top+42,top+64)
    o.text('Figure 1. SpatialMind and Gazebo system architecture.',W/2,557,12,'TNR',True)
    o.para('During the hazard, Gazebo replays poses and effects computed by SpatialMind/Rapier while the robot remains parked. Before retrieval, replay entities are removed and full aftermath collision geometry is restored. Live robot navigation and pickup then use Gazebo dynamics and feedback. This boundary prevents a visual replay from being mistaken for a native fluid, fire or robot-survivability solver.',604)
    end(o,8)

    continued(o,'SYSTEM DESIGN AND METHODOLOGY')
    o.heading('4.2 Block Diagram',146)
    for i,t in enumerate(['Video -> camera views -> material and object evidence','Defined structure -> full room export -> mission generation','Reference disaster + settling -> retained aftermath collision parts','Obstacle inflation -> eight-neighbour A* -> clear waypoints','Pose feedback -> wheel commands -> lift / couple / deliver']):
        top=182+i*61;box(o,t,63.72,top,467.52,42)
        if i<4:arrow(o,W/2,top+42,top+61)
    o.text('Figure 2. Processing and robot-control blocks.',W/2,486,12,'TNR',True)
    section(o,'4.3 System Workflow','A saved room enters the suite builder. It generates earthquake, fire and flood missions, each with an intact world, replay timeline, settled geometry, obstacle maps and package target. In all mode, the robot patrols and returns, the hazard plays, and collisions are restored. The robot then approaches the package, confirms coupling, lifts and retracts it, returns with loaded clearance, lowers and releases it, and records delivery or failure.',535)
    end(o,9)

    continued(o,'SYSTEM DESIGN AND METHODOLOGY')
    y=o.heading('4.4 Algorithms Used',146)
    for t in [
        'Computer vision: COLMAP reconstructs camera views; SegFormer and YOLO supply material and instance masks. Visible-view association and geometric fitting produce defined assemblies. Established identities are protected before uncertain category estimation.',
        'Mapping and planning: obstacle outlines are clipped across the unloaded or loaded robot height. A 0.10 m grid is inflated using robot clearance; the reference robot radius is 0.35 m with a 0.05 m planning margin. Eight-neighbour A* forbids diagonal corner cutting. Smoothing retains only collision-clear segments.',
        'Control: simulator poses supply x, y and heading. A heading-error controller publishes linear and angular velocity. Large errors trigger a turn in place, and a sampled stopping corridor can suppress forward motion. Lift/reach feedback and detachable-joint status control retrieval.',
    ]:y=o.para(t,y)+10
    y=section(o,'4.5 Methodology','The normal and aftermath maps are derived from retained geometry. Target selection prefers a genuine fallen-wall detour, then falls back to another reachable target while recording that a detour was not demonstrated. Debris is not moved to create access. Runs record robot poses, replay checks, collision restoration and package delivery. Known geometry and ground-truth simulator poses are used; no onboard LiDAR, SLAM or learned navigation policy is claimed.',y+2)
    o.para('Individual project contribution: '+member['name']+' - '+member['role']+'. The shared implementation and results described here are the team project; this role statement follows the supplied team allocation.',y)
    end(o,10)

    o.chapter('5','IMPLEMENTATION')
    y=section(o,'5.1 Development Environment','SpatialMind runs as a local Next.js frontend and Python/FastAPI backend on Windows. Gazebo and its Python Transport controller run in Ubuntu-24.04 under WSL2. PowerShell launchers build and select suites; each mission uses an isolated transport partition. Source code and generated artifacts remain in separate project folders.',146)
    y=section(o,'5.2 Dataset or Input Description','The CV example uses an overlapping room video and a saved automatically fitted structure. The audited Gazebo suite uses the earlier video-reviewed hostel proxy, deliberately scaled 2x in width and length with unchanged height. These are separate saved examples, not the same room reconstructed twice. Dimensions, material properties and connections include reference assumptions. Full room exports can be converted by the same builder.',y)
    y=o.heading('5.3 Module Description',y)
    for t in ['reconstruction.py, materials.py and objects.py: input processing, reconstruction and visual recognition.',
              'auto_structure.py and object_refinement.py: defined geometry, protected identities and unresolved-object estimates.',
              'gazebo_mission.py and build-gazebo-suite.py: world assets, scenarios, collision maps and mission metadata.',
              'gazebo_navigation.py: obstacle checks, A* routes, smoothing and waypoint velocity logic.',
              'gazebo-disaster-playback.py, run-gazebo-mission.py and gazebo-mission-session.py: replay, robot control, pickup, logging and lifecycle.']:
        y=o.para(t,y,justify=False)+10
    end(o,11)

    continued(o,'IMPLEMENTATION')
    y=o.heading('5.4 Implementation Steps',146)
    for t in ['1. Process the room video and save defined geometry with provenance.',
              '2. Export the room or select a saved structure as mission input.',
              '3. Apply the requested scale and compute reference hazard states.',
              '4. Retain settled debris and build unloaded/loaded obstacle maps.',
              '5. Select reachable base, package and approach configurations.',
              '6. Start Gazebo and run patrol, hazard replay and collision restoration.',
              '7. Plan and follow the rescue route; confirm pickup, carry and release.',
              '8. Save pose traces and validate delivery, clearance and replay checks.']:
        y=o.para(t,y,justify=False)+6
    y=section(o,'5.5 Code Explanation','Grid.path() searches free cells, uses Euclidean distance as its heuristic and rejects diagonal corner cutting. Grid.segment() samples clearance before shortcutting a route. velocity() computes a wrapped heading error, limits speed and checks a future motion corridor. The controller checks fresh simulator poses and commands a stop on failure. It confirms coupling before moving the lifted package.',y+8)
    o.para('For a differential-drive base, linear speed v and yaw rate w correspond to wheel rates proportional to (v - wL/2)/r and (v + wL/2)/r, where L is wheel separation and r is wheel radius. The code publishes v and w; the Gazebo drive system applies them to the robot. This is feedback waypoint control, not a claimed full PID or reinforcement-learning controller.',y)
    end(o,12)

    o.chapter('6','RESULTS AND DISCUSSION')
    y=section(o,'6.1 Experimental Setup','The saved hostel-enhanced suite runs strong reference earthquake, fire and flood cases. The robot operates on known maps before and after the recorded event. Audit results come from the saved execution artifact [6]. Separate CV and Gazebo examples retain their own provenance; a new experiment was not performed solely to generate this report.',146)
    o.heading('6.2 Output Screenshots',y)
    picture(o,'structure',y+30,180,'Figure 3. Automatic SpatialMind structure (separate CV scan).')
    picture(o,'normal',y+250,180,'Figure 4. Gazebo hostel room and rescue robot.')
    end(o,13)

    continued(o,'RESULTS AND DISCUSSION')
    y=section(o,'6.3 Results Obtained','All three audited missions delivered their marked packages. The earthquake case demonstrated a fallen-wall detour. The selected fire and flood routes did not demonstrate that detour, although they retained debris and completed retrieval. Fire recorded wood consumption and plastic softening without treating metal as fuel.',146)
    y=o.heading('6.4 Performance Evaluation',y)
    rows=[['Metric','Earthquake','Fire','Flood'],['Delivered','Yes','Yes','Yes'],['Base distance (m)','0.202','0.200','0.201'],['Robot pose samples','977','2,703','2,078'],['Collision parts','98','94','98'],['Wall debris parts','34','26','34'],['Replay pose checks','20','20','20'],['Wall detour','Yes','No','No']]
    widths=[166,100,100,101.52]
    for i,row in enumerate(rows):
        x=63.72
        for j,val in enumerate(row):
            o.c.setLineWidth(.5);o.c.rect(x,H-y-27,widths[j],27,fill=0,stroke=1)
            o.text(val,x+6,y+7,12,'TNR-B' if i==0 else 'TNR');x+=widths[j]
        y+=27
    y=o.para('The audit checked 5,758 robot poses and their connecting navigation segments, plus 60 replay poses. Collision restoration passed for every case. Delivery was achieved in 3/3 recorded missions; this is not a statistically generalised success rate. Recognition accuracy and real-world safety are different measures.',y+13)+12
    section(o,'6.5 Discussion of Results','The results support the implemented patrol-to-aftermath retrieval workflow. The planner retains obstacles and uses larger clearance when carrying a package. However, known geometry and simulator poses simplify perception. Recorded disaster animation has no event-time collision coupling to the parked robot. Physical deployment would require measured maps, sensor localisation, uncertain obstacle handling and hardware validation.',y)
    end(o,14)

    o.chapter('7','CONCLUSION AND FUTURE SCOPE')
    y=section(o,'7.1 Conclusion','SpatialMind and Gazebo form a working pipeline from room evidence to simulated patrol and post-disaster package retrieval. The project integrates learned visual interpretation, defined geometry, reference disaster states, obstacle mapping, A* planning, feedback control and a lift/coupling mechanism. The audited suite completes retrieval in three hazard cases while retaining aftermath collision parts. The contribution is the integrated and traceable workflow, not a claim of a new recognition network or validated real rescue system.',146)
    section(o,'7.2 Future work','Future work includes measured scale, independently labelled room data, stronger multi-room reconstruction and realistic sensor uncertainty. Robot localisation should be replaced or supplemented with onboard perception and SLAM. Planning could account for changing obstacles and uncertain traversability. Physical robot trials, calibrated material/connectivity data and validated fire/flood/structural solvers are needed before drawing real-world safety conclusions.',y)
    end(o,15)

    o.text('REFERENCES',W/2,82,14,'TNR-B',True);y=146
    for ref in REFS:y=o.para(ref,y,justify=False)+16
    end(o,16)

    o.text('Appendix A: Source Code',63.72,82,14,'TNR-B')
    y=o.heading('A.1 Route expansion and collision-aware neighbours',146)
    y=o.para('Excerpt from backend/app/gazebo_navigation.py, Grid.path(). The existing accumulated cost is g. Only free neighbour cells enter the queue, and diagonal moves require both adjacent orthogonal cells to be free.',y)+15
    src=(ROOT/'backend/app/gazebo_navigation.py').read_text().splitlines()
    a=next(i for i,t in enumerate(src) if 'x,y=current' in t)
    b=next(i for i in range(a,len(src)) if 'return []' in src[i])
    code='\n'.join(t[12:] if t.startswith('            ') else t for t in src[a:b])
    y=o.code(code,y,size=12)+18
    section(o,'A.2 Planning logic','The priority is accumulated path cost plus the remaining Euclidean-distance estimate. The search reconstructs the path through parent cells once it reaches the goal. Subsequent smoothing removes waypoints only if the straight connecting segment remains collision-clear. The code is reproduced as an excerpt, not as a standalone runnable program.',y)
    end(o,17)

    o.text('Appendix A: Source Code (continued)',63.72,82,14,'TNR-B')
    y=o.heading('A.3 Closed-loop velocity calculation',146)
    a=next(i for i,t in enumerate(src) if t.startswith('def velocity('))
    y=o.code('\n'.join(src[a:a+8]),y,size=12)+19
    y=o.heading('A.4 Mission pseudocode',y)
    for t in ['LOAD intact world, scenario, maps and target.','IF mode is all: patrol and return to base.','REPLAY recorded disaster and settling with robot parked.','REMOVE replay entities; RESTORE aftermath collisions.','PLAN a reachable pickup and loaded return route.','FOLLOW waypoints using fresh simulator pose feedback.','CONFIRM coupling; LIFT and RETRACT the package.','RETURN to base; LOWER, RELEASE and VERIFY delivery.','ON stale feedback, lost cargo or blocked route: STOP and log failure.']:
        y=o.para(t,y,justify=False)+5
    end(o,18)

    o.text('Appendix B: Additional Output Screenshots',63.72,82,14,'TNR-B')
    picture(o,'quake',144,340,'Figure 5. Earthquake aftermath with retained collision debris.')
    o.para('Recorded Gazebo output from the hostel reference suite. The earthquake case retains 98 collision parts, including 34 wall-debris parts. Its selected retrieval route demonstrates a detour around fallen wall geometry. The scene is not cleared to make that route possible.',536)
    end(o,19)

    o.text('Appendix B: Additional Output Screenshots',63.72,82,14,'TNR-B')
    picture(o,'fire',140,245,'Figure 6. Fire event and material response in Gazebo.')
    picture(o,'flood',432,245,'Figure 7. Flood event and transported debris in Gazebo.')
    o.para('Hazard effects replay recorded reference states. The robot retrieves only after the settled collision geometry is restored.',715)
    end(o,20)

    o.text('Appendix B: Additional Output Screenshots',63.72,82,14,'TNR-B')
    picture(o,'pickup',140,245,'Figure 8. Robot package approach and pickup sequence.')
    picture(o,'route',432,245,'Figure 9. Route plot from saved earthquake mission data.')
    o.para('The route plot visualises saved planning/trace data. It is not an onboard sensor map; localisation is supplied by Gazebo.',715)
    end(o,21)

    for page,title,url in [(22,'Appendix C: GitHub Repository Link',GITHUB),(23,'Appendix D: Video Demonstration Link',VIDEO)]:
        o.text(title,63.72,82,14,'TNR-B');o.text(url,63.72,146,12)
        o.c.linkURL(url,(63.72,H-162,531.24,H-144),relative=0,thickness=0)
        if page==23:o.para('SpatialMind + Gazebo implementation demonstration. IA 3 assessment: '+DATE+'.',194)
        end(o,page)
    o.c.save();return WORK/(member['id']+'-body.pdf')


def evaluation(member):
    o=Layout(WORK/(member['id']+'-evaluation.pdf'))
    o.text(member['id'],142,133.4,14.04,'Arial-B')
    o.text(member['name'],126,158.7,14.04,'Arial-B')
    o.footer(24);o.next();o.footer(25);o.next();o.c.save()
    return WORK/(member['id']+'-evaluation.pdf')


def build():
    WORK.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
    base.setup_fonts();pdfmetrics.registerFont(TTFont('Arial-B','C:/Windows/Fonts/arialbd.ttf'))
    clean=clean_template();files=[]
    for m in base.MEMBERS:
        front=PdfReader(cover_overlays(m));content=PdfReader(body(m));evals=PdfReader(evaluation(m));w=PdfWriter()
        for n,source in enumerate([0,2,3]):
            page=PdfReader(clean).pages[source];page.merge_page(front.pages[n]);w.add_page(page)
        w.add_page(front.pages[3])
        for page in content.pages:w.add_page(page)
        for n,source in enumerate([8,9]):
            page=PdfReader(clean).pages[source];page.merge_page(evals.pages[n]);w.add_page(page)
        w.add_metadata({'/Title':'SpatialMind + Gazebo - IR IA3 Report','/Author':m['name']+' ('+m['id']+')','/Subject':'24AI2003 Intelligent Robotics - 28 October 2026 FN'})
        for title,p in CONTENTS:w.add_outline_item(title,p-1)
        file=OUT/(m['name'].replace(' ','_')+'_'+m['id']+'_IR_IA3.pdf')
        with file.open('wb') as f:w.write(f)
        r=PdfReader(file);assert len(r.pages)==25,len(r.pages)
        text='\n'.join(p.extract_text() or '' for p in r.pages)
        assert not any(t in text for t in ['<<','Font Size','STUDENT NAME','TEAM MEMBER NAME'])
        assert all(t in text for t in ['1.4 Objectives','3.3 Functional Requirements','3.4 Non-Functional Requirements','4.1 System Architecture','6.4 Performance Evaluation','Appendix D: Video Demonstration Link',VIDEO,GITHUB])
        assert m['id'] in r.pages[0].extract_text() and m['id'] in r.pages[23].extract_text()
        assert all(x['id'] in r.pages[1].extract_text() for x in base.MEMBERS)
        # Evaluation text and layout are preserved, except filled identity fields.
        assert 'Performance-Level Assessment' in r.pages[23].extract_text()
        files.append(file);print('Created',file,flush=True)
    package=OUT/'SpatialMind_IR_IA3_Individual_Reports.zip'
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(f,f.name)
    doc=pdfium.PdfDocument(str(files[1]))
    for i in range(len(doc)):doc[i].render(scale=1.35).to_pil().save(WORK/f'page-{i+1:02}.png')
    sheet=Image.new('RGB',(1500,5*440),'#bbbbbb');draw=ImageDraw.Draw(sheet)
    for i in range(len(doc)):
        im=Image.open(WORK/f'page-{i+1:02}.png');sheet.paste(ImageOps.contain(im,(292,412)),((i%5)*300+4,(i//5)*440+24));draw.text(((i%5)*300+8,(i//5)*440+6),str(i+1),fill='black')
    sheet.save(WORK/'report-contact.png')
    (WORK/'facts.json').write_text(json.dumps({'video':VIDEO,'github':GITHUB,'faculty':FACULTY,'assessment':DATE,'references':REFS,'audit':AUDIT,'screenshots':{k:str(v) for k,v in SHOTS.items()}},indent=2))
    print('Verified four 25-page reports; code 2 pages, output screenshots 4 pages.',flush=True)


if __name__=='__main__':build()
