"""人物の組み分けの精度に関わる決まり（不鮮明な顔・1 枚に同じ人は 1 回・よく似た組の自動統合）のテスト。"""
from __future__ import annotations

from src.services import face_service
from tests.test_people_merge import PeopleTestCase, _vector


class TestGroupingRules(PeopleTestCase):
    def scored(self, rel: str, *faces: tuple[bytes, float]) -> int:
        """検出スコア（顔のはっきり具合）を指定して写真を入れる。"""
        fid = self.photo(rel, *(vec for vec, _score in faces))
        self.db.save_face_scan_batch(
            face_service.FACE_MODEL_ID, [(fid, len(faces))],
            [(fid, 0.1 + 0.4 * i, 0.2, 0.3, 0.3, score, vec) for i, (vec, score) in enumerate(faces)])
        return fid

    def group_sizes(self, **options) -> list[int]:
        options = {"similarity_threshold": 0.46, "min_faces": 2, **options}
        face_service.cluster_faces(self.db, **options)
        return [p["photo_count"] for p in self.db.list_people_summary()]

    def test_unclear_faces_do_not_make_a_person(self) -> None:
        self.photos("a", 0, 4)
        for i in range(6):
            self.scored(f"dish_{i}.jpg", (_vector(5, seed=i), 0.76))
        self.assertEqual(self.group_sizes(), [4])

    def test_unclear_face_joins_only_when_very_similar(self) -> None:
        a = self.photos("a", 0, 4)
        near = self.scored("near.jpg", (_vector(0, seed=9), 0.76))
        self.scored("vague.jpg", (_vector(6, lean=(0, 0.6), seed=9), 0.76))  # 類似 0.51
        self.assertEqual(self.group_sizes(), [5])
        self.assertEqual(sorted(self.person_of(a[0])["file_ids"]), sorted([*a, near]))

    def test_one_person_appears_once_in_a_photo(self) -> None:
        a = self.photos("a", 0, 4)
        both = self.photo("two.jpg", _vector(0, seed=8), _vector(1, lean=(0, 0.8), seed=8))
        self.group_sizes()
        faces = self.db.conn.execute(
            "SELECT person_id IS NOT NULL FROM faces WHERE file_id = ? ORDER BY id", (both,)).fetchall()
        self.assertEqual([f[0] for f in faces], [1, 0])
        self.assertIn(both, self.person_of(a[0])["file_ids"])

    def test_named_person_appears_once_in_a_photo(self) -> None:
        a = self.photos("a", 0, 4)
        self.group_sizes()
        self.named(a[0], "太郎")
        self.photo("two.jpg", _vector(0, seed=8), _vector(1, lean=(0, 0.8), seed=8))
        self.group_sizes()
        self.assertEqual(self.person_of(a[0])["face_count"], 5)

    def similar_groups(self) -> tuple[list[int], list[int]]:
        """類似 0.7 の 2 組（厳しさ 0.75 では別々になる）。"""
        return self.photos("a", 0, 5), self.photos("b", 1, 4, lean=(0, 1.0))

    def test_very_similar_groups_become_one_person_only_when_asked(self) -> None:
        self.similar_groups()
        self.assertEqual(self.group_sizes(similarity_threshold=0.75), [5, 4])
        self.assertEqual(self.group_sizes(similarity_threshold=0.75, merge_similar=True), [9])

    def test_people_in_the_same_photo_are_not_merged(self) -> None:
        self.similar_groups()
        self.photo("together.jpg", _vector(0, seed=7), _vector(1, lean=(0, 1.0), seed=7))
        self.assertEqual(self.group_sizes(similarity_threshold=0.75, merge_similar=True), [6, 5])

    def test_people_answered_as_different_are_not_merged(self) -> None:
        a, b = self.similar_groups()
        self.group_sizes(similarity_threshold=0.75)
        face_service.mark_different_people(self.db, self.person_of(a[0])["id"], self.person_of(b[0])["id"])
        self.assertEqual(self.group_sizes(similarity_threshold=0.75, merge_similar=True), [5, 4])

    def test_candidates_ignore_groups_of_unclear_faces(self) -> None:
        """以前の方法で作られた、顔でないものの組が候補の先頭に並ばないこと。"""
        ids = [self.scored(f"dish_{k}_{i}.jpg", (_vector(5 + k, lean=(5, 1.0), seed=i), 0.76))
               for k in range(2) for i in range(4)]
        faces = {fid: face for face, fid in self.db.conn.execute("SELECT id, file_id FROM faces").fetchall()}
        self.db.replace_unnamed_people_and_assign(
            [("人物_01", faces[ids[0]], [faces[f] for f in ids[:4]]),
             ("人物_02", faces[ids[4]], [faces[f] for f in ids[4:]])], [])
        self.assertEqual(face_service.suggest_same_people(self.db)["total"], 0)


class TestRepeatedRegrouping(PeopleTestCase):
    """自動で付けた顔を見本にすると、組み直すたびに別人が増えていく（実際の写真で 101 枚→582 枚になった）。"""

    def sizes(self, times: int = 1) -> list[int]:
        for _ in range(times):
            self.cluster()
        return [p["photo_count"] + len(p["foldered_file_ids"]) for p in self.db.list_people_summary()]

    def named_with_lookalikes(self) -> tuple[list[int], list[int], list[int]]:
        """太郎（認めた顔 4 つ）、太郎に少し似た顔 8 つ、その似た顔にだけ似ている別人 6 つ。"""
        a = self.photos("a", 0, 4)
        self.cluster()
        self.named(a[0], "太郎")
        return a, self.photos("near", 1, 8, lean=(0, 0.75)), self.photos("other", 1, 6)

    def test_named_person_does_not_grow_by_regrouping_again(self) -> None:
        self.named_with_lookalikes()
        self.assertEqual(self.sizes(), [12, 6])
        self.assertEqual(self.sizes(times=3), [12, 6])

    def test_faces_joined_automatically_are_judged_again(self) -> None:
        a, near, _other = self.named_with_lookalikes()
        self.cluster()
        self.assertEqual(self.person_of(near[0])["name"], "太郎")
        face_service.cluster_faces(self.db, similarity_threshold=0.75)
        self.assertNotEqual(self.person_of(near[0])["name"], "太郎")
        self.assertEqual(sorted(self.person_of(a[0])["file_ids"]), a)

    def test_photos_moved_into_the_folder_stay_but_are_not_samples(self) -> None:
        a, near, other = self.named_with_lookalikes()
        self.cluster()
        self.export(self.person_of(a[0]), mode="move")
        self.assertEqual(self.sizes(times=3), [12, 6])
        self.assertEqual(sorted(self.person_of(a[0])["foldered_file_ids"]), sorted(a + near))
        self.assertNotEqual(self.person_of(other[0])["name"], "太郎")

    def test_person_keeps_the_photos_when_the_confirmed_ones_are_gone(self) -> None:
        a, near, _other = self.named_with_lookalikes()
        self.cluster()
        self.db.conn.executemany("UPDATE files SET status = 'trash' WHERE id = ?", [(f,) for f in a])
        self.assertEqual(self.sizes(times=2)[0], 8)
        self.assertEqual(self.person_of(near[0])["name"], "太郎")

    def test_undone_merge_gives_back_faces_that_joined_because_of_it(self) -> None:
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4)
        self.cluster()
        self.named(a[0], "太郎")
        merge = face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        late = self.photos("late", 1, 2)
        self.cluster()
        self.assertEqual(self.person_of(late[0])["name"], "太郎")
        face_service.undo_people_merge(self.db, merge["merge_id"])
        self.cluster()
        self.assertEqual(sorted(self.person_of(b[0])["file_ids"]), sorted(b + late))
