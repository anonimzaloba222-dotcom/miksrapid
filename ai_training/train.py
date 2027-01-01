import argparse
import contextlib
import json
import math
import os
import time
from dataclasses import asdict
from pathlib import Path

import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch.nn.parallel import DistributedDataParallel as DDP

from data import Batches, Prefetcher, build_corpus
from model import Config, Model
from optim import build_optimizer
from tokenizer import from_data


def get_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="corpus")
    p.add_argument("--source")
    p.add_argument("--out", default="runs/default")
    p.add_argument("--arch", choices=["modern", "gpt2", "oss"], default="modern")
    p.add_argument("--optimizer", choices=["muon", "adamw"], default="muon")
    p.add_argument("--dim", type=int, default=128)
    p.add_argument("--layers", type=int, default=4)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--kv-heads", type=int, default=2)
    p.add_argument("--experts", type=int, default=8)
    p.add_argument("--top-k", type=int, default=2)
    p.add_argument("--window", type=int, default=32)
    p.add_argument("--max-len", type=int, default=128)
    p.add_argument("--batch-size", type=int, default=32)
    p.add_argument("--accum", type=int, default=1)
    p.add_argument("--steps", type=int, default=600)
    p.add_argument("--max-seconds", type=float, help="stop after this much training time")
    p.add_argument("--short-steps", type=float, default=0.5,
                   help="share of training that uses half the context length")
    p.add_argument("--per-head-muon", action="store_true")
    p.add_argument("--ema", type=float, default=0.0, help="decay of the weight average used for evaluation, e.g. 0.99")
    p.add_argument("--lr", type=float, default=6e-3)
    p.add_argument("--muon-lr", type=float, default=0.02)
    p.add_argument("--eval-every", type=int, default=100)
    p.add_argument("--eval-batches", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--resume", action="store_true")
    return p.parse_args(argv)


def schedule(step, total):
    warmup = max(1, total // 20)
    if step < warmup:
        return (step + 1) / warmup
    t = (step - warmup) / max(1, total - warmup)
    return 0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, t)))


@torch.no_grad()
def evaluate(model, path, args, device, amp):
    batches = Batches(path, args.max_len, args.batch_size, seed=1234, dtype=from_data(Path(path).parent).dtype)
    model.eval()
    total = 0.0
    for _ in range(args.eval_batches):
        x, y = batches(device)
        with amp():
            total += F.cross_entropy(model(x).flatten(0, 1).float(), y.flatten()).item()
    model.train()
    return total / args.eval_batches


def main(argv=None):
    args = get_args(argv)
    ddp = "LOCAL_RANK" in os.environ
    cuda = torch.cuda.is_available()
    if ddp:
        dist.init_process_group("nccl" if cuda else "gloo")
    rank = dist.get_rank() if ddp else 0
    local = int(os.environ.get("LOCAL_RANK", 0))
    device = torch.device(f"cuda:{local}" if cuda else "cpu")
    if cuda:
        torch.cuda.set_device(device)
        torch.set_float32_matmul_precision("high")

    def amp():
        if cuda and torch.cuda.is_bf16_supported():
            return torch.autocast("cuda", dtype=torch.bfloat16)
        return contextlib.nullcontext()

    data, out = Path(args.data), Path(args.out)
    if rank == 0:
        out.mkdir(parents=True, exist_ok=True)
        if not (data / "train.bin").exists():
            build_corpus(data, args.source)
    if ddp:
        dist.barrier()

    torch.manual_seed(args.seed)
    tokenizer = from_data(data)
    meta = json.loads((data / "meta.json").read_text()) if tokenizer.spec else {}
    config = Config(vocab_size=tokenizer.vocab_size, dim=args.dim, layers=args.layers, heads=args.heads,
                    kv_heads=args.kv_heads, max_len=args.max_len, arch=args.arch,
                    experts=args.experts, top_k=args.top_k, window=args.window)
    model = Model(config).to(device)
    optimizer = build_optimizer(model, args.optimizer, args.lr, args.muon_lr, per_head=args.per_head_muon)
    start = 0
    average = [p.detach().clone() for p in model.parameters()] if args.ema else None
    ckpt = out / "ckpt.pt"
    if args.resume and ckpt.exists():
        state = torch.load(ckpt, map_location=device, weights_only=True)
        if state.get("tokenizer") != tokenizer.spec:
            raise SystemExit("checkpoint was trained with a different tokenizer")
        model.load_state_dict(state.get("raw_model", state["model"]))
        if average:
            shadow = Model(config).to(device)
            shadow.load_state_dict(state["model"])
            average = [p.detach().clone() for p in shadow.parameters()]
        optimizer.load_state_dict(state["optimizer"])
        start = state["step"]
    net = DDP(model, device_ids=[local] if cuda else None) if ddp else model
    if args.compile:
        net = torch.compile(net)

    batches = Batches(data / "train.bin", args.max_len, args.batch_size, seed=args.seed * 1000 + rank + start, dtype=tokenizer.dtype)
    batches = Prefetcher(batches, device)
    history, train_time, tokens = [], 0.0, 0
    if args.resume and (out / "history.json").exists():
        history = [h for h in json.loads((out / "history.json").read_text()) if h["step"] <= start]
    for step in range(start, args.steps):
        t0 = time.perf_counter()
        progress = step / args.steps
        if args.max_seconds:
            elapsed = torch.tensor(train_time, device=device)
            if ddp:
                dist.all_reduce(elapsed, op=dist.ReduceOp.MAX)
            progress = max(progress, min(1.0, elapsed.item() / args.max_seconds))
        optimizer.set_lr(schedule(int(progress * args.steps), args.steps))
        length = args.max_len // 2 if progress < args.short_steps else args.max_len
        optimizer.zero_grad()
        for micro in range(args.accum):
            x, y = batches()
            x, y = x[:, :length], y[:, :length]
            tokens += x.numel()
            sync = net.no_sync() if ddp and micro < args.accum - 1 else contextlib.nullcontext()
            with sync:
                with amp():
                    logits = net(x)
                loss = F.cross_entropy(logits.flatten(0, 1).float(), y.flatten())
                (loss / args.accum).backward()
        norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        if not torch.isfinite(norm):
            raise RuntimeError(f"non-finite gradient at step {step}")
        optimizer.step()
        if average:
            with torch.no_grad():
                torch._foreach_lerp_(average, list(model.parameters()), 1 - min(args.ema, (step + 1) / (step + 10)))
        train_time += time.perf_counter() - t0

        done = step + 1
        finished = done == args.steps
        if args.max_seconds:
            elapsed = torch.tensor(train_time, device=device)
            if ddp:
                dist.all_reduce(elapsed, op=dist.ReduceOp.MAX)
            finished = finished or elapsed.item() >= args.max_seconds
        if rank == 0 and (done % args.eval_every == 0 or finished):
            extra = {}
            if average:
                extra["raw_model"] = {k: v.detach().clone() for k, v in model.state_dict().items()}
                with torch.no_grad():
                    for p, a in zip(model.parameters(), average):
                        p.copy_(a)
            val = evaluate(model, data / "val.bin", args, device, amp)
            world = dist.get_world_size() if ddp else 1
            speed = tokens * world / train_time
            memory = f"  peak_mem {torch.cuda.max_memory_allocated() / 2**30:.1f}GB" if cuda else ""
            bits = val / math.log(2) / meta.get("val_bytes_per_token", 1.0)
            history.append({"step": done, "val_loss": val, "bits_per_byte": bits,
                            "seconds": train_time, "tokens_per_second": speed})
            print(f"step {done:5d}  val_loss {val:.4f}  bits/byte {bits:.3f}  train_time {train_time:.1f}s  tok/s {speed:.0f}{memory}", flush=True)
            torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "step": done, "config": asdict(config),
                        "tokenizer": tokenizer.spec, **extra}, out / "ckpt.tmp")
            os.replace(out / "ckpt.tmp", ckpt)
            if average:
                model.load_state_dict(extra["raw_model"])
            (out / "history.json").write_text(json.dumps(history))
        if finished:
            break
    if ddp:
        dist.destroy_process_group()
    return history


if __name__ == "__main__":
    main()
