from dataclasses import dataclass

import torch
import torch.nn.functional as F
from torch import nn


@dataclass
class Config:
    vocab_size: int = 256
    dim: int = 128
    layers: int = 4
    heads: int = 4
    kv_heads: int = 2
    max_len: int = 128
    arch: str = "modern"


class RMSNorm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.rms_norm(x, (x.size(-1),), self.weight, 1e-5)


def rotary(x, base=10000.0):
    t, d = x.size(-2), x.size(-1)
    inv = base ** (-torch.arange(0, d, 2, device=x.device).float() / d)
    ang = torch.outer(torch.arange(t, device=x.device).float(), inv)
    cos, sin = ang.cos().to(x.dtype), ang.sin().to(x.dtype)
    a, b = x[..., 0::2], x[..., 1::2]
    return torch.stack((a * cos - b * sin, a * sin + b * cos), -1).flatten(-2)


class Attention(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.modern = c.arch == "modern"
        self.heads = c.heads
        self.kv_heads = c.kv_heads if self.modern else c.heads
        self.hd = c.dim // c.heads
        self.q = nn.Linear(c.dim, c.heads * self.hd, bias=False)
        self.k = nn.Linear(c.dim, self.kv_heads * self.hd, bias=False)
        self.v = nn.Linear(c.dim, self.kv_heads * self.hd, bias=False)
        self.out = nn.Linear(c.dim, c.dim, bias=False)
        if self.modern:
            self.qn, self.kn = RMSNorm(self.hd), RMSNorm(self.hd)

    def forward(self, x):
        b, t, d = x.shape
        q, k, v = (f(x).view(b, t, -1, self.hd).transpose(1, 2) for f in (self.q, self.k, self.v))
        if self.modern:
            q, k = rotary(self.qn(q)), rotary(self.kn(k))
            rep = self.heads // self.kv_heads
            k, v = k.repeat_interleave(rep, 1), v.repeat_interleave(rep, 1)
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        return self.out(y.transpose(1, 2).reshape(b, t, d))


class FeedForward(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.modern = c.arch == "modern"
        if self.modern:
            hidden = 64 * ((int(c.dim * 8 / 3) + 63) // 64)
            self.gate = nn.Linear(c.dim, hidden, bias=False)
        else:
            hidden = 4 * c.dim
        self.up = nn.Linear(c.dim, hidden, bias=False)
        self.down = nn.Linear(hidden, c.dim, bias=False)

    def forward(self, x):
        if self.modern:
            return self.down(F.silu(self.gate(x)) * self.up(x))
        return self.down(F.gelu(self.up(x)))


class Block(nn.Module):
    def __init__(self, c):
        super().__init__()
        norm = RMSNorm if c.arch == "modern" else nn.LayerNorm
        self.n1, self.n2 = norm(c.dim), norm(c.dim)
        self.attn, self.ff = Attention(c), FeedForward(c)

    def forward(self, x):
        x = x + self.attn(self.n1(x))
        return x + self.ff(self.n2(x))


class Model(nn.Module):
    def __init__(self, c):
        super().__init__()
        assert c.dim % c.heads == 0 and c.heads % c.kv_heads == 0
        self.config = c
        self.embed = nn.Embedding(c.vocab_size, c.dim)
        self.pos = None if c.arch == "modern" else nn.Embedding(c.max_len, c.dim)
        self.blocks = nn.ModuleList(Block(c) for _ in range(c.layers))
        self.norm = (RMSNorm if c.arch == "modern" else nn.LayerNorm)(c.dim)
        self.head = nn.Linear(c.dim, c.vocab_size, bias=False)
        self.head.weight = self.embed.weight
        self.apply(self._init)
        for name, p in self.named_parameters():
            if name.endswith(("out.weight", "down.weight")):
                nn.init.normal_(p, 0, 0.02 / (2 * c.layers) ** 0.5)

    def _init(self, m):
        if isinstance(m, (nn.Linear, nn.Embedding)):
            nn.init.normal_(m.weight, 0, 0.02)
            if getattr(m, "bias", None) is not None:
                nn.init.zeros_(m.bias)

    def forward(self, idx):
        x = self.embed(idx)
        if self.pos is not None:
            x = x + self.pos(torch.arange(idx.size(1), device=idx.device))
        for block in self.blocks:
            x = block(x)
        return self.head(self.norm(x))
