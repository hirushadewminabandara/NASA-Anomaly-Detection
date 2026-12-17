"""Scaffold model architectures (torch optional; D3).

Three small device-aware models:
- ``build_real_bogus_cnn``  - ConvNeXt-style CNN (depthwise-separable inverted
  bottleneck blocks, LayerNorm, GELU, residual connections);
- ``build_anomaly_autoencoder`` - MLP encoder/decoder with a latent bottleneck;
- ``build_vetting_mlp``     - small MLP vetting classifier.

torch is an OPTIONAL ``train`` extra. Every builder calls ``_require_torch()``
which raises an explicit, actionable error when torch is absent - never a
silent failure. The pure-python ``*_spec`` helpers describe the architecture
without torch so config/spec tests run without the extra.

These are scaffold-sized (fast synthetic smoke runs), NOT calibrated or tuned
for survey-grade performance (TODO note 3).
"""
from __future__ import annotations

from typing import Any


def _require_torch():
    try:
        import torch  # noqa: F401
        return torch
    except ImportError as exc:  # pragma: no cover - exercised only w/o torch
        raise ImportError(
            "torch is required for model construction/training but is not "
            "installed. Install the optional extra: uv sync --extra train "
            "(torch is deliberately not a default dependency)."
        ) from exc


def resolve_device(requested: str = "auto") -> str:
    """Map 'auto' to the best available device (cuda > mps > cpu)."""
    torch = None
    try:
        import torch as _t  # noqa: F401
        torch = _t
    except ImportError:
        torch = None
    if requested != "auto":
        return requested
    if torch is None:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


# --- pure-python architecture specs (no torch) -----------------------------

def real_bogus_spec(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "convnext_style",
        "in_channels": int(cfg.get("in_channels", 1)),
        "width": int(cfg.get("width", 32)),
        "depth": int(cfg.get("depth", 4)),
        "num_classes": int(cfg.get("num_classes", 2)),
    }


def anomaly_autoencoder_spec(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "autoencoder",
        "in_dim": int(cfg.get("in_dim", 64)),
        "hidden": int(cfg.get("hidden", 16)),
        "latent": int(cfg.get("latent", 4)),
    }


def vetting_mlp_spec(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "mlp",
        "in_dim": int(cfg.get("in_dim", 16)),
        "hidden": int(cfg.get("hidden", 16)),
        "num_classes": int(cfg.get("num_classes", 3)),
    }


# --- torch model builders ---------------------------------------------------

def build_real_bogus_cnn(cfg: dict[str, Any], device: str = "cpu"):
    """Small ConvNeXt-style CNN: depthwise-separable inverted bottleneck blocks."""
    torch = _require_torch()
    import torch.nn as nn
    import torch.nn.functional as F  # noqa: F401  (kept for clarity)

    spec = real_bogus_spec(cfg)
    w, depth, cin, ncls = spec["width"], spec["depth"], spec["in_channels"], spec["num_classes"]

    class Block(nn.Module):
        def __init__(self, dim: int):
            super().__init__()
            mid = 4 * dim
            self.norm = nn.LayerNorm(dim)
            self.expand = nn.Linear(dim, mid)
            self.depthwise = nn.Conv1d(mid, mid, kernel_size=7, padding=3, groups=mid)
            self.project = nn.Linear(mid, dim)
            self.act = nn.GELU()

        def forward(self, x):  # x: [B, C, H, W] -> treat H*W as sequence
            b, c, h, wd = x.shape
            seq = x.flatten(2).transpose(1, 2)          # [B, H*W, C]
            y = self.norm(seq)
            y = self.expand(y)                            # [B, L, 4C]
            y = y.transpose(1, 2)                         # [B, 4C, L]
            y = self.depthwise(y)
            y = y.transpose(1, 2)                         # [B, L, 4C]
            y = self.project(self.act(y))                 # [B, L, C]
            y = self.act(y)
            return x + y.transpose(1, 2).reshape(b, c, h, wd)  # residual

    class RealBogusCNN(nn.Module):
        def __init__(self):
            super().__init__()
            self.stem = nn.Conv2d(cin, w, kernel_size=4, stride=4)
            self.blocks = nn.Sequential(*[Block(w) for _ in range(depth)])
            self.norm = nn.LayerNorm(w)
            self.head = nn.Linear(w, ncls)

        def forward(self, x):
            x = self.stem(x)
            x = self.blocks(x)
            x = x.mean(dim=(2, 3))                        # global pool [B, C]
            x = self.norm(x)
            return self.head(x)

    model = RealBogusCNN().to(device)
    return model


def build_anomaly_autoencoder(cfg: dict[str, Any], device: str = "cpu"):
    """MLP autoencoder with a latent bottleneck (reconstruction anomaly score)."""
    torch = _require_torch()
    import torch.nn as nn

    spec = anomaly_autoencoder_spec(cfg)
    in_dim, hidden, latent = spec["in_dim"], spec["hidden"], spec["latent"]

    class Autoencoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.encoder = nn.Sequential(
                nn.Linear(in_dim, hidden), nn.GELU(), nn.Linear(hidden, latent),
            )
            self.decoder = nn.Sequential(
                nn.Linear(latent, hidden), nn.GELU(), nn.Linear(hidden, in_dim),
            )

        def forward(self, x):
            z = self.encoder(x)
            return self.decoder(z), z

        def reconstruct(self, x):
            return self.forward(x)[0]

    return Autoencoder().to(device)


def build_vetting_mlp(cfg: dict[str, Any], device: str = "cpu"):
    """Small MLP vetting classifier."""
    torch = _require_torch()
    import torch.nn as nn

    spec = vetting_mlp_spec(cfg)
    in_dim, hidden, ncls = spec["in_dim"], spec["hidden"], spec["num_classes"]

    class VettingMLP(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(in_dim, hidden), nn.GELU(),
                nn.Linear(hidden, hidden), nn.GELU(),
                nn.Linear(hidden, ncls),
            )

        def forward(self, x):
            return self.net(x)

    return VettingMLP().to(device)