"""Direct monthly forecast with a small LSTM and learned temporal attention."""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import torch
from torch import nn


@dataclass(frozen=True)
class LSTMSettings:
    """Training options; half_life is measured in monthly training examples."""

    hidden: int = 8
    lr: float = 0.008
    decay: float = 0.01
    max_epochs: int = 40
    patience: int = 7
    half_life: float | None = None
    dropout: float = 0.0

    def __post_init__(self):
        for value in (self.hidden, self.max_epochs, self.patience):
            if not isinstance(value, int) or value < 1:
                raise ValueError("hidden, max_epochs and patience must be positive integers")
        if not math.isfinite(self.lr) or self.lr <= 0 or not math.isfinite(self.decay) or self.decay < 0:
            raise ValueError("lr must be positive and decay nonnegative, both finite")
        if self.half_life is not None and (not math.isfinite(self.half_life) or self.half_life <= 0):
            raise ValueError("half_life must be a positive finite number of months")
        if not 0 <= self.dropout < 1:
            raise ValueError("dropout must be in [0, 1)")


class AttentionLSTM(nn.Module):
    def __init__(self, features, hidden=8, dropout=0.0):
        super().__init__()
        self.lstm = nn.LSTM(features, hidden, batch_first=True)
        self.attention = nn.Linear(hidden, 1, bias=False)
        self.output = nn.Linear(hidden, 1)
        self.dropout = nn.Dropout(dropout)

    def forward(self, inputs):
        states, _ = self.lstm(inputs)
        weights = torch.softmax(self.attention(states), dim=1)
        context = (states * weights).sum(dim=1)
        return self.output(self.dropout(context)).squeeze(-1)


def _scale(x, y, other_x):
    # Only the training block fits the scaler. Use a unit scale for constants.
    mean_x, std_x = x.mean(axis=(0, 1)), x.std(axis=(0, 1))
    std_x = np.where(std_x < 1e-6, 1.0, std_x)
    mean_y, std_y = float(y.mean()), float(y.std())
    if std_y < 1e-6:
        std_y = 1.0
    return (x - mean_x) / std_x, (y - mean_y) / std_y, (other_x - mean_x) / std_x, mean_y, std_y


def _train(x, y, x_check, y_check, epochs, seed, device, config):
    torch.manual_seed(seed)
    model = AttentionLSTM(x.shape[-1], config.hidden, config.dropout).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=config.lr, weight_decay=config.decay)

    def tensor(array):
        return torch.as_tensor(array, dtype=torch.float32, device=device)

    x, y, x_check = tensor(x), tensor(y), tensor(x_check)
    if y_check is not None:
        y_check = tensor(y_check)
    weights = None
    if config.half_life is not None:
        age_months = np.arange(len(y) - 1, -1, -1)
        relative_weight = np.exp2(-age_months / config.half_life)
        weights = tensor(relative_weight / relative_weight.sum())
    best_epoch, best_loss, best_train = 0, float("inf"), None
    for epoch in range(1, epochs + 1):
        model.train()
        optimizer.zero_grad()
        estimate = model(x)
        if weights is None:
            training_loss = nn.functional.smooth_l1_loss(estimate, y)
        else:
            by_month = nn.functional.smooth_l1_loss(estimate, y, reduction="none")
            training_loss = (by_month * weights).sum()
        training_loss.backward()
        optimizer.step()
        if y_check is not None:
            model.eval()
            with torch.no_grad():
                loss = (model(x_check) - y_check).abs().mean().item()
                if loss < best_loss - 1e-5:
                    best_epoch, best_loss = epoch, loss
                    best_train = (model(x) - y).abs().mean().item()
                elif epoch - best_epoch >= config.patience:
                    break
    model.eval()
    with torch.no_grad():
        predictions = model(x_check).cpu().numpy()
    return predictions, best_epoch, best_loss, best_train, epoch


def fit_predict(train_windows, train_targets, predict_windows, seed=27, device="cpu", validation_gap=0,
                *, config=None):
    """Select epochs on a chronological tail, then refit all origin-available labels.

    Pass horizon-1 as validation_gap for contiguous monthly direct-horizon
    examples to purge labels unavailable at the first validation origin.
    Input and output refer to the caller's target units, before internal scaling.
    If half_life is set, a training example one half-life older receives half
    the loss weight. Validation and diagnostics use unweighted absolute errors.
    """
    if config is None:
        config = LSTMSettings()
    if device not in ("cpu", "mps"):
        raise ValueError("device must be 'cpu' or 'mps'")
    if device == "mps" and not torch.backends.mps.is_available():
        raise RuntimeError("MPS is unavailable; choose device='cpu' for the PyTorch CPU backend.")
    if device == "cpu" and torch.get_num_threads() != 1:
        torch.set_num_threads(1)  # Small full-batch matrix operations.
    if not isinstance(validation_gap, int) or validation_gap < 0:
        raise ValueError("validation_gap must be a nonnegative integer")
    x, y, future = (np.asarray(a, dtype=np.float32) for a in (train_windows, train_targets, predict_windows))
    if x.ndim != 3 or y.shape != (len(x),) or future.ndim != 3 or future.shape[1:] != x.shape[1:]:
        raise ValueError("Expected train and prediction windows [rows,time,features], with one target per train row.")
    if not all(np.isfinite(a).all() for a in (x, y, future)):
        raise ValueError("Input features and targets must be finite.")
    val_size = min(8, max(4, len(y) // 5))
    start_val = len(y) - val_size
    end_fit = start_val - validation_gap
    if end_fit < 8:
        raise ValueError("Too few chronological training examples before validation and horizon purge.")

    x_fit, y_fit, x_val, mean_y, std_y = _scale(x[:end_fit], y[:end_fit], x[start_val:])
    _, best, loss, fit_loss, tried = _train(
        x_fit, y_fit, x_val, (y[start_val:] - mean_y) / std_y, config.max_epochs, seed, device, config)
    if best < 1 or not np.isfinite(loss):
        raise ArithmeticError("Validation produced no finite loss.")
    x_full, y_full, x_predict, mean_full, std_full = _scale(x, y, future)
    forecast, *_ = _train(x_full, y_full, x_predict, None, best, seed, device, config)
    diagnostics = {
        "device": device, "inner_train_rows": end_fit, "validation_rows": val_size,
        "validation_gap": validation_gap, "best_epoch": best, "epochs_tried": tried,
        "refit_rows": len(y), "train_mae": fit_loss * std_y, "validation_mae": loss * std_y,
        "validation_zero_mae": float(np.abs(y[start_val:]).mean()),
    }
    return forecast * std_full + mean_full, diagnostics
