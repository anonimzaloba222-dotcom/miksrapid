import argparse
import json
import secrets
import subprocess
from pathlib import Path

import torch

from model import Config, Model
from tokenizer import Bytes, from_spec

SANDBOX = ["docker", "run", "--rm", "-i", "--network", "none", "--memory", "512m", "--cpus", "1",
           "--pids-limit", "64", "--read-only", "--cap-drop", "ALL", "--user", "65534:65534",
           "python:3.12-slim", "timeout", "10", "python", "-I", "-"]


@torch.no_grad()
def generate(model, prompt, max_new=200, temperature=0.0, tokenizer=Bytes()):
    device = next(model.parameters()).device
    ids = tokenizer.encode(prompt) + [tokenizer.sep]
    if len(ids) > model.config.max_len:
        raise ValueError(f"prompt has {len(ids)} tokens, the model reads at most {model.config.max_len}")
    out, cache = [], None
    use_cache = model.config.arch == "modern"
    for _ in range(max_new):
        if use_cache and cache and len(ids) <= model.config.max_len:
            window = ids[-1:]
        else:
            window = ids[-model.config.max_len:]
            cache = [] if use_cache and len(ids) <= model.config.max_len else None
        logits = model(torch.tensor([window], device=device), cache)[0, -1].float()
        if temperature > 0:
            token = torch.multinomial(torch.softmax(logits / temperature, -1), 1).item()
        else:
            token = logits.argmax().item()
        if token == tokenizer.end:
            break
        ids.append(token)
        out.append(token)
    return tokenizer.decode(out)


def passes(program, command=SANDBOX, timeout=30):
    marker = secrets.token_hex(16)
    program += f"\nprint({marker!r})\n"
    try:
        result = subprocess.run(command, input=program.encode(), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False
    if result.returncode == 125:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return result.returncode == 0 and result.stdout.decode(errors="replace").rstrip().endswith(marker)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--ckpt", required=True)
    p.add_argument("--tasks", required=True)
    p.add_argument("--samples", type=int, default=1)
    p.add_argument("--save", help="write only the solutions that passed their tests to this JSONL file")
    p.add_argument("--pairs", help="try every sample and write passed/failed pairs for DPO to this JSONL file")
    args = p.parse_args(argv)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    state = torch.load(args.ckpt, map_location=device, weights_only=True)
    model = Model(Config(**state["config"])).to(device).eval()
    model.load_state_dict(state["model"])
    tasks = [json.loads(line) for line in Path(args.tasks).read_text().splitlines() if line.strip()]
    if not passes("pass"):
        raise SystemExit("sandbox does not work: check that docker is running and python:3.12-slim can be pulled")
    tokenizer = from_spec(state.get("tokenizer"))
    solved, pairs = [], []
    for task in tasks:
        good, bad = None, None
        for i in range(args.samples):
            code = generate(model, task["prompt"], temperature=0.0 if i == 0 else 0.7,
                            tokenizer=tokenizer)
            if passes(task["prompt"] + code + "\n" + task["tests"]):
                good = code if good is None else good
            else:
                bad = code if bad is None else bad
            if good is not None and (not args.pairs or bad is not None):
                break
        if good is not None:
            solved.append({"prompt": task["prompt"], "answer": good})
            if bad is not None:
                pairs.append({"prompt": task["prompt"], "chosen": good, "rejected": bad})
    if args.pairs:
        Path(args.pairs).write_text("".join(json.dumps(x) + "\n" for x in pairs))
    if args.save:
        Path(args.save).write_text("".join(json.dumps(s) + "\n" for s in solved))
    print(f"solved {len(solved)}/{len(tasks)}")


if __name__ == "__main__":
    main()
