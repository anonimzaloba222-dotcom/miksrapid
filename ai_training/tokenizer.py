from pathlib import Path

from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers


class Bytes:
    vocab_size, sep, end, dtype, spec = 256, 1, 0, "uint8", None

    def encode(self, text):
        return list(text.encode())

    def decode(self, ids):
        return bytes(ids).decode(errors="replace")


class BPE:
    end, sep, dtype = 0, 1, "uint16"

    def __init__(self, spec):
        self.spec = spec
        self.inner = Tokenizer.from_str(spec)
        self.inner.encode_special_tokens = True
        self.vocab_size = self.inner.get_vocab_size()

    def encode(self, text):
        return self.inner.encode(text).ids

    def decode(self, ids):
        return self.inner.decode(ids, skip_special_tokens=False)


def from_spec(spec):
    return BPE(spec) if spec else Bytes()


def from_data(folder):
    path = Path(folder) / "tokenizer.json"
    return from_spec(path.read_text() if path.exists() else None)


def train_bpe(texts, vocab_size):
    if not 258 <= vocab_size <= 65536:
        raise ValueError("vocab size must be between 258 and 65536")
    inner = Tokenizer(models.BPE())
    inner.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    inner.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(vocab_size=vocab_size, special_tokens=["<end>", "<sep>"],
                                  initial_alphabet=pre_tokenizers.ByteLevel.alphabet(), show_progress=False)
    inner.train_from_iterator(texts, trainer)
    return BPE(inner.to_str())
