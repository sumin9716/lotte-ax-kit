"""월별 생산 소표본용 제곱오차 그래디언트 부스팅."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class TreeSettings:
    rounds: int = 40
    lr: float = 0.05
    min_leaf: int = 6
    half_life: float | None = None

    def __post_init__(self):
        if not isinstance(self.rounds, int) or self.rounds < 1:
            raise ValueError("rounds must be a positive integer")
        if not 0 < self.lr <= 1:
            raise ValueError("lr must be in (0, 1]")
        if not isinstance(self.min_leaf, int) or self.min_leaf < 1:
            raise ValueError("min_leaf must be a positive integer")
        if self.half_life is not None and (not np.isfinite(self.half_life) or self.half_life <= 0):
            raise ValueError("half_life must be finite and positive")


def fit_predict(train_windows, train_targets, predict_windows, seed=27, config=TreeSettings()):
    """잔차에 깊이 1인 결정적 트리를 차례로 맞추고, 변환된 목표값을 예측한다.

    두 창 배열의 모양은 (표본, 과거 개월, 특성)이다. 분할과 잎 평균은 학습 행으로만 계산한다.
    seed는 신경망 모델과 인터페이스를 맞추려고 받을 뿐이고, 분할은 모두 탐색하므로 난수를 쓰지 않는다.
    학습 행은 한 달 간격으로 오래된 것부터 놓인다. half_life를 주면 그만큼 오래된 행은
    가장 최근 행의 절반 가중치를 받는다.
    """
    train = np.asarray(train_windows, dtype=np.float64)
    future = np.asarray(predict_windows, dtype=np.float64)
    targets = np.asarray(train_targets, dtype=np.float64)
    if train.ndim != 3 or future.ndim != 3 or future.shape[1:] != train.shape[1:]:
        raise ValueError("Expected train and prediction windows with matching time and feature axes")
    if targets.shape != (len(train),) or 0 in train.shape:
        raise ValueError("Expected a nonempty training set with one target per window")
    if not all(np.isfinite(array).all() for array in (train, future, targets)):
        raise ValueError("The boosting benchmark requires finite features and targets")

    n = len(train)
    features = train.reshape(n, -1)
    query = future.reshape(len(future), features.shape[1])
    weights = np.ones(n)
    if config.half_life is not None:
        age = np.arange(n - 1, -1, -1, dtype=float)
        weights = np.exp2(-age / config.half_life)
    initial = np.average(targets, weights=weights)
    train_prediction = np.full(n, initial)
    prediction = np.full(len(query), initial)

    # 정렬한 특성 열을 부스팅 내내 재사용한다. 값이 같은 관측 사이는 잔차가 달라도
    # 분할 경계가 될 수 없다.
    order = np.argsort(features, axis=0, kind="stable")
    sorted_features = np.take_along_axis(features, order, axis=0)
    left_n = np.arange(1, n)[:, None]
    right_n = n - left_n
    min_leaf = max(config.min_leaf, int(np.ceil(0.06 * n)))
    valid = ((left_n >= min_leaf) & (right_n >= min_leaf)
             & (sorted_features[:-1] < sorted_features[1:]))
    sorted_weights = weights[order]
    left_weight = sorted_weights.cumsum(axis=0)[:-1]
    right_weight = sorted_weights[::-1].cumsum(axis=0)[-2::-1]
    valid &= (left_weight > 0) & (right_weight > 0)
    if not valid.any():
        return prediction

    for _ in range(config.rounds):
        residuals = weights * (targets - train_prediction)
        left_sum = residuals[order].cumsum(axis=0)[:-1]
        # 아주 오래되어 가중치 합이 매우 작은 관측만 든 잎에서 자릿수 상쇄가 생기지 않도록
        # 뒤에서부터 누적한다.
        if config.half_life is None:
            right_sum = residuals.sum() - left_sum
        else:
            right_sum = residuals[order[::-1]].cumsum(axis=0)[-2::-1]
        left_mean = np.divide(left_sum, left_weight, out=np.zeros_like(left_sum), where=valid)
        right_mean = np.divide(right_sum, right_weight, out=np.zeros_like(right_sum), where=valid)
        gain = (left_weight * right_weight / weights.sum()) * (left_mean - right_mean) ** 2
        gain[~valid] = -np.inf
        row, column = np.unravel_index(gain.argmax(), gain.shape)
        if gain[row, column] <= 0:
            break
        threshold = sorted_features[row + 1, column]
        left = config.lr * left_mean[row, column]
        right = config.lr * right_mean[row, column]
        train_prediction += np.where(features[:, column] < threshold, left, right)
        prediction += np.where(query[:, column] < threshold, left, right)
    return prediction
