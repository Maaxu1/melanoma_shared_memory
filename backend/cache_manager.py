from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Literal, Optional, Tuple

CachePolicy = Literal["FIFO", "LRU"]


class PredictionCache:
    """
    Caché en memoria indexada por SHA-256 con soporte intercambiable entre
    políticas de reemplazo FIFO y LRU, y cronómetros internos de alta precisión
    para lecturas (hits) y escrituras/expulsiones (misses).
    """

    def __init__(self, capacity: int = 1000, policy: CachePolicy = "FIFO") -> None:
        if capacity <= 0:
            raise ValueError("La capacidad de la caché debe ser mayor a 0.")
        normalized_policy = self._validate_policy(policy)

        self.capacity: int = capacity
        self.policy: CachePolicy = normalized_policy
        self._store: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()

        # Contadores de operación
        self.total_hits: int = 0
        self.total_misses: int = 0
        self.total_evictions: int = 0

        # Cronómetros internos de alta precisión (ms)
        self.total_read_ms: float = 0.0
        self.read_count: int = 0
        self.total_write_ms: float = 0.0
        self.write_count: int = 0

    @staticmethod
    def _validate_policy(policy: str) -> CachePolicy:
        upper = policy.strip().upper()
        if upper not in ("FIFO", "LRU"):
            raise ValueError(
                f"Política de caché no soportada: '{policy}'. Use 'FIFO' o 'LRU'."
            )
        return upper  # type: ignore[return-value]

    def get(self, sha256: str) -> Tuple[Optional[Dict[str, Any]], float]:
        """
        Consulta una entrada por SHA-256.
        Retorna (entrada_o_None, tiempo_puro_lectura_ms).
        En modo LRU mueve la clave al final (más recientemente usada);
        en modo FIFO conserva su orden original de inserción.
        """
        with self._lock:
            t0 = time.perf_counter()
            entry = self._store.get(sha256)
            if entry is not None:
                if self.policy == "LRU":
                    self._store.move_to_end(sha256, last=True)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.total_hits += 1
                self.total_read_ms += elapsed_ms
                self.read_count += 1
                return dict(entry), elapsed_ms

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.total_misses += 1
            return None, elapsed_ms

    def put(self, sha256: str, prediction: Dict[str, Any]) -> Tuple[float, bool]:
        """
        Inserta o actualiza una predicción asociada a su SHA-256.
        Retorna (tiempo_puro_escritura_expulsion_ms, hubo_expulsion).
        """
        with self._lock:
            t0 = time.perf_counter()
            evicted = False

            if sha256 in self._store:
                self._store[sha256] = dict(prediction)
                if self.policy == "LRU":
                    self._store.move_to_end(sha256, last=True)
            else:
                while len(self._store) >= self.capacity:
                    self._store.popitem(last=False)
                    self.total_evictions += 1
                    evicted = True
                self._store[sha256] = dict(prediction)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.total_write_ms += elapsed_ms
            self.write_count += 1
            return elapsed_ms, evicted

    def lookup_many(
        self,
        hashes: List[str],
        record_misses: bool = False,
    ) -> Dict[str, Any]:
        """
        Consulta un lote de hashes SHA-256 midiendo el tiempo puro de lectura en hits.
        Por defecto (record_misses=False) evita incrementar total_misses dos veces
        cuando los misses se envían inmediatamente a los endpoints de inferencia.
        """
        t_batch_start = time.perf_counter()
        hits: Dict[str, Dict[str, Any]] = {}
        misses: List[str] = []
        batch_read_ms = 0.0

        with self._lock:
            for sha in hashes:
                t0 = time.perf_counter()
                entry = self._store.get(sha)
                if entry is not None:
                    if self.policy == "LRU":
                        self._store.move_to_end(sha, last=True)
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    self.total_hits += 1
                    self.total_read_ms += elapsed_ms
                    self.read_count += 1
                    batch_read_ms += elapsed_ms
                    hits[sha] = dict(entry)
                else:
                    if record_misses:
                        self.total_misses += 1
                    misses.append(sha)

            stats_snapshot = self._get_stats_unlocked()

        lookup_ms = round((time.perf_counter() - t_batch_start) * 1000.0, 4)
        total_req = len(hashes)
        hits_count = len(hashes) - len(misses)
        misses_count = len(misses)
        hit_rate_pct = (
            round((hits_count / total_req) * 100.0, 2) if total_req > 0 else 0.0
        )

        return {
            "hits": hits,
            "misses": misses,
            "hits_count": hits_count,
            "misses_count": misses_count,
            "hit_rate_pct": hit_rate_pct,
            "lookup_ms": lookup_ms,
            "read_ms": round(batch_read_ms, 6),
            "cache_stats": stats_snapshot,
        }

    def set_policy(
        self,
        policy: Optional[str] = None,
        capacity: Optional[int] = None,
        clear: bool = False,
    ) -> Dict[str, Any]:
        """
        Cambia dinámicamente entre FIFO y LRU, ajusta la capacidad máxima y,
        opcionalmente, reinicia el contenido y las métricas.
        """
        with self._lock:
            if policy is not None:
                self.policy = self._validate_policy(policy)

            if capacity is not None:
                if capacity <= 0:
                    raise ValueError("La capacidad debe ser mayor a 0.")
                self.capacity = capacity
                while len(self._store) > self.capacity:
                    self._store.popitem(last=False)
                    self.total_evictions += 1

            if clear:
                self._reset_unlocked()

            return self._get_stats_unlocked()

    def clear(self) -> Dict[str, Any]:
        with self._lock:
            self._reset_unlocked()
            return self._get_stats_unlocked()

    def _reset_unlocked(self) -> None:
        self._store.clear()
        self.total_hits = 0
        self.total_misses = 0
        self.total_evictions = 0
        self.total_read_ms = 0.0
        self.read_count = 0
        self.total_write_ms = 0.0
        self.write_count = 0

    def _get_stats_unlocked(self) -> Dict[str, Any]:
        size = len(self._store)
        total_ops = self.total_hits + self.total_misses
        global_hit_rate = (
            round((self.total_hits / total_ops) * 100.0, 2) if total_ops > 0 else 0.0
        )
        usage_pct = (
            round((size / self.capacity) * 100.0, 2) if self.capacity > 0 else 0.0
        )
        avg_read_ms = (
            round(self.total_read_ms / self.read_count, 6)
            if self.read_count > 0
            else 0.0
        )
        avg_write_ms = (
            round(self.total_write_ms / self.write_count, 6)
            if self.write_count > 0
            else 0.0
        )

        return {
            "policy": self.policy,
            "size": size,
            "capacity": self.capacity,
            "usage_pct": usage_pct,
            "total_hits": self.total_hits,
            "total_misses": self.total_misses,
            "total_evictions": self.total_evictions,
            "global_hit_rate_pct": global_hit_rate,
            "total_read_ms": round(self.total_read_ms, 6),
            "avg_read_ms": avg_read_ms,
            "total_write_ms": round(self.total_write_ms, 6),
            "avg_write_ms": avg_write_ms,
        }

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            return self._get_stats_unlocked()


DEFAULT_CACHE_CAPACITY = int(os.getenv("CACHE_MAX_SIZE") or "1000")
DEFAULT_CACHE_POLICY: CachePolicy = PredictionCache._validate_policy(
    os.getenv("CACHE_POLICY") or "FIFO"
)
prediction_cache = PredictionCache(
    capacity=DEFAULT_CACHE_CAPACITY,
    policy=DEFAULT_CACHE_POLICY,
)