# fast orthographic depth-shaded viewer with measurement grid (embree)
import numpy as np, sys, cv2
from embreex import rtcore_scene as rs
from embreex.mesh_construction import TriangleMesh
def tri(f):
    f=np.asarray(f); q=f[:,3]>=0 if f.shape[1]==4 else np.zeros(len(f),bool)
    a=f[:,:3]; b=f[q][:,[0,2,3]] if f.shape[1]==4 else f[:0]
    return np.vstack([a,b]).astype(np.int32)
def ortho(meshes,axis,lo,hi,res=1000,out=None,grid=.1,pts=None,cols=None):
    # axis: 'front' (look +Y), 'back','left' (from +X), 'right','top'
    H=res; W=int(res*(hi[0]-lo[0])/(hi[1]-lo[1]))
    u=np.linspace(lo[0],hi[0],W); w=np.linspace(hi[1],lo[1],H); U,V=np.meshgrid(u,w)
    n=U.size; O=np.zeros((n,3),np.float32); D=np.zeros((n,3),np.float32)
    if axis=='front': O[:,0]=U.ravel(); O[:,1]=-5; O[:,2]=V.ravel(); D[:,1]=1
    if axis=='back': O[:,0]=-U.ravel(); O[:,1]=5; O[:,2]=V.ravel(); D[:,1]=-1
    if axis=='left': O[:,0]=5; O[:,1]=U.ravel(); O[:,2]=V.ravel(); D[:,0]=-1
    if axis=='right': O[:,0]=-5; O[:,1]=-U.ravel(); O[:,2]=V.ravel(); D[:,0]=1
    if axis=='top': O[:,0]=U.ravel(); O[:,1]=V.ravel(); O[:,2]=5; D[:,2]=-1
    sc=rs.EmbreeScene(); T=[]
    for v,f in meshes:
        t=tri(f); T.append((v,t)); TriangleMesh(sc,v[t].astype(np.float32))
    r=sc.run(O,D,output=1)
    img=np.full((n,3),255,np.float32); hit=r['primID']>=0
    base=[(200,190,180),(120,160,220),(140,200,140),(220,160,120),(200,140,200),(120,210,210)]
    for g,(v,t) in enumerate(T):
        m=hit&(r['geomID']==g); tt=t[r['primID'][m]]
        nn=np.cross(v[tt[:,1]]-v[tt[:,0]],v[tt[:,2]]-v[tt[:,0]]); nn/=np.linalg.norm(nn,axis=1,keepdims=True)+1e-12
        L=np.array([.35,-.5,.79]) if axis in('front','top') else np.array([.5,.35,.79]) if axis in('back','left') else np.array([-.5,-.35,.79])
        s=np.clip(np.abs((nn*-D[m]).sum(1))*.45+np.clip((nn*L).sum(1),0,1)*.5+.08,0,1)
        img[m]=np.array(cols[g] if cols else base[g%6])*s[:,None]
    img=np.ascontiguousarray(np.clip(img.reshape(H,W,3),0,255).astype(np.uint8))
    def P(a,b): return int(round((a-lo[0])/(hi[0]-lo[0])*W)),int(round((hi[1]-b)/(hi[1]-lo[1])*H))
    if grid:
        for g in np.arange(np.ceil(lo[0]/grid)*grid,hi[0],grid):
            cv2.line(img,P(g,lo[1]),P(g,hi[1]),(90,90,200),1); cv2.putText(img,f'{g:.2f}',(P(g,0)[0]+2,H-4),0,.35,(0,0,160),1)
        for g in np.arange(np.ceil(lo[1]/grid)*grid,hi[1],grid):
            cv2.line(img,P(lo[0],g),P(hi[0],g),(90,90,200),1); cv2.putText(img,f'{g:.2f}',(2,P(0,g)[1]-2),0,.35,(0,0,160),1)
    if pts:
        for name,p in pts.items():
            q={'front':(p[0],p[2]),'back':(-p[0],p[2]),'left':(p[1],p[2]),'right':(-p[1],p[2]),'top':(p[0],p[1])}[axis]
            cv2.circle(img,P(*q),4,(0,0,255),-1); cv2.putText(img,name,(P(*q)[0]+5,P(*q)[1]),0,.33,(160,0,0),1)
    if out: cv2.imwrite(out,img)
    return img
if __name__=='__main__':
    S=sys.argv[1]; K=1.78/1.69
    b=np.load(S+'/work/body1.npz'); v=b['v']*K; v[:,2]-=v[:,2].min(); f=b['f']
    a=ortho([(v,f)],'front',(-.5,-.02),(.5,1.82),1300); c=ortho([(v,f)],'left',(-.25,-.02),(.25,1.82),1300)
    cv2.imwrite(S+'/render/ortho_fs.png',np.hstack([a,c]))
def ortho_cam(meshes,origin,right,up,ext,res=900,out=None,grid=.02,pts=None,cols=None,back=1.0,light=None,near=None,smooth=None):
    """arbitrary orthographic camera. right/up unit-ish vectors; looks along up x right... view dir = -(right x up)"""
    right=np.array(right,float); right/=np.linalg.norm(right); up=np.array(up,float); up-=right*(up@right); up/=np.linalg.norm(up)
    n_=np.cross(right,up); vd=-n_; origin=np.array(origin,float)
    (l,r,b,t)=ext; H=res; W=int(res*(r-l)/(t-b)); u=np.linspace(l,r,W); w=np.linspace(t,b,H); U,V=np.meshgrid(u,w); n=U.size
    st=back if near is None else near
    O=(origin+n_*st)[None]+U.ravel()[:,None]*right+V.ravel()[:,None]*up; D=np.repeat(vd[None],n,0)
    sc=rs.EmbreeScene(); T=[]
    for v,f in meshes:
        tt=tri(f); T.append((v,tt)); TriangleMesh(sc,v[tt].astype(np.float32))
    R=sc.run(O.astype(np.float32),D.astype(np.float32),output=1)
    img=np.full((n,3),255,np.float32); hit=R['primID']>=0
    base=[(200,190,180),(120,160,220),(140,200,140),(220,160,120),(200,140,200),(120,210,210)]
    L=(right*.45+up*.55+n_*.7) if light is None else np.array(light); L=L/np.linalg.norm(L)
    for g,(v,tt) in enumerate(T):
        m=hit&(R['geomID']==g); q=tt[R['primID'][m]]
        if smooth is not None:
            N=smooth[g]; uu=R['u'][m][:,None]; vv=R['v'][m][:,None]; nn=N[q[:,0]]*(1-uu-vv)+N[q[:,1]]*uu+N[q[:,2]]*vv
        else: nn=np.cross(v[q[:,1]]-v[q[:,0]],v[q[:,2]]-v[q[:,0]])
        nn=nn/(np.linalg.norm(nn,axis=1,keepdims=True)+1e-12)
        s=np.clip(np.abs(nn@n_)*.4+np.clip(nn@L,0,1)*.55+.06,0,1)
        img[m]=np.array(cols[g] if cols else base[g%6])*s[:,None]
    img=np.ascontiguousarray(np.clip(img.reshape(H,W,3),0,255).astype(np.uint8))
    P=lambda a,c:(int(round((a-l)/(r-l)*W)),int(round((t-c)/(t-b)*H)))
    if grid:
        for g in np.arange(np.ceil(l/grid)*grid,r,grid): cv2.line(img,P(g,b),P(g,t),(190,170,170),1); cv2.putText(img,f'{g:.2f}',(P(g,0)[0]+2,H-4),0,.33,(160,0,0),1)
        for g in np.arange(np.ceil(b/grid)*grid,t,grid): cv2.line(img,P(l,g),P(r,g),(190,170,170),1); cv2.putText(img,f'{g:.2f}',(2,P(0,g)[1]-2),0,.33,(160,0,0),1)
    if pts:
        for name,p in pts.items():
            d=np.array(p)-origin; q=P(d@right,d@up); cv2.circle(img,q,3,(0,0,255),-1); cv2.putText(img,name,(q[0]+4,q[1]),0,.33,(0,0,200),1)
    if out: cv2.imwrite(out,img)
    return img
