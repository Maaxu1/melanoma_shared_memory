#!/usr/bin/env python3
"""
Consolida los JSON de benchmark_cache.py (Nativo y Docker), calcula media y
desviación estándar (3 semillas) para las tablas Beamer y genera las gráficas.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path("../ejecuciones")
OUT_FIGS = Path("../ejecuciones/graficas")


def load_block(env_dir: Path, block_name: str) -> List[Dict[str, Any]]:
    block_path = env_dir / block_name
    if not block_path.exists():
        return []
    runs = []
    for jf in sorted(block_path.glob("*.json")):
        runs.append(json.loads(jf.read_text(encoding="utf-8")))
    return runs


def agg(values: List[float], decimals: int = 2) -> str:
    if not values:
        return "N/A"
    mean = statistics.mean(values)
    std = statistics.stdev(values) if len(values) > 1 else 0.0
    return f"{mean:.{decimals}f} ± {std:.{decimals}f}"


def summarize_env(env_name: str) -> Dict[str, Dict[str, Any]]:
    env_dir = BASE_DIR / env_name
    blocks = [
        "bloque1_q1000",
        "bloque1_q3000",
        "bloque1_q6000",
        "bloque2_cap250",
        "bloque2_cap500",
        "bloque2_cap1000",
    ]
    summary: Dict[str, Dict[str, Any]] = {}

    for b in blocks:
        runs = load_block(env_dir, b)
        if not runs:
            continue
        summary[b] = {"n_runs": len(runs), "local": {}, "global": {}}
        base_global_times = [r["global_benchmark"]["NO-CACHE"]["total_end_to_end_ms"] for r in runs]

        for pol in ("NO-CACHE", "FIFO", "LRU"):
            loc = [r["local_benchmark"][pol] for r in runs]
            glob = [r["global_benchmark"][pol] for r in runs]
            glob_times = [g["total_end_to_end_ms"] for g in glob]
            speedups = [b_t / g_t for b_t, g_t in zip(base_global_times, glob_times)]

            summary[b]["local"][pol] = {
                "hit_rate_mean": statistics.mean(x["hit_rate_pct"] for x in loc),
                "hit_rate_std": statistics.stdev(x["hit_rate_pct"] for x in loc) if len(loc) > 1 else 0.0,
                "hit_rate_str": agg([x["hit_rate_pct"] for x in loc], 2),
                "evictions_mean": statistics.mean(x["evictions"] for x in loc),
                "evictions_std": statistics.stdev(x["evictions"] for x in loc) if len(loc) > 1 else 0.0,
                "evictions_str": agg([float(x["evictions"]) for x in loc], 1),
                "sha256_us_str": agg([x["sha256_avg_us"] for x in loc], 2),
                "read_us_str": agg([x["avg_read_ms"] * 1000.0 for x in loc], 2),
                "write_us_str": agg([x["avg_write_ms"] * 1000.0 for x in loc], 2),
                "combined_ms_str": agg([x["combined_cache_ops_ms"] for x in loc], 3),
            }

            summary[b]["global"][pol] = {
                "hit_rate_str": agg([x["hit_rate_pct"] for x in glob], 2),
                "item_hit_ms_str": agg([x["server_mean_item_hit_ms"] for x in glob], 3),
                "item_miss_ms_str": agg([x["server_mean_item_miss_ms"] for x in glob], 2),
                "total_ms_mean": statistics.mean(glob_times),
                "total_ms_std": statistics.stdev(glob_times) if len(glob_times) > 1 else 0.0,
                "total_ms_str": agg(glob_times, 1),
                "speedup_mean": statistics.mean(speedups),
                "speedup_str": agg(speedups, 2),
            }

    return summary


def print_beamer_tables(nativo: Dict[str, Any], docker: Dict[str, Any]) -> None:
    print("\n=========================================================================")
    print("DATOS PARA DIAPOSITIVA 13: NIVEL LOCAL (BLOQUE 2, Q=4000, NATIVO)")
    print("=========================================================================")
    rows_d13 = [
        ("Sin Caché (C=0)", "bloque2_cap250", "NO-CACHE"),
        ("FIFO (C=250)", "bloque2_cap250", "FIFO"),
        ("LRU (C=250)", "bloque2_cap250", "LRU"),
        ("FIFO (C=500)", "bloque2_cap500", "FIFO"),
        ("LRU (C=500)", "bloque2_cap500", "LRU"),
        ("FIFO (C=1000)", "bloque2_cap1000", "FIFO"),
        ("LRU (C=1000)", "bloque2_cap1000", "LRU"),
    ]
    for label, blk, pol in rows_d13:
        if blk not in nativo:
            continue
        d = nativo[blk]["local"][pol]
        print(
            f"{label:<18} | Hit%: {d['hit_rate_str']:<13} | Expuls: {d['evictions_str']:<12} | "
            f"SHA256(us): {d['sha256_us_str']:<11} | Lect(us): {d['read_us_str']:<10} | "
            f"Escr(us): {d['write_us_str']:<10} | Comb(ms): {d['combined_ms_str']}"
        )

    print("\n=========================================================================")
    print("DATOS PARA DIAPOSITIVA 17: NATIVO VS DOCKER (BLOQUE 1C, C=500, Q=6000)")
    print("=========================================================================")
    for env_label, data in (("Nativo (WSL2)", nativo), ("Docker Compose", docker)):
        if "bloque1_q6000" not in data:
            print(f"{env_label:<16} | (Aún sin datos de bloque1_q6000)")
            continue
        for pol in ("NO-CACHE", "FIFO", "LRU"):
            g = data["bloque1_q6000"]["global"][pol]
            print(
                f"{env_label:<15} | {pol:<8} | Hit%: {g['hit_rate_str']:<13} | "
                f"ItemHit(ms): {g['item_hit_ms_str']:<11} | ItemMiss(ms): {g['item_miss_ms_str']:<11} | "
                f"Total(ms): {g['total_ms_str']:<15} | Speedup: {g['speedup_str']}x"
            )

    print("\n=========================================================================")
    print("RESUMEN COMPLETO BLOQUE 1 (ESCALABILIDAD Q=1000, 3000, 6000)")
    print("=========================================================================")
    for env_label, data in (("Nativo", nativo), ("Docker", docker)):
        for blk in ("bloque1_q1000", "bloque1_q3000", "bloque1_q6000"):
            if blk not in data:
                continue
            for pol in ("NO-CACHE", "FIFO", "LRU"):
                g = data[blk]["global"][pol]
                print(
                    f"{env_label:<6} | {blk:<14} | {pol:<8} | Hit%: {g['hit_rate_str']:<13} | "
                    f"Total(ms): {g['total_ms_str']:<15} | Speedup: {g['speedup_str']}x"
                )


def generate_plots(nativo: Dict[str, Any], docker: Dict[str, Any]) -> None:
    try:
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        print("\n[Aviso] Instala matplotlib para generar las gráficas: pip install matplotlib")
        return

    OUT_FIGS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.3})

    # CAPTURA 4: Sensibilidad de Capacidad (Bloque 2 - Nativo)
    cap_blocks = ["bloque2_cap250", "bloque2_cap500", "bloque2_cap1000"]
    if all(b in nativo for b in cap_blocks):
        caps = ["250\n(12.5%)", "500\n(25.0%)", "1000\n(50.0%)"]
        fifo_hr = [nativo[b]["local"]["FIFO"]["hit_rate_mean"] for b in cap_blocks]
        fifo_err = [nativo[b]["local"]["FIFO"]["hit_rate_std"] for b in cap_blocks]
        lru_hr = [nativo[b]["local"]["LRU"]["hit_rate_mean"] for b in cap_blocks]
        lru_err = [nativo[b]["local"]["LRU"]["hit_rate_std"] for b in cap_blocks]

        x = np.arange(len(caps))
        w = 0.35
        fig, ax = plt.subplots(figsize=(6.2, 4.6), dpi=300)
        b1 = ax.bar(x - w / 2, fifo_hr, w, yerr=fifo_err, capsize=4, label="FIFO", color="#2b6cb0")
        b2 = ax.bar(x + w / 2, lru_hr, w, yerr=lru_err, capsize=4, label="LRU", color="#2f855a")
        ax.set_ylabel("Tasa de Aciertos / Hit Rate (%)")
        ax.set_xlabel("Capacidad de Caché (slots)")
        ax.set_title("Sensibilidad de Capacidad: FIFO vs. LRU (Q = 4,000)")
        ax.set_xticks(x)
        ax.set_xticklabels(caps)
        ax.set_ylim(0, 100)
        ax.legend()
        for bars in (b1, b2):
            for bar in bars:
                h = bar.get_height()
                ax.annotate(f"{h:.1f}%", xy=(bar.get_x() + bar.get_width() / 2, h),
                            xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)
        fig.tight_layout()
        fig.savefig(OUT_FIGS / "captura4_sensibilidad_capacidad.png")
        plt.close(fig)

    # CAPTURA 5: Escalabilidad Global vs Consultas Q (Bloque 1 - Nativo)
    q_blocks = ["bloque1_q1000", "bloque1_q3000", "bloque1_q6000"]
    if all(b in nativo for b in q_blocks):
        qs = [1000, 3000, 6000]
        fig, ax = plt.subplots(figsize=(6.2, 4.6), dpi=300)
        styles = [
            ("NO-CACHE", "Sin Caché", "#c53030", "o"),
            ("FIFO", "Caché FIFO", "#2b6cb0", "s"),
            ("LRU", "Caché LRU", "#2f855a", "^"),
        ]
        for pol, label, color, marker in styles:
            means = [nativo[b]["global"][pol]["total_ms_mean"] / 1000.0 for b in q_blocks]
            stds = [nativo[b]["global"][pol]["total_ms_std"] / 1000.0 for b in q_blocks]
            ax.errorbar(qs, means, yerr=stds, marker=marker, linewidth=2, capsize=4, label=label, color=color)

        ax.set_xlabel("Tamaño de Carga de Trabajo (Consultas Q)")
        ax.set_ylabel("Tiempo Total Global (segundos)")
        ax.set_title("Escalabilidad Global en Entorno Nativo (C = 500)")
        ax.set_xticks(qs)
        ax.legend()
        fig.tight_layout()
        fig.savefig(OUT_FIGS / "captura5_escalabilidad_carga.png")
        plt.close(fig)

    # CAPTURA 6: Comparativa Nativo vs Docker (C=500, Q=6000)
    if "bloque1_q6000" in nativo and "bloque1_q6000" in docker:
        pols = ["NO-CACHE", "FIFO", "LRU"]
        labels = ["Sin Caché", "Caché FIFO", "Caché LRU"]
        nat_s = [nativo["bloque1_q6000"]["global"][p]["total_ms_mean"] / 1000.0 for p in pols]
        doc_s = [docker["bloque1_q6000"]["global"][p]["total_ms_mean"] / 1000.0 for p in pols]

        x = np.arange(len(labels))
        w = 0.35
        fig, ax = plt.subplots(figsize=(6.4, 4.6), dpi=300)
        b1 = ax.bar(x - w / 2, nat_s, w, label="Nativo (WSL2)", color="#2b6cb0")
        b2 = ax.bar(x + w / 2, doc_s, w, label="Docker Compose", color="#dd6b20")
        ax.set_ylabel("Tiempo Total Global (segundos)")
        ax.set_title("Nativo vs. Docker Compose (C = 500, Q = 6,000)")
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.legend()
        for bars in (b1, b2):
            for bar in bars:
                h = bar.get_height()
                ax.annotate(f"{h:.1f}s", xy=(bar.get_x() + bar.get_width() / 2, h),
                            xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8)
        fig.tight_layout()
        fig.savefig(OUT_FIGS / "captura6_nativo_vs_docker.png")
        plt.close(fig)

    print(f"\nGráficas guardadas en: {OUT_FIGS.resolve()}")


if __name__ == "__main__":
    nativo_summary = summarize_env("nativo")
    docker_summary = summarize_env("docker")
    print_beamer_tables(nativo_summary, docker_summary)
    generate_plots(nativo_summary, docker_summary)