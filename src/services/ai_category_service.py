"""
PhotoSortX Phase 1 — ローカル ONNX CLIP による自動カテゴリー発見・分類サービス。

特徴:
  - PyTorch 不要。onnxruntime-directml / onnxruntime + tokenizers + huggingface_hub のみで動作。
  - Windows AMD/Intel/NVIDIA GPU で DirectML アクセラレーション（利用不可時は自動で CPU フォールバック）。
  - 既存サムネイルを優先利用＋マルチスレッド前処理で 26,490 枚規模でも数分で埋め込み完了。
  - 1度計算した特徴ベクトル（512次元 float32）を SQLite に保存するため、
    カテゴリー追加やしきい値調整は 0.1 秒未満で全件再分類できる。
  - 辞書ベースの自動カテゴリー発掘（ゴルフ・食事など枚数が多いテーマだけ自動でフォルダ候補化）＋
    辞書にない未知の視覚クラスター発掘（未命名グループ提案）＋
    安全なバッチ移動＆ワンクリック Undo（move_history）を提供。
"""
from __future__ import annotations

import io
import logging
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

# 200MP クラスのスマホ超高解像度写真も DecompressionBombError で落とさず読めるよう上限を緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from src.config import config
from src.database import DatabaseManager
from src.services.organize_service import sanitize_folder_name
from src.utils import ensure_ai_folder_name

logger = logging.getLogger(__name__)

MODEL_REPO = "Xenova/clip-vit-base-patch32"
MODEL_ID = "clip-vit-base-patch32-onnx"
EMBED_DIM = 512

# OpenAI CLIP 標準の正規化定数
_CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32).reshape(3, 1, 1)
_CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32).reshape(3, 1, 1)

_SCREENSHOT_RE = re.compile(
    r"(screenshot|screen[\s_-]?shot|スクリーンショット|スクショ|snip|capture_\d+)",
    re.IGNORECASE,
)

StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int], None]
StopPredicate = Callable[[], bool]
PauseHook = Callable[[], None]


@dataclass(frozen=True)
class ConceptSpec:
    name: str
    prompts: tuple[str, ...]
    source: str = "builtin"  # "builtin" | "custom"


# 日常の写真ライブラリで自動的に発掘したい標準テーマ辞書。
# CLIP は英語プロンプトの精度が高いため、各日本語フォルダ名に複数英語プロンプトを紐づける。
DEFAULT_CONCEPT_CATALOG: tuple[ConceptSpec, ...] = (
    ConceptSpec(
        "ゴルフ",
        (
            "a photo of playing golf on a green golf course",
            "a golfer swinging a golf club on grass fairway",
            "a golf driving range or golf cart or putting green",
            "a golf ball and golf clubs on green grass",
        ),
    ),
    ConceptSpec(
        "食事・料理",
        (
            "a photo of delicious food and dishes served on a dining table",
            "a restaurant meal plate of food lunch or dinner",
            "japanese food izakaya dinner dishes on a table",
            "home cooked meal bento or sushi plate",
        ),
    ),
    ConceptSpec(
        "カフェ・スイーツ",
        (
            "a photo of a coffee cup latte and cake dessert at a cafe",
            "sweet pastry pancakes parfait or ice cream dessert",
        ),
    ),
    ConceptSpec(
        "ラーメン・麺類",
        (
            "a bowl of japanese ramen noodles in broth soup",
            "a bowl of udon soba or pasta noodles",
        ),
    ),
    ConceptSpec(
        "お酒・飲み会",
        (
            "glasses of beer wine sake or cocktails on a bar table",
            "people drinking and toasting glasses at a pub or dinner party",
        ),
    ),
    ConceptSpec(
        "旅行・観光",
        (
            "a travel sightseeing photo of a famous landmark or tourist spot",
            "japanese shrine temple historic castle or scenic resort",
            "vacation sightseeing outdoors with scenic architecture",
        ),
    ),
    ConceptSpec(
        "海・ビーチ",
        (
            "a scenic photo of the ocean sea beach and waves",
            "sandy beach shoreline blue water and coastal view",
        ),
    ),
    ConceptSpec(
        "山・自然",
        (
            "a landscape photo of mountains forest hiking trail and nature",
            "green mountain valley river lake or waterfall scenery",
        ),
    ),
    ConceptSpec(
        "花・植物",
        (
            "a close-up photo of blooming flowers cherry blossoms or plants",
            "colorful garden flowers trees and autumn foliage",
        ),
    ),
    ConceptSpec(
        "夜景・街並み",
        (
            "a photo of city streets buildings and urban skyline",
            "night city lights neon streetscape and illuminated buildings",
        ),
    ),
    ConceptSpec(
        "空・夕焼け",
        (
            "a scenic photo of blue sky clouds sunset or sunrise",
            "dramatic golden hour sunset sky horizon",
        ),
    ),
    ConceptSpec(
        "ペット・動物",
        (
            "a photo of a cute pet dog or puppy",
            "a photo of a cute pet cat or kitten",
            "animals birds fish at a zoo or aquarium",
        ),
    ),
    ConceptSpec(
        "人物・ポートレート",
        (
            "a portrait photo of a person smiling at the camera",
            "a selfie or close-up photo of a person",
        ),
    ),
    ConceptSpec(
        "集合写真・イベント",
        (
            "a group photo of friends family or colleagues posing together",
            "people celebrating at a party wedding banquet or concert event",
        ),
    ),
    ConceptSpec(
        "車・バイク",
        (
            "a photo of a car automobile parked or driving on a road",
            "a motorcycle motorbike or sports car",
        ),
    ),
    ConceptSpec(
        "電車・飛行機",
        (
            "a photo of a train shinkansen or railway station",
            "an airplane aircraft at an airport or view from airplane window",
        ),
    ),
    ConceptSpec(
        "スポーツ・運動",
        (
            "people playing sports basketball baseball soccer or tennis",
            "gym workout fitness running or outdoor athletic sports",
        ),
    ),
    ConceptSpec(
        "スクリーンショット",
        (
            "a mobile smartphone screenshot of an app screen or chat messages",
            "a computer desktop screenshot of a website software window or social media",
        ),
    ),
    ConceptSpec(
        "書類・メモ",
        (
            "a photo of a printed paper document form textbook or notebook",
            "a whiteboard presentation slide chart or handwritten notes",
            "a paper receipt invoice ticket or business card",
        ),
    ),
    ConceptSpec(
        "商品・ガジェット",
        (
            "a product photo of an electronics gadget smartphone charger or camera",
            "a packaged consumer item box or product on a desk or store shelf",
        ),
    ),
    ConceptSpec(
        "インテリア・部屋",
        (
            "an indoor photo of a living room bedroom office desk or hotel room",
            "home interior furniture and room layout",
        ),
    ),
)


def runtime_capabilities() -> dict:
    """ONNX CLIP 推論ランタイムの利用可否とプロバイダ情報を返す。"""
    try:
        import onnxruntime as ort
        import tokenizers  # noqa: F401
        import huggingface_hub  # noqa: F401

        providers = list(ort.get_available_providers())
        has_dml = "DmlExecutionProvider" in providers
        return {
            "available": True,
            "onnxruntime_version": ort.__version__,
            "providers": providers,
            "gpu_accelerated": has_dml,
            "accelerator": "DirectML (GPU)" if has_dml else "CPU",
            "model_id": MODEL_ID,
            "model_repo": MODEL_REPO,
        }
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "providers": [],
            "gpu_accelerated": False,
            "accelerator": "Unavailable",
            "model_id": MODEL_ID,
            "model_repo": MODEL_REPO,
        }


class OnnxClipEngine:
    """
    Xenova/clip-vit-base-patch32 の ONNX vision/text エンコーダを管理するシングルトン。
    初回呼び出し時にのみモデルをダウンロード・ロードする（スレッドセーフ）。
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._vision_session = None
        self._text_session = None
        self._tokenizer = None
        self._pad_token_id: int = 49407
        self._text_cache: dict[str, np.ndarray] = {}
        self._vision_providers: list[str] = []

    def ensure_loaded(self, status_cb: Optional[StatusCallback] = None) -> None:
        with self._lock:
            if self._vision_session is not None and self._text_session is not None:
                return
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download
            from tokenizers import Tokenizer

            if status_cb:
                status_cb("AI モデル (CLIP ONNX) を準備中...")

            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            try:
                vision_path = hf_hub_download(MODEL_REPO, "onnx/vision_model.onnx", local_files_only=True)
                text_path = hf_hub_download(MODEL_REPO, "onnx/text_model.onnx", local_files_only=True)
                tokenizer_path = hf_hub_download(MODEL_REPO, "tokenizer.json", local_files_only=True)
            except Exception:
                vision_path = hf_hub_download(MODEL_REPO, "onnx/vision_model.onnx")
                text_path = hf_hub_download(MODEL_REPO, "onnx/text_model.onnx")
                tokenizer_path = hf_hub_download(MODEL_REPO, "tokenizer.json")

            available = ort.get_available_providers()
            preferred = ["DmlExecutionProvider", "CPUExecutionProvider"]
            vision_providers = [p for p in preferred if p in available] or ["CPUExecutionProvider"]

            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

            if status_cb:
                accel = "GPU (DirectML)" if "DmlExecutionProvider" in vision_providers else "CPU"
                status_cb(f"AI モデルをロード中 ({accel})...")

            self._vision_session = ort.InferenceSession(
                vision_path, sess_options=opts, providers=vision_providers
            )
            self._vision_providers = list(self._vision_session.get_providers())
            # テキスト側はカテゴリー数分(数十件)しか走らないため CPU が最も安定・高速
            self._text_session = ort.InferenceSession(
                text_path, sess_options=opts, providers=["CPUExecutionProvider"]
            )
            raw_tok = Tokenizer.from_file(tokenizer_path)
            tok = raw_tok.compile() if hasattr(raw_tok, "compile") else raw_tok
            eos_id = tok.token_to_id("<|endoftext|>") if hasattr(tok, "token_to_id") else None
            self._pad_token_id = int(eos_id) if eos_id is not None else 49407
            self._tokenizer = tok
            logger.info("OnnxClipEngine loaded. vision_providers=%s", self._vision_providers)

    @property
    def active_accelerator(self) -> str:
        if "DmlExecutionProvider" in self._vision_providers:
            return "DirectML (GPU)"
        return "CPU"

    def encode_images(self, batch_nchw: np.ndarray) -> np.ndarray:
        """(B, 3, 224, 224) float32 -> L2 正規化済み (B, 512) float32。"""
        self.ensure_loaded()
        inp_name = self._vision_session.get_inputs()[0].name
        with self._lock:
            out = self._vision_session.run(None, {inp_name: batch_nchw})[0]
        embeds = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(embeds, axis=-1, keepdims=True)
        norms = np.maximum(norms, 1e-12)
        return embeds / norms

    def encode_texts(self, prompts: list[str]) -> np.ndarray:
        """テキスト配列 -> L2 正規化済み (M, 512) float32（メモリキャッシュ付き）。"""
        self.ensure_loaded()
        missing = [p for p in prompts if p not in self._text_cache]
        if missing:
            encodings = self._tokenizer.encode_batch(missing)
            max_len = min(77, max((len(e.ids) for e in encodings), default=2))
            input_ids = np.full((len(missing), max_len), self._pad_token_id, dtype=np.int64)
            for i, enc in enumerate(encodings):
                ids = enc.ids[:max_len]
                input_ids[i, : len(ids)] = ids
            inp_name = self._text_session.get_inputs()[0].name
            with self._lock:
                out = self._text_session.run(None, {inp_name: input_ids})[0]
            embeds = np.asarray(out, dtype=np.float32)
            norms = np.linalg.norm(embeds, axis=-1, keepdims=True)
            embeds = embeds / np.maximum(norms, 1e-12)
            for p, vec in zip(missing, embeds):
                self._text_cache[p] = vec
        return np.stack([self._text_cache[p] for p in prompts], axis=0)


_engine = OnnxClipEngine()


def get_clip_engine() -> OnnxClipEngine:
    return _engine


def _preprocess_pil_for_clip(img: Image.Image) -> np.ndarray:
    """PIL Image -> (3, 224, 224) float32 (OpenAI CLIP 標準前処理)。"""
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    if w <= 0 or h <= 0:
        raise ValueError("empty image")
    # 短辺 224 にリサイズしてから中央 224x224 クロップ
    if w < h:
        new_w = 224
        new_h = max(224, int(round(h * 224 / w)))
    else:
        new_h = 224
        new_w = max(224, int(round(w * 224 / h)))
    img = img.resize((new_w, new_h), Image.Resampling.BICUBIC)
    left = (new_w - 224) // 2
    top = (new_h - 224) // 2
    img = img.crop((left, top, left + 224, top + 224))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = np.transpose(arr, (2, 0, 1))
    return (arr - _CLIP_MEAN) / _CLIP_STD


def _load_clip_tensor(
    db: DatabaseManager,
    fid: int,
    path: str,
    extension: str,
) -> Optional[np.ndarray]:
    """
    既存サムネイルがあれば最速でそれを読み込み、無ければ元画像/動画先頭フレームから作る。
    """
    thumb = db.get_thumbnail(fid)
    if thumb:
        try:
            with Image.open(io.BytesIO(thumb)) as img:
                return _preprocess_pil_for_clip(img)
        except Exception:
            pass

    if not path or not os.path.exists(path):
        return None

    ext = (extension or os.path.splitext(path)[1]).lower()
    if ext in config.VIDEO_EXTENSIONS:
        cap = cv2.VideoCapture(path)
        try:
            if not cap.isOpened():
                return None
            ok, frame = cap.read()
            if not ok or frame is None:
                return None
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            return _preprocess_pil_for_clip(Image.fromarray(rgb))
        except Exception:
            return None
        finally:
            cap.release()

    try:
        with Image.open(path) as img:
            # 高画素 JPEG を libjpeg の DCT スケーリングで省メモリ・高速デコード
            if hasattr(img, "draft"):
                img.draft("RGB", (512, 512))
            return _preprocess_pil_for_clip(img)
    except Exception:
        return None


def run_embedding_job(
    db: DatabaseManager,
    batch_size: int = 32,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
    engine: Optional[OnnxClipEngine] = None,
    include_videos: bool = False,
) -> dict:
    """
    未計算のファイルに対して CLIP 特徴ベクトルをバッチ計算し SQLite へ保存する。
    既定では写真のみ対象（動画は VideoCapture が重く走査を遅くするため除外）。
    一時停止・再開・中止に対応し、途中まで計算した分もそのまま自動カテゴリー発見に使える。
    """
    clip = engine or _engine
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    clip.ensure_loaded(status_cb=emit)

    stats0 = db.get_embedding_stats(MODEL_ID, include_videos=include_videos)
    total_pending = stats0["pending"]
    if total_pending == 0:
        emit(f"AI 特徴解析は完了済みです（{stats0['embedded']:,} 件）")
        return {
            "embedded": 0,
            "skipped": 0,
            "total": stats0["total"],
            "already_embedded": stats0["embedded"],
            "stopped": False,
            "accelerator": clip.active_accelerator,
        }

    processed = 0
    embedded_now = 0
    skipped_now = 0
    stopped = False
    cursor_id = 0
    workers = max(2, min(6, config.ANALYZE_WORKERS))

    emit(f"AI 特徴解析を開始 ({clip.active_accelerator}): 対象 {total_pending:,} 件")
    prog(0, total_pending)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            pause_wait()
            if stop():
                stopped = True
                break

            batch = db.get_files_needing_embedding(
                MODEL_ID, limit=batch_size, after_id=cursor_id, include_videos=include_videos
            )
            if not batch:
                break
            cursor_id = batch[-1][0]

            # 画像デコード＆前処理を並列実行
            futures = [
                (fid, pool.submit(_load_clip_tensor, db, fid, path, ext))
                for fid, path, ext in batch
            ]
            valid_ids: list[int] = []
            tensors: list[np.ndarray] = []
            skipped_rows: list[tuple[int, str, int, bytes]] = []
            for fid, fut in futures:
                tensor = fut.result()
                if tensor is not None:
                    valid_ids.append(fid)
                    tensors.append(tensor)
                else:
                    skipped_now += 1
                    # 読込不可・不在ファイルは dim=0 で記録し、次回以降「未解析」に残ってループしないようにする
                    skipped_rows.append((fid, MODEL_ID, 0, b""))

            rows_to_save: list[tuple[int, str, int, bytes]] = []
            if tensors:
                arr = np.stack(tensors, axis=0)
                vecs = clip.encode_images(arr)
                rows_to_save.extend(
                    (fid, MODEL_ID, int(vecs.shape[1]), vec.astype(np.float32).tobytes())
                    for fid, vec in zip(valid_ids, vecs)
                )
                embedded_now += len(valid_ids)
            if skipped_rows:
                rows_to_save.extend(skipped_rows)
            if rows_to_save:
                db.save_embeddings_batch(rows_to_save)

            processed += len(batch)
            prog(min(processed, total_pending), total_pending)
            emit(
                f"AI 特徴解析中 ({clip.active_accelerator}): "
                f"{min(processed, total_pending):,} / {total_pending:,} 件"
            )

    if stopped:
        emit(f"中止しました（今回 {embedded_now:,} 件を保存済み）")
    else:
        emit(f"完了: {embedded_now:,} 件の AI 特徴解析を保存しました（スキップ {skipped_now:,} 件）")

    return {
        "embedded": embedded_now,
        "skipped": skipped_now,
        "total": stats0["total"],
        "stopped": stopped,
        "accelerator": clip.active_accelerator,
    }


def _build_concept_specs(db: DatabaseManager) -> list[ConceptSpec]:
    """標準テーマ辞書 + ユーザー追加カスタムカテゴリを統合して返す。"""
    specs: list[ConceptSpec] = list(DEFAULT_CONCEPT_CATALOG)
    existing_names = {s.name for s in specs}

    for custom in db.get_custom_categories_with_prompts():
        name = custom["name"].strip()
        if not name:
            continue
        custom_prompt = custom.get("prompt")
        prompts = (
            (custom_prompt, f"a photo of {custom_prompt}")
            if custom_prompt
            else (f"a photo of {name}", name)
        )
        if name in existing_names:
            # 既存辞書名にユーザーがカスタムプロンプトを上書きした場合
            if custom_prompt:
                specs = [
                    ConceptSpec(name, prompts, source="custom") if s.name == name else s
                    for s in specs
                ]
        else:
            specs.append(ConceptSpec(name, prompts, source="custom"))
            existing_names.add(name)
    return specs


def _discover_unknown_clusters(
    embeddings: np.ndarray,
    unmatched_indices: list[int],
    min_cluster_size: int,
    max_clusters: int = 8,
) -> tuple[list[dict], list[int]]:
    """
    標準辞書に当てはまらなかった写真群から、視覚的に似ているまとまりを自動発掘する。
    """
    n = len(unmatched_indices)
    if n < max(6, min_cluster_size * 2):
        return [], unmatched_indices

    from sklearn.cluster import MiniBatchKMeans

    sub = embeddings[unmatched_indices]
    k = min(max(3, n // max(min_cluster_size * 2, 12)), 20)
    k = min(k, n - 1)
    if k < 2:
        return [], unmatched_indices

    km = MiniBatchKMeans(n_clusters=k, random_state=42, batch_size=min(256, n), n_init=3)
    labels = km.fit_predict(sub)

    clusters: list[dict] = []
    consumed: set[int] = set()
    for cid in range(k):
        member_local = np.flatnonzero(labels == cid)
        if member_local.size < min_cluster_size:
            continue
        vecs = sub[member_local]
        centroid = vecs.mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm < 1e-12:
            continue
        centroid /= norm
        sims = vecs @ centroid
        mean_sim = float(sims.mean())
        # バラバラな寄せ集めを除外し、視覚的な凝集度が高いまとまりだけ提案する
        if mean_sim < 0.72:
            continue
        order = np.argsort(-sims)
        ordered_global = [unmatched_indices[int(member_local[o])] for o in order]
        clusters.append(
            {
                "mean_similarity": round(mean_sim, 3),
                "indices": ordered_global,
                "scores": [float(sims[o]) for o in order],
            }
        )
        consumed.update(ordered_global)

    clusters.sort(key=lambda c: len(c["indices"]), reverse=True)
    clusters = clusters[:max_clusters]
    kept_set = {idx for c in clusters for idx in c["indices"]}
    remaining = [idx for idx in unmatched_indices if idx not in kept_set]
    return clusters, remaining


def discover_categories(
    db: DatabaseManager,
    min_score: float = 0.22,
    min_category_count: int = 5,
    include_unknown_clusters: bool = True,
    only_unsorted: bool = False,
    max_preview_items: int = 12,
    engine: Optional[OnnxClipEngine] = None,
    include_videos: bool = False,
) -> dict:
    """
    保存済み CLIP ベクトルからカテゴリーフォルダ候補を自動発見して返す。
    全件再分類は行列積のみのため、26,490 枚でも 0.2 秒以内で応答する。
    """
    clip = engine or _engine
    embed_stats = db.get_embedding_stats(MODEL_ID, include_videos=include_videos)
    raw_rows = db.load_embeddings_raw(
        MODEL_ID, only_unsorted=only_unsorted, include_videos=include_videos
    )
    specs = _build_concept_specs(db)

    if not raw_rows:
        return {
            "embedding_stats": embed_stats,
            "analyzed_count": 0,
            "categories": [],
            "unclassified_count": 0,
            "unclassified_ids": [],
            "unclassified_items": [],
            "available_concepts": [{"name": s.name, "source": s.source} for s in specs],
            "destination_default": _default_destination(db),
            "ai_folder_prefix": config.AI_FOLDER_PREFIX,
        }

    # (N, 512) 埋め込み行列を復元
    vecs = [np.frombuffer(r[7], dtype=np.float32) for r in raw_rows]
    matrix = np.vstack(vecs)
    n_files = matrix.shape[0]

    # 全コンセプトの平均テキスト埋め込みを計算 (C, 512)
    all_prompts: list[str] = []
    slices: list[tuple[int, int]] = []
    for spec in specs:
        start = len(all_prompts)
        all_prompts.extend(spec.prompts)
        slices.append((start, len(all_prompts)))

    prompt_embeds = clip.encode_texts(all_prompts)
    concept_vecs = []
    for start, end in slices:
        v = prompt_embeds[start:end].mean(axis=0)
        v = v / max(float(np.linalg.norm(v)), 1e-12)
        concept_vecs.append(v)
    concept_matrix = np.stack(concept_vecs, axis=0)  # (C, 512)

    # コサイン類似度行列 (N, C)
    sims = matrix @ concept_matrix.T

    # スクリーンショット等の明確なファイル名ルール補正
    screenshot_idx = next((i for i, s in enumerate(specs) if s.name == "スクリーンショット"), None)
    if screenshot_idx is not None:
        for i, row in enumerate(raw_rows):
            filename = row[2] or ""
            if _SCREENSHOT_RE.search(filename):
                sims[i, screenshot_idx] += 0.08

    best_idx = np.argmax(sims, axis=1)
    best_scores = sims[np.arange(n_files), best_idx]

    # 確信度しきい値を超えたものをコンセプトごとにまとめる
    buckets: dict[int, list[tuple[int, float]]] = {}
    unmatched_indices: list[int] = []
    for i in range(n_files):
        sc = float(best_scores[i])
        if sc >= min_score:
            cidx = int(best_idx[i])
            buckets.setdefault(cidx, []).append((i, sc))
        else:
            unmatched_indices.append(i)

    categories: list[dict] = []
    for cidx, entries in buckets.items():
        spec = specs[cidx]
        # 枚数が min_category_count 未満のテーマは自動フォルダ化せず未分類側へ戻す
        # （ただしユーザーが明示追加したカスタムカテゴリは 1 件から表示する）
        effective_min = 1 if spec.source == "custom" else min_category_count
        if len(entries) < effective_min:
            unmatched_indices.extend(idx for idx, _ in entries)
            continue

        entries.sort(key=lambda pair: pair[1], reverse=True)
        file_ids = [raw_rows[idx][0] for idx, _ in entries]
        scores = [score for _, score in entries]
        preview_items = [
            {
                "id": raw_rows[idx][0],
                "filename": raw_rows[idx][2],
                "path": raw_rows[idx][1],
                "score": round(score, 3),
            }
            for idx, score in entries[:max_preview_items]
        ]
        categories.append(
            {
                "id": f"concept:{spec.name}",
                "name": spec.name,
                "source": spec.source,
                "count": len(file_ids),
                "avg_score": round(float(np.mean(scores)), 3),
                "min_score": round(float(np.min(scores)), 3),
                "max_score": round(float(np.max(scores)), 3),
                "file_ids": file_ids,
                "items": preview_items,
            }
        )

    categories.sort(key=lambda c: c["count"], reverse=True)

    # 辞書に当てはまらなかった写真から未知の視覚クラスターを発掘
    if include_unknown_clusters and unmatched_indices:
        clusters, unmatched_indices = _discover_unknown_clusters(
            matrix, unmatched_indices, min_cluster_size=max(5, min_category_count)
        )
        for rank, cl in enumerate(clusters, start=1):
            c_indices = cl["indices"]
            c_scores = cl["scores"]
            file_ids = [raw_rows[idx][0] for idx in c_indices]
            preview_items = [
                {
                    "id": raw_rows[idx][0],
                    "filename": raw_rows[idx][2],
                    "path": raw_rows[idx][1],
                    "score": round(sc, 3),
                }
                for idx, sc in zip(c_indices[:max_preview_items], c_scores[:max_preview_items])
            ]
            categories.append(
                {
                    "id": f"cluster:{rank}",
                    "name": f"未命名グループ_{rank:02d}",
                    "source": "cluster",
                    "count": len(file_ids),
                    "avg_score": cl["mean_similarity"],
                    "min_score": round(float(min(c_scores)), 3),
                    "max_score": round(float(max(c_scores)), 3),
                    "file_ids": file_ids,
                    "items": preview_items,
                }
            )

    unclassified_ids = [raw_rows[idx][0] for idx in unmatched_indices]
    unclassified_items = [
        {
            "id": raw_rows[idx][0],
            "filename": raw_rows[idx][2],
            "path": raw_rows[idx][1],
            "score": round(float(best_scores[idx]), 3),
        }
        for idx in unmatched_indices[:max_preview_items]
    ]

    return {
        "embedding_stats": embed_stats,
        "analyzed_count": n_files,
        "categories": categories,
        "unclassified_count": len(unclassified_ids),
        "unclassified_ids": unclassified_ids,
        "unclassified_items": unclassified_items,
        "available_concepts": [{"name": s.name, "source": s.source} for s in specs],
        "destination_default": _default_destination(db),
        "ai_folder_prefix": config.AI_FOLDER_PREFIX,
    }


def _default_destination(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        return ""
    return os.path.join(os.path.normpath(root), "カテゴリー別")


def apply_category_plan(
    db: DatabaseManager,
    destination_root: str,
    categories: list[dict],
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    選択されたカテゴリー計画を <destination_root>/_AI_<カテゴリー名>/ 直下へ移動し、
    Undo 用の移動履歴（move_history）を記録する。
    進捗コールバック・一時停止・中止（途中まで移動した分の Undo 保証）に対応。
    """
    import time

    root = os.path.normpath(destination_root.strip())
    if not root:
        raise ValueError("destination_root is empty")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_cats = [c for c in categories if c.get("file_ids")]
    total_cats = len(valid_cats)
    total_files = sum(len(c.get("file_ids", [])) for c in valid_cats)

    batch_id = uuid.uuid4().hex[:12]
    total_moved = 0
    total_failed: list[int] = []
    history_rows: list[tuple[int, str, str, str]] = []
    folder_results: list[dict] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"フォルダ移動を開始: {total_cats} フォルダ（計 {total_files:,} 件）")
    prog(0, total_files)

    for cat_idx, cat in enumerate(valid_cats, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        raw_name = str(cat.get("name", "")).strip()
        folder_name = ensure_ai_folder_name(sanitize_folder_name(raw_name), config.AI_FOLDER_PREFIX)
        file_ids = [int(fid) for fid in cat.get("file_ids", [])]
        if not file_ids:
            continue

        dest_dir = os.path.join(root, folder_name)
        emit(f"移動中: {folder_name}（{cat_idx}/{total_cats} フォルダ · {processed:,} / {total_files:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("apply_category_plan: mkdir failed %s: %s", dest_dir, exc)
            total_failed.extend(file_ids)
            processed += len(file_ids)
            prog(processed, total_files)
            folder_results.append(
                {
                    "name": folder_name,
                    "path": dest_dir,
                    "moved": 0,
                    "failed_ids": file_ids,
                    "error": str(exc),
                }
            )
            continue

        moved = 0
        failed: list[int] = []
        for idx_in_cat, fid in enumerate(file_ids, start=1):
            pause_wait()
            if stop():
                stopped = True
                break

            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed.append(fid)
                processed += 1
                continue
            src = row["path"]
            filename = row.get("filename") or os.path.basename(src)
            dest_path = db.move_file_returning_dest(fid, src, dest_dir)
            if dest_path is None:
                failed.append(fid)
            else:
                moved += 1
                if os.path.abspath(src) != os.path.abspath(dest_path):
                    history_rows.append((fid, src, dest_path, folder_name))

            processed += 1
            prog(processed, total_files)
            now = time.monotonic()
            if idx_in_cat == 1 or idx_in_cat == len(file_ids) or (now - last_emit_ts) >= 0.08:
                last_emit_ts = now
                emit(
                    f"移動中: {folder_name}（{cat_idx}/{total_cats}）· {filename}"
                    f"（{processed:,} / {total_files:,} 件）"
                )

        if moved > 0:
            db.record_custom_category(folder_name)
        total_moved += moved
        total_failed.extend(failed)
        folder_results.append(
            {"name": folder_name, "path": dest_dir, "moved": moved, "failed_ids": failed}
        )
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_files)
    if stopped:
        emit(f"移動を中止しました（途中まで {total_moved:,} 件を移動済み · Undo可）")
    elif total_failed:
        emit(
            f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動"
            f"（失敗 {len(total_failed):,} 件）"
        )
    else:
        emit(f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動しました（Undo可）")

    return {
        "batch_id": batch_id if history_rows else None,
        "moved": total_moved,
        "failed_ids": total_failed,
        "folders": folder_results,
        "stopped": stopped,
    }


def undo_move_batch(
    db: DatabaseManager,
    batch_id: str,
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
) -> dict:
    """指定バッチのカテゴリー移動をすべて元のパスへ戻し、空になったフォルダを片付ける。"""
    import time

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)

    items = db.get_move_batch_items(batch_id)
    if not items:
        emit("元に戻す対象が見つかりませんでした")
        return {"batch_id": batch_id, "restored": 0, "failed_ids": [], "removed_dirs": 0}

    total = len(items)
    restored = 0
    failed: list[int] = []
    touched_dirs: set[str] = set()
    last_emit_ts = 0.0

    emit(f"元のフォルダへ戻しています...（0 / {total:,} 件）")
    prog(0, total)

    for idx, (fid, src_path, dest_path, _cat) in enumerate(items, start=1):
        touched_dirs.add(os.path.dirname(dest_path))
        if src_path == "__LINK__":
            try:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                restored += 1
            except OSError:
                failed.append(fid)
        elif db.restore_moved_file(fid, dest_path, src_path):
            restored += 1
        else:
            failed.append(fid)
        prog(idx, total)
        now = time.monotonic()
        if idx == 1 or idx == total or (now - last_emit_ts) >= 0.08:
            last_emit_ts = now
            emit(f"元のフォルダへ戻しています...（{idx:,} / {total:,} 件）")

    # 全て戻せた（または失敗以外）バッチの履歴を削除
    db.delete_move_batch(batch_id)

    removed_dirs = 0
    for d in sorted(touched_dirs, key=len, reverse=True):
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
                removed_dirs += 1
        except OSError:
            pass

    prog(total, total)
    extra = f"（空フォルダ {removed_dirs} 個削除）" if removed_dirs > 0 else ""
    emit(f"完了: {restored:,} 件を元の場所へ戻しました{extra}")

    return {
        "batch_id": batch_id,
        "restored": restored,
        "failed_ids": failed,
        "removed_dirs": removed_dirs,
    }
