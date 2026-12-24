"""Joint centres of the left limbs = centroids of body cross sections around measured landmarks."""
import numpy as np, trimesh, json
from skeleton import *
def tri(f): f=np.asarray(f); return np.vstack([f[:,:3],f[f[:,3]>=0][:,[0,2,3]]])
v,f,_,_=load_body(2); m=trimesh.Trimesh(v,tri(f),process=False)
up=np.array([0,0,SOLE])
def centroid(p,t):
    p=np.array(p,float); s=m.section(plane_origin=p,plane_normal=norm(t)); best=None
    for e in s.discrete:
        c=(e[:-1]+e[1:])/2; w=np.linalg.norm(np.diff(e,axis=0),axis=1); a=np.cross(e[:-1]-e[:-1].mean(0),e[1:]-e[:-1].mean(0)).sum(0); A=np.linalg.norm(a)/2
        # area centroid of the closed loop
        o=e[:-1].mean(0); k=np.cross(e[:-1]-o,e[1:]-o)@norm(a); C=o+((e[:-1]-o)+(e[1:]-o)).T@k/(3*k.sum()+1e-12)
        d=np.linalg.norm(C-p)
        if best is None or d<best[0]: best=(d,C,A)
    return best[1],best[2]
g={}
sh=np.array([.183,.014,1.428])+up
el,_=centroid(np.array([.300,.008,1.160])+up,(.38,-.17,-.9)); wr,Aw=centroid(np.array([.397,-.073,.925])+up,(.38,-.33,-.86))
hp=np.array([.090,.004,.918])+up; kn,_=centroid(np.array([.140,.012,.492])+up,(.1,.07,-1)); kn[1]+=.004
an,_=centroid(np.array([.180,.058,.092])+up,(0,0,1)); an[2]=.086+SOLE
g.update(upperarm=sh,lowerarm=el,hand=wr,thigh=hp,calf=kn,foot=an)
toe_out=np.radians(6.); d=np.array([np.sin(toe_out),-np.cos(toe_out),0])
g['ball']=an*[1,1,0]+d*.134+[0,0,.030+SOLE*.75]; g['toe']=an*[1,1,0]+d*.215+[0,0,.022+SOLE*.75]
# fingers: landmarks measured in the hand plane, depth from ray casting through the finger
u=np.array([.40287,-.37266,-.83596]); side=np.array([-.16179,-.92797,.33570]); w=np.cross(side,-u); w0=np.array([.397,-.073,.925])+up
pts=dict(index=[(.027,-.086),(.0355,-.1265),(.0405,-.1515),(.0430,-.1700)],middle=[(.0080,-.090),(.0085,-.1385),(.0095,-.1650),(.0100,-.1880)],
         ring=[(-.0125,-.087),(-.0200,-.1300),(-.0210,-.1555),(-.0212,-.1775)],pinky=[(-.0335,-.078),(-.0520,-.1110),(-.0590,-.1300),(-.0645,-.1495)],
         thumb=[(.0240,-.020),(.0520,-.0450),(.0670,-.0730),(.0800,-.0950)])
for n,L in pts.items():
    for k,(a,b) in enumerate(L):
        c=w0+side*a-u*b; o=np.array([c+w*.12,c-w*.12]); h=[]
        for q,dv in ((o[0],-w),(o[1],w)):
            loc,_,_=m.ray.intersects_location([q],[dv],multiple_hits=True); h.append(loc)
        H=np.vstack(h); t=(H-c)@w; t=np.sort(t[np.abs(t)<.075]); 
        # the finger is the closest solid interval
        iv=[(t[i],t[i+1]) for i in range(0,len(t)-1) if .006<t[i+1]-t[i]<.045]; iv=min(iv,key=lambda q:abs(sum(q)/2)) if iv else (0,0)
        g[f'{n}_0{k+1}' if k<3 else f'{n}_tip']=c+w*(sum(iv)/2)
json.dump({k:list(map(float,x)) for k,x in g.items()},open(WORK+'/joints_l.json','w'),indent=0)
for k,x in g.items(): print(f'{k:12s}',np.round(x,4))
