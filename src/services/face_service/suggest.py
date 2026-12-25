"""人物（顔）: 「同じ人かも？」の候補。自動ではまとめず、人が見て答えるための組を出す。"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import Optional

import numpy as np

from src.database import DatabaseManager

from .clustering import often_together
from .features import CLEAR_FACE_SCORE, center_of, load_features
from .models import FACE_MODEL_ID

#: 画面で見せる顔の数
_SAMPLE_FACES = 6


def _faces_by_person(rows: list[tuple]) -> dict[int, list[int]]:
    """人ごとの、rows の何番目か。"""
    groups: dict[int, list[int]] = defaultdict(list)
    for k, row in enumerate(rows):
        if row[10] is not None:
            groups[row[10]].append(k)
    return groups


def suggest_same_people(
    db: DatabaseManager,
    min_similarity: Optional[float] = None,
    min_photos: int = 3,
    limit: int = 30,
) -> dict:
    """
    別々のグループのうち、顔がよく似ている組を、確かめる価値の高い順に返す。

    比べるのは、はっきり写った顔だけ。不鮮明な顔どうしは、別人でも似た特徴になる。
    同じ写真に何度も一緒に写っている組と、「別人」と答えた組は出さない。
    """
    rows = db.load_all_faces(FACE_MODEL_ID, include_foldered=True)
    groups = _faces_by_person(rows)
    clear = {pid: [k for k in ks if rows[k][8] >= CLEAR_FACE_SCORE] for pid, ks in groups.items()}
    photos = {pid: {rows[k][1] for k in ks} for pid, ks in groups.items()}
    people = {p["id"]: p for p in db.list_people_summary()
              if len({rows[k][1] for k in clear.get(p["id"], ())}) >= min_photos}
    ids = sorted(people)
    if len(ids) < 2:
        return {"total": 0, "pairs": []}

    features = load_features(db, rows)
    centers = np.stack([center_of(features.vectors[clear[pid]]) for pid in ids])
    similar = np.triu(centers @ centers.T, 1)
    enough = features.suggest if min_similarity is None else min_similarity

    in_photo: dict[int, set[int]] = defaultdict(set)
    for pid in ids:
        for file_id in photos[pid]:
            in_photo[file_id].add(pid)
    together = Counter(pair for pids in in_photo.values() for pair in combinations(sorted(pids), 2))

    owner = {rows[k][0]: pid for pid, ks in groups.items() for k in ks}
    different = {tuple(sorted((owner.get(a, -1), owner.get(b, -1)))) for a, b in db.get_different_faces()}

    found = []
    for i, j in np.argwhere(similar >= enough).tolist():
        a, b = ids[i], ids[j]
        # 1 回だけなら、鏡やコラージュかもしれないので、人に見てもらう
        many = together[(a, b)] > 1 and often_together(together[(a, b)], len(photos[a]), len(photos[b]))
        if many or (a, b) in different:
            continue
        score = float(similar[i, j])
        # 似ているほど、枚数が多いほど先に出す（まとめたときの効果が大きい）
        found.append((score * float(np.log1p(min(len(photos[a]), len(photos[b])))), score, a, b))
    found.sort(reverse=True)

    def brief(pid: int) -> dict:
        best: dict[int, int] = {}
        for k in sorted(clear[pid], key=lambda k: rows[k][8] * min(0.1, rows[k][6] * rows[k][7]), reverse=True):
            best.setdefault(rows[k][1], rows[k][0])
        return {
            "id": pid,
            "name": people[pid]["name"],
            "is_named": people[pid]["is_named"],
            "photo_count": len(photos[pid]),
            "faces": [{"id": face_id, "photo_id": photo} for photo, face_id in list(best.items())[:_SAMPLE_FACES]],
        }

    return {
        "total": len(found),
        "pairs": [
            {"similarity": round(score, 3), "together": together[(a, b)], "a": brief(a), "b": brief(b)}
            for _order, score, a, b in found[:limit]
        ],
    }


def mark_different_people(db: DatabaseManager, person_a: int, person_b: int) -> tuple[int, int]:
    """
    2 つのグループを「別人」と覚える。それぞれの中心にいちばん近い顔の番号で記録し、その組を返す。

    人が見つからないときは LookupError。
    """
    rows = db.load_all_faces(FACE_MODEL_ID, include_foldered=True)
    groups = _faces_by_person(rows)
    if person_a == person_b or not groups.get(person_a) or not groups.get(person_b):
        raise LookupError("person not found")
    vectors = load_features(db, rows).vectors
    faces = []
    for pid in (person_a, person_b):
        own = groups[pid]
        faces.append(int(rows[own[int(np.argmax(vectors[own] @ center_of(vectors[own])))]][0]))
    db.mark_different_faces(faces[0], faces[1])
    return faces[0], faces[1]
