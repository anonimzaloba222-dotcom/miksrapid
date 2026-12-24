import bpy, numpy as np, sys, mathutils
S=sys.argv[-1]
src=bpy.data.objects['GEO-body_male_realistic']
SCALE=1.78/1.69
def dump(o,lvl,name):
    for m in o.modifiers:
        if m.type=='MULTIRES': m.levels=lvl; m.sculpt_levels=lvl; m.render_levels=lvl
    dg=bpy.context.evaluated_depsgraph_get(); dg.update()
    e=o.evaluated_get(dg); me=e.to_mesh()
    n=len(me.vertices); v=np.empty(n*3,np.float32); me.vertices.foreach_get('co',v); v=v.reshape(-1,3)
    ls=np.empty(len(me.polygons),np.int32); me.polygons.foreach_get('loop_start',ls)
    lt=np.empty(len(me.polygons),np.int32); me.polygons.foreach_get('loop_total',lt)
    li=np.empty(len(me.loops),np.int32); me.loops.foreach_get('vertex_index',li)
    f=np.full((len(ls),4),-1,np.int32)
    for k in range(4):
        mk=lt>k; f[mk,k]=li[ls[mk]+k]
    fs=None
    for a in me.attributes:
        if 'face_set' in a.name: fs=np.empty(len(ls),np.int32); a.data.foreach_get('value',fs)
    uv=np.empty(len(me.loops)*2,np.float32); me.uv_layers[0].data.foreach_get('uv',uv); uv=uv.reshape(-1,2)
    luv=np.zeros((len(ls),4,2),np.float32)
    for k in range(4):
        mk=lt>k; luv[mk,k]=uv[ls[mk]+k]
    np.savez(f'{S}/work/{name}.npz',v=v,f=f,fs=fs if fs is not None else np.zeros(1),luv=luv)
    print("DUMP",name,v.shape,f.shape,"lt",np.unique(lt),"bbox",v.min(0),v.max(0),"fs",None if fs is None else np.unique(fs,return_counts=True), [a.name for a in me.attributes])
    e.to_mesh_clear()
dump(src,0,'body0'); dump(src,1,'body1'); dump(src,2,'body2')
for s in ('L','R'):
    o=bpy.data.objects[f'GEO-body_male_realistic.eye.{s}']; mw=src.matrix_world.inverted()@o.matrix_world
    v=np.array([mw@x.co for x in o.data.vertices]); print("EYE",s,v.mean(0),np.ptp(v,axis=0), 'loc',tuple(mw.translation))
print("SRC mw",src.matrix_world)
