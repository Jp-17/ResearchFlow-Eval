from __future__ import annotations

import torch
from torch import nn


class UnitSetDecoder(nn.Module):
    def __init__(
        self,
        window: int,
        behavior_dim: int,
        hidden_dim: int = 96,
        n_heads: int = 4,
        identity_mode: str = "context",
        identity_scale: float = 0.05,
        max_units: int = 256,
    ) -> None:
        super().__init__()
        self.window = window
        self.behavior_dim = behavior_dim
        self.hidden_dim = hidden_dim
        self.identity_mode = identity_mode
        self.identity_scale = identity_scale
        self.id_phi = nn.Sequential(nn.Linear(window, hidden_dim), nn.GELU(), nn.Linear(hidden_dim, window))
        self.read_in = nn.Sequential(nn.Linear(window, hidden_dim), nn.GELU(), nn.LayerNorm(hidden_dim))
        self.absolute_pe = nn.Parameter(torch.zeros(max_units, window))
        nn.init.normal_(self.absolute_pe, std=0.02)
        self.queries = nn.Parameter(torch.randn(behavior_dim, hidden_dim) * 0.02)
        self.attn = nn.MultiheadAttention(hidden_dim, n_heads, batch_first=True)
        self.ff = nn.Sequential(nn.LayerNorm(hidden_dim), nn.Linear(hidden_dim, hidden_dim * 2), nn.GELU(), nn.Linear(hidden_dim * 2, hidden_dim))
        self.out = nn.Linear(hidden_dim, 1)

    def infer_identity(self, calibration: torch.Tensor) -> torch.Tensor:
        # calibration: batch, units, shots, window
        if self.identity_mode == "none":
            return torch.zeros(calibration.shape[0], calibration.shape[1], self.window, device=calibration.device, dtype=calibration.dtype)
        if self.identity_mode == "absolute":
            return self.absolute_pe[: calibration.shape[1]][None].expand(calibration.shape[0], -1, -1)
        b, n, m, w = calibration.shape
        encoded = self.id_phi(calibration.reshape(b * n * m, w)).reshape(b, n, m, w)
        return encoded.mean(dim=2)

    def forward(self, x: torch.Tensor, calibration: torch.Tensor) -> torch.Tensor:
        # x: batch, units, window. calibration: batch, units, shots, window.
        identity = self.infer_identity(calibration)
        z = x + self.identity_scale * identity
        tokens = self.read_in(z)
        q = self.queries[None].expand(x.shape[0], -1, -1)
        attn_out, _ = self.attn(q, tokens, tokens, need_weights=False)
        h = attn_out + self.ff(attn_out)
        return self.out(h).squeeze(-1)


class GRUBaseline(nn.Module):
    def __init__(self, n_units: int, behavior_dim: int, hidden_dim: int = 96) -> None:
        super().__init__()
        self.gru = nn.GRU(input_size=n_units, hidden_size=hidden_dim, batch_first=True)
        self.out = nn.Linear(hidden_dim, behavior_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: batch, units, window
        seq = x.transpose(1, 2)
        y, _ = self.gru(seq)
        return self.out(y[:, -1])
