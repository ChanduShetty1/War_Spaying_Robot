"""Starts / stops the detector process that opens the camera window."""
from __future__ import annotations

import atexit
import re
import subprocess
import sys
import threading
import time

import config

LOG_FILE = config.LOG_DIR / "detector.log"
_SOURCE_RE = re.compile(r"^(\d{1,2}|(rtsp|rtmp|http|https)://\S{3,300})$", re.IGNORECASE)


def valid_source(raw: str) -> bool:
    return bool(_SOURCE_RE.match((raw or "").strip()))


class DetectorManager:
    """Only one detector can own the camera at a time."""

    def __init__(self):
        self._lock = threading.RLock()
        self._proc = None
        self._log_handle = None
        self.mode = None
        self.source = None
        self.started_at = None
        self.last_result = None  # {"state": "stopped"|"error", "mode":..., "message":...}
        atexit.register(self.stop)

    # -- helpers ----------------------------------------------------------
    def _build_cmd(self, mode: str, source: str, user_id: int) -> list:
        return [
            sys.executable, "-u", "-m", "detectors.run_detector",
            "--mode", mode, "--source", source, "--user-id", str(user_id),
            "--stop-file", str(config.STOP_FILE),
        ]

    def _log_tail(self, max_bytes: int = 6000) -> str:
        try:
            with open(LOG_FILE, "rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - max_bytes))
                return fh.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def _close_log(self) -> None:
        if self._log_handle:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None

    def _reap(self) -> None:
        """If the process has exited, record how it ended."""
        if self._proc is None:
            return
        code = self._proc.poll()
        if code is None:
            return
        tail = self._log_tail()
        errors = [ln[6:].strip() for ln in tail.splitlines() if ln.startswith("ERROR:")]
        if errors:
            self.last_result = {"state": "error", "mode": self.mode, "message": errors[-1]}
        elif code <= 0:  # 0 = normal exit, negative = stopped by a signal
            self.last_result = {"state": "stopped", "mode": self.mode, "message": "Detection stopped."}
        else:  # crashed without our own message (e.g. a traceback)
            last = (tail.strip().splitlines() or ["Detector exited unexpectedly."])[-1]
            self.last_result = {"state": "error", "mode": self.mode, "message": last}
        self._close_log()
        self._proc = None
        self.mode = self.source = self.started_at = None

    # -- public API -----------------------------------------------------------
    def start(self, mode: str, source: str, user_id: int) -> dict:
        with self._lock:
            self._reap()
            if self._proc is not None:
                if self.mode == mode and self.source == source:
                    return self.status()
                self._stop_locked()
            config.STOP_FILE.unlink(missing_ok=True)
            self._log_handle = open(LOG_FILE, "wb")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no extra console on Windows
            self._proc = subprocess.Popen(
                self._build_cmd(mode, source, user_id),
                cwd=str(config.BASE_DIR),
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            self.mode, self.source, self.started_at = mode, source, time.time()
            self.last_result = None
            return self.status()

    def _stop_locked(self) -> None:
        proc = self._proc
        if proc is None:
            return
        config.STOP_FILE.touch()  # polite request: the detector checks this file every frame
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        config.STOP_FILE.unlink(missing_ok=True)
        stopped_mode = self.mode
        self._close_log()
        self._proc = None
        self.mode = self.source = self.started_at = None
        self.last_result = {"state": "stopped", "mode": stopped_mode, "message": "Detection stopped."}

    def stop(self) -> dict:
        with self._lock:
            self._reap()
            self._stop_locked()
            return self.status()

    def status(self) -> dict:
        with self._lock:
            self._reap()
            if self._proc is None:
                res = self.last_result or {"state": "idle", "mode": None, "message": ""}
                return {"running": False, "state": res["state"], "mode": res["mode"],
                        "message": res["message"], "source": None, "uptime": 0}
            ready = "detection started" in self._log_tail()
            return {
                "running": True,
                "state": "running" if ready else "starting",
                "mode": self.mode,
                "message": "" if ready else "Loading model and opening camera...",
                "source": self.source,
                "uptime": int(time.time() - self.started_at),
            }


manager = DetectorManager()
