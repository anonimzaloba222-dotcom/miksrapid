import sysconfig
from pathlib import Path

import numpy as np
import torch


def build_corpus(out_dir, source=None, limit=4_000_000):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(source or sysconfig.get_paths()["stdlib"])
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.suffix in (".py", ".txt", ".md"))
    chunks, size = [], 0
    for path in np.random.RandomState(0).permutation(np.array(files, dtype=object)):
        raw = path.read_bytes()
        chunks.append(raw)
        size += len(raw)
        if size >= limit:
            break
    data = np.frombuffer(b"\0".join(chunks)[:limit], dtype=np.uint8)
    cut = int(len(data) * 0.95)
    data[:cut].tofile(out / "train.bin")
    data[cut:].tofile(out / "val.bin")


class Batches:
    def __init__(self, path, max_len, batch_size, seed=0):
        self.data = np.memmap(path, dtype=np.uint8, mode="r")
        self.max_len, self.batch_size = max_len, batch_size
        self.rng = np.random.default_rng(seed)

    def __call__(self, device):
        starts = self.rng.integers(0, len(self.data) - self.max_len - 1, self.batch_size)
        x = np.stack([self.data[s:s + self.max_len + 1] for s in starts]).astype(np.int64)
        x = torch.from_numpy(x).to(device, non_blocking=True)
        return x[:, :-1], x[:, 1:]
