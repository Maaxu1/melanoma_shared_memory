import argparse
import csv
import statistics
import time
from pathlib import Path
import numpy as np
import requests

EXTENSIONES_VALIDAS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def cargar_catalogo_nombres(
    names_csv: Path | None, images_dir: Path | None, num_unique: int
) -> list[str]:
    nombres: list[str] = []

    if names_csv is not None and names_csv.is_file():
        with names_csv.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                archivo = (row.get("archivo") or "").strip()
                estado = (row.get("estado_http") or "").strip()
                if archivo and estado in {"200", "201", ""}:
                    nombres.append(archivo)
    elif images_dir is not None and images_dir.is_dir():
        nombres = sorted(
            p.name
            for p in images_dir.iterdir()
            if p.is_file() and p.suffix.lower() in EXTENSIONES_VALIDAS
        )
    else:
        raise ValueError("Debes proporcionar --names-csv o --images-dir válido.")

    if len(nombres) < num_unique:
        raise ValueError(
            f"El catálogo solo tiene {len(nombres)} imágenes, se pidieron {num_unique}."
        )
    return nombres[:num_unique]


def generar_secuencia_exponencial(
    catalogo: list[str], num_queries: int, exp_scale: float, seed: int
) -> list[str]:
    rng = np.random.default_rng(seed)
    n = len(catalogo)
    muestras = rng.exponential(scale=exp_scale, size=num_queries)
    indices = np.clip(np.floor(muestras).astype(int), 0, n - 1)
    return [catalogo[i] for i in indices]


def ejecutar_escenario(
    sesion: requests.Session,
    api_url: str,
    chord_url: str,
    consultas: list[str],
    batch_size: int,
    policy: str | None,
    capacity: int,
    use_json_store: bool,
    chord_cache_policy: str | None,
) -> dict:
    # Limpiar caché RAM antes de cada escenario
    sesion.post(f"{api_url}/cache/clear", timeout=15).raise_for_status()
    use_local_cache = policy is not None
    if use_local_cache:
        sesion.post(
            f"{api_url}/cache/policy",
            json={"policy": policy, "capacity": capacity, "clear": True},
            timeout=15,
        ).raise_for_status()

    total_ram_hits = 0
    total_json_hits = 0
    total_chord_misses = 0
    total_chord_node_hits = 0
    total_chord_dl_ms = 0.0
    total_cnn_ms = 0.0
    hops_acumulados: list[float] = []
    latencias_lote_ms: list[float] = []

    t_inicio = time.perf_counter()

    for idx_lote, start in enumerate(range(0, len(consultas), batch_size)):
        lote = consultas[start : start + batch_size]
        payload = {
            "filenames": lote,
            "chord_url": chord_url,
            "chord_cache_policy": chord_cache_policy,
            "buffer_mode": "ram",
            "use_local_cache": use_local_cache,
            "use_json_store": use_json_store,
            "clear_json": (idx_lote == 0),  # Inicia en frío en el primer lote de cada corrida
        }

        t_lote = time.perf_counter()
        resp = sesion.post(f"{api_url}/predict/chord-batch-placeholder", json=payload) if False else sesion.post(
            f"{api_url}/predict/chord-names", json=payload, timeout=120
        )
        resp.raise_for_status()
        latencias_lote_ms.append((time.perf_counter() - t_lote) * 1000.0)

        data = resp.json()
        m = data["jerarquia_metricas"]
        total_ram_hits += m["nivel1_cache_ram_hits"]
        total_json_hits += m["nivel2_json_local_hits"]
        total_chord_misses += m["nivel3_chord_misses"]
        total_chord_node_hits += m["nivel3_chord_node_hits"]
        total_chord_dl_ms += m["nivel3_chord_download_ms"]
        total_cnn_ms += m["nivel3_inferencia_cnn_ms"]
        if m["nivel3_chord_misses"] > 0:
            hops_acumulados.append(m["nivel3_chord_avg_hops"])

    tiempo_total_ms = (time.perf_counter() - t_inicio) * 1000.0
    q = len(consultas)

    return {
        "escenario": f"RAM-{policy}" if use_local_cache else "Sin-Cache-RAM",
        "use_json_store": use_json_store,
        "total_consultas": q,
        "ram_hits": total_ram_hits,
        "ram_hit_pct": round((total_ram_hits / q) * 100.0, 2),
        "json_hits": total_json_hits,
        "json_hit_pct": round((total_json_hits / q) * 100.0, 2),
        "chord_misses": total_chord_misses,
        "chord_node_hits": total_chord_node_hits,
        "chord_avg_hops": round(statistics.mean(hops_acumulados), 4) if hops_acumulados else 0.0,
        "chord_download_ms": round(total_chord_dl_ms, 2),
        "cnn_infer_ms": round(total_cnn_ms, 2),
        "tiempo_total_ms": round(tiempo_total_ms, 2),
        "lote_media_ms": round(statistics.mean(latencias_lote_ms), 2),
        "lote_desv_ms": round(statistics.stdev(latencias_lote_ms), 2) if len(latencias_lote_ms) > 1 else 0.0,
        "lote_mediana_ms": round(statistics.median(latencias_lote_ms), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Experimentación exponencial sobre jerarquía Caché RAM -> JSON Local -> Chord."
    )
    parser.add_argument("--names-csv", type=Path, default=None, help="CSV generado por subir_chord.py")
    parser.add_argument("--images-dir", type=Path, default=None, help="Carpeta local con las 1000 imágenes")
    parser.add_argument("--num-unique", type=int, default=1000)
    parser.add_argument("--capacity", type=int, default=250)
    parser.add_argument("--num-queries", type=int, default=2000)
    parser.add_argument("--exp-scale", type=float, default=300.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--chord-url", default="http://148.247.204.174:8000")
    parser.add_argument("--chord-cache-policy", choices=["lru", "fifo", "none"], default=None)
    parser.add_argument("--output-csv", type=Path, default=Path("../ejecuciones/experimento_chord.csv"))
    args = parser.parse_args()

    catalogo = cargar_catalogo_nombres(args.names_csv, args.images_dir, args.num_unique)
    consultas = generar_secuencia_exponencial(catalogo, args.num_queries, args.exp_scale, args.seed)

    print(
        f"Iniciando experimento Chord | U={args.num_unique} | C={args.capacity} | "
        f"Q={args.num_queries} | beta={args.exp_scale} | seed={args.seed}\n"
    )

    resultados_tabla = []
    with requests.Session() as sesion:
        for policy in [None, "FIFO", "LRU"]:
            nombre_esc = f"Caché {policy}" if policy else "Sin Caché RAM"
            print(f"Ejecutando {nombre_esc} (con respaldo JSON local -> Chord)...")
            res = ejecutar_escenario(
                sesion=sesion,
                api_url=args.api_url.rstrip("/"),
                chord_url=args.chord_url.rstrip("/"),
                consultas=consultas,
                batch_size=args.batch_size,
                policy=policy,
                capacity=args.capacity,
                use_json_store=True,
                chord_cache_policy=args.chord_cache_policy,
            )
            resultados_tabla.append(res)

    args.output_csv.parent.mkdir(parents=True, exist_ok=True)
    campos = list(resultados_tabla[0].keys())
    with args.output_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(resultados_tabla)

    print("\nEscenario     | RAM Hit% | JSON Hit% | Chord Miss | Avg Hops | Total (ms)")
    print("-" * 76)
    for r in resultados_tabla:
        print(
            f"{r['escenario']:<13} | {r['ram_hit_pct']:>7.2f}% | {r['json_hit_pct']:>8.2f}% | "
            f"{r['chord_misses']:>10} | {r['chord_avg_hops']:>8.2f} | {r['tiempo_total_ms']:>10.2f}"
        )
    print(f"\nCSV guardado en: {args.output_csv.resolve()}")


if __name__ == "__main__":
    main()