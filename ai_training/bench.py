import argparse
import json
import subprocess
from pathlib import Path

import torch

from finetune import END, SEP
from model import Config, Model

SANDBOX = ["docker", "run", "--rm", "-i", "--network", "none", "--memory", "512m", "--cpus", "1",
           "--pids-limit", "64", "--read-only", "--cap-drop", "ALL", "--user", "65534:65534",
           "python:3.12-slim", "timeout", "10", "python", "-I", "-"]


@torch.no_grad()
def generate(model, prompt, max_new=200, temperature=0.0):
    device = next(model.parameters()).device
    ids = list(prompt.encode() + SEP)
    out = []
    for _ in range(max_new):
        x = torch.tensor([ids[-model.config.max_len:]], device=device)
        logits = model(x)[0, -1].float()
        if temperature > 0:
            token = torch.multinomial(torch.softmax(logits / temperature, -1), 1).item()
        else:
            token = logits.argmax().item()
        if token == END[0]:
            break
        ids.append(token)
        out.append(token)
    return bytes(out).decode(errors="replace")


def passes(program, command=SANDBOX, timeout=30):
    try:
        result = subprocess.run(command, input=program.encode(), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False
    if result.returncode == 125:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return result.returncode == 0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--ckpt", required=True)
    p.add_argument("--tasks", required=True)
    p.add_argument("--samples", type=int, default=1)
    args = p.parse_args(argv)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    state = torch.load(args.ckpt, map_location=device, weights_only=True)
    model = Model(Config(**state["config"])).to(device).eval()
    model.load_state_dict(state["model"])
    tasks = [json.loads(line) for line in Path(args.tasks).read_text().splitlines() if line.strip()]
    solved = 0
    for task in tasks:
        for i in range(args.samples):
            code = generate(model, task["prompt"], temperature=0.0 if i == 0 else 0.7)
            done = '\nraise SystemExit(0)\n'
            guard = "\nimport sys\n"
            if passes(task["prompt"] + code + guard + task["tests"] + done):
                solved += 1
                break
    print(f"solved {solved}/{len(tasks)}")


if __name__ == "__main__":
    main()
