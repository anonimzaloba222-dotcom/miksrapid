import argparse
import json
from pathlib import Path

import numpy as np

from tokenizer import train_bpe


def documents(path):
    for doc in Path(path).read_bytes().split(b"\0"):
        if doc:
            yield doc.decode(errors="replace")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("corpus")
    p.add_argument("--out", required=True)
    p.add_argument("--vocab", type=int, default=32000)
    args = p.parse_args(argv)
    source, out = Path(args.corpus), Path(args.out)
    if source.resolve() == out.resolve():
        raise SystemExit("--out must differ from the source corpus")
    tokenizer = train_bpe(documents(source / "train.bin"), args.vocab)
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    for split in ("train", "val"):
        ids, size = [], 0
        for doc in documents(source / f"{split}.bin"):
            ids += tokenizer.encode(doc)
            ids.append(tokenizer.end)
            size += len(doc.encode()) + 1
        np.array(ids, dtype=np.uint16).tofile(out / f"{split}.bin")
        meta[f"{split}_bytes_per_token"] = size / max(1, len(ids))
    (out / "tokenizer.json").write_text(tokenizer.spec)
    (out / "meta.json").write_text(json.dumps(meta))
    print(f"vocab {tokenizer.vocab_size}  bytes per token {meta['train_bytes_per_token']:.2f}")


if __name__ == "__main__":
    main()
