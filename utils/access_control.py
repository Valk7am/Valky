from __future__ import annotations

import json
from pathlib import Path
from threading import Lock


class AllowlistStore:
    def __init__(self, storage_file: Path) -> None:
        self._storage_file = storage_file
        self._lock = Lock()
        self._storage_file.parent.mkdir(parents=True, exist_ok=True)
        if not self._storage_file.exists():
            self._write_ids(set())

    def is_allowed(self, user_id: int) -> bool:
        with self._lock:
            return user_id in self._read_ids()

    def add_user(self, user_id: int) -> bool:
        with self._lock:
            user_ids = self._read_ids()
            if user_id in user_ids:
                return False
            user_ids.add(user_id)
            self._write_ids(user_ids)
            return True

    def _read_ids(self) -> set[int]:
        try:
            raw = json.loads(self._storage_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return set()
            ids = raw.get("allowed_user_ids", [])
            if not isinstance(ids, list):
                return set()
            return {int(item) for item in ids}
        except (OSError, ValueError, TypeError):
            return set()

    def _write_ids(self, user_ids: set[int]) -> None:
        payload = {"allowed_user_ids": sorted(user_ids)}
        self._storage_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
