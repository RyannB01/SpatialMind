"""Plane-stress triangular wall patches with actual proxy opening geometry."""
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve


def triangle_matrices(nodes,triangles,young=2e9,poisson=.2):
    xy=nodes[triangles];matrix=np.concatenate([np.ones((*xy.shape[:2],1)),xy],axis=2)
    gradients=np.linalg.inv(matrix)[:,1:,:].transpose(0,2,1)
    area=np.abs(np.linalg.det(matrix))/2
    B=np.zeros((len(triangles),3,6))
    B[:,0,0::2]=gradients[:,:,0];B[:,1,1::2]=gradients[:,:,1]
    B[:,2,0::2]=gradients[:,:,1];B[:,2,1::2]=gradients[:,:,0]
    D=young/(1-poisson**2)*np.array([[1,poisson,0],[poisson,1,0],[0,0,(1-poisson)/2]])
    return B,D,area


def solve_wall(panels,spacing=.2,young=2e9):
    normal=int(np.argmin(panels[0]['size']));along=0 if normal==2 else 2
    rectangles=[]
    for p in panels:
        c,s=np.asarray(p['center']),np.asarray(p['size'])
        rectangles.append([c[[along,1]]-s[[along,1]]/2,c[[along,1]]+s[[along,1]]/2])
    bounds=np.asarray(rectangles)
    axes=[]
    for axis in range(2):
        anchors=np.unique(np.round(bounds[:,:,axis].ravel(),6));values=[]
        for a,b in zip(anchors[:-1],anchors[1:]):values.extend(np.linspace(a,b,max(1,int(np.ceil((b-a)/spacing)))+1))
        axes.append(np.unique(values))
    nodes=[];triangles=[];thickness=[];lookup={}
    def vertex(i,j):
        key=(i,j)
        if key not in lookup:lookup[key]=len(nodes);nodes.append([axes[0][i],axes[1][j]])
        return lookup[key]
    for i in range(len(axes[0])-1):
        for j in range(len(axes[1])-1):
            middle=np.array([(axes[0][i]+axes[0][i+1])/2,(axes[1][j]+axes[1][j+1])/2])
            owners=np.flatnonzero(np.all(middle>=bounds[:,0]-1e-7,axis=1)&np.all(middle<=bounds[:,1]+1e-7,axis=1))
            if not len(owners):continue
            corners=[vertex(i,j),vertex(i+1,j),vertex(i+1,j+1),vertex(i,j+1)]
            triangles.extend([[corners[0],corners[1],corners[2]],[corners[0],corners[2],corners[3]]])
            thickness.extend([panels[int(owners[0])]['size'][normal]]*2)
    nodes=np.asarray(nodes);triangles=np.asarray(triangles);thickness=np.asarray(thickness)
    if len(triangles)>2500:raise ValueError('Wall crack mesh exceeds reference budget')
    B,D,area=triangle_matrices(nodes,triangles,young=young)
    dofs=(triangles[:,:,None]*2+np.arange(2)).reshape(-1,6)
    elements=np.einsum('esi,st,etj,e->eij',B,D,B,area*thickness)
    K=sparse.coo_matrix((elements.ravel(),(np.broadcast_to(dofs[:,:,None],elements.shape).ravel(),np.broadcast_to(dofs[:,None,:],elements.shape).ravel())),shape=(2*len(nodes),2*len(nodes))).tocsr()
    bottom=np.isclose(nodes[:,1],nodes[:,1].min());top=np.isclose(nodes[:,1],nodes[:,1].max())
    fixed=np.repeat(bottom|top,2);free=np.flatnonzero(~fixed);u=np.zeros(2*len(nodes));u[2*np.flatnonzero(top)]=1
    u[free]=spsolve(K[free][:,free],-K[free]@u)
    if not np.isfinite(u).all():raise ValueError('Unsupported or disconnected wall patch')
    stress=np.einsum('st,eti,ei->es',D,B,u[dofs])
    tensor=np.zeros((len(triangles),2,2));tensor[:,0,0]=stress[:,0];tensor[:,1,1]=stress[:,1];tensor[:,0,1]=tensor[:,1,0]=stress[:,2]
    eigen,vectors=np.linalg.eigh(tensor)
    edges={}
    for t,triangle in enumerate(triangles):
        for a,b in ((0,1),(1,2),(2,0)):edges.setdefault(tuple(sorted((int(triangle[a]),int(triangle[b])))),[]).append(t)
    corner_edges={}
    lo,hi=nodes.min(0),nodes.max(0)
    for edge,owners in edges.items():
        if len(owners)!=1:continue
        middle=nodes[list(edge)].mean(0)
        if np.any(np.isclose(middle,lo)|np.isclose(middle,hi)):continue
        direction=np.argmax(np.abs(nodes[edge[1]]-nodes[edge[0]]))
        for n in edge:corner_edges.setdefault(n,set()).add(int(direction))
    corners=[n for n,directions in corner_edges.items() if len(directions)>1]
    if not corners:
        # Without openings, seed from the highest unit tensile demand location.
        corners=list(triangles[int(np.argmax(eigen[:,1]))])[:1]
    return {'nodes':nodes,'triangles':triangles,'stress_unit':stress,'eigen':eigen,'vectors':vectors,
            'edges':edges,'corners':corners,'normal':normal,'along':along,
            'plane':panels[0]['center'][normal]+(1 if normal==0 and panels[0]['part'].startswith('wall.left') or normal==2 and panels[0]['part'].startswith('wall.back') else -1)*(panels[0]['size'][normal]/2+.0007)}


def trace_crack(wall,seed,triangle,sign):
    nodes,triangles=wall['nodes'],wall['triangles'];center=nodes[triangles[triangle]].mean(0)
    point=nodes[seed]*.98+center*.02;points=[point.copy()];owners=[];visited=set();previous=None
    for _ in range(80):
        if triangle in visited:break
        visited.add(triangle)
        tensile=wall['vectors'][triangle,:,1 if sign>0 else 0]
        direction=np.array([-tensile[1],tensile[0]])
        preferred=center-point if previous is None else previous
        if direction@preferred<0:direction=-direction
        if previous is not None:direction=.55*direction+.45*previous;direction/=np.linalg.norm(direction)
        hits=[];vertices=triangles[triangle]
        for a,b in ((0,1),(1,2),(2,0)):
            edge=tuple(sorted((int(vertices[a]),int(vertices[b]))));start,end=nodes[list(edge)]
            system=np.column_stack((direction,-(end-start)))
            if abs(np.linalg.det(system))<1e-10:continue
            distance,fraction=np.linalg.solve(system,start-point)
            if distance>1e-6 and -1e-7<=fraction<=1+1e-7:hits.append((distance,edge))
        if not hits:break
        distance,edge=min(hits,key=lambda h:h[0]);point=point+direction*distance
        points.append(point.copy());owners.append(triangle)
        adjacent=[t for t in wall['edges'][edge] if t!=triangle]
        if not adjacent:break
        triangle=adjacent[0];previous=direction;point=point+direction*1e-6;center=nodes[triangles[triangle]].mean(0)
    return np.asarray(points),owners
