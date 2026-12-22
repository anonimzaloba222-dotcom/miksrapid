#!/bin/sh
# Сборка игрового кода в один файл www/game.js
set -e
cd "$(dirname "$0")/.."
npx --no-install esbuild src/main.js --bundle --format=iife --minify --target=chrome80 --outfile=www/game.js "$@"
