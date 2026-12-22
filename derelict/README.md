# DERELICT

First-person "body cam" walk through an abandoned, squatted brick building at golden hour.
Procedural textures, graffiti and geometry; global illumination path-traced offline with Blender Cycles;
dependency-free WebGL2 HDR renderer.

## Run

    node tools/serve.mjs            # http://localhost:8080/

WASD move, mouse look, Shift run, C crouch, F torch, B body cam, Q quality, M mute, H overlay, R respawn.

## Rebuild

    pip install bpy==5.3.1 numpy pillow scipy xatlas      # Python 3.13
    python tools/textures/generate.py                     # assets_src/
    python tools/bake.py --samples 64 --size 4096         # assets/ (about 45 min on 4 CPU cores)

## Android

    android/build.sh derelict.apk   # see the script header for required packages

Set `KEYSTORE` to keep one signing key; an APK signed with a different key will not install over an older one.
