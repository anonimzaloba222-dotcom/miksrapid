#!/usr/bin/env bash
# Rebuilds the XroMax film from source.  usage: build.sh <work_dir>
# Needs: Blender 4.2 ($BLENDER), ffmpeg, Chromium via Playwright, pip: numpy scipy opencv-python-headless OpenEXR pillow playwright
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$1"; W="$(cd "$1" && pwd)"
B="${BLENDER:-blender}"
python3 "$SRC/assets.py" "$W"
"$B" -b -noaudio -P "$SRC/flower_meadow.py" -- "$W/assets/sky.hdr" "$W/flowers.png" 40
python3 -c "from PIL import Image; Image.open('$W/flowers.png').convert('RGB').save('$W/wall/flowers.jpg', quality=93)"
"$B" -b -noaudio -P "$SRC/desk_scene.py" -- "$W/assets" "$W/desk" 100 128
python3 "$SRC/shoot_screen.py" "$W"
python3 "$SRC/composite.py" "$W"
python3 "$SRC/sound.py" "$W/audio.wav"
ffmpeg -y -v warning -framerate 30 -i "$W/frames/%04d.jpg" -i "$W/audio.wav" \
  -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -profile:v high \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -vf scale=in_range=full:in_color_matrix=bt601:out_range=tv:out_color_matrix=bt709,format=yuv420p \
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -ar 48000 -c:a aac -b:a 256k -shortest -movflags +faststart \
  "$SRC/../XroMax_intro_1080x1920.mp4"
