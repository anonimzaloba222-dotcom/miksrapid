import argparse
import copy
import json
import random
from pathlib import Path

import torch
import torch.nn.functional as F

from model import Config, Model
from optim import build_optimizer
from tokenizer import Bytes, from_spec


def encode(prompt, answer, max_len, tokenizer=Bytes()):
    head = tokenizer.encode(prompt) + [tokenizer.sep]
    tail = tokenizer.encode(answer) + [tokenizer.end]
    if len(head) + len(tail) > max_len + 1:
        raise ValueError(f"example is longer than max_len={max_len}: {prompt[:40]!r}")
    return head + tail, len(head)


def collate(rows, device):
    width = max(len(ids) for ids, _ in rows)
    tokens = torch.zeros(len(rows), width, dtype=torch.long)
    mask = torch.zeros(len(rows), width, dtype=torch.bool)
    for i, (ids, start) in enumerate(rows):
        tokens[i, :len(ids)] = torch.tensor(ids)
        mask[i, start:len(ids)] = True
    return tokens[:, :-1].to(device), tokens[:, 1:].to(device), mask[:, 1:].to(device)


def answer_logprob(model, rows, device):
    x, y, mask = collate(rows, device)
    logp = F.log_softmax(model(x).float(), -1).gather(-1, y[..., None]).squeeze(-1)
    return (logp * mask).sum(1)


def sft_loss(model, examples, max_len, device, tokenizer):
    rows = [encode(e["prompt"], e["answer"], max_len, tokenizer) for e in examples]
    x, y, mask = collate(rows, device)
    return F.cross_entropy(model(x)[mask].float(), y[mask])


def dpo_loss(model, reference, examples, max_len, device, tokenizer, beta=0.1):
    good = [encode(e["prompt"], e["chosen"], max_len, tokenizer) for e in examples]
    bad = [encode(e["prompt"], e["rejected"], max_len, tokenizer) for e in examples]
    policy = answer_logprob(model, good, device) - answer_logprob(model, bad, device)
    with torch.no_grad():
        base = answer_logprob(reference, good, device) - answer_logprob(reference, bad, device)
    return -F.logsigmoid(beta * (policy - base)).mean()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["sft", "dpo"])
    p.add_argument("--ckpt", required=True)
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--steps", type=int, default=200)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--lr", type=float)
    args = p.parse_args(argv)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    state = torch.load(args.ckpt, map_location=device, weights_only=True)
    config = Config(**state["config"])
    model = Model(config).to(device)
    model.load_state_dict(state["model"])
    reference = copy.deepcopy(model).eval().requires_grad_(False)
    lr = args.lr or (3e-4 if args.mode == "sft" else 3e-5)
    optimizer = build_optimizer(model, "adamw", lr)
    examples = [json.loads(line) for line in Path(args.data).read_text().splitlines() if line.strip()]
    rng = random.Random(0)
    tokenizer = from_spec(state.get("tokenizer"))

    for step in range(args.steps):
        batch = [rng.choice(examples) for _ in range(args.batch_size)]
        if args.mode == "sft":
            loss = sft_loss(model, batch, config.max_len, device, tokenizer)
        else:
            loss = dpo_loss(model, reference, batch, config.max_len, device, tokenizer)
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        if (step + 1) % 20 == 0:
            print(f"step {step + 1}  loss {loss.item():.4f}", flush=True)
    torch.save({"model": model.state_dict(), "config": state["config"],
                "tokenizer": state.get("tokenizer")}, args.out)


if __name__ == "__main__":
    main()
