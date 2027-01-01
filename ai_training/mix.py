import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".c", ".h", ".cpp", ".rs", ".go",
            ".java", ".sh", ".md", ".txt", ".json", ".jsonl", ".scad", ".obj", ".gltf"}


def read_domain(folder, budget, rng, seen):
    files = sorted(p for p in Path(folder).rglob("*") if p.is_file() and p.suffix in SUFFIXES)
    if not files:
        raise SystemExit(f"no training files in {folder}")
    docs = []
    for path in files:
        doc = path.read_bytes()
        digest = hashlib.sha256(doc).digest()
        if doc and digest not in seen:
            seen.add(digest)
            docs.append(doc)
    if len(docs) < 2:
        raise SystemExit(f"{folder}: need at least 2 different non-empty files, one of them is held out for validation")
    order = rng.permutation(len(docs))
    val_count = max(1, len(docs) // 20)
    val = [docs[i] for i in order[:val_count]]
    train = [docs[i] for i in order[val_count:]]
    out, size, i = [], 0, 0
    while size < budget:
        doc = train[i % len(train)]
        out.append(doc)
        size += len(doc) + 1
        i += 1
    return out, val, sum(map(len, train))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument("--out", default="corpus")
    p.add_argument("--size", type=int, default=50_000_000)
    args = p.parse_args(argv)

    domains = json.loads(Path(args.config).read_text())
    total = sum(d["weight"] for d in domains.values())
    rng = np.random.default_rng(0)
    train, val, seen = [], [], set()
    for name, d in domains.items():
        budget = int(args.size * d["weight"] / total)
        docs, held_out, unique = read_domain(d["path"], budget, rng, seen)
        train += docs
        val += held_out
        print(f"{name:10s} share {d['weight'] / total:.0%}  unique {unique}  repeats x{budget / max(unique, 1):.1f}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng.shuffle(train)
    (out / "train.bin").write_bytes(b"\0".join(train))
    (out / "val.bin").write_bytes(b"\0".join(val))


if __name__ == "__main__":
    main()
