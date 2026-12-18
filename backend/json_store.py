import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_JSON_PATH = Path(
    os.getenv(
        "CHORD_LOCAL_JSON_PATH",
        str(BASE_DIR / "chord_resultados" / "predicciones_chord.json"),
    )
)


class LocalPredictionJsonStore:
    """Almacén local en JSON para evitar re-descargar desde Chord o re-inferir con la CNN."""

    def __init__(self, json_path: Path = DEFAULT_JSON_PATH) -> None:
        self.json_path = Path(json_path)
        self._lock = threading.Lock()
        self._records: dict[str, dict] = {}
        self._ensure_loaded()

    def _ensure_loaded(self) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        if self.json_path.exists():
            try:
                raw = json.loads(self.json_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._records = raw
            except (json.JSONDecodeError, OSError):
                self._records = {}
        else:
            self._flush_to_disk()

    def _flush_to_disk(self) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.json_path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(self._records, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_path.replace(self.json_path)

    def get(self, filename: str) -> tuple[Optional[dict], float]:
        """Busca una predicción por nombre de imagen en el JSON local."""
        t0 = time.perf_counter()
        with self._lock:
            entry = self._records.get(filename)
            result = dict(entry) if entry is not None else None
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return result, elapsed_ms

    def put_many(self, entries: dict[str, dict]) -> float:
        """Guarda múltiples predicciones nuevas en el JSON local en una sola escritura."""
        if not entries:
            return 0.0
        t0 = time.perf_counter()
        with self._lock:
            timestamp = datetime.now().isoformat()
            for fname, data in entries.items():
                self._records[fname] = {
                    **data,
                    "updated_at": timestamp,
                }
            self._flush_to_disk()
        return (time.perf_counter() - t0) * 1000.0

    def clear(self) -> None:
        """Vacía el archivo JSON local (útil al iniciar una corrida experimental en frío)."""
        with self._lock:
            self._records.clear()
            self._flush_to_disk()

    def count(self) -> int:
        with self._lock:
            return len(self._records)


local_json_store = LocalPredictionJsonStore()