import torch


def orthogonalize(g, steps=5):
    a, b, c = 3.4445, -4.7750, 2.0315
    x = g.float()
    tall = x.size(0) > x.size(1)
    if tall:
        x = x.T
    x = x / (x.norm() + 1e-7)
    for _ in range(steps):
        s = x @ x.T
        x = a * x + (b * s + c * s @ s) @ x
    return x.T if tall else x


class Muon(torch.optim.Optimizer):
    def __init__(self, params, lr=0.02, momentum=0.95, weight_decay=0.01):
        super().__init__(params, dict(lr=lr, momentum=momentum, weight_decay=weight_decay, blocks=1))

    @torch.no_grad()
    def step(self, closure=None):
        loss = closure() if closure is not None else None
        for group in self.param_groups:
            m = group["momentum"]
            for p in group["params"]:
                if p.grad is None:
                    continue
                state = self.state[p]
                if "buf" not in state:
                    state["buf"] = torch.zeros_like(p)
                buf = state["buf"]
                buf.lerp_(p.grad, 1 - m)
                parts = p.grad.lerp(buf, m).chunk(group["blocks"])
                update = torch.cat([orthogonalize(g) for g in parts])
                scale = max(1.0, parts[0].size(0) / parts[0].size(1)) ** 0.5
                p.mul_(1 - group["lr"] * group["weight_decay"])
                p.add_(update.to(p.dtype), alpha=-group["lr"] * scale)
        return loss


class Combined:
    def __init__(self, optimizers):
        self.optimizers = optimizers
        self.param_groups = [g for o in optimizers for g in o.param_groups]
        for g in self.param_groups:
            g["base_lr"] = g["lr"]

    def set_lr(self, factor):
        for g in self.param_groups:
            g["lr"] = g["base_lr"] * factor

    def step(self):
        for o in self.optimizers:
            o.step()

    def zero_grad(self):
        for o in self.optimizers:
            o.zero_grad(set_to_none=True)

    def state_dict(self):
        return [o.state_dict() for o in self.optimizers]

    def load_state_dict(self, states):
        for o, s in zip(self.optimizers, states):
            o.load_state_dict(s)
        self.param_groups = [g for o in self.optimizers for g in o.param_groups]


def build_optimizer(model, name, lr=3e-3, muon_lr=0.02, weight_decay=0.1, per_head=False):
    muon, decay, plain = {}, [], []
    for pname, p in model.named_parameters():
        if p.ndim < 2:
            plain.append(p)
        elif name == "muon" and not pname.startswith(("embed", "pos", "head")):
            blocks = 1
            if per_head and pname.endswith(("attn.q.weight", "attn.k.weight", "attn.v.weight")):
                blocks = p.size(0) // (model.config.dim // model.config.heads)
            muon.setdefault(blocks, []).append(p)
        else:
            decay.append(p)
    adam = torch.optim.AdamW(
        [{"params": decay, "weight_decay": weight_decay}, {"params": plain, "weight_decay": 0.0}],
        lr=lr, betas=(0.9, 0.95), fused=torch.cuda.is_available())
    optimizers = [adam]
    if muon:
        groups = [{"params": params, "blocks": blocks} for blocks, params in sorted(muon.items())]
        optimizers.append(Muon(groups, lr=muon_lr, weight_decay=0.01))
    return Combined(optimizers)
