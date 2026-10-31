"""Conservative map navigation shared by the mission builder and WSL controller.

The map is simulator geometry, not a claim of onboard perception or SLAM.
"""
import heapq
import math


def obstacle_polygon(obstacle):
    if isinstance(obstacle[0],(int,float)):
        a,b,c,d=obstacle;return [[a,b],[c,b],[c,d],[a,d]]
    return obstacle


def segment_intersects_polygon(a,b,obstacle):
    points=obstacle_polygon(obstacle)
    if polygon_distance_squared(*a,points)<1e-16 or polygon_distance_squared(*b,points)<1e-16:return True
    def cross(x,y):return x[0]*y[1]-x[1]*y[0]
    v=[b[i]-a[i] for i in range(2)]
    for c,d in zip(points,points[1:]+points[:1]):
        w=[d[i]-c[i] for i in range(2)];den=cross(v,w)
        if abs(den)<1e-14:continue
        delta=[c[i]-a[i] for i in range(2)]
        t,u=cross(delta,w)/den,cross(delta,v)/den
        if 0<=t<=1 and 0<=u<=1:return True
    return False


def polygon_distance_squared(x,y,points):
    positive=negative=False;nearest=math.inf
    for a,b in zip(points,points[1:]+points[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1];cross=dx*(y-a[1])-dy*(x-a[0])
        positive|=cross>1e-10;negative|=cross<-1e-10
        t=max(0.,min(1.,((x-a[0])*dx+(y-a[1])*dy)/max(dx*dx+dy*dy,1e-20)))
        nearest=min(nearest,(x-a[0]-t*dx)**2+(y-a[1]-t*dy)**2)
    return nearest if positive and negative else 0.


class Grid:
    def __init__(self, bounds, obstacles, resolution=.1, radius=.35):
        self.bounds, self.resolution, self.radius = bounds, resolution, radius
        self.nx = math.ceil((bounds[2]-bounds[0])/resolution)
        self.ny = math.ceil((bounds[3]-bounds[1])/resolution)
        self.blocked = set()
        shapes=[]
        for obstacle in obstacles:
            points=obstacle_polygon(obstacle)
            shapes.append((min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points),points))
        self.shapes=shapes
        for i in range(self.nx):
            for j in range(self.ny):
                x,y=self.point((i,j))
                if min(x-bounds[0], y-bounds[1], bounds[2]-x, bounds[3]-y) < radius:
                    self.blocked.add((i,j)); continue
                for a,b,c,d,points in shapes:
                    dx=max(a-x,0,x-c);dy=max(b-y,0,y-d)
                    if dx*dx+dy*dy <= radius*radius and polygon_distance_squared(x,y,points)<=radius*radius:
                        self.blocked.add((i,j));break

    def point(self, cell):
        return [self.bounds[0]+(cell[0]+.5)*self.resolution,
                self.bounds[1]+(cell[1]+.5)*self.resolution]

    def cell(self, point):
        return (math.floor((point[0]-self.bounds[0])/self.resolution),
                math.floor((point[1]-self.bounds[1])/self.resolution))

    def free(self, cell):
        return 0<=cell[0]<self.nx and 0<=cell[1]<self.ny and cell not in self.blocked

    def clear(self, point):
        x,y=point;a,b,c,d=self.bounds
        if min(x-a,y-b,c-x,d-y)<self.radius:return False
        for a,b,c,d,points in self.shapes:
            dx=max(a-x,0,x-c);dy=max(b-y,0,y-d)
            if dx*dx+dy*dy<=self.radius**2 and polygon_distance_squared(x,y,points)<=self.radius**2:return False
        return True

    def segment(self, a, b):
        n=max(1, math.ceil(math.dist(a,b)/(self.resolution*.35)))
        return all(self.clear([a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n]) for i in range(n+1))

    def path(self, start, goal):
        start,goal=self.cell(start),self.cell(goal)
        if not self.free(start) or not self.free(goal): return []
        queue=[(0,0,start)];cost={start:0};parent={}
        while queue:
            _,g,current=heapq.heappop(queue)
            if g>cost[current]+1e-9:continue
            if current==goal:
                result=[goal]
                while result[-1]!=start:result.append(parent[result[-1]])
                points=[self.point(c) for c in reversed(result)]
                # Only remove points with a collision-free straight segment.
                smooth=[points[0]];index=0
                while index<len(points)-1:
                    nxt=index+1
                    for k in range(index+2,len(points)):
                        if self.segment(points[index],points[k]):nxt=k
                        else:break
                    smooth.append(points[nxt]);index=nxt
                return smooth
            x,y=current
            for dx,dy in [(-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)]:
                nxt=(x+dx,y+dy)
                if not self.free(nxt):continue
                if dx and dy and (not self.free((x+dx,y)) or not self.free((x,y+dy))):continue
                ng=g+math.hypot(dx,dy)
                if ng<cost.get(nxt,math.inf):
                    cost[nxt]=ng;parent[nxt]=current
                    heapq.heappush(queue,(ng+math.dist(nxt,goal),ng,nxt))
        return []


def velocity(grid, pose, target, max_speed=.28):
    """Follow a waypoint with a checked stopping corridor; turn in place if needed."""
    x,y,yaw=pose;dx,dy=target[0]-x,target[1]-y
    error=math.atan2(math.sin(math.atan2(dy,dx)-yaw),math.cos(math.atan2(dy,dx)-yaw))
    angular=max(-1.,min(1.,2.2*error))
    linear=min(max_speed,math.hypot(dx,dy)) * max(0.,math.cos(error))
    if abs(error)>.6:linear=0.
    for step in range(1,11):
        t=step*.1
        if abs(angular)<1e-6:q=[x+linear*t*math.cos(yaw),y+linear*t*math.sin(yaw)]
        else:q=[x+linear/angular*(math.sin(yaw+angular*t)-math.sin(yaw)),
                y-linear/angular*(math.cos(yaw+angular*t)-math.cos(yaw))]
        if not grid.clear(q):linear=0.;break
    return linear,angular
