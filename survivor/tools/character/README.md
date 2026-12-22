# Survivor character builder

    git clone --depth 1 https://github.com/makehumancommunity/mpfb2   # CC0 data only; point MPFB_DATA at src/mpfb/data
    python skeleton.py            # assets/skeleton.json (rest pose; do not change once animations exist)
    python build.py [--half]      # assets/character.glb
    python render.py OUT face,front,q,back --pose      # Cycles previews

Modules: base (targets, joints) / body (subdivision, weights, morphs) / clothes / gear / head / mats + tex (painting) / glb.
