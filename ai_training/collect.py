import argparse
import ast
import gzip
import hashlib
import json
import re
import warnings
from pathlib import Path

LICENSES = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "cc0-1.0", "unlicense", "cc-by-4.0"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<![\w.])\+\d[\d ()-]{8,}\d(?!\w)")


def records(path):
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    name = path.name[:-3] if path.suffix == ".gz" else path.name
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        if not name.endswith(".jsonl"):
            yield {"text": f.read()}
            return
        for line in f:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def clean_prose(text):
    text = text.replace("\r\n", "\n").strip()
    words = text.split()
    if len(words) < 30:
        return None
    if sum(c.isalpha() or c.isspace() for c in text) / len(text) < 0.75:
        return None
    lines = [s for s in text.split("\n") if s.strip()]
    if len(set(lines)) / len(lines) < 0.7 or len(set(words)) / len(words) < 0.2:
        return None
    sentences = [s for s in re.split(r"[.!?…]+(?:\s|$)", text) if s.strip()]
    if not 4 <= len(words) / len(sentences) <= 60:
        return None
    return text


def clean_code(text, language):
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    if not text.strip() or len(text) > 200_000 or max(map(len, lines)) > 1000:
        return None
    if language == "python":
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return None
    return text


def fingerprint(text):
    normal = re.sub(r"\s+", " ", re.sub(r"\d+", "0", text.lower())).strip()
    return hashlib.blake2b(normal.encode(errors="replace"), digest_size=8).digest()


def collect(paths, kind, seen, banned=(), allow_unlicensed=False, stats=None):
    stats = {} if stats is None else stats

    def count(key):
        stats[key] = stats.get(key, 0) + 1

    for path in paths:
        for row in records(path):
            text = row.get("text") or row.get("content")
            if not isinstance(text, str):
                count("no_text")
                continue
            if kind == "code":
                license_name = str(row.get("license", "")).lower()
                if not allow_unlicensed and license_name not in LICENSES:
                    count("license")
                    continue
                language = str(row.get("language") or row.get("lang") or "").lower()
                if not language and str(path).removesuffix(".gz").endswith(".py"):
                    language = "python"
                text = clean_code(text, language)
            else:
                text = clean_prose(text)
            if text is None:
                count("low_quality")
                continue
            if any(b in text for b in banned):
                count("benchmark_leak")
                continue
            text = PHONE.sub("<phone>", EMAIL.sub("<email>", text))
            key = fingerprint(text)
            if key in seen:
                count("duplicate")
                continue
            seen.add(key)
            count("kept")
            yield text


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("inputs", nargs="+", help="dumps of open datasets: .jsonl, .jsonl.gz or plain files")
    p.add_argument("--kind", choices=["prose", "code"], required=True)
    p.add_argument("--out", required=True, help="domain folder for mix.py, for example raw/web")
    p.add_argument("--exclude", help="file with one benchmark prompt per line; documents containing one are dropped")
    p.add_argument("--allow-unlicensed", action="store_true", help="for your own code that has no license field")
    p.add_argument("--shard-docs", type=int, default=1)
    args = p.parse_args(argv)

    banned = []
    if args.exclude:
        banned = [s.strip() for s in Path(args.exclude).read_text().splitlines() if len(s.strip()) > 10]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stats, shard, written = {}, [], 0

    def flush():
        nonlocal written
        if shard:
            name = hashlib.sha256("".join(shard).encode(errors="replace")).hexdigest()[:16]
            (out / f"{name}.txt").write_text("\n\n".join(shard), errors="replace")
            written += 1
            shard.clear()

    for text in collect(args.inputs, args.kind, set(), banned, args.allow_unlicensed, stats):
        shard.append(text)
        if len(shard) >= args.shard_docs:
            flush()
    flush()
    print(f"files {written}  {stats}")
    return stats


if __name__ == "__main__":
    main()
