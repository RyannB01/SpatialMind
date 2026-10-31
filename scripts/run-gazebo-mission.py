"""Gazebo Transport robot controller. Run inside Ubuntu-24.04, not Windows Python."""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.gazebo_navigation import Grid,velocity
from gz.transport import Node
from gz.msgs.twist_pb2 import Twist
from gz.msgs.pose_v_pb2 import Pose_V
from gz.msgs.empty_pb2 import Empty
from gz.msgs.boolean_pb2 import Boolean
from gz.msgs.stringmsg_pb2 import StringMsg
from gz.msgs.double_pb2 import Double
from gz.msgs.world_control_pb2 import WorldControl
from gz.msgs.entity_pb2 import Entity
from gz.msgs.entity_factory_pb2 import EntityFactory
from gz.msgs.entity_factory_v_pb2 import EntityFactory_V
from gz.msgs.entity_plugin_v_pb2 import EntityPlugin_V
from gz.msgs.scene_pb2 import Scene
from gz.msgs.model_pb2 import Model
from google.protobuf import text_format


class Controller:
    def __init__(self,folder,timeout):
        self.folder=folder;self.spec=json.loads((folder/'mission.json').read_text());self.mode='all'
        self.node=Node();self.lock=threading.Lock();self.poses={};self.last_pose=0.;self.coupled=False;self.coupler_state=None
        self.timeout=timeout;self.phase='initializing';self.stop=False;self.trace=[];self.events=[];self.distance=0.;self.joints={};self.last_joint=0.
        self.publisher=self.node.advertise('/rescue/cmd_vel',Twist)
        self.attach=self.node.advertise('/rescue/attach',Empty)
        self.detach=self.node.advertise('/rescue/detach',Empty)
        self.lift=self.node.advertise('/rescue/lift_velocity',Double)
        self.reach=self.node.advertise('/rescue/reach_velocity',Double)
        self.status=self.node.advertise('/rescue/mission_status',StringMsg)
        self.node.subscribe(Pose_V,'/world/rescue_room/pose/info',self.on_pose)
        self.node.subscribe(Pose_V,'/world/rescue_room/dynamic_pose/info',self.on_pose)
        self.node.subscribe(StringMsg,'/rescue/coupler_state',self.on_coupler)
        self.node.subscribe(Model,'/rescue/joints',self.on_joints)

    def on_joints(self,message):
        with self.lock:
            self.joints.update({j.name:j.axis1.position for j in message.joint});self.last_joint=time.monotonic()

    def on_pose(self,message):
        with self.lock:
            for pose in message.pose:
                if pose.name in {'rescue_robot','rescue_package'}:
                    self.poses[pose.name]=[pose.position.x,pose.position.y,pose.position.z,
                       math.atan2(2*(pose.orientation.w*pose.orientation.z+pose.orientation.x*pose.orientation.y),1-2*(pose.orientation.y**2+pose.orientation.z**2))]
                    if pose.name=='rescue_robot':self.last_pose=time.monotonic()

    def on_coupler(self,message):
        self.coupler_state=message.data;self.coupled=message.data=='attached'

    def command(self,v=0.,w=0.):
        message=Twist();message.linear.x=v;message.angular.z=w
        if not self.publisher.publish(message):raise RuntimeError('Failed to send wheel command')

    def request(self,service,request,response=Boolean,check_boolean=True):
        # Isolate blocking service requests from high-rate Python pose callbacks.
        # The installed transport binding can otherwise stall reply delivery.
        result=subprocess.run(['gz','service','-s',service if service.startswith('/') else '/world/rescue_room/'+service,
            '--reqtype',request.DESCRIPTOR.full_name,'--reptype',response.DESCRIPTOR.full_name,
            '--timeout','20000','--req',text_format.MessageToString(request)],capture_output=True,text=True,timeout=25)
        reply=response()
        if result.returncode:raise RuntimeError('Gazebo service failed: '+service+' '+result.stderr[-300:])
        if not check_boolean:return reply  # Scene inventory verifies asynchronous removal below.
        text_format.Parse(result.stdout,reply)
        if check_boolean and hasattr(reply,'data') and not reply.data:raise RuntimeError('Gazebo service rejected: '+service)
        return reply

    def event(self,name,**details):
        self.phase=name;entry={'event':name,'wall_time':time.time(),**details};self.events.append(entry)
        message=StringMsg();message.data=json.dumps(entry);self.status.publish(message)
        print(message.data,flush=True);self.write()

    def write(self,success=None,error=None):
        result={'phase':self.phase,'mode':self.mode,'hazard':self.spec.get('hazard','earthquake'),'success':success,'error':error,'events':self.events,'trace':self.trace,
                'distance_m':self.distance,'coupled':self.coupled,'localization':'Gazebo ground truth',
                'obstacle_source':'Known geometry; clipped convex outlines across unloaded/loaded height, not lidar or SLAM'}
        tmp=self.folder/'mission-result.tmp';tmp.write_text(json.dumps(result,indent=2));tmp.replace(self.folder/'mission-result.json')

    def wait_pose(self):
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            if self.last_pose and time.monotonic()-self.last_pose<1:return
            if self.stop:raise RuntimeError('Stopped by user')
            time.sleep(.1)
        raise RuntimeError('No fresh robot world pose; start mission.sdf and press Play')

    def position(self,name='rescue_robot'):
        with self.lock:
            if name not in self.poses:raise RuntimeError('Missing model feedback: '+name)
            return self.poses[name][:]

    def move_lift(self,height):
        deadline=time.monotonic()+40
        try:
            while time.monotonic()<deadline:
                if self.stop or time.monotonic()-self.last_pose>1:raise RuntimeError('Lift feedback interrupted')
                error=height-self.position('rescue_package')[2]
                if abs(error)<.008:return
                self.lift.publish(Double(data=max(-.08,min(.08,2*error))));time.sleep(.05)
            raise RuntimeError('Package lift did not reach its target height')
        finally:self.lift.publish(Double(data=0.))

    def move_reach(self,target):
        deadline=time.monotonic()+40
        try:
            while time.monotonic()<deadline:
                if self.stop or time.monotonic()-self.last_joint>1:raise RuntimeError('Reach joint feedback interrupted')
                with self.lock:error=target-self.joints['reach_joint']
                if abs(error)<.008:return
                self.reach.publish(Double(data=max(-.08,min(.08,2*error))));time.sleep(.05)
            raise RuntimeError('Reach carriage did not reach its target')
        finally:self.reach.publish(Double(data=0.))

    def navigate(self,goal,obstacles,carrying=False,tolerance=.14):
        grid=Grid(self.spec['bounds'],self.spec['after_loaded_obstacles'] if carrying else obstacles,radius=self.spec['carrying_radius_m'] if carrying else self.spec['robot_radius_m'])
        planner=Grid(self.spec['bounds'],self.spec['after_loaded_obstacles'] if carrying else obstacles,radius=grid.radius+self.spec['planning_margin_m'])
        deadline=time.monotonic()+self.timeout;waypoints=[];next_plan=0;last_xy=None;last_progress=time.monotonic();best=math.inf
        while time.monotonic()<deadline:
            if self.stop:raise RuntimeError('Stopped by user')
            if time.monotonic()-self.last_pose>1:
                self.command();raise RuntimeError('Robot pose feedback went stale; stopped')
            p=self.position();xy=p[:2]
            if p[2]>.5 or p[2]<-.08:raise RuntimeError('Robot left safe ground contact')
            if carrying and (math.dist(self.position('rescue_package')[:2],xy)>.17 or self.position('rescue_package')[2]<.35):raise RuntimeError('Package left its checked carrying envelope')
            distance=math.dist(xy,goal)
            if distance<tolerance:self.command();return
            if not waypoints:
                waypoints=planner.path(xy,goal)
                if not waypoints:raise RuntimeError('Goal blocked for robot clearance')
            # Do not cut a corner merely because its waypoint is nearby.
            while len(waypoints)>1 and math.dist(xy,waypoints[0])<.08 and planner.segment(xy,waypoints[1]):waypoints.pop(0)
            target=waypoints[0]
            if len(waypoints)==1:target=goal
            remaining=math.dist(xy,target)+sum(math.dist(a,b) for a,b in zip(waypoints,waypoints[1:]))
            if remaining<best-.04:best=remaining;last_progress=time.monotonic()
            if time.monotonic()-last_progress>25:raise RuntimeError('Robot made no progress; stopped instead of teleporting')
            v,w=velocity(grid,[p[0],p[1],p[3]],target,max_speed=.2 if carrying else .3)
            if not grid.clear(xy):self.command();raise RuntimeError('Robot entered inflated obstacle boundary')
            self.command(v,w)
            if last_xy:self.distance+=math.dist(last_xy,xy)
            last_xy=xy
            self.trace.append({'time':time.time(),'phase':self.phase,'position':p,'cmd_vel':[v,w],
                               'package_position':self.position('rescue_package'),'coupled':self.coupled,'clearance_radius':grid.radius,'reach_joint':self.joints.get('reach_joint'),'obstacle_height_m':.6 if carrying else .38})
            if len(self.trace)%20==0:self.write()
            time.sleep(.1)
        self.command();raise RuntimeError('Mission leg timed out')

    def run(self, rescue_only=False):
        try:
            self.wait_pose()
            if not rescue_only:
                self.event('normal_patrol')
                self.navigate(self.spec['goal'],self.spec['before_obstacles'],tolerance=.48)
                self.event('return_before_disaster');self.navigate(self.spec['base'],self.spec['before_obstacles'],tolerance=.025)
            if self.mode=='normal':
                self.command();self.event('normal_patrol_complete');self.write(success=True);return
            hazard=self.spec.get('hazard','earthquake')
            scenario=self.spec.get('scenario',self.spec.get('earthquake'))
            if self.mode=='disaster' and not self.spec.get('playback'):raise RuntimeError('Rebuild this mission to enable recorded disaster playback')
            if self.spec.get('playback') and self.mode in {'all','disaster'}:
                self.command();self.event('disaster_playback',hazard=hazard,basis=self.spec['playback']['basis'])
                with (self.folder/'playback.log').open('w') as log:
                    player=subprocess.Popen([sys.executable,str(Path(__file__).with_name('gazebo-disaster-playback.py')),str(self.folder)],stdout=log,stderr=subprocess.STDOUT)
                    try:
                        while player.poll() is None:
                            if self.stop:raise RuntimeError('Stopped during disaster playback')
                            time.sleep(.1)
                        if player.returncode:raise RuntimeError('Disaster playback failed; see playback.log')
                    finally:
                        if player.poll() is None:
                            player.terminate()
                            try:player.wait(timeout=15)
                            except subprocess.TimeoutExpired:player.kill();player.wait()
                self.event('disaster_complete',hazard=hazard)
                if self.mode=='disaster':self.write(success=True);return
            else:
                self.load_aftermath(hazard,scenario)
            if self.mode=='aftermath':
                self.event('aftermath_ready');self.write(success=True);return
            self.retrieve()
        except Exception as exc:
            self.command();self.event('failed',reason=str(exc),robot_position=self.poses.get('rescue_robot'));self.write(success=False,error=str(exc));raise
        finally:self.command();self.lift.publish(Double(data=0.));self.reach.publish(Double(data=0.))

    def load_aftermath(self,hazard,scenario):
            self.command();self.event('loading_'+hazard+'_aftermath',scenario={k:scenario[k] for k in ['parameters','solver','run','state'] if k in scenario})
            create=EntityFactory_V();factory=create.data.add()
            factory.sdf_filename=str(self.folder/'aftermath.sdf');factory.allow_renaming=False
            self.request('create_multiple/blocking',create)
            remove=Entity();remove.name='intact_room';remove.type=Entity.MODEL
            self.request('remove',remove,check_boolean=False)
            # This Gazebo version can return an unset Boolean after successful
            # removal; verify actual scene inventory rather than assume success.
            deadline=time.monotonic()+10
            while True:
                inventory=self.request('scene/info',Empty(),Scene)
                names={model.name for model in inventory.model}
                if 'intact_room' not in names or time.monotonic()>deadline:break
                time.sleep(.2)
            if 'intact_room' in names or 'aftermath_room' not in names:raise RuntimeError('Aftermath scene transition incomplete')
            time.sleep(1.)

    def retrieve(self):
            self.wait_pose();self.event('rescue_approach')
            package=self.position('rescue_package');grid=Grid(self.spec['bounds'],self.spec['after_loaded_obstacles'],radius=self.spec['carrying_radius_m']+self.spec['planning_margin_m'])
            pickup=Grid(self.spec['bounds'],self.spec['after_loaded_obstacles'],radius=.45)
            unloaded=Grid(self.spec['bounds'],self.spec['after_obstacles'],radius=self.spec['robot_radius_m']+self.spec['planning_margin_m'])
            # Approach along a reachable bearing; no package teleport or remote attachment.
            candidates=[];p=self.position()
            for i in range(24):
                angle=i*math.tau/24;point=[package[0]-.32*math.cos(angle),package[1]-.32*math.sin(angle)]
                route=unloaded.path(p[:2],point)
                if pickup.clear(point) and route and grid.path(point,self.spec['base']):candidates.append((sum(math.dist(a,b) for a,b in zip(route,route[1:])),point,angle))
            if not candidates:raise RuntimeError('No safe package approach')
            _,approach,bearing=min(candidates,key=lambda v:v[0])
            self.navigate(approach,self.spec['after_obstacles'],tolerance=.025)
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                p=self.position();package=self.position('rescue_package')
                bearing=math.atan2(package[1]-p[1],package[0]-p[0])
                error=math.atan2(math.sin(bearing-p[3]),math.cos(bearing-p[3]))
                if abs(error)<.08:break
                self.command(0,max(-.6,min(.6,2*error)));time.sleep(.1)
            self.command();p=self.position();package=self.position('rescue_package')
            if math.dist(p[:2],package[:2])>.38:raise RuntimeError('Package outside coupling reach')
            inventory=self.request('scene/info',Empty(),Scene)
            robot=next(model for model in inventory.model if model.name=='rescue_robot')
            add=EntityPlugin_V();add.entity.id=robot.id;add.entity.type=Entity.MODEL
            plugin=add.plugins.add();plugin.filename='gz-sim-detachable-joint-system';plugin.name='gz::sim::systems::DetachableJoint'
            plugin.innerxml=self.spec['pickup_plugin_xml']
            self.request('entity/system/add',add);deadline=time.monotonic()+5
            while not self.coupled and time.monotonic()<deadline:time.sleep(.1)
            if not self.coupled:raise RuntimeError('Package coupling was not confirmed by Gazebo')
            self.event('lifting_package');self.move_lift(.4)
            self.event('retracting_package');self.move_reach(-.32)
            self.event('package_attached');self.navigate(self.spec['base'],self.spec['after_obstacles'],carrying=True)
            self.command();time.sleep(.5);package=self.position('rescue_package')
            if math.dist(package[:2],self.spec['base'])>.65:raise RuntimeError('Robot returned without package')
            self.event('placing_package');self.move_reach(0.);self.move_lift(.075)
            self.detach.publish(Empty());deadline=time.monotonic()+5
            while self.coupled and time.monotonic()<deadline:time.sleep(.1)
            if self.coupled:raise RuntimeError('Package release was not confirmed')
            self.event('package_delivered',robot_position=self.position(),package_position=self.position('rescue_package'));self.write(success=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--leg-timeout',type=float,default=180)
    parser.add_argument('--rescue-only',action='store_true',help='Validate retrieval without the preliminary patrol')
    parser.add_argument('--mode',choices=['all','normal','disaster','aftermath','rescue'],default='all')
    args=parser.parse_args();controller=Controller(args.folder.resolve(),args.leg_timeout)
    controller.mode=args.mode
    for sig in [signal.SIGINT,signal.SIGTERM]:signal.signal(sig,lambda *_:setattr(controller,'stop',True))
    controller.run(args.rescue_only or args.mode in {'disaster','aftermath','rescue'})
