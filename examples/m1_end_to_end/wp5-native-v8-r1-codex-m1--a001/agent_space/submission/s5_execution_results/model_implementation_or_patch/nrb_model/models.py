from __future__ import annotations

import math

import torch
from torch import nn


class CalibratedSetDecoder(nn.Module):
    def __init__(
        self,
        context: int,
        stat_dim: int,
        output_dim: int,
        width: int = 96,
        heads: int = 4,
        latents: int = 4,
        no_calibration: bool = False,
        mean_pool: bool = False,
    ):
        super().__init__()
        self.no_calibration = no_calibration
        self.mean_pool = mean_pool
        self.temporal = nn.Sequential(nn.Linear(context, width), nn.GELU(), nn.Linear(width, width))
        self.stats = nn.Sequential(nn.Linear(stat_dim, width), nn.GELU(), nn.Linear(width, width))
        enc_layer = nn.TransformerEncoderLayer(
            d_model=width,
            nhead=heads,
            dim_feedforward=width * 2,
            dropout=0.05,
            batch_first=True,
            activation="gelu",
        )
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers=1)
        self.queries = nn.Parameter(torch.randn(latents, width) / math.sqrt(width))
        self.cross = nn.MultiheadAttention(width, heads, dropout=0.0, batch_first=True)
        readin = width if mean_pool else latents * width
        self.readout = nn.Sequential(nn.LayerNorm(readin), nn.Linear(readin, width), nn.GELU(), nn.Linear(width, output_dim))

    def forward(self, x: torch.Tensor, stats: torch.Tensor, unit_mask: torch.Tensor) -> torch.Tensor:
        if self.no_calibration:
            stats = torch.zeros_like(stats)
        tok = self.temporal(x) + self.stats(stats)
        key_padding_mask = ~unit_mask.bool()
        tok = self.encoder(tok, src_key_padding_mask=key_padding_mask)
        if self.mean_pool:
            weights = unit_mask.float().unsqueeze(-1)
            pooled = (tok * weights).sum(dim=1) / weights.sum(dim=1).clamp_min(1.0)
            return self.readout(pooled)
        q = self.queries.unsqueeze(0).expand(x.shape[0], -1, -1)
        z, _ = self.cross(q, tok, tok, key_padding_mask=key_padding_mask, need_weights=False)
        return self.readout(z.flatten(1))


class FixedMLP(nn.Module):
    def __init__(self, context: int, max_units: int, output_dim: int, width: int = 256):
        super().__init__()
        self.context = context
        self.max_units = max_units
        self.net = nn.Sequential(
            nn.Linear(context * max_units, width),
            nn.GELU(),
            nn.Linear(width, width),
            nn.GELU(),
            nn.Linear(width, output_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, u, c = x.shape
        if u < self.max_units:
            pad = torch.zeros(b, self.max_units - u, c, dtype=x.dtype, device=x.device)
            x = torch.cat([x, pad], dim=1)
        elif u > self.max_units:
            x = x[:, : self.max_units]
        return self.net(x.flatten(1))

