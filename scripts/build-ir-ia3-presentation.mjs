import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const ROOT='D:/SpatialMind';
const RUNTIME='C:/Users/Ryann/.cache/codex-runtimes/codex-primary-runtime';
const SKILL='C:/Users/Ryann/.codex/plugins/cache/openai-primary-runtime/presentations/26.1020.11348/skills/presentations';
process.env.RUNTIME_NODE_MODULES=RUNTIME+'/dependencies/node/node_modules';
const {Presentation,PresentationFile}=await import(pathToFileURL(RUNTIME+'/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs'));
const {finalizePresentation,applyPresentationChartFont}=await import(pathToFileURL(SKILL+'/container_tools/artifact_tool_utils.mjs'));
const BUILD=ROOT+'/tmp/ir-ia3-ppt';await fs.mkdir(BUILD,{recursive:true});
const facts=JSON.parse(await fs.readFile(ROOT+'/tmp/ir-ia3/facts.json','utf8'));
const p=Presentation.create({slideSize:{width:1280,height:720}});
const FONT='Times New Roman',INK='#111111',MUTED='#444444',LINE='#999999';
const tableOwners=[],chartOwners=[];let count=0;
function text(s,value,x,y,w,h,size=28,bold=false,align='left'){
 const v=s.shapes.add({geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 v.text=value;v.text.style={typeface:FONT,fontSize:size,bold,color:INK,alignment:align,verticalAlignment:'top',insets:0,autoFit:'none',wrap:'square'};return v;
}
function slide(title,notes=''){
 const s=p.slides.add();s.background.fill='#FFFFFF';count++;
 text(s,title,64,42,1152,76,42,true,'center');text(s,String(count),1170,674,44,23,18,false,'right');
 s.speakerNotes.text=notes;return s;
}
function foot(s,t){text(s,t,64,630,1152,43,21);}
function points(s,items,{x=64,y=165,w=1145,step=112}={}){
 items.forEach(([a,b],i)=>{text(s,a,x,y+i*step,w,34,29,true);text(s,b,x,y+39+i*step,w,65,27);});
}
async function img(s,key,x,y,w,h){const file=facts.screenshots[key],b=await fs.readFile(file);s.images.add({blob:b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),contentType:/\.png$/i.test(file)?'image/png':'image/jpeg',alt:key+' recorded project evidence',fit:'contain',position:{left:x,top:y,width:w,height:h}});}
function table(s,values,widths,{x=64,y=160,h=420,size=25}={}){
 tableOwners.push(count);const t=s.tables.add({rows:values.length,columns:values[0].length,left:x,top:y,width:widths.reduce((a,b)=>a+b,0),height:h,columnWidths:widths,values});
 t.borders.assign({fill:LINE,width:1,style:'solid'});
 for(let r=0;r<values.length;r++){t.rows[r].height=h/values.length;for(let c=0;c<values[0].length;c++){
  const cell=t.getCell(r,c);cell.fill=r===0?'#EEEEEE':'#FFFFFF';cell.text.style={typeface:FONT,fontSize:size,color:INK,bold:r===0,verticalAlignment:'middle',insets:9};
 }}return t;
}
function box(s,label,x,y,w=320,h=106){const q=s.shapes.add({geometry:'rect',position:{left:x,top:y,width:w,height:h},fill:'#FFFFFF',line:{fill:INK,width:1.4}});text(s,label,x+15,y+20,w-30,h-28,28,true,'center');return q;}
let s=slide('SpatialMind + Gazebo','Team names and roles supplied by the user. Course code 24AI2003 and title Intelligent Robotics are printed in the uploaded IR template. Faculty and IR video link confirmed by the user.');
text(s,'Intelligent Room Modelling and\nPost-Disaster Robotic Retrieval',64,135,1152,110,38,true,'center');
text(s,'Joel Libni             URK24CS5010\nRyann Binoy        URK24CS5025\nKarthick M           URK24CS5040\nJoshua Kumar     URK24CS5059',96,286,610,185,29);
text(s,'24AI2003\nINTELLIGENT ROBOTICS',760,286,440,82,30,true);
text(s,'Faculty-in-charge\nMs. Mary Shreya',760,401,430,88,28);
text(s,'IA 3: 28 October 2026 (FN)\nKarunya Institute of Technology and Sciences',64,552,1152,74,26,false,'center');

s=slide('Introduction','Based on the saved SpatialMind pipeline and Gazebo suite. The photographed simulation asset is the video-reviewed hostel proxy, with reference dimensions.');
points(s,[['From room evidence to robot tasks','A room video provides appearance. A robot also needs usable geometry, clearance and control.'],['A changing environment','Disaster aftermath can block an earlier route and alter object access.'],['Project scope','SpatialMind prepares the room; Gazebo performs simulated patrol and package retrieval.']],{w:560,y:160,step:145});
await img(s,'normal',660,170,555,395);
foot(s,'Gazebo uses the saved hostel reference room. The automatic CV scan is a separate example.');

s=slide('Problem Statement and Objectives','Required outcomes follow the user request and current code. Robot operation uses known geometry and simulator poses.');
text(s,'How can a captured room become a reusable robot mission that retains disaster debris and supports package retrieval?',64,152,1152,110,34,true);
points(s,[['Represent the room','Retain geometry, object/material evidence and uncertainty.'],['Generate changed environments','Build earthquake, fire and flood reference missions from the saved room.'],['Complete a robot task','Plan clear routes, control pickup and delivery, and verify recorded outcomes.']],{y:300,step:101});

s=slide('Literature Review',facts.references.join('\n\n'));
table(s,[['Existing work','Useful capability','Remaining need'],['COLMAP [1]','Camera poses and observed 3D geometry.','Room semantics and robot mission generation.'],['SegFormer [2]','Pixel-level semantic segmentation.','3D association and verified physical properties.'],['YOLO segmentation [3]','Instance masks and object classes.','Cross-view identity and missing categories.'],['A* search [4]','Cost-guided graph route planning.','Clearance maps and feedback execution.'],['Gazebo [5]','Robot simulation and control plugins.','Captured-room conversion and scenario logic.']],[300,420,432],{h:410,size:24});
foot(s,'The contribution is integration of these methods into a traceable room-to-robot workflow.');

s=slide('Existing System','Comparison describes separate scan-only and manually constructed simulation workflows. It is not a measured performance comparison with a commercial product.');
points(s,[['Reconstruction alone','Points and surfaces do not provide a complete robot mission.'],['Standalone object recognition','Image masks need spatial association before they become room objects.'],['Manually arranged simulation','A single custom room does not establish a reusable export pipeline.'],['Static navigation demonstrations','An unchanged map does not test retrieval around retained aftermath debris.']],{y:156,step:112});

s=slide('Proposed System','Local code: auto_structure.py, object_refinement.py, gazebo_mission.py, gazebo_navigation.py, run-gazebo-mission.py and gazebo-disaster-playback.py.');
points(s,[['Defined room with provenance','Fit geometry automatically; preserve existing labels and mark estimates.'],['Reusable Gazebo mission builder','Convert saved structures or full exports, retaining scale and collision assets.'],['Normal and aftermath operation','Patrol, replay the recorded event, restore debris collisions and retrieve a package.'],['Recorded verification','Save pose traces, scene-transition checks and delivery results.']],{y:156,step:112});

s=slide('System Architecture','The diagram describes the implemented execution boundary. Hazard replay uses computed Rapier states, without hazard-time robot collision coupling. Full aftermath collision parts are restored before robot retrieval.');
box(s,'RGB video and\nvisual evidence',64,180);box(s,'Defined structure\nand material metadata',480,180);box(s,'Export and reference\nhazard computation',896,180);
text(s,'→',406,208,60,60,42,false,'center');text(s,'→',822,208,60,60,42,false,'center');
text(s,'↓',1028,310,60,60,42,false,'center');
box(s,'A* planning and\nrobot package retrieval',64,395);box(s,'Restored aftermath\ncollision geometry',480,395);box(s,'Gazebo patrol and\nrecorded event replay',896,395);
text(s,'←',406,424,60,60,42,false,'center');text(s,'←',822,424,60,60,42,false,'center');
foot(s,'Robot only in Gazebo. Hazard replay and live aftermath navigation are separate stages.');

s=slide('Methodology','Source: backend/app/gazebo_navigation.py and saved earthquake route data. Grid resolution 0.1 m; reference robot radius 0.35 m; planning margin 0.05 m. Loaded routes use larger clearance.');
points(s,[['Map construction','Clip obstacle outlines over robot height and inflate for clearance.'],['Route planning','Eight-neighbour A* rejects corner cutting; smoothing keeps clear segments.'],['Motion control','Fresh poses drive wheel commands; a stopping corridor checks forward motion.'],['Retrieval','Confirm coupling, lift and retract, return, lower and release.']],{w:575,y:156,step:112});
await img(s,'route',674,178,540,370);
text(s,'Saved route-data visualisation',674,565,540,36,23,false,'center');

s=slide('Implementation','Verified local package manifests and source. Gazebo Transport is used directly; ROS2, onboard lidar, SLAM and reinforcement learning are not claimed. Controller includes proportional heading/lift/reach feedback and failure checks.');
table(s,[['Part','Implementation'],['Room processing','Python, FastAPI, OpenCV, COLMAP, SegFormer, YOLO'],['Browser viewer','Next.js, React, TypeScript and Three.js'],['Scenario / geometry','Rapier, NumPy, SciPy and trimesh'],['Robot environment','Gazebo Jetty / Sim 10 on Ubuntu-24.04 through WSL2'],['Planner and control','0.10 m grid; 0.35 m radius + 0.05 m planning margin'],['Feedback and pickup','Gazebo poses, wheel commands, lift/reach joints, coupling']],[330,822],{h:414,size:25});
foot(s,'Windows hosts SpatialMind; Ubuntu runs Gazebo and its Python Transport controller.');

s=slide('Results and Output','Actual saved project outputs: automatic SpatialMind room structure and Gazebo earthquake, fire and flood screenshots. The CV room and hostel Gazebo proxy are separate source examples. Screenshot paths: '+JSON.stringify(facts.screenshots));
for(const [key,label,x,y] of [['structure','Automatic SpatialMind structure',64,146],['quake','Gazebo earthquake aftermath',664,146],['fire','Gazebo fire response',64,389],['flood','Gazebo flood response',664,389]]){
 await img(s,key,x,y,548,199);text(s,label,x,y+205,548,30,24,false,'center');
}
foot(s,'Recorded hazard effects; retained collision geometry supports the later robot mission.');

s=slide('Performance Evaluation','Source: data/verification/gazebo-enhanced-suite-audit.json. These are three recorded reference runs, not generalised success statistics. Pose samples are trace density, not speed, efficiency or recognition accuracy.\n'+JSON.stringify(facts.audit));
table(s,[['Metric','Earthquake','Fire','Flood'],['Package delivered','Yes','Yes','Yes'],['Base distance (m)','0.202','0.200','0.201'],['Collision parts','98','94','98'],['Wall debris parts','34','26','34'],['Wall detour','Yes','No','No']],[230,140,140,140],{x:64,y:166,h:357,size:22});
chartOwners.push(count);
const chart=s.charts.add('bar',{position:{left:755,top:168,width:460,height:358},categories:['Earthquake','Fire','Flood'],series:[{name:'Robot pose samples',values:[977,2703,2078],fill:'#666666'}],hasLegend:false,barOptions:{direction:'column',grouping:'clustered',gapWidth:85},chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF',title:'Recorded robot pose samples',xAxis:{textStyle:{fontSize:20,fill:INK}},yAxis:{min:0,max:3000,majorUnit:1000,textStyle:{fontSize:18,fill:INK}},dataLabels:{showValue:true,position:'outEnd',textStyle:{fontSize:20,fill:INK}}});
applyPresentationChartFont(chart,{fontFamily:FONT});
text(s,'5,758 robot poses and 60 replay pose checks; collision restoration passed in all three cases.',64,557,1152,52,26,true);
foot(s,'3/3 recorded deliveries. Only the earthquake case demonstrated the selected fallen-wall detour.');

s=slide('Conclusion','Supported by the saved suite audit and current implementation. Disaster forces and material/connection properties use reference assumptions. Robot execution is simulated, not a physical deployment.');
points(s,[['Implemented workflow','SpatialMind room data feeds reusable Gazebo disaster and robot missions.'],['Achieved robot output','The audited suite completed patrol and package retrieval across three hazard cases.'],['Obstacle handling','Retained aftermath geometry constrains planning and loaded return routes.'],['Practical boundary','Known maps and simulator poses support the demo; real-world rescue validity remains untested.']],{y:156,step:112});

s=slide('Future Scope','Future items are not presented as implemented.');
points(s,[['Measured perception','Validate room geometry and replace ground-truth localisation with onboard sensing and SLAM.'],['Uncertain environments','Plan for changing obstacles, missing observations and traversability uncertainty.'],['Calibrated hazards','Validate physical properties, connections and hazard responses against experiments.'],['Physical deployment','Test navigation, pickup and failure handling on a real robot with independent evaluation.']],{y:156,step:112});

s=slide('References',facts.references.join('\n\n')+'\nVideo: '+facts.video+'\nRepository: '+facts.github);
const shortRefs=[
 '[1] COLMAP, “Tutorial: Structure-from-Motion and Multi-View Stereo.” colmap.github.io/tutorial.html.',
 '[2] E. Xie et al., “SegFormer,” Advances in Neural Information Processing Systems, 2021. arXiv:2105.15203.',
 '[3] Ultralytics, “Instance Segmentation,” documentation. docs.ultralytics.com/tasks/segment/.',
 '[4] P. E. Hart, N. J. Nilsson, and B. Raphael, “A Formal Basis for the Heuristic Determination of Minimum Cost Paths,” IEEE TSSC, vol. 4, no. 2, pp. 100–107, 1968.',
 '[5] Gazebo, “Simulation Tutorials,” Jetty documentation. gazebosim.org/docs/jetty/tutorials/.',
 '[6] SpatialMind, enhanced Gazebo suite audit and source implementation, 2026. Local execution evidence.'
];
shortRefs.forEach((t,i)=>text(s,t,64,140+i*67,1152,62,23));
const repo=text(s,'GitHub: '+facts.github,64,566,1152,32,24);
repo.text.get(facts.github).link={uri:facts.github,isExternal:true};
const video=text(s,'IR video: '+facts.video,64,611,1152,32,24);
video.text.get(facts.video).link={uri:facts.video,isExternal:true};

if(count!==14)throw Error('Expected exactly 14 slides');
const candidate=BUILD+'/candidate.pptx';await(await PresentationFile.exportPptx(p)).save(candidate);
console.log('Exported 14 slides');
for(let i=0;i<count;i++){
 const b=await p.export({slide:p.slides.items[i],format:'png',scale:1});await fs.writeFile(BUILD+'/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await b.arrayBuffer()));console.log('Rendered '+(i+1));
}
const finalPath=ROOT+'/output/ir-ia3/SpatialMind_Gazebo_IR_IA3.pptx';
const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:candidate,finalPath,explicitTotalSlideCount:14,pythonExecutable:RUNTIME+'/dependencies/python/python.exe',integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit',...tableOwners.flatMap(i=>['--require-native-table-slide',String(i)])],requiredNativeTableOwnerSlides:tableOwners,requiredNativeChartOwnerSlides:chartOwners,materializeLiteralChartWorkbooks:true,fontPolicy:{basis:'design',families:[FONT]},verifyArtifactToolImport:true,receiptPath:BUILD+'/validation.json'});
console.log(JSON.stringify(result));
