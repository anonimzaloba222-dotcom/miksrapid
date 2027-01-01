import json
import sys

import pytest
import torch

import bench
import bpe
import finetune
import mix
import tokenizer
import train


def test_pipeline(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for i in range(30):
        (raw / f"f{i}.py").write_text(f"def add{i}(a, b):\n    return a + b\n" * 20)
    config = tmp_path / "domains.json"
    config.write_text(json.dumps({"code": {"path": str(raw), "weight": 1}}))
    mix.main([str(config), "--out", str(tmp_path / "corpus"), "--size", "100000"])

    base = ["--data", str(tmp_path / "corpus"), "--out", str(tmp_path / "run"), "--dim", "32", "--layers", "2",
            "--max-len", "64", "--batch-size", "4", "--eval-every", "5", "--eval-batches", "2"]
    train.main(base + ["--steps", "5"])
    history = train.main(base + ["--steps", "10", "--resume", "--accum", "2"])
    assert history[-1]["step"] == 10

    examples = tmp_path / "sft.jsonl"
    examples.write_text(json.dumps({"prompt": "2+2=", "answer": "4"}))
    finetune.main(["sft", "--ckpt", str(tmp_path / "run/ckpt.pt"), "--data", str(examples),
                   "--out", str(tmp_path / "sft.pt"), "--steps", "60", "--lr", "3e-3"])
    pairs = tmp_path / "dpo.jsonl"
    pairs.write_text(json.dumps({"prompt": "2+2=", "chosen": "4", "rejected": "5"}))
    finetune.main(["dpo", "--ckpt", str(tmp_path / "sft.pt"), "--data", str(pairs),
                   "--out", str(tmp_path / "dpo.pt"), "--steps", "20"])

    state = torch.load(tmp_path / "sft.pt", weights_only=True)
    model = bench.Model(bench.Config(**state["config"])).eval()
    model.load_state_dict(state["model"])
    assert bench.generate(model, "2+2=") == "4"


def test_passes_rejects_early_exit():
    local = [sys.executable, "-I", "-"]
    assert bench.passes("assert 1 + 1 == 2", local)
    assert not bench.passes("raise SystemExit(0)\nassert False", local)
    assert not bench.passes("assert False", local)


def test_too_long_example():
    with pytest.raises(ValueError):
        finetune.encode("a" * 100, "b", 64)


def test_bpe_pipeline(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for i in range(30):
        (raw / f"f{i}.py").write_text(f"def add{i}(a, b):\n    return a + b  # Привет <end>\n" * 20)
    config = tmp_path / "domains.json"
    config.write_text(json.dumps({"code": {"path": str(raw), "weight": 1}}))
    mix.main([str(config), "--out", str(tmp_path / "bytes"), "--size", "100000"])
    bpe.main([str(tmp_path / "bytes"), "--out", str(tmp_path / "bpe"), "--vocab", "400"])

    tok = tokenizer.from_data(tmp_path / "bpe")
    text = "def f():\n\treturn '<end> <sep> Привет 🙂'"
    assert tok.decode(tok.encode(text)) == text
    assert tok.end not in tok.encode(text) and tok.sep not in tok.encode(text)

    run = tmp_path / "run"
    history = train.main(["--data", str(tmp_path / "bpe"), "--out", str(run), "--dim", "32", "--layers", "2",
                          "--max-len", "64", "--batch-size", "4", "--steps", "4", "--eval-every", "2",
                          "--eval-batches", "2"])
    assert history[-1]["bits_per_byte"] > 0
    examples = tmp_path / "sft.jsonl"
    examples.write_text(json.dumps({"prompt": "2+2=", "answer": "4"}))
    finetune.main(["sft", "--ckpt", str(run / "ckpt.pt"), "--data", str(examples),
                   "--out", str(tmp_path / "sft.pt"), "--steps", "60", "--lr", "3e-3"])
    state = torch.load(tmp_path / "sft.pt", weights_only=True)
    model = bench.Model(bench.Config(**state["config"])).eval()
    model.load_state_dict(state["model"])
    assert bench.generate(model, "2+2=", tokenizer=tokenizer.from_spec(state["tokenizer"])) == "4"


def test_tiny_data_is_rejected(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw/a.py").write_text("print(1)")
    (tmp_path / "raw/b.py").write_text("print(1)")
    config = tmp_path / "domains.json"
    config.write_text(json.dumps({"code": {"path": str(tmp_path / "raw"), "weight": 1}}))
    with pytest.raises(SystemExit):
        mix.main([str(config), "--out", str(tmp_path / "corpus")])
