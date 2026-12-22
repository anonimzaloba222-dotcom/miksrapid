# DERELICT: module contract

Goal: the most photorealistic first-person "body cam" walk through an abandoned, squatted, filthy brick
building at golden hour, running in a desktop browser. Sun outside, light leaking through broken windows,
wall breaches and roof holes. Graffiti tags, traces of human life. Gritty, not clean, not stylised.
All code and assets are written from scratch (no third-party assets, no engine libraries at runtime).

Layout:
    derelict/
      tools/textures/*.py   -> writes assets_src/            (TEXTURE agent)
      tools/scene/*.py      -> builds Blender scene          (SCENE agent)
      tools/bake.py         -> bakes + exports to assets/    (LEAD)
      index.html, src/*.js  -> WebGL2 runtime                (ENGINE agent)
      tools/serve.mjs       -> static server                 (ENGINE agent)
      assets/               -> built output consumed by the runtime
Only edit files you own. Python: /tmp/claude-0/s/455328683402/scratchpad/venv/bin/python (bpy 5.3, numpy,
pillow, scipy, xatlas). Scratch/test output goes under /tmp/claude-0/s/455328683402/scratchpad/<yourname>/.
The machine has 4 CPU cores shared by all agents, no GPU. Do not commit; the lead commits.
Do not look at anything in /home/user/miksrapid outside derelict/.

## Conventions
- Blender space: X east, Y north, Z up, metres. Runtime space: (x, z, -y) of Blender.
- Direction TOWARDS the sun (Blender): (-0.865, -0.419, 0.276). Low golden sun from west-south-west;
  light travels toward +X/+Y. Put the big openings in the WEST and SOUTH walls and in the roof.
- All PNGs are ordinary images (row 0 = top). Mesh UVs are Blender convention (v up); the runtime samples
  material/decal images at (u, 1-v).
- Normal maps: tangent space, OpenGL (green = +v = image up).

## Materials (TEXTURE agent produces, SCENE agent uses)
Names, in this layer order:
brick_red, brick_painted, plaster_peeling, plaster_dirty, concrete_floor, concrete_wall, concrete_ceiling,
wood_floor, wood_planks, rust_metal, painted_metal, fabric_mattress, fabric_nylon, fabric_sofa, cardboard,
paper_litter, rubble, dirt, tile_dirty, plastic, charred, leaf, ground_exterior, facade_exterior
Files: assets_src/textures/<name>_albedo.png, <name>_normal.png, <name>_orm.png (R=ambient occlusion,
G=roughness, B=metallic). All 1024x1024 and seamlessly tileable. `leaf_albedo.png` is RGBA (alpha cutout
of a leaf cluster, not tiling-critical). `plastic`, `painted_metal`, `fabric_nylon`, `fabric_sofa` must be
near-neutral grey-ish so a per-object tint can colour them.
assets_src/materials.json: {"order":[names...], "metersPerTile":{name: float}}

## Decals (graffiti tags, throw-ups, pieces, posters, stains, cracks, stickers, newspaper sheets)
assets_src/decals.png: one 4096x4096 RGBA atlas. assets_src/decals.json:
{"name": {"px":[x0,y0,x1,y1] (PIL pixel box, y down), "size":[width_m, height_m], "kind":"graffiti|poster|stain|crack|paper", "rough": 0..1}}
At least: 14 graffiti (names tag_01.., throw_01.., piece_01..), 5 posters/notices, 6 water/grime stains
(stain_01..), 3 cracks (crack_01..), 4 loose newspaper/flyer sheets (sheet_01..), 2 floor stains (floor_01..).

## Scene module (SCENE agent)
tools/scene/build.py must expose `build(tex_dir) -> dict`, called inside an empty bpy scene. It creates
mesh objects (modifiers are applied by the exporter; keep transforms on objects, that is fine) and returns:
  {
   "colliders": [((minx,miny,minz),(maxx,maxy,maxz)), ...],   # Blender space AABBs
   "decals": [{"name":"tag_01","pos":(x,y,z),"normal":(..),"up":(..),"scale":1.0}, ...],
   "spawn": {"pos":(x,y,z_of_feet), "look":(x,y,z)},
   "probes": [{"pos":(..),"box_min":(..),"box_max":(..)}, ...]   # 3 to 6 reflection probes, interior
   "shots": [{"name":..., "pos":(x,y,z_eye), "look":(x,y,z)}, ...]  # 6+ nice viewpoints for QA
  }
Materials: every material slot must be a bpy material whose name is "<layer>" or "<layer>#RRGGBB" (tint,
sRGB hex). The scene module only creates named materials; the baker replaces their node trees.
UVs: by default the exporter box-projects UVs in world space using metersPerTile, so do nothing. To keep
your own UVs set obj["keep_uv"]=True and write a UV layer called "uv0" (v up, in texture-tile units).
Flags: obj["glass"]=True (window glass shards, drawn transparent, excluded from bake),
obj["cutout"]=True (leaf cards, material `leaf`, needs keep_uv), obj["no_lightmap_detail"]=True for tiny
clutter (gets a small share of lightmap area). obj["exterior"]=True for things outside the building.
Colliders are the ONLY physics: floors, stair steps, walls, big furniture. The player is a cylinder of
radius 0.28, height 1.75, eye at 1.65, can step up 0.35; ground height = highest box top under the feet
not above feet+0.35. Make sure spawn is on a floor and all intended areas are reachable.
Budget: <= 350k triangles total. Lightmap is one 4096x4096 atlas, so keep total surface area reasonable
(exterior geometry is cheap/low and flagged exterior).
A wall with a decal must be a flat face (decals are projected onto the surface behind them; place pos ON
the surface, normal pointing out into the room).

## Asset format (LEAD writes, ENGINE reads) — assets/
manifest.json:
{
 "stride": 14,                      // float32 per vertex: pos3, normal3, uv0 2, uv1 2 (lightmap), layer 1, tint3 (linear)
 "meshes": {"opaque":{"file":"opaque.bin.gz","count":N}, "cutout":{...}, "decal":{...}, "glass":{...}},
     // non-indexed triangle lists, runtime space. Any count may be 0 (file then absent or empty).
     // decal: uv0 = decal atlas uv (v up), uv1 = lightmap uv of the surface behind, layer = roughness of decal
 "layers": N,                       // texture array depth
 "albedo":["tex/0_albedo.webp",...N], "normal":[...N], "orm":[...N],  // one S x S image per layer (leaf albedo has alpha)
 "decals":"decals.webp",            // RGBA atlas
 "lightmap":{"file":"lightmap.bin.gz","width":W,"height":H},  // GL_RGB9_E5 uint32 texels, row 0 = v=0.
     // Holds sky light + all indirect bounces, NOT direct sun. outgoing diffuse = albedo * sampled value.
 "sun":{"dir":[x,y,z],"irradiance":[r,g,b]},     // runtime space; direct term = albedo/PI * irradiance * NdotL * shadow
 "sky":{"zenith":[..],"horizon":[..],"ground":[..],"strength":s},  // linear; sky(d) = s * (d.y>0 ? mix(horizon,zenith,pow(d.y,0.45)) : mix(horizon,ground,min(1,-d.y*6)))
 "probes":[{"pos":[..],"boxMin":[..],"boxMax":[..],"file":"probe0.bin.gz","width":512,"height":256}],
     // RGB9_E5 equirect, row 0 = up; u = atan2(d.z,d.x)/(2PI)+0.5, v = acos(d.y)/PI
 "colliders":[[minx,miny,minz,maxx,maxy,maxz],...],   // runtime space
 "spawn":{"pos":[x,y,z] (feet),"yaw":rad,"pitch":rad},  // yaw 0 looks toward -Z, positive yaw turns left
 "shots":[{"name":..,"pos":[eye],"yaw":..,"pitch":..}]
}
.bin.gz files are gzip; decode with DecompressionStream('gzip') (serve them without Content-Encoding).
