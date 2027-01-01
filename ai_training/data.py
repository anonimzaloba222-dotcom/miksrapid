import queue
import sysconfig
import threading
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
    def __init__(self, path, max_len, batch_size, seed=0, dtype=np.uint8):
        size = Path(path).stat().st_size // np.dtype(dtype).itemsize
        if size < max_len + 2:
            raise ValueError(f"{path} has {size} tokens, need at least {max_len + 2}: add data or lower --max-len")
        self.data = np.memmap(path, dtype=dtype, mode="r")
        self.max_len, self.batch_size = max_len, batch_size
        self.rng = np.random.default_rng(seed)

    def sample(self):
        starts = self.rng.integers(0, len(self.data) - self.max_len - 1, self.batch_size)
        x = np.stack([self.data[s:s + self.max_len + 1] for s in starts]).astype(np.int64)
        return torch.from_numpy(x)

    def __call__(self, device):
        x = self.sample().to(device)
        return x[:, :-1], x[:, 1:]


class Prefetcher:
    def __init__(self, batches, device, depth=4):
        self.batches, self.device = batches, device
        self.queue = queue.Queue(depth)
        threading.Thread(target=self._fill, daemon=True).start()

    def _fill(self):
        try:
            while True:
                x = self.batches.sample()
                self.queue.put(x.pin_memory() if self.device.type == "cuda" else x)
        except Exception as error:
            self.queue.put(error)

    def __call__(self):
        x = self.queue.get()
        if isinstance(x, Exception):
            raise x
        x = x.to(self.device, non_blocking=True)
        return x[:, :-1], x[:, 1:]
