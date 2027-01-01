import json
import sys

import pytest
import torch

import bench
import bpe
import cai
import finetune
import mix
import research
import tokenizer
import train
import optim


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


def test_oss_model_is_causal_windowed_and_trains_every_expert():
    torch.manual_seed(0)
    config = bench.Config(arch="oss", dim=32, layers=2, max_len=32, window=4, experts=4)
    model = bench.Model(config).eval()
    x = torch.randint(0, 256, (2, 16))
    y = x.clone()
    y[:, -1] = (y[:, -1] + 1) % 256
    assert torch.allclose(model(x)[:, :-1], model(y)[:, :-1], atol=1e-5)
    assert not torch.allclose(model(x)[:, -1], model(y)[:, -1])

    attention = model.blocks[0].attn
    mask = attention._mask(8, torch.zeros(1))
    assert mask.shape == (4, 8, 9)
    assert torch.isinf(mask[0, 7, 1:5]).all() and torch.isfinite(mask[0, 7, 5:]).all()

    model(x).sum().backward()
    assert all(p.grad is not None for p in model.parameters())


def test_cai_writes_sft_and_dpo(tmp_path):
    def teacher(text):
        if text.startswith("REVISE"):
            return "better"
        return "too vague" if text.startswith("CRITIQUE") else "draft"

    sft, dpo = cai.build(["hi"], ["Be specific."], teacher)
    assert sft == [{"prompt": "hi", "answer": "better"}]
    assert dpo == [{"prompt": "hi", "chosen": "better", "rejected": "draft"}]


def test_time_budget_and_short_context(tmp_path):
    (tmp_path / "text.txt").write_text("hello world\n" * 2000)
    history = train.main(["--data", str(tmp_path / "corpus"), "--source", str(tmp_path / "text.txt"),
                          "--out", str(tmp_path / "run"), "--dim", "32", "--layers", "1", "--max-len", "64",
                          "--batch-size", "4", "--steps", "1000000", "--max-seconds", "0.5",
                          "--short-steps", "0.5", "--eval-batches", "1"])
    assert history[-1]["seconds"] >= 0.5 and history[-1]["step"] < 1000000


def test_verdict_needs_every_seed_to_win():
    assert research.verdict([2.0, 2.1], [1.8, 1.9])[1] == "keep"
    assert research.verdict([2.0, 2.1], [1.8, 2.05])[1] == "not proven"


def test_cache_matches_full_forward():
    torch.manual_seed(0)
    model = bench.Model(bench.Config(dim=32, layers=2, max_len=32)).eval()
    x = torch.randint(0, 256, (2, 12))
    cache = []
    steps = [model(x[:, :5], cache)] + [model(x[:, i:i + 1], cache) for i in range(5, 12)]
    assert torch.allclose(torch.cat(steps, 1), model(x), atol=1e-5)


def test_per_head_muon_and_ema(tmp_path):
    model = bench.Model(bench.Config(dim=32, layers=1))
    optimizer = optim.build_optimizer(model, "muon", per_head=True)
    assert sorted(g["blocks"] for g in optimizer.optimizers[1].param_groups) == [1, 2, 4]
    (tmp_path / "text.txt").write_text("hello world\n" * 2000)
    args = ["--data", str(tmp_path / "corpus"), "--source", str(tmp_path / "text.txt"), "--out", str(tmp_path / "run"),
            "--dim", "32", "--layers", "1", "--max-len", "64", "--batch-size", "4", "--eval-batches", "1",
            "--ema", "0.99", "--per-head-muon", "--eval-every", "5"]
    train.main(args + ["--steps", "5"])
    state = torch.load(tmp_path / "run/ckpt.pt", weights_only=True)
    assert not torch.equal(state["model"]["embed.weight"], state["raw_model"]["embed.weight"])
    assert train.main(args + ["--steps", "10", "--resume"])[-1]["step"] == 10
