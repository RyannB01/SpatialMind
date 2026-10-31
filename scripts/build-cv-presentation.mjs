// Editable CV assessment presentation from local project evidence.
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const ROOT='D:/SpatialMind';
const RUNTIME='C:/Users/Ryann/.cache/codex-runtimes/codex-primary-runtime';
process.env.RUNTIME_NODE_MODULES=RUNTIME+'/dependencies/node/node_modules';
const SKILL='C:/Users/Ryann/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11348/skills/presentations';
const {Presentation,PresentationFile}=await import(pathToFileURL(RUNTIME+'/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs'));
const {finalizePresentation,applyPresentationChartFont}=await import(pathToFileURL(SKILL+'/container_tools/artifact_tool_utils.mjs'));
const BUILD=ROOT+'/tmp/cv-ppt';
await fs.mkdir(BUILD,{recursive:true});await fs.mkdir(ROOT+'/output/presentations',{recursive:true});
const e=JSON.parse(await fs.readFile(ROOT+'/data/materials/public-validation/evaluation.json','utf8'));
const cm=e.confusion, n=cm.length, support=cm.map(r=>r.reduce((a,b)=>a+b,0)), selected=support.map((x,i)=>x?i:-1).filter(i=>i>=0);
const total=support.reduce((a,b)=>a+b,0), majority=support.indexOf(Math.max(...support));
function metrics(m){
 const tp=m.map((r,i)=>r[i]), gt=m.map(r=>r.reduce((a,b)=>a+b,0)), pred=m.map((_,i)=>m.reduce((s,r)=>s+r[i],0));
 const precision=tp.map((x,i)=>pred[i]?x/pred[i]:0),recall=tp.map((x,i)=>gt[i]?x/gt[i]:0);
 const f1=tp.map((x,i)=>gt[i]+pred[i]?2*x/(gt[i]+pred[i]):0),iou=tp.map((x,i)=>gt[i]+pred[i]-x?x/(gt[i]+pred[i]-x):0);
 const avg=a=>selected.reduce((s,i)=>s+a[i],0)/selected.length;
 return {accuracy:tp.reduce((a,b)=>a+b,0)/total,precision:avg(precision),recall:avg(recall),f1:avg(f1),miou:avg(iou),iou:selected.map(i=>iou[i])};
}
const measured=metrics(cm),baseline=metrics(cm.map((r,i)=>r.map((_,j)=>j===majority?support[i]:0)));
if(Math.abs(measured.accuracy-e.pixel_accuracy)>1e-10)throw Error('Accuracy mismatch');
await fs.writeFile(BUILD+'/derived-metrics.json',JSON.stringify({source:e,measured,baseline,total,macroClasses:selected.map(i=>e.classes[i]),baselineDefinition:'Always predict plaster, the largest truth class in this evaluated subset. Descriptive same-subset baseline, not a trained model.'},null,2));
const p=Presentation.create({slideSize:{width:1280,height:720}});
const C={bg:'#FAF8F3',ink:'#182B2A',muted:'#52635F',green:'#267866',gold:'#B67A31',line:'#D5DDD5',white:'#FFFFFF'};
const FONT='Arial';let count=0;const tableOwners=[],chartOwners=[];
function text(s,value,x,y,w,h,size=26,bold=false,color=C.ink,align='left'){
 const o=s.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 o.text=value;o.text.style={typeface:FONT,fontSize:size,bold,color,alignment:align,verticalAlignment:'top',insets:0,autoFit:'none',wrap:'square'};return o;
}
function slide(title,notes=''){
 const s=p.slides.add();s.background.fill=C.bg;count++;
 text(s,title,64,46,1148,80,42,true);
 text(s,String(count).padStart(2,'0'),1160,674,50,24,17,false,C.muted,'right');
 s.speakerNotes.text=notes;return s;
}
function foot(s,t){text(s,t,64,630,1120,40,18,false,C.muted);}
function points(s,items,x=64,y=170,w=1120,step=108){items.forEach(([a,b],i)=>{text(s,a,x,y+i*step,w,34,28,true,C.green);text(s,b,x,y+40+i*step,w,66,25);});}
async function img(s,file,x,y,w,h){const b=await fs.readFile(file);s.images.add({blob:b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),contentType:/\.png$/i.test(file)?'image/png':'image/jpeg',alt:path.basename(file),fit:'contain',position:{left:x,top:y,width:w,height:h}});}
function table(s,values,widths,{x=64,y=165,h=405,size=23}={}){
 tableOwners.push(count);const t=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:widths.reduce((a,b)=>a+b,0),height:h,columnWidths:widths,values});
 t.borders.assign({fill:C.line,width:1,style:'solid'});
 for(let r=0;r<values.length;r++){t.rows[r].height=h/values.length;for(let c=0;c<values[0].length;c++){
 const cell=t.getCell(r,c);cell.fill=r===0?C.green:(r%2?C.white:'#F0F3ED');cell.text.style={typeface:FONT,fontSize:size,color:r===0?C.white:C.ink,bold:r===0,verticalAlignment:'middle',insets:10};
 }}return t;
}
function chart(s,categories,series,x,y,w,h,legend=true){chartOwners.push(count);const ch=s.charts.add('bar',{
 position:{left:x,top:y,width:w,height:h},categories,series:series.map(s=>({...s,values:s.values.map(v=>Number(v.toFixed(6)))})),hasLegend:legend,legend:{position:'bottom',textStyle:{fontSize:19,fill:C.ink}},
 barOptions:{direction:'column',grouping:'clustered',gapWidth:80},chartFill:C.bg,plotAreaFill:C.bg,
 xAxis:{textStyle:{fontSize:18,fill:C.ink}},yAxis:{min:0,max:1,majorUnit:.2,numberFormatCode:'0%',textStyle:{fontSize:18,fill:C.muted},majorGridlines:{fill:C.line,width:1,style:'solid'}},
 dataLabels:{showValue:true,position:'outEnd',numberFormatCode:'0.0%',numberFormatSourceLinked:false,textStyle:{fontSize:17,fill:C.ink}},
 });applyPresentationChartFont(ch,{fontFamily:FONT});return ch;}
const SH=ROOT+'/output/cv-authoring/screenshots/',SIM=ROOT+'/tmp/cv-simulations/';
const refs=[
 '[1] J. L. Schönberger and J.-M. Frahm, “Structure-from-Motion Revisited,” in Proc. IEEE CVPR, 2016, pp. 4104–4113. https://www.cv-foundation.org/openaccess/content_cvpr_2016/html/Schonberger_Structure-From-Motion_Revisited_CVPR_2016_paper.html',
 '[2] E. Xie et al., “SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers,” in Advances in Neural Information Processing Systems, vol. 34, 2021, pp. 12077–12090. https://arxiv.org/abs/2105.15203',
 '[3] C. R. Qi, H. Su, K. Mo, and L. J. Guibas, “PointNet: Deep Learning on Point Sets for 3D Classification and Segmentation,” in Proc. IEEE CVPR, 2017, pp. 652–660. https://arxiv.org/abs/1612.00593',
 '[4] A. Dai et al., “ScanNet: Richly-annotated 3D Reconstructions of Indoor Scenes,” in Proc. IEEE CVPR, 2017, pp. 5828–5839. https://arxiv.org/abs/1702.04405',
 '[5] I. Armeni et al., “3D Scene Graph: A Structure for Unified Semantics, 3D Space, and Camera,” in Proc. IEEE/CVF ICCV, 2019, pp. 5664–5673. https://arxiv.org/abs/1910.02527',
 '[6] A. Kirillov et al., “Segment Anything,” in Proc. IEEE/CVF ICCV, 2023, pp. 4015–4026. https://arxiv.org/abs/2304.02643',
 '[7] Ultralytics, “Ultralytics YOLO11,” documentation. Accessed: Oct. 26, 2026. [Online]. Available: https://docs.ultralytics.com/models/yolo11/',
 '[8] AllanK24, “apple-dms-materials-v2,” Hugging Face dataset. Accessed: Oct. 26, 2026. [Online]. Available: https://huggingface.co/datasets/AllanK24/apple-dms-materials-v2',
 '[9] AllanK24, “segformer-b5-finetuned-apple-dms-v2-run1,” model checkpoint. Accessed: Oct. 26, 2026. [Online]. Available: https://huggingface.co/AllanK24/segformer-b5-finetuned-apple-dms-v2-run1',
];
let s=slide('SpatialMind','Project team and roles supplied by the user. Course and faculty copied from the institutional assessment template. Assessment: 27 October 2026.');
text(s,'Computer Vision-Based Room Reconstruction\nand Material-Aware Disaster Simulation',64,137,1120,100,34,true,C.green);
text(s,'Joel Libni          URK24CS5010\nRyann Binoy     URK24CS5025\nKarthick M        URK24CS5040\nJoshua Kumar  URK24CS5059',64,285,580,175,27);
text(s,'24AI2002\nFoundations of Computer Vision',700,285,510,90,28,true);
text(s,'Faculty-in-charge\nMs. Mary Shreya\nAssistant Professor',700,408,510,120,26);
text(s,'Karunya Institute of Technology and Sciences\n27 October 2026',64,555,1100,65,24,false,C.muted);

s=slide('Introduction','Project motivation based on the SpatialMind implementation and room-capture demonstration. No disaster-safety validation claimed.');
points(s,[['Room video is easy to capture','A phone records appearance, but the video alone does not provide an inspectable room structure.'],['Geometry needs semantic context','Walls, objects and visible materials need identities before the model can support useful inspection.'],['A defined representation supports experiments','SpatialMind links visual evidence to neutral room assemblies and illustrative disaster playback.']],64,170,1120,140);

s=slide('Problem statement','Scope follows the local implementation. Single RGB captures do not reveal hidden construction or absolute scale without a reference.');
text(s,'How can an ordinary room video produce a defined 3D structure with object and material information while preserving uncertainty?',64,170,1110,160,37,true,C.green);
points(s,[['Input','Overlapping RGB images from a moving phone camera.'],['Required output','Defined floor, walls and object assemblies with retained evidence, estimated identities and unresolved objects.']],64,375,1110,111);

s=slide('Objectives','Computer vision scope only. Gazebo and robot navigation excluded. The project uses pretrained models rather than claiming new model training.');
points(s,[['Recover spatial structure','Select usable frames, register camera views and fit the room boundaries.'],['Recognise visible evidence','Infer material pixels and object instances, then combine support across camera views.'],['Protect established identities','Estimate only unclassified objects and preserve existing labels and materials.'],['Demonstrate downstream use','Inspect the defined structure and show material-aware fire, earthquake and flood scenarios.']],64,155,1130,112);

s=slide('Novelty and project contribution','These are integration contributions within this project, not claims of first-ever research novelty. See auto_structure.py, structural_completion.py, object_refinement.py and object_identity.py.');
points(s,[['Geometry before estimated labels','The program fits outlines, dimensions and junctions before proposing a category for unresolved assemblies.'],['Estimation only where needed','Existing identities retain their labels. Unsupported objects can remain unclassified with defined geometry.'],['Evidence stays attached','Observed material labels and assumed scenario properties remain separate in the saved representation.']],64,170,1110,140);
foot(s,'The contribution is the integrated workflow. SegFormer, YOLO and COLMAP are existing methods.');

s=slide('Literature survey: reconstruction and recognition',refs.slice(0,3).join('\n\n')+'\nLimitations in the table describe suitability for this project, not benchmark rankings.');
table(s,[['Related work','Contribution','Limitation for this project'],['COLMAP / SfM [1]\nSchönberger & Frahm, 2016','Camera poses and 3D structure from overlapping images.','Needs overlap and texture. Does not assign materials or complete room objects.'],['SegFormer [2]\nXie et al., 2021','Transformer features with an MLP segmentation decoder.','Image segmentation alone provides no persistent 3D identity or hidden material evidence.'],['PointNet [3]\nQi et al., 2017','Learns classification and segmentation directly on point sets.','Needs 3D input and suitable training labels. Does not reconstruct a room from video.']],[295,405,452],{h:425,size:23});

s=slide('Literature survey: indoor scene understanding',refs.slice(3,6).join('\n\n')+'\nOnly COLMAP and SegFormer are deployed from this six-work survey. PointNet, ScanNet, 3D Scene Graph and SAM are related work, not claimed installed modules.');
table(s,[['Related work','Contribution','Limitation for this project'],['ScanNet [4]\nDai et al., 2017','RGB-D indoor data with poses and semantic annotations.','Depth-based capture differs from the project’s RGB phone-video input.'],['3D Scene Graph [5]\nArmeni et al., 2019','Links objects, rooms, cameras and semantic attributes.','Uses reconstructed geometry and registered panoramas, with semi-automatic processing.'],['Segment Anything [6]\nKirillov et al., 2023','Promptable masks that transfer across image tasks.','Masks alone do not give material names, 3D structure or physical properties.']],[295,405,452],{h:425,size:23});

s=slide('Proposed system','Local source: reconstruction.py, materials.py, objects.py, auto_structure.py, structural_completion.py, object_refinement.py, object_identity.py.');
points(s,[['Learned image recognition','SegFormer predicts visible surface materials. YOLO instance segmentation supplies object masks.'],['Spatial association','Calibrated projection and visibility checks connect image evidence to the recovered geometry.'],['Automatic defined output','Geometric fitting produces neutral room assemblies. Residual objects receive estimates only when evidence supports them.']],64,170,1110,140);
foot(s,'Creativity: one evidence-preserving workflow connects recognition, completion and scenario response.');

s=slide('System architecture','Diagram shows the actual conceptual processing order. Material/object inference uses registered RGB frames. Defined structure derives from observed geometry and fused evidence. Internal reconstruction surfaces are not displayed as output examples.');
const stages=[['1  Phone video','Overlapping RGB frames'],['2  Frame preparation','Sharpness and motion checks'],['3  COLMAP','Camera poses and geometry'],['4  SegFormer + YOLO','Material pixels and object masks'],['8  Viewer and scenarios','Defined room and saved states'],['7  Identity protection','Estimate unresolved objects only'],['6  Geometry fitting','Floor, walls and object outlines'],['5  Multi-view fusion','Projection and visible support']];
for(let i=0;i<8;i++){let x=64+(i%4)*292,y=i<4?185:412;const box=s.shapes.add({geometry:'rect',position:{left:x,top:y,width:260,height:142},fill:i===7||i===3?'#E1EDE4':'#EEF1EA',line:{fill:C.green,width:1.5}});text(s,stages[i][0],x+16,y+17,228,48,25,true);text(s,stages[i][1],x+16,y+73,228,55,22);}
for(let row=0;row<2;row++)for(let i=0;i<3;i++)s.shapes.add({geometry:row?'leftArrow':'rightArrow',position:{left:330+i*292,top:row?466:239,width:25,height:22},fill:C.green,line:{fill:'none',width:0}});
s.shapes.add({geometry:'downArrow',position:{left:1055,top:347,width:28,height:42},fill:C.green,line:{fill:'none',width:0}});
foot(s,'Input evidence and provenance persist through every stage. Estimates never replace established labels.');

s=slide('Methodology: pre-processing','Source: backend/app/reconstruction.py, scripts/build-cv-submission.py. Actual frame montage: output/cv-authoring/screenshots/02-input-frames.png.');
await img(s,SH+'02-input-frames.png',594,154,620,420);
points(s,[['Frame selection','Sample time windows and select sharp, overlapping views.'],['Capture checks','Reject stationary or rotate-in-place capture with insufficient baseline.'],['Tracking preparation','Use clarification only when the feature evidence improves.']],64,164,490,143);
foot(s,'Sample input: selected frames from the supplied room recording.');

s=slide('Methodology: feature extraction and models',[refs[0],refs[1],refs[6],refs[8]].join('\n\n')+'\nSource: reconstruction.py SIFT extraction with ORB used only for preprocessing checks, materials.py and objects.py.');
table(s,[['Stage','Features / model','Output'],['Geometric tracking','COLMAP SIFT features, matching and bundle adjustment. ORB supports preliminary quality checks.','Registered cameras and observed 3D support.'],['Material recognition','Pretrained SegFormer-B5 with hierarchical transformer features and MLP decoder.','Per-pixel material class and confidence.'],['Object recognition','Pretrained YOLO11s-seg with learned image features and instance masks.','Object category, confidence and mask.']],[253,540,359],{h:414,size:23});
foot(s,'The team integrates pretrained models. No training-from-scratch claim.');

s=slide('Methodology: fusion, refinement and estimation','Source: materials.py, objects.py, structural_completion.py, object_refinement.py and object_identity.py. Detector labels are not equivalent to human confirmation.');
points(s,[['Project and fuse','Use camera calibration and visibility to combine material and object evidence across views.'],['Fit defined geometry','Estimate floor and wall directions, surface junctions and object outlines from observed support.'],['Apply the identity guard','Retain established identities, materials and protected geometry before considering any estimate.'],['Handle unresolved objects','Use residual shape and detector evidence to propose a category. Keep weak evidence unclassified.']],64,155,1120,112);

s=slide('Implementation details','Verified local source and README. README identifies NVIDIA RTX 2050 with 4 GB VRAM. CPU model and system RAM were not verified and are intentionally omitted. Parameters refer to the demonstrated run. Checkpoint revision: '+e.revision+'\n'+refs[8]);
table(s,[['Component','Implementation'],['Application','Python / FastAPI backend, Next.js frontend and Three.js viewer.'],['Vision and geometry','PyTorch, Transformers, Ultralytics, OpenCV, NumPy, SciPy, trimesh and COLMAP.'],['Models','SegFormer-B5 DMS-v2 checkpoint and yolo11s-seg.pt.'],['Key thresholds','Material confidence ≥ 0.60, object confidence ≥ 0.50, at least 2 supporting material views.'],['Recorded run / hardware','30 selected frames, 22 registered views. Local NVIDIA RTX 2050, 4 GB VRAM.']],[300,852],{h:440,size:23});
foot(s,'Scale uses a reference assumption unless a measured distance is supplied.');

s=slide('Results: automatically defined room','Recorded structure ac8c8f7e-791e-4683-a407-192e15e4527c, generator automatic-structure-v4. Source c88e25fd-35d5-4844-a4e7-31cb57e0f7a3. Sources: automatic-structure.json, reconstruction.json and screenshot 04-automatic-structure.jpg.');
await img(s,SH+'04-automatic-structure.jpg',64,145,780,455);
text(s,'11 assemblies',880,170,330,52,34,true,C.green);
text(s,'2 retained detector tracks\n\n7 estimated categories\n\n2 unclassified objects',880,248,330,260,26);
foot(s,'Reference dimensions: 3.614 × 5.25 × 2.2 m. These are assumed-scale dimensions, not measurements.');

s=slide('Results: material and object evidence','Saved 2D evidence screenshots 07-material-evidence.png and 08-object-evidence.png. Neutral 3D geometry does not imply that every material is known. Human confirmations in this recorded example: zero.');
await img(s,SH+'07-material-evidence.png',64,173,554,365);await img(s,SH+'08-object-evidence.png',662,173,554,365);
text(s,'Material segmentation',64,555,550,40,27,true,C.green);text(s,'Object instance evidence',662,555,550,40,27,true,C.green);
foot(s,'Predictions retain confidence and provenance. Estimated categories remain distinguishable from detections.');

s=slide('Results: downstream disaster demonstration','Actual SpatialMind browser recordings: tmp/cv-simulations/fire-live-095.jpg, quake-step-060.jpg, flood-balanced-step-060.jpg. Illustrative prescribed-hazard scenarios, not calibrated combustion, structural or fluid solvers. No Gazebo screenshots used.');
await img(s,SIM+'fire-live-095.jpg',64,180,365,300);await img(s,SIM+'quake-step-060.jpg',457,180,365,300);await img(s,SIM+'flood-balanced-step-060.jpg',850,180,365,300);
text(s,'Fire',64,506,365,38,29,true,C.green);text(s,'Earthquake',457,506,365,38,29,true,C.green);text(s,'Flood',850,506,365,38,29,true,C.green);
text(s,'Combustible material response',64,550,365,64,24);text(s,'Cracking and object motion',457,550,365,64,24);text(s,'Submersion, buoyancy and drift',850,550,365,64,24);
foot(s,'Illustrative reference scenarios. The project does not claim validated disaster or safety predictions.');

s=slide('Performance evaluation: protocol',refs[7]+'\nSaved local evaluation: data/materials/public-validation/evaluation.json. Reproduction script: scripts/evaluate-public-materials.py. Original masks verified by stored SHA-256 hashes. The same dataset family was used for checkpoint development, so this is a validation-subset result, not an independent generalisation test.');
points(s,[['Evaluation data','First 5 images in validation shard 0000 of apple-dms-materials-v2. Original lossless masks.'],['Scoring population','2,973,274 supported labelled pixels across 8 material classes. Unknown predictions count as errors.'],['Metric definitions','Pixel accuracy and macro precision, recall, F1 and IoU over the 8 supported truth classes. Zero division gives 0.'],['Baseline','Always predict plaster, the largest class in this subset. This is a descriptive constant-class reference.']],64,150,1130,111);
foot(s,'No room-level ground truth, reconstruction accuracy or object-detection benchmark is claimed.');

const keys=['accuracy','precision','recall','f1','miou'], labels=['Accuracy','Precision','Recall','F1','mIoU'];
s=slide('Performance: model and baseline','All values recomputed directly from the saved 12×12 confusion matrix. Macro averaging uses glass, wood, metal, plaster, fabric, plastic, stone and tile. Unknown predictions remain in denominators as errors. Baseline selects the most prevalent ground-truth class on this same subset, so it is a descriptive reference rather than a separately trained baseline.\n'+JSON.stringify({measured,baseline}));
table(s,[['Metric','SegFormer','Baseline'],...keys.map((k,i)=>[labels[i],(100*measured[k]).toFixed(2)+'%',(100*baseline[k]).toFixed(2)+'%'])],[210,173,173],{x:64,y:170,h:364,size:24});
chart(s,['Accuracy','Macro F1','mIoU'],[{name:'SegFormer',values:[measured.accuracy,measured.f1,measured.miou],fill:C.green},{name:'Always plaster',values:[baseline.accuracy,baseline.f1,baseline.miou],fill:'#B8C3BA'}],655,162,560,395);
foot(s,'Five-image validation subset. Macro precision/recall/F1 average equally across supported classes.');

s=slide('Performance: confusion matrix','Rows are ground truth and columns are predictions. Each displayed row is normalised to 100%. All original counts and class labels are retained below. Drywall, concrete and brick have zero truth and prediction counts and are omitted from the display.\n'+JSON.stringify(e.confusion)+'\nClass order: '+e.classes.join(', '));
const cols=[0,...selected], names=['Unknown',...selected.map(i=>e.classes[i][0].toUpperCase()+e.classes[i].slice(1))];
const vals=[['True / Pred.',...names],...selected.map(i=>[e.classes[i][0].toUpperCase()+e.classes[i].slice(1),...cols.map(j=>(100*cm[i][j]/support[i]).toFixed(1))])];
const heat=table(s,vals,[140,124,...Array(8).fill(111)],{y:170,h:387,size:21});
for(let r=1;r<vals.length;r++)for(let c=1;c<vals[r].length;c++){const v=Number(vals[r][c])/100;heat.getCell(r,c).fill=v>.7?'#267866':v>.3?'#A2CBB8':v>.05?'#D8E9DC':'#F5F6F1';heat.getCell(r,c).text.style={typeface:FONT,fontSize:21,color:v>.7?C.white:C.ink,verticalAlignment:'middle',insets:10};}
foot(s,'Row-normalised percentages. Stone mostly becomes wood (96.5%). Drywall, concrete and brick have no test pixels.');

s=slide('Performance: IoU by material','Per-class IoU recomputed from data/materials/public-validation/evaluation.json. Eight supported truth classes, no drywall, concrete or brick examples. No confidence intervals reported because the sample is small and not independently sampled.');
chart(s,selected.map(i=>e.classes[i]),[{name:'Material IoU',values:measured.iou,fill:C.green}],64,164,1150,398,false);
foot(s,'Plaster: 90.86% IoU. Stone: 0%. The small, imbalanced subset limits generalisation.');

s=slide('Challenges faced','Based on implemented capture checks, alignment, structured completion, object identity protection and material provenance. These changes reduce known failure modes but do not guarantee complete or correct reconstructions.');
table(s,[['Challenge','Implemented response'],['Blur or insufficient camera movement','Select sharper frames and reject poor baseline or stationary captures.'],['Wrong orientation and fragmented output','Align using camera/image cues and fit defined room geometry.'],['Estimates replacing known objects','Check protected identity first and estimate only unresolved objects.'],['Unknown materials in scenarios','Keep observed material labels separate from disclosed category assumptions.'],['Small GPU and incomplete evidence','Bound processing work and retain uncertainty instead of filling every label.']],[435,717],{h:427,size:23});

s=slide('Conclusion and future scope','Achieved capabilities supported by saved structures and evaluation evidence. Future items are not represented as completed.');
text(s,'Achieved',64,164,520,48,32,true,C.green);text(s,'A working phone-video pipeline produces defined room assemblies with material and object evidence.\n\nThe saved material validation reaches 77.26% pixel accuracy and 47.21% mIoU on five images.',64,232,530,305,27);
text(s,'Future scope',682,164,520,48,32,true,C.green);text(s,'Collect independently labelled room data and measured dimensions.\n\nImprove occlusion handling and multi-room boundaries.\n\nCalibrate physical properties and hazard response against reference experiments.',682,232,530,340,27);
foot(s,'Completion, recognition correctness and physical validity require separate evaluation.');

s=slide('Team contribution','Roles supplied explicitly by the user. Ryann leads the project idea and implementation with AI-assisted development. No additional individual authorship claims inferred.');
table(s,[['Team member','Register number','Contribution'],['Joel Libni','URK24CS5010','Technical support'],['Ryann Binoy','URK24CS5025','Project idea and implementation'],['Karthick M','URK24CS5040','Documentation'],['Joshua Kumar','URK24CS5059','Presentation and planning']],[330,300,522],{y:185,h:342,size:27});

for(let j=0;j<2;j++){
 s=slide('References '+(j+1)+' of 2',refs.join('\n\n'));
 const set=j===0?refs.slice(0,5):refs.slice(5);
 set.forEach((r,i)=>text(s,r,64,145+i*(j===0?97:115),1150,j===0?91:106,21));
}
const temp='C:/Users/Ryann/AppData/Local/Temp/';
const certs=[['Joel Libni','URK24CS5010','codex-clipboard-c1a1cd95-f573-45da-b302-fb9a29b801b1.png'],['Ryann Binoy','URK24CS5025','codex-clipboard-ff24bc5c-de9e-46b6-983d-1a75502da1b9.png'],['Karthick M','URK24CS5040','codex-clipboard-449d24ee-4baf-4655-a949-222647f2a8ef.png'],['Joshua Kumar','URK24CS5059','codex-clipboard-7d08e561-0c5f-472c-ae11-b505006f64fd.png']];
for(const [name,id,file] of certs){s=slide('Course certificate: '+name,'Original certificate image supplied by the user, reproduced without modification.');await img(s,temp+file,235,136,810,523);text(s,id,64,136,170,42,22,false,C.muted);}
s=slide('Demonstration and source code','Links supplied by the user. Video: https://youtu.be/jq_Uv_gbA5M. Repository: https://github.com/RyannB01/SpatialMind. Local changes may be newer than the remote repository.');
text(s,'Video explanation',64,184,1100,50,32,true,C.green);
const v=text(s,'https://youtu.be/jq_Uv_gbA5M',64,252,1120,55,31);v.text.get('https://youtu.be/jq_Uv_gbA5M').link={uri:'https://youtu.be/jq_Uv_gbA5M',isExternal:true};
text(s,'GitHub repository',64,382,1100,50,32,true,C.green);
const g=text(s,'https://github.com/RyannB01/SpatialMind',64,450,1120,55,31);g.text.get('https://github.com/RyannB01/SpatialMind').link={uri:'https://github.com/RyannB01/SpatialMind',isExternal:true};
foot(s,'SpatialMind computer vision demonstration and implementation');

const candidate=BUILD+'/candidate.pptx';
await (await PresentationFile.exportPptx(p)).save(candidate);
console.log('Exported '+count+' editable slides');
for(let i=0;i<p.slides.items.length;i++){
 const b=await p.export({slide:p.slides.items[i],format:'png',scale:1});
 await fs.writeFile(BUILD+'/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await b.arrayBuffer()));
 console.log('Rendered '+(i+1));
}
const finalPath=ROOT+'/output/presentations/SpatialMind_CV_Assessment.pptx';
const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:candidate,finalPath,pythonExecutable:RUNTIME+'/dependencies/python/python.exe',integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...tableOwners.flatMap(i=>['--require-native-table-slide',String(i)])],requiredNativeTableOwnerSlides:tableOwners,requiredNativeChartOwnerSlides:chartOwners,materializeLiteralChartWorkbooks:true,fontPolicy:{basis:'design',families:[FONT]},verifyArtifactToolImport:true,receiptPath:BUILD+'/validation.json'});
console.log(JSON.stringify(result));
