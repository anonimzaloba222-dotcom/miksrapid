import gzip
import json

import collect

GOOD = ("The river rises in the mountains and flows north. Farmers along its banks grow wheat and barley. "
        "Every spring the water floods the fields. People have built dams to control it. "
        "Write to me at someone@example.com for the full story of the valley.")


def test_prose_filters_dedup_and_masking(tmp_path):
    path = tmp_path / "web.jsonl.gz"
    rows = [{"text": GOOD}, {"text": GOOD.upper()}, {"text": "buy now " * 100}, {"text": "short"}, {"no": 1}]
    with gzip.open(path, "wt") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows) + "broken\n")
    stats = collect.main([str(path), "--kind", "prose", "--out", str(tmp_path / "web")])
    assert stats == {"kept": 1, "duplicate": 1, "low_quality": 2, "no_text": 1}
    text = next((tmp_path / "web").iterdir()).read_text()
    assert "<email>" in text and "@example.com" not in text


def test_code_license_syntax_and_benchmark_exclusion(tmp_path):
    rows = [{"content": "def f():\n    return 1\n", "license": "MIT", "language": "Python"},
            {"content": "def broken(:\n", "license": "mit", "language": "python"},
            {"content": "x = 1\n", "license": "proprietary", "language": "python"},
            {"content": "def has_close_elements(numbers):\n    pass\n", "license": "mit", "language": "python"}]
    path = tmp_path / "code.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "ban.txt").write_text("def has_close_elements(\n")
    stats = collect.main([str(path), "--kind", "code", "--out", str(tmp_path / "code"),
                          "--exclude", str(tmp_path / "ban.txt")])
    assert stats == {"kept": 1, "low_quality": 1, "license": 1, "benchmark_leak": 1}
