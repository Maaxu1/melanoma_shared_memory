#!/usr/bin/env python3
"""
Benchmark automatizado: Comparación de políticas de caché FIFO vs LRU vs Sin Caché
bajo carga de trabajo con distribución exponencial.

Ejecuta exactamente la misma traza de consultas en dos niveles:
1. Nivel Local  : Estructura PredictionCache aislada en RAM + costo de SHA-256.
2. Nivel Global : Peticiones HTTP completas extremo a extremo contra FastAPI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

from cache_manager import PredictionCache

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def load_unique_images(images_dir: Path, num_unique: int) -> List[Dict[str, Any]]:
    """Carga imágenes únicas deduplicadas por SHA-256 desde el directorio indicado."""
    if not images_dir.exists() or not images_dir.is_dir():
        raise FileNotFoundError(f"El directorio de imágenes no existe: {images_dir}")

    unique_pool: List[Dict[str, Any]] = []
    seen_hashes: set[str] = set()

    for path in sorted(images_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        raw_bytes = path.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()
        if sha in seen_hashes:
            continue
        seen_hashes.add(sha)
        unique_pool.append(
            {
                "filename": path.name,
                "sha256": sha,
                "bytes": raw_bytes,
            }
        )
        if len(unique_pool) >= num_unique:
            break

    if len(unique_pool) < num_unique:
        raise ValueError(
            f"Se solicitaron {num_unique} imágenes únicas, pero solo se encontraron "
            f"{len(unique_pool)} en '{images_dir}'."
        )

    return unique_pool


def generate_exponential_trace(
    num_unique: int,
    num_queries: int,
    exp_scale: float,
    seed: int,
) -> List[int]:
    """
    Genera una secuencia de índices [0, num_unique - 1] siguiendo una distribución
    exponencial truncada (sin plegamiento por módulo).
    """
    rng = np.random.default_rng(seed)
    trace: List[int] = []
    while len(trace) < num_queries:
        batch = rng.exponential(scale=exp_scale, size=num_queries - len(trace))
        valid = [int(val) for val in batch if int(val) < num_unique]
        trace.extend(valid)
    return trace[:num_queries]


def _encode_multipart(
    fields: Dict[str, str],
    files: List[Tuple[str, bytes, str]],
) -> Tuple[bytes, str]:
    boundary = f"----BenchmarkBoundary{uuid.uuid4().hex}"
    chunks: List[bytes] = []

    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )

    for filename, content, content_type in files:
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            (
                f'Content-Disposition: form-data; name="files"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
        )
        chunks.append(content)
        chunks.append(b"\r\n")

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def http_post_json(url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_post_multipart(
    url: str,
    fields: Dict[str, str],
    files: List[Tuple[str, bytes, str]],
) -> Dict[str, Any]:
    body, content_type = _encode_multipart(fields, files)
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": content_type},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_local_benchmark(
    pool: List[Dict[str, Any]],
    trace: List[int],
    capacity: int,
) -> Dict[str, Dict[str, Any]]:
    """Ejecuta la traza directamente sobre PredictionCache en RAM (nivel local) y mide SHA-256."""
    results: Dict[str, Dict[str, Any]] = {}

    # 1. Línea base Sin Caché (nivel local: sin hashing ni estructura de caché)
    t0 = time.perf_counter()
    for idx in trace:
        _ = pool[idx]["bytes"]
    no_cache_ms = (time.perf_counter() - t0) * 1000.0

    results["NO-CACHE"] = {
        "scenario": "Sin Caché (Local)",
        "policy": "NONE",
        "queries": len(trace),
        "hits": 0,
        "misses": len(trace),
        "hit_rate_pct": 0.0,
        "evictions": 0,
        "sha256_total_ms": 0.0,
        "sha256_avg_us": 0.0,
        "total_read_ms": 0.0,
        "avg_read_ms": 0.0,
        "total_write_ms": 0.0,
        "avg_write_ms": 0.0,
        "combined_cache_ops_ms": 0.0,
        "wall_time_ms": round(no_cache_ms, 4),
    }

    # 2. Políticas FIFO y LRU (incluyendo medición explícita del overhead SHA-256)
    for policy in ("FIFO", "LRU"):
        cache = PredictionCache(capacity=capacity, policy=policy)  # type: ignore[arg-type]
        sha_total_ms = 0.0
        t_wall_start = time.perf_counter()

        for idx in trace:
            raw_bytes = pool[idx]["bytes"]

            t_hash = time.perf_counter()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            sha_total_ms += (time.perf_counter() - t_hash) * 1000.0

            hit_entry, _ = cache.get(sha)
            if hit_entry is None:
                cache.put(
                    sha,
                    {
                        "sha256": sha,
                        "prob_maligno": 0.1234,
                        "prob_benigno": 0.8766,
                        "diagnostico": "Melanoma benigno",
                        "confianza": 0.8766,
                    },
                )

        wall_ms = (time.perf_counter() - t_wall_start) * 1000.0
        stats = cache.get_stats()
        avg_sha_us = (sha_total_ms / len(trace)) * 1000.0 if trace else 0.0

        results[policy] = {
            "scenario": f"Caché {policy} (Local)",
            "policy": policy,
            "queries": len(trace),
            "hits": stats["total_hits"],
            "misses": stats["total_misses"],
            "hit_rate_pct": stats["global_hit_rate_pct"],
            "evictions": stats["total_evictions"],
            "sha256_total_ms": round(sha_total_ms, 4),
            "sha256_avg_us": round(avg_sha_us, 3),
            "total_read_ms": stats["total_read_ms"],
            "avg_read_ms": stats["avg_read_ms"],
            "total_write_ms": stats["total_write_ms"],
            "avg_write_ms": stats["avg_write_ms"],
            "combined_cache_ops_ms": round(
                stats["total_read_ms"] + stats["total_write_ms"], 6
            ),
            "wall_time_ms": round(wall_ms, 4),
        }

    return results


def run_global_benchmark(
    api_base: str,
    pool: List[Dict[str, Any]],
    trace: List[int],
    capacity: int,
    buffer_mode: str,
    batch_size: int,
) -> Dict[str, Dict[str, Any]]:
    """Ejecuta exactamente la misma traza vía HTTP de extremo a extremo."""
    results: Dict[str, Dict[str, Any]] = {}
    predict_url = f"{api_base}/predict/batch-buffer"
    policy_url = f"{api_base}/cache/policy"

    batches = [trace[i : i + batch_size] for i in range(0, len(trace), batch_size)]

    scenarios = [
        ("NO-CACHE", "Sin Caché (Global)", False, "FIFO"),
        ("FIFO", "Caché FIFO (Global)", True, "FIFO"),
        ("LRU", "Caché LRU (Global)", True, "LRU"),
    ]

    for key, label, use_cache, policy in scenarios:
        http_post_json(
            policy_url,
            {"policy": policy, "capacity": capacity, "clear": True},
        )

        batch_latencies_ms: List[float] = []
        item_hit_latencies_ms: List[float] = []
        item_miss_latencies_ms: List[float] = []
        total_hits = 0
        total_misses = 0
        latest_stats: Dict[str, Any] = {}

        t_global_start = time.perf_counter()

        for batch_indices in batches:
            files_payload = [
                (
                    pool[idx]["filename"],
                    pool[idx]["bytes"],
                    "image/jpeg",
                )
                for idx in batch_indices
            ]

            t_req = time.perf_counter()
            resp = http_post_multipart(
                predict_url,
                fields={
                    "buffer_mode": buffer_mode,
                    "use_cache": "true" if use_cache else "false",
                },
                files=files_payload,
            )
            req_ms = (time.perf_counter() - t_req) * 1000.0
            batch_latencies_ms.append(req_ms)

            latest_stats = resp.get("cache_stats", {})
            batch_metrics = resp.get("batch_cache_metrics", {})
            total_hits += batch_metrics.get("hits", 0)
            total_misses += batch_metrics.get("misses", len(batch_indices))

            for item in resp.get("resultados", []):
                status = item.get("cache_status")
                t_item = item.get("tiempo_ms")
                if isinstance(t_item, (int, float)):
                    if status == "HIT":
                        item_hit_latencies_ms.append(float(t_item))
                    elif status in ("MISS", "NO-CACHE"):
                        item_miss_latencies_ms.append(float(t_item))

        total_global_ms = (time.perf_counter() - t_global_start) * 1000.0
        total_queries = len(trace)
        hit_rate = round((total_hits / total_queries) * 100.0, 2) if total_queries else 0.0

        results[key] = {
            "scenario": label,
            "policy": key,
            "queries": total_queries,
            "batch_size": batch_size,
            "buffer_mode": buffer_mode,
            "hits": total_hits,
            "misses": total_misses,
            "hit_rate_pct": hit_rate,
            "evictions": latest_stats.get("total_evictions", 0) if use_cache else 0,
            "internal_read_ms": latest_stats.get("total_read_ms", 0.0) if use_cache else 0.0,
            "internal_avg_read_ms": latest_stats.get("avg_read_ms", 0.0) if use_cache else 0.0,
            "internal_write_ms": latest_stats.get("total_write_ms", 0.0) if use_cache else 0.0,
            "internal_avg_write_ms": latest_stats.get("avg_write_ms", 0.0) if use_cache else 0.0,
            "total_end_to_end_ms": round(total_global_ms, 2),
            "mean_batch_request_ms": round(statistics.mean(batch_latencies_ms), 2),
            "mean_per_query_end_to_end_ms": round(total_global_ms / max(total_queries, 1), 3),
            "server_mean_item_hit_ms": (
                round(statistics.mean(item_hit_latencies_ms), 4)
                if item_hit_latencies_ms
                else 0.0
            ),
            "server_mean_item_miss_ms": (
                round(statistics.mean(item_miss_latencies_ms), 4)
                if item_miss_latencies_ms
                else 0.0
            ),
        }

    return results


def build_summary_text(
    meta: Dict[str, Any],
    local_res: Dict[str, Dict[str, Any]],
    global_res: Dict[str, Dict[str, Any]],
) -> str:
    baseline_ms = global_res["NO-CACHE"]["total_end_to_end_ms"]
    fifo_ms = global_res["FIFO"]["total_end_to_end_ms"]
    lru_ms = global_res["LRU"]["total_end_to_end_ms"]

    fifo_speedup = round(baseline_ms / fifo_ms, 2) if fifo_ms > 0 else 0.0
    lru_speedup = round(baseline_ms / lru_ms, 2) if lru_ms > 0 else 0.0
    fifo_reduction = round(((baseline_ms - fifo_ms) / baseline_ms) * 100.0, 2) if baseline_ms > 0 else 0.0
    lru_reduction = round(((baseline_ms - lru_ms) / baseline_ms) * 100.0, 2) if baseline_ms > 0 else 0.0

    lines = [
        "BENCHMARK COMPARATIVO: SIN CACHÉ vs FIFO vs LRU (DISTRIBUCIÓN EXPONENCIAL)",
        "============================================================================",
        f"Fecha             : {meta['generated_at']}",
        f"Imágenes únicas   : {meta['num_unique']} (Capacidad caché: {meta['capacity']})",
        f"Total consultas   : {meta['num_queries']} (Batch size HTTP: {meta['batch_size']})",
        f"Escala exponencial: {meta['exp_scale']} | Semilla: {meta['seed']}",
        f"Modo buffer HTTP  : {meta['buffer_mode']}",
        "",
        "1. NIVEL LOCAL (ESTRUCTURA AISLADA EN RAM + OVERHEAD SHA-256)",
        "----------------------------------------------------------------------------",
        f"{'Escenario':<22} | {'Hit%':>6} | {'Expuls.':>7} | {'SHA256(ms)':>10} | {'Lect.Hits(ms)':>13} | {'Escr.Miss(ms)':>13}",
        "-" * 88,
    ]

    for key in ("NO-CACHE", "FIFO", "LRU"):
        r = local_res[key]
        lines.append(
            f"{r['scenario']:<22} | {r['hit_rate_pct']:>5.2f}% | {r['evictions']:>7} | "
            f"{r['sha256_total_ms']:>10.4f} | {r['total_read_ms']:>13.6f} | {r['total_write_ms']:>13.6f}"
        )

    lines.extend(
        [
            "",
            "2. NIVEL GLOBAL (SISTEMA COMPLETO EXTREMO A EXTREMO VÍA HTTP)",
            "----------------------------------------------------------------------------",
            f"{'Escenario':<22} | {'Hits':>5} | {'Miss':>5} | {'Hit%':>6} | {'Expuls.':>7} | {'Total(ms)':>10} | {'ItemHit(ms)':>11} | {'ItemMiss(ms)':>12}",
            "-" * 102,
        ]
    )

    for key in ("NO-CACHE", "FIFO", "LRU"):
        r = global_res[key]
        lines.append(
            f"{r['scenario']:<22} | {r['hits']:>5} | {r['misses']:>5} | "
            f"{r['hit_rate_pct']:>5.2f}% | {r['evictions']:>7} | "
            f"{r['total_end_to_end_ms']:>10.2f} | {r['server_mean_item_hit_ms']:>11.4f} | {r['server_mean_item_miss_ms']:>12.4f}"
        )

    lines.extend(
        [
            "",
            "3. MEJORA FRENTE A EJECUCIÓN SIN CACHÉ (NIVEL GLOBAL)",
            "----------------------------------------------------------------------------",
            f"  FIFO vs Sin Caché : {fifo_speedup}x más rápido (reducción del {fifo_reduction}% en tiempo total)",
            f"  LRU  vs Sin Caché : {lru_speedup}x más rápido (reducción del {lru_reduction}% en tiempo total)",
        ]
    )

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark FIFO vs LRU vs Sin Caché con carga exponencial."
    )
    parser.add_argument("--images-dir", type=Path, required=True)
    parser.add_argument("--num-unique", type=int, default=2000)
    parser.add_argument("--capacity", type=int, default=500)
    parser.add_argument("--num-queries", type=int, default=3000)
    parser.add_argument("--exp-scale", type=float, default=300.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--buffer-mode", choices=["ram", "disk"], default="ram")
    parser.add_argument("--api-url", type=str, default="http://localhost:8001")
    parser.add_argument("--output-dir", type=Path, default=Path("../ejecuciones"))
    args = parser.parse_args()

    if args.num_unique <= args.capacity:
        raise ValueError(
            f"--num-unique ({args.num_unique}) debe ser estrictamente mayor que "
            f"--capacity ({args.capacity}) para forzar reemplazos en caché."
        )

    pool = load_unique_images(args.images_dir, args.num_unique)
    trace = generate_exponential_trace(
        num_unique=args.num_unique,
        num_queries=args.num_queries,
        exp_scale=args.exp_scale,
        seed=args.seed,
    )

    local_results = run_local_benchmark(pool, trace, args.capacity)
    global_results = run_global_benchmark(
        api_base=args.api_url.rstrip("/"),
        pool=pool,
        trace=trace,
        capacity=args.capacity,
        buffer_mode=args.buffer_mode,
        batch_size=args.batch_size,
    )

    meta = {
        "generated_at": datetime.now().isoformat(),
        "images_dir": str(args.images_dir),
        "num_unique": args.num_unique,
        "capacity": args.capacity,
        "num_queries": args.num_queries,
        "exp_scale": args.exp_scale,
        "seed": args.seed,
        "batch_size": args.batch_size,
        "buffer_mode": args.buffer_mode,
    }

    report_txt = build_summary_text(meta, local_results, global_results)
    print("\n" + report_txt + "\n")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    txt_path = args.output_dir / f"benchmark_fifo_lru_{stamp}.txt"
    json_path = args.output_dir / f"benchmark_fifo_lru_{stamp}.json"

    txt_path.write_text(report_txt, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "metadata": meta,
                "local_benchmark": local_results,
                "global_benchmark": global_results,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Reportes guardados en:\n  - {txt_path}\n  - {json_path}")


if __name__ == "__main__":
    main()