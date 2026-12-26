"""
AI 自動カテゴリー: もう分けたフォルダを見本にして、まだ分けていない写真の行き先を決める。

手がかりは 3 つ。
  - 見た目（AI の特徴）が、どのフォルダの写真に近いか
  - 近くで撮った写真を、どのフォルダに入れたか
  - 同じ出来事の写真を、どのフォルダに入れたか

分けた写真を 1 枚ずつ「まだ分けていない」ことにして当ててみて、点数ごとの正しさを測る。
その正しさを「見込み」として返すので、見込み 0.9 なら、10 枚に 9 枚ほどが正しい。
"""
from __future__ import annotations

import numpy as np

from .context import PhotoContext

_FOLDS = 5
#: 見本に合わせすぎないための強さと、枚数の少ないフォルダの重み。
#: 分けた写真 21,131 枚を出来事ごとに抜いて当て、正しさがいちばん高かった組み合わせ
_RIDGE = 1e-4
_BALANCE = 0.5
#: 場所と出来事の効かせ方。強くしすぎると、同じ日の写真が全部同じ行き先になる
_PLACE_WEIGHT = 0.06
_EVENT_WEIGHT = 0.06
#: 見本が少ない場所や出来事を信じすぎないための枚数
_PRIOR_PHOTOS = 5.0
#: 同じ場所とみなす升目の大きさ（度。約 300 m）
_CELL_DEG = 0.0027
#: 正しさを測るのに使う写真の上限。これで十分に決まり、多いほど遅くなる
_CALIBRATION_PHOTOS = 6000


def _lines(gram: np.ndarray, side: np.ndarray) -> np.ndarray:
    return np.linalg.solve(gram + _RIDGE * np.eye(len(gram)), side)


def _looks(vectors: np.ndarray, label: np.ndarray, kinds: int, fold: np.ndarray, targets: np.ndarray) -> np.ndarray:
    """
    見た目がどのフォルダに近いか（写真 × フォルダ）。フォルダを見分ける線を引く計算（リッジ回帰）。

    見本の写真は、自分と同じ組の出来事を除いて引いた線で採点する。よく似た同じ日の写真に頼った、
    甘い点数にならないようにするため。
    """
    known = np.flatnonzero(label >= 0)
    center = vectors[known].mean(axis=0)
    x = np.column_stack([vectors - center, np.ones(len(vectors), dtype=np.float32)])
    weight = np.bincount(label[known], minlength=kinds)[label[known]].astype(np.float32) ** -_BALANCE
    weight /= weight.sum()
    answer = np.eye(kinds, dtype=np.float32)[label[known]] * weight[:, None]

    parts = []
    for number in range(_FOLDS):
        rows = np.flatnonzero(fold[known] == number)
        block = x[known[rows]]
        gram = (block * weight[rows, None]).T @ block
        parts.append((rows, gram.astype(np.float64), (block.T @ answer[rows]).astype(np.float64)))
    gram = sum(part[1] for part in parts)
    side = sum(part[2] for part in parts)

    score = np.zeros((len(vectors), kinds))
    for rows, own_gram, own_side in parts:
        score[known[rows]] = x[known[rows]] @ _lines(gram - own_gram, side - own_side)
    score[targets] = x[targets] @ _lines(gram, side)
    return score


def _lift(counts: np.ndarray, share: np.ndarray) -> np.ndarray:
    """フォルダの割合が、全体の割合より何倍多いか（対数）。見本が無ければ 0。"""
    total = counts.sum(axis=1, keepdims=True)
    return np.log((counts + _PRIOR_PHOTOS * share) / (total + _PRIOR_PHOTOS) / share)


def _same_event(context: PhotoContext, label: np.ndarray, kinds: int) -> np.ndarray:
    """同じ出来事の、ほかの写真が入っているフォルダの枚数。"""
    _, event = np.unique(context.event, return_inverse=True)
    known = np.flatnonzero(label >= 0)
    table = np.zeros((event.max() + 1, kinds), dtype=np.float32)
    np.add.at(table, (event[known], label[known]), 1)
    counts = table[event]
    counts[known, label[known]] -= 1
    return counts


def _same_place(context: PhotoContext, label: np.ndarray, kinds: int) -> np.ndarray:
    """近くで、別の出来事のときに撮った写真が入っているフォルダの枚数。"""
    counts = np.zeros((len(label), kinds), dtype=np.float32)
    located = np.flatnonzero(context.located)
    if located.size == 0:
        return counts
    # 経度の幅は緯度で変わる。1 度ごとに同じ幅を使い、となりの升目とずれないようにする
    lat, lon = context.lat[located], context.lon[located]
    cell = np.column_stack([
        np.floor(lat / _CELL_DEG),
        np.floor(lon * np.cos(np.radians(np.round(lat))) / _CELL_DEG),
        context.event[located],
    ]).astype(np.int64)
    spots, spot_of = np.unique(cell, axis=0, return_inverse=True)
    spot_of = spot_of.ravel()
    table = np.zeros((len(spots), kinds), dtype=np.float32)
    known = np.flatnonzero(label[located] >= 0)
    np.add.at(table, (spot_of[known], label[located[known]]), 1)

    near = np.zeros_like(table)
    for start in range(0, len(spots), 1000):
        part = spots[start:start + 1000]
        close = (np.abs(part[:, None, 0] - spots[None, :, 0]) <= 1) & (np.abs(part[:, None, 1] - spots[None, :, 1]) <= 1)
        other_event = part[:, None, 2] != spots[None, :, 2]
        near[start:start + 1000] = (close & other_event).astype(np.float32) @ table
    counts[located] = near[spot_of]
    return counts


def _closeness(
    vectors: np.ndarray, event: np.ndarray, label: np.ndarray, ids: np.ndarray, guess: np.ndarray
) -> np.ndarray:
    """行き先のフォルダの写真のうち、別の出来事でいちばん近い 3 枚との近さ。どれにも似ていない写真を見分ける。"""
    result = np.zeros(len(ids), dtype=np.float32)
    for kind in np.unique(guess):
        samples = np.flatnonzero(label == kind)
        rows = np.flatnonzero(guess == kind)
        for start in range(0, len(rows), 1000):
            part = rows[start:start + 1000]
            sims = vectors[ids[part]] @ vectors[samples].T
            sims[event[ids[part], None] == event[samples][None, :]] = -1.0
            top = min(3, len(samples))
            result[part] = np.partition(sims, -top, axis=1)[:, -top:].mean(axis=1)
    return result


def suggest_folders(
    vectors: np.ndarray, context: PhotoContext, label: np.ndarray, kinds: int, targets: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """
    まだ分けていない写真（targets）の行き先と、それが正しい見込み（0〜1）を返す。

    label: 写真ごとのフォルダの番号（0〜kinds-1）。見本でない写真は -1
    """
    from sklearn.linear_model import LogisticRegression

    known = np.flatnonzero(label >= 0)
    share = np.bincount(label[known], minlength=kinds) / len(known)
    _, event_no = np.unique(context.event, return_inverse=True)
    fold = np.random.default_rng(0).integers(0, _FOLDS, event_no.max() + 1)[event_no]

    score = (
        _looks(vectors, label, kinds, fold, targets)
        + _PLACE_WEIGHT * _lift(_same_place(context, label, kinds), share)
        + _EVENT_WEIGHT * _lift(_same_event(context, label, kinds), share)
    )

    def judge(ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """行き先と、見込みを決めるための材料（2 番目との差・近さ・行き先の種類）"""
        rows = score[ids]
        guess = rows.argmax(axis=1)
        second, first = np.partition(rows, -2, axis=1)[:, -2:].T
        lead = first - second
        close = _closeness(vectors, context.event, label, ids, guess)
        return guess, np.column_stack([np.sqrt(lead), lead, close * 10, np.eye(kinds)[guess]])

    checked = known
    if len(known) > _CALIBRATION_PHOTOS:
        checked = np.random.default_rng(0).choice(known, _CALIBRATION_PHOTOS, replace=False)
    guess, clues = judge(checked)
    right = guess == label[checked]
    target_guess, target_clues = judge(targets)
    if right.all() or not right.any():
        # 全部当たった（または全部外れた）ときは、近さだけを頼りにする
        usual = np.quantile(clues[:, 2], 0.05)
        chance = np.where(target_clues[:, 2] >= usual, float(right.mean()), 0.0)
        return target_guess, chance
    model = LogisticRegression(max_iter=1000).fit(clues, right)
    return target_guess, model.predict_proba(target_clues)[:, 1]
