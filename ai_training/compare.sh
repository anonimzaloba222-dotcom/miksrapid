#!/bin/sh
set -e
cd "$(dirname "$0")"
for seed in 0 1 2; do
  for run in "gpt2 adamw" "modern adamw" "gpt2 muon" "modern muon"; do
    set -- $run
    echo "== arch=$1 optimizer=$2 seed=$seed"
    python train.py --arch "$1" --optimizer "$2" --seed "$seed" --out "runs/$1-$2-$seed"
  done
done
