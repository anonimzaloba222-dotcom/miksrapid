import argparse
import json
import random
import shlex
import subprocess
from pathlib import Path


def build(prompts, principles, teacher, seed=0):
    rng = random.Random(seed)
    sft, dpo = [], []
    for prompt in prompts:
        principle = rng.choice(principles)
        draft = teacher(prompt)
        critique = teacher(f"CRITIQUE the answer against this principle: {principle}\n"
                           f"Request: {prompt}\nAnswer: {draft}")
        revised = teacher(f"REVISE the answer using the critique. Output only the new answer.\n"
                          f"Request: {prompt}\nAnswer: {draft}\nCritique: {critique}")
        if not revised:
            continue
        sft.append({"prompt": prompt, "answer": revised})
        if draft and draft != revised:
            dpo.append({"prompt": prompt, "chosen": revised, "rejected": draft})
    return sft, dpo


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--prompts", required=True, help="one request per line")
    p.add_argument("--principles", default=Path(__file__).with_name("principles.txt"))
    p.add_argument("--teacher", required=True,
                   help="command that reads a prompt on stdin and prints the answer of your own or an open model")
    p.add_argument("--sft", default="cai_sft.jsonl")
    p.add_argument("--dpo", default="cai_dpo.jsonl")
    args = p.parse_args(argv)
    command = shlex.split(args.teacher)

    def teacher(text):
        result = subprocess.run(command, input=text, capture_output=True, text=True, timeout=600, check=True)
        return result.stdout.strip()

    def lines(path):
        return [s.strip() for s in Path(path).read_text().splitlines() if s.strip()]

    sft, dpo = build(lines(args.prompts), lines(args.principles), teacher)
    for path, rows in ((args.sft, sft), (args.dpo, dpo)):
        Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"sft {len(sft)}  dpo {len(dpo)}")


if __name__ == "__main__":
    main()
