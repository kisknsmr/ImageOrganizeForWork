"""AI 自動カテゴリー: ONNX CLIP エンジン（モデルの読み込み・画像の前処理・特徴ベクトル化）。"""
from __future__ import annotations

import io
import logging
import os
import threading
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import StatusCallback

logger = logging.getLogger(__name__)


MODEL_REPO = "Xenova/clip-vit-base-patch32"


MODEL_ID = "clip-vit-base-patch32-onnx"


EMBED_DIM = 512


# OpenAI CLIP 標準の正規化定数
_CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32).reshape(3, 1, 1)


_CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32).reshape(3, 1, 1)


def runtime_capabilities() -> dict:
    """ONNX CLIP 推論ランタイムの利用可否とプロバイダ情報を返す。"""
    try:
        import huggingface_hub  # noqa: F401
        import onnxruntime as ort
        import tokenizers  # noqa: F401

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
