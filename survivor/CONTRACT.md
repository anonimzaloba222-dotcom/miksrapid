# SURVIVOR: module contract

A playable, photorealistic post-apocalyptic survivor in the browser, seen through a body camera.
Quality target: AAA character close-ups. Desktop browser with a real GPU is the primary target.
All code is written from scratch. Allowed third-party inputs, each recorded in assets/CREDITS.md with licence:
MakeHuman/MPFB2 base mesh, targets, rigs, weights (CC0 data; do not copy their code), CMU motion capture,
Poly Haven / ambientCG textures and HDRIs (CC0), three.js from npm. Nothing from elsewhere in this repository:
never read anything outside survivor/.

    survivor/
      tools/character/  -> assets/skeleton.json, assets/character.glb      CHARACTER agent
      tools/anim/       -> assets/anims.glb, assets/anims.json             ANIMATION agent
      tools/env/        -> assets/env.glb, assets/env.json, assets/sky.hdr ENVIRONMENT agent
      index.html, src/, vendor/, tools/serve.mjs                           ENGINE agent
      assets/CREDITS.md  (append your own section only)

Python with Blender: /tmp/claude-0/s/455328683402/scratchpad/venv/bin/python (bpy 5.3, numpy, pillow, scipy).
Downloads go in their own new directory under /tmp/claude-0/s/455328683402/scratchpad/dl/<agent>/ ; keep
scripts elsewhere and run Python that reads downloads with -I. Scratch output:
/tmp/claude-0/s/455328683402/scratchpad/<agent>/. 4 CPU cores shared, no GPU. Do not commit.
Keep committed assets small: total survivor/assets under 90 MB, no single file over 40 MB.

## Conventions
glTF 2.0, metres, Y up. The character faces +Z, feet on y=0 at the origin, about 1.80 m tall.
Skeleton: MPFB2 "game_engine" rig (Unreal-style names: Root, pelvis, spine_01.., clavicle_l, upperarm_l,
lowerarm_l, hand_l, fingers, thigh_l, calf_l, foot_l, ball_l, neck_01, head; same for _r). Extra bones are
allowed (eye_l, eye_r, jaw, strap/backpack/hair bones prefixed "spring_").

## skeleton.json  (CHARACTER writes this FIRST, within its first minutes; ANIMATION waits for it)
{"bones":[{"name","parent"|null,"head":[x,y,z],"tail":[x,y,z],"matrix":[16 floats rest world, column-major]}]}
in glTF space. It must match character.glb exactly. Do not change bone rest poses after publishing it.

## character.glb
Skinned meshes bound to that one skeleton, max 4 influences, <= 220k triangles, textures embedded
(<= 2048 px, JPEG/WebP where no alpha). Material names start with: skin, eye, cornea, teeth, hair, cloth,
leather, metal, rubber, plastic. Morph targets on the face mesh: blink_l, blink_r, brow_down, mouth_open,
squint, breathe (chest, on torso meshes). Separate node "head_group" is not required, but head/hair/face
meshes must have names starting "head_" so the first-person camera can hide them.

## anims.glb / anims.json
anims.glb: the skeleton (no mesh) plus one glTF animation per clip, in place (no horizontal root drift),
30 fps. Clips: idle, idle_alert, walk, walk_back, strafe_l, strafe_r, jog, sprint, crouch_idle, crouch_walk,
jump_start, jump_air, jump_land, turn_l, turn_r, pickup, open_door, inspect.
anims.json: {"clips":{name:{"loop":bool,"speed":m_per_s,"duration":s,"footDown":{"l":[[t0,t1]],"r":[...]},
"event":s (moment the hand touches, for interactions)}}}

## env.glb / env.json
A small post-apocalyptic street corner with a shelter, roughly 24 x 24 m, golden or overcast light.
env.json: {"sun":{"dir":[x,y,z] toward sun,"color":[r,g,b],"intensity"},"sky":"sky.hdr","exposure",
"spawn":{"pos":[x,y,z],"yaw"},"colliders":[[minx,miny,minz,maxx,maxy,maxz]],
"interactables":[{"id","type":"pickup"|"door","node":"name of node in env.glb","pos":[x,y,z],"prompt"}]}
Lightmaps/AO, if any, go in the glTF occlusionTexture on TEXCOORD_1. Door node origin is at its hinge.
