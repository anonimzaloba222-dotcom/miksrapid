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
    experts: int = 8
    top_k: int = 2
    window: int = 32


class RMSNorm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.rms_norm(x, (x.size(-1),), self.weight, 1e-5)


def rotary(x, offset=0, base=10000.0):
    t, d = x.size(-2), x.size(-1)
    inv = base ** (-torch.arange(0, d, 2, device=x.device).float() / d)
    ang = torch.outer(torch.arange(offset, offset + t, device=x.device).float(), inv)
    cos, sin = ang.cos().to(x.dtype), ang.sin().to(x.dtype)
    a, b = x[..., 0::2], x[..., 1::2]
    return torch.stack((a * cos - b * sin, a * sin + b * cos), -1).flatten(-2)


class Attention(nn.Module):
    def __init__(self, c, window=None):
        super().__init__()
        self.modern = c.arch != "gpt2"
        self.window = window
        self.heads = c.heads
        self.kv_heads = c.kv_heads if self.modern else c.heads
        self.hd = c.dim // c.heads
        self.q = nn.Linear(c.dim, c.heads * self.hd, bias=False)
        self.k = nn.Linear(c.dim, self.kv_heads * self.hd, bias=False)
        self.v = nn.Linear(c.dim, self.kv_heads * self.hd, bias=False)
        self.out = nn.Linear(c.dim, c.dim, bias=False)
        if self.modern:
            self.qn, self.kn = RMSNorm(self.hd), RMSNorm(self.hd)
        self.sink = nn.Parameter(torch.zeros(c.heads)) if c.arch == "oss" else None

    def forward(self, x, cache=None):
        b, t, d = x.shape
        q, k, v = (f(x).view(b, t, -1, self.hd).transpose(1, 2) for f in (self.q, self.k, self.v))
        past = 0
        if self.modern:
            past = cache[0].size(2) if cache else 0
            q, k = rotary(self.qn(q), past), rotary(self.kn(k), past)
        if cache is not None:
            if past and t != 1:
                raise ValueError("after the prompt the cache accepts one token at a time")
            if past:
                k, v = torch.cat((cache[0], k), 2), torch.cat((cache[1], v), 2)
            cache[:] = [k, v]
        if self.modern:
            rep = self.heads // self.kv_heads
            k, v = k.repeat_interleave(rep, 1), v.repeat_interleave(rep, 1)
        if self.sink is None:
            y = F.scaled_dot_product_attention(q, k, v, is_causal=not past)
        else:
            y = F.scaled_dot_product_attention(F.pad(q, (0, 0)), F.pad(k, (0, 0, 1, 0)), F.pad(v, (0, 0, 1, 0)),
                                               attn_mask=self._mask(t, q))
        return self.out(y.transpose(1, 2).reshape(b, t, d))

    def _mask(self, t, like):
        i = torch.arange(t, device=like.device)
        distance = i[:, None] - i[None, :]
        allowed = distance >= 0
        if self.window:
            allowed &= distance < self.window
        mask = torch.zeros(t, t, dtype=like.dtype, device=like.device).masked_fill(~allowed, float("-inf"))
        sink = self.sink.to(like.dtype).view(-1, 1, 1).expand(-1, t, 1)
        return torch.cat((sink, mask.expand(self.heads, t, t)), -1)


class FeedForward(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.modern = c.arch != "gpt2"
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


class Expert(nn.Module):
    def __init__(self, dim, hidden):
        super().__init__()
        self.gate = nn.Linear(dim, hidden, bias=False)
        self.up = nn.Linear(dim, hidden, bias=False)
        self.down = nn.Linear(hidden, dim, bias=False)

    def forward(self, x):
        return self.down(F.silu(self.gate(x)) * self.up(x))


class MoE(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.top_k = c.top_k
        self.router = nn.Linear(c.dim, c.experts, bias=False)
        hidden = 64 * ((int(c.dim * 8 / 3 / c.top_k) + 63) // 64)
        self.experts = nn.ModuleList(Expert(c.dim, hidden) for _ in range(c.experts))

    def forward(self, x):
        flat = x.reshape(-1, x.size(-1))
        scores, chosen = self.router(flat).topk(self.top_k, -1)
        weights = scores.float().softmax(-1).to(flat.dtype)
        out = torch.zeros_like(flat)
        for n, expert in enumerate(self.experts):
            rows, slot = (chosen == n).nonzero(as_tuple=True)
            out = out.index_add(0, rows, (expert(flat[rows]) * weights[rows, slot, None]).to(out.dtype))
        return out.view_as(x)


class Block(nn.Module):
    def __init__(self, c, index=0):
        super().__init__()
        norm = nn.LayerNorm if c.arch == "gpt2" else RMSNorm
        self.n1, self.n2 = norm(c.dim), norm(c.dim)
        oss = c.arch == "oss"
        self.attn = Attention(c, window=c.window if oss and index % 2 == 0 else None)
        self.ff = MoE(c) if oss else FeedForward(c)

    def forward(self, x, cache=None):
        x = x + self.attn(self.n1(x), cache)
        return x + self.ff(self.n2(x))


class Model(nn.Module):
    def __init__(self, c):
        super().__init__()
        assert c.dim % c.heads == 0 and c.heads % c.kv_heads == 0
        assert 1 <= c.top_k <= c.experts
        self.config = c
        self.embed = nn.Embedding(c.vocab_size, c.dim)
        self.pos = None if c.arch != "gpt2" else nn.Embedding(c.max_len, c.dim)
        self.blocks = nn.ModuleList(Block(c, i) for i in range(c.layers))
        self.norm = (nn.LayerNorm if c.arch == "gpt2" else RMSNorm)(c.dim)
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

    def forward(self, idx, cache=None):
        x = self.embed(idx)
        if self.pos is not None:
            x = x + self.pos(torch.arange(idx.size(1), device=idx.device))
        if cache is not None:
            if self.config.arch != "modern":
                raise ValueError("the cache is implemented only for arch=modern")
            if not cache:
                cache.extend([] for _ in self.blocks)
        for i, block in enumerate(self.blocks):
            x = block(x, None if cache is None else cache[i])
        return self.head(self.norm(x))
