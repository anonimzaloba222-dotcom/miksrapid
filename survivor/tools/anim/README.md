# Animation pipeline
    CMU_DIR=<folder with CMU BVH takes> python build.py [sheet_dir]   # writes assets/anims.glb, anims.json
    python verify.py                                                  # independent read-back: seams, foot slide
Takes come from github.com/una-dinosauria/cmu-mocap (data/SSS/SSS_TT.bvh); used: 08/35, 16, 69, 77, 115,
127, 132, 136, 141 (exact takes and frames are printed by build.py). Needs numpy, scipy, pillow.

Engine notes: clips are in place, facing +Z, 30 fps. speed = m/s along the clip's travel direction
(walk_back -Z, strafe_l +X, strafe_r -X). turn_l/turn_r are heading-free; rotate the character by the
extra field yawRate (rad/s, + = left) for planted feet to stay put, or scale playback to the actual rate.
Jump clips have no vertical travel (the engine moves the capsule). Root, eye_*, jaw, spring_* are not animated.
