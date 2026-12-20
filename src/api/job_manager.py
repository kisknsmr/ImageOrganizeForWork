"""時間のかかる処理（ジョブ）の進捗・一時停止・中止を管理する。"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from typing import Optional


@dataclass
class JobState:
    kind: str = "idle"
    running: bool = False
    #: 実行中だがユーザー操作で待機している状態
    paused: bool = False
    current: int = 0
    total: int = 0
    percent: int = 0
    message: str = "待機中"
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: Optional[str] = None
    result: Optional[dict] = None


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = JobState()
        # set() = 動作中 / clear() = 一時停止中。ワーカーはこれを待つ
        self._resume = threading.Event()
        self._resume.set()
        self._cancelled = False

    def snapshot(self) -> dict:
        with self._lock:
            return asdict(self._state)

    def start(self, kind: str, target, *args) -> None:
        with self._lock:
            if self._state.running:
                raise RuntimeError(f"{self._state.kind} is already running")
            self._state = JobState(kind=kind, running=True, message="開始中...", started_at=time.time())
            self._cancelled = False
            self._resume.set()

        thread = threading.Thread(target=self._run, args=(target, args), daemon=True)
        thread.start()

    # --- 一時停止・中止 ------------------------------------------------
    def pause(self) -> bool:
        with self._lock:
            if not self._state.running or self._state.paused:
                return False
            self._state.paused = True
            self._resume.clear()
            self._state.message = "一時停止中"
            return True

    def resume(self) -> bool:
        with self._lock:
            if not self._state.running or not self._state.paused:
                return False
            self._state.paused = False
            self._state.message = "再開しました"
            self._resume.set()
            return True

    def cancel(self) -> bool:
        with self._lock:
            if not self._state.running:
                return False
            self._cancelled = True
            self._state.paused = False
            self._state.message = "停止中..."
        # 一時停止中に中止された場合、待っているワーカーを起こす
        self._resume.set()
        return True

    def should_stop(self) -> bool:
        with self._lock:
            return self._cancelled

    def wait_if_paused(self) -> None:
        """一時停止中はここで待つ。中止されると待機は解除される。"""
        self._resume.wait()

    def _run(self, target, args) -> None:
        try:
            target(*args)
            with self._lock:
                self._state.running = False
                self._state.paused = False
                # 中止された場合は進捗を 100% に書き換えない（途中で終わっている）
                if not self._cancelled:
                    self._state.percent = 100
                self._state.finished_at = time.time()
        except Exception as exc:
            with self._lock:
                self._state.running = False
                self._state.paused = False
                self._state.error = str(exc)
                self._state.message = f"エラー: {exc}"
                self._state.finished_at = time.time()
        finally:
            # 次のジョブが一時停止状態から始まらないようにする
            self._resume.set()

    def set_status(self, message: str) -> None:
        with self._lock:
            self._state.message = message

    def set_percent(self, percent: int) -> None:
        with self._lock:
            self._state.percent = max(0, min(100, int(percent)))

    def set_progress(self, current: int, total: int) -> None:
        with self._lock:
            self._state.current = int(current)
            self._state.total = int(total)
            self._state.percent = int(current / total * 100) if total else 0

    def reset(self) -> bool:
        """
        完了済みジョブの結果を破棄して待機中に戻す。

        結果を保持したままだと、画面に前回の実行結果がいつまでも残り続ける。
        実行中は破棄しない（進捗表示が消えてしまうため）。
        """
        with self._lock:
            if self._state.running:
                return False
            self._state = JobState()
            return True

    def set_result(self, result: dict) -> None:
        with self._lock:
            self._state.result = result
