import multiprocessing as mp

mp.set_start_method("fork", force=True)

import hashlib
import io
import json
import os
import time
from pathlib import Path
from typing import List, Literal, Optional


import numpy as np
import tensorflow as tf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field

from cache_manager import prediction_cache
from kax_manager import KaxBufferManager

from chord_client import DEFAULT_CHORD_URL, descargar_lote_chord
from json_store import local_json_store

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = Path(
    os.getenv("MODEL_PATH", str(BASE_DIR / "melanoma_cnn_classifier.keras"))
)

TARGET_SIZE = (128, 128)

app = FastAPI(title="Melanoma CNN Inference API", version="1.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

model = tf.keras.models.load_model(MODEL_PATH)
kax_buf = KaxBufferManager()


class CacheLookupRequest(BaseModel):
    hashes: List[str]


class CachePolicyRequest(BaseModel):
    policy: Optional[str] = Field(default=None, description="FIFO o LRU")
    capacity: Optional[int] = Field(default=None, gt=0)
    clear: bool = False

class ChordNamesRequest(BaseModel):
    filenames: List[str] = Field(..., min_length=1)
    chord_url: str = Field(default=DEFAULT_CHORD_URL)
    chord_cache_policy: Optional[Literal["lru", "fifo", "none"]] = Field(
        default=None,
        description="Política de caché en Chord: 'lru', 'fifo', 'none' o None (por defecto del nodo)",
    )
    buffer_mode: Literal["ram", "disk"] = Field(default="ram")
    use_local_cache: bool = Field(
        default=True,
        description="Nivel 1: Consultar caché en RAM (FIFO/LRU)",
    )
    use_json_store: bool = Field(
        default=True,
        description="Nivel 2: Consultar archivo JSON local antes de ir a Chord",
    )
    clear_json: bool = Field(
        default=False,
        description="Si es True, limpia el JSON local antes de ejecutar el lote",
    )


def compute_sha256(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def preprocess_image_bytes(raw_bytes: bytes) -> np.ndarray:
    """Redimensiona a (128, 128, 3) y normaliza a [0.0, 1.0]."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb_img = img.convert("RGB")
        resized = rgb_img.resize(TARGET_SIZE, Image.Resampling.BILINEAR)
        return np.asarray(resized, dtype=np.float32) / 255.0


def build_prediction_payload(
    filename: str,
    sha256: str,
    raw_prob: float,
    mode: str,
    elapsed_ms: float,
    cache_status: Literal["HIT", "MISS", "NO-CACHE"] = "MISS",
) -> dict:
    malignant_prob = float(np.clip(raw_prob, 0.0, 1.0))
    benign_prob = float(1.0 - malignant_prob)
    is_malignant = malignant_prob >= 0.5
    return {
        "filename": filename,
        "sha256": sha256,
        "cache_status": cache_status,
        "mode": mode,
        "prob_maligno": round(malignant_prob, 6),
        "prob_benigno": round(benign_prob, 6),
        "diagnostico": "Melanoma maligno" if is_malignant else "Melanoma benigno",
        "confianza": round(max(malignant_prob, benign_prob), 6),
        "tiempo_ms": round(elapsed_ms, 4),
    }


def cacheable_entry(pred_dict: dict) -> dict:
    return {
        "sha256": pred_dict["sha256"],
        "prob_maligno": pred_dict["prob_maligno"],
        "prob_benigno": pred_dict["prob_benigno"],
        "diagnostico": pred_dict["diagnostico"],
        "confianza": pred_dict["confianza"],
        "cached_from_mode": pred_dict["mode"],
    }


# ---------- Endpoints de Caché (FIFO / LRU) ----------


@app.post("/cache/policy")
async def cache_set_policy(payload: CachePolicyRequest):
    try:
        stats = prediction_cache.set_policy(
            policy=payload.policy,
            capacity=payload.capacity,
            clear=payload.clear,
        )
        return {
            "message": f"Política de caché actualizada a {stats['policy']}.",
            "policy": stats["policy"],
            "capacity": stats["capacity"],
            "cache_stats": stats,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/cache/lookup")
async def cache_lookup(payload: CacheLookupRequest):
    normalized_hashes = [h.strip().lower() for h in payload.hashes if h.strip()]
    return prediction_cache.lookup_many(normalized_hashes)


@app.get("/cache/stats")
async def cache_stats():
    return prediction_cache.get_stats()


@app.post("/cache/clear")
async def cache_clear():
    stats = prediction_cache.clear()
    return {
        "message": f"Caché {stats['policy']} limpiado correctamente.",
        "cache_stats": stats,
    }


# ---------- Endpoints de Inferencia ----------


@app.post("/predict/batch-buffer")
async def predict_batch_buffer(
    files: List[UploadFile] = File(...),
    buffer_mode: Literal["ram", "disk"] = Form("ram"),
    use_cache: bool = Form(True),
):
    if not files:
        raise HTTPException(
            status_code=400, detail="Debes enviar al menos una imagen."
        )

    t0 = time.perf_counter()
    raw_items: list[tuple[str, bytes, str]] = []

    for f in files:
        content = await f.read()
        raw_items.append(
            (f.filename or "imagen.jpg", content, compute_sha256(content))
        )

    results: list[Optional[dict]] = [None] * len(raw_items)
    miss_indices: list[int] = []
    miss_raw_files: list[tuple[str, bytes]] = []
    miss_hashes: list[str] = []

    batch_hits = 0
    batch_misses = 0
    batch_read_ms = 0.0
    batch_write_ms = 0.0

    for idx, (fname, content, sha256) in enumerate(raw_items):
        if use_cache:
            cached, read_ms = prediction_cache.get(sha256)
            if cached is not None:
                batch_hits += 1
                batch_read_ms += read_ms
                results[idx] = {
                    "filename": fname,
                    "sha256": sha256,
                    "cache_status": "HIT",
                    "mode": f"cache-{prediction_cache.policy.lower()}",
                    "prob_maligno": cached["prob_maligno"],
                    "prob_benigno": cached["prob_benigno"],
                    "diagnostico": cached["diagnostico"],
                    "confianza": cached["confianza"],
                    "tiempo_ms": round(read_ms, 4),
                    "indice": idx,
                }
                continue

        batch_misses += 1
        miss_indices.append(idx)
        miss_raw_files.append((fname, content))
        miss_hashes.append(sha256)

    t_buf = t_w = t_r = t_end = time.perf_counter()

    if miss_raw_files:
        # --- solo el buffer para misses (o todas si use_cache=False) ---
        t_buf = time.perf_counter()
        t_r = t_buf
        try:
            if buffer_mode == "ram":
                handle = kax_buf.write_ram_buffer(miss_raw_files)
                t_w = time.perf_counter()
                try:
                    raw_list = kax_buf.read_ram_buffer(handle)
                    t_r = time.perf_counter()
                finally:
                    kax_buf.cleanup_ram_buffer(handle)
            else:
                handle = kax_buf.write_disk_buffer(miss_raw_files)
                t_w = time.perf_counter()
                try:
                    raw_list = kax_buf.read_disk_buffer(handle)
                    t_r = time.perf_counter()
                finally:
                    kax_buf.cleanup_disk_buffer(handle)
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail=f"Error en buffer ({buffer_mode}): {exc}"
            ) from exc
        t_end = time.perf_counter()
        # --------------------------------------------------------------

        try:
            batch_tensor = np.stack(
                [preprocess_image_bytes(r) for r in raw_list], axis=0
            )
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Imagen inválida en el lote: {exc}"
            ) from exc

        preds = model.predict(batch_tensor, verbose=0).reshape(-1)
        infer_elapsed_ms = (time.perf_counter() - t_buf) * 1000.0
        per_item_ms = infer_elapsed_ms / max(len(miss_raw_files), 1)
        status_label: Literal["MISS", "NO-CACHE"] = (
            "MISS" if use_cache else "NO-CACHE"
        )

        for orig_idx, (fname, _), sha256, prob in zip(
            miss_indices, miss_raw_files, miss_hashes, preds
        ):
            item = build_prediction_payload(
                filename=fname,
                sha256=sha256,
                raw_prob=float(prob),
                mode=f"buffer-{buffer_mode}",
                elapsed_ms=per_item_ms,
                cache_status=status_label,
            )
            item["indice"] = orig_idx

            if use_cache:
                w_ms, _ = prediction_cache.put(sha256, cacheable_entry(item))
                batch_write_ms += w_ms

            results[orig_idx] = item

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    total_count = len(raw_items)
    hit_rate_pct = (
        round((batch_hits / total_count) * 100.0, 2) if total_count > 0 else 0.0
    )

    return {
        "buffer_mode": buffer_mode,
        "use_cache": use_cache,
        "cache_policy": prediction_cache.policy if use_cache else "NONE",
        "total_imagenes": total_count,
        "tiempo_total_ms": round(elapsed_ms, 2),
        "buffer_ms": {
            "write": round((t_w - t_buf) * 1000, 2),
            "read": round((t_r - t_w) * 1000, 2),
            "cleanup": round((t_end - t_r) * 1000, 2),
            "total": round((t_end - t_buf) * 1000, 2),
        },
        "batch_cache_metrics": {
            "hits": batch_hits,
            "misses": batch_misses,
            "hit_rate_pct": hit_rate_pct,
            "read_ms": round(batch_read_ms, 6),
            "write_ms": round(batch_write_ms, 6),
        },
        "cache_stats": prediction_cache.get_stats(),
        "resultados": results,
    }


@app.post("/predict/batch-stream")
async def predict_batch_stream(
    files: List[UploadFile] = File(...),
    use_cache: bool = Form(True),
):
    """
    Sin buffer compartido: procesa y predice una imagen a la vez,
    utilizando la caché activa (FIFO/LRU) o ejecutando sin caché si use_cache=False.
    """
    if not files:
        raise HTTPException(
            status_code=400, detail="Debes enviar al menos una imagen."
        )

    payloads: list[tuple[str, bytes, str]] = []
    for f in files:
        content = await f.read()
        payloads.append(
            (f.filename or "imagen.jpg", content, compute_sha256(content))
        )

    def event_generator():
        t_stream_start = time.perf_counter()
        status_label: Literal["MISS", "NO-CACHE"] = (
            "MISS" if use_cache else "NO-CACHE"
        )

        for idx, (fname, raw_bytes, sha256) in enumerate(payloads):
            if use_cache:
                cached, read_ms = prediction_cache.get(sha256)
                if cached is not None:
                    hit_item = {
                        "indice": idx,
                        "filename": fname,
                        "sha256": sha256,
                        "cache_status": "HIT",
                        "mode": f"cache-{prediction_cache.policy.lower()}",
                        "prob_maligno": cached["prob_maligno"],
                        "prob_benigno": cached["prob_benigno"],
                        "diagnostico": cached["diagnostico"],
                        "confianza": cached["confianza"],
                        "tiempo_ms": round(read_ms, 4),
                    }
                    yield json.dumps(hit_item) + "\n"
                    continue

            t_item = time.perf_counter()
            try:
                img_arr = preprocess_image_bytes(raw_bytes)
                single_input = np.expand_dims(img_arr, axis=0)
                prob = float(model.predict(single_input, verbose=0)[0][0])
                elapsed_ms = (time.perf_counter() - t_item) * 1000.0

                item = build_prediction_payload(
                    filename=fname,
                    sha256=sha256,
                    raw_prob=prob,
                    mode="no-buffer",
                    elapsed_ms=elapsed_ms,
                    cache_status=status_label,
                )
                item["indice"] = idx

                if use_cache:
                    prediction_cache.put(sha256, cacheable_entry(item))

                yield json.dumps(item) + "\n"
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - t_item) * 1000.0
                yield json.dumps(
                    {
                        "indice": idx,
                        "filename": fname,
                        "sha256": sha256,
                        "mode": "no-buffer",
                        "error": f"Imagen inválida: {exc}",
                        "tiempo_ms": round(elapsed_ms, 2),
                    }
                ) + "\n"

        total_elapsed_ms = round(
            (time.perf_counter() - t_stream_start) * 1000.0, 2
        )
        yield json.dumps(
            {
                "done": True,
                "use_cache": use_cache,
                "cache_policy": prediction_cache.policy if use_cache else "NONE",
                "tiempo_total_ms": total_elapsed_ms,
                "cache_stats": prediction_cache.get_stats(),
            }
        ) + "\n"

    return StreamingResponse(event_generator(), media_type="application/x-ndjson")

@app.post("/predict/chord-names")
async def predict_chord_names(payload: ChordNamesRequest):
    """
    Flujo en 3 niveles a partir de una lista de nombres de imágenes en Chord:
      1. Consulta caché en RAM (FIFO/LRU).
      2. Si no está en caché, consulta el archivo JSON local (y lo promueve a RAM).
      3. Si no está en el JSON, descarga desde Chord (GET /upload/{name}),
         clasifica con Kax + CNN, guarda en el JSON local y actualiza caché RAM.
    """
    clean_names = [name.strip() for name in payload.filenames if name.strip()]
    if not clean_names:
        raise HTTPException(
            status_code=400, detail="Debes enviar al menos un nombre de imagen."
        )

    if payload.clear_json:
        local_json_store.clear()

    t_total_start = time.perf_counter()
    total_count = len(clean_names)
    results: list[Optional[dict]] = [None] * total_count

    tier1_cache_hits = 0
    tier2_json_hits = 0
    tier3_chord_misses = 0

    tier1_read_ms = 0.0
    tier2_read_ms = 0.0

    # Lista de (indice_original, nombre_archivo) que deberán buscarse en Chord
    chord_pending: list[tuple[int, str]] = []

    for idx, fname in enumerate(clean_names):
        cache_key = f"chord:{fname}"

        # --- NIVEL 1: Caché en memoria RAM (FIFO / LRU) ---
        if payload.use_local_cache:
            cached, read_ms = prediction_cache.get(cache_key)
            if cached is not None:
                tier1_cache_hits += 1
                tier1_read_ms += read_ms
                results[idx] = {
                    "indice": idx,
                    "filename": fname,
                    "fuente": "CACHE-HIT",
                    "diagnostico": cached["diagnostico"],
                    "prob_maligno": cached["prob_maligno"],
                    "prob_benigno": cached["prob_benigno"],
                    "confianza": cached["confianza"],
                    "sha256": cached["sha256"],
                    "tiempo_ms": round(read_ms, 4),
                }
                continue

        # --- NIVEL 2: Archivo JSON local en carpeta ---
        if payload.use_json_store:
            json_entry, j_read_ms = local_json_store.get(fname)
            if json_entry is not None:
                tier2_json_hits += 1
                tier2_read_ms += j_read_ms

                # Promover a Nivel 1 (Caché RAM) para futuras consultas
                if payload.use_local_cache:
                    prediction_cache.put(
                        cache_key,
                        {
                            "sha256": json_entry["sha256"],
                            "prob_maligno": json_entry["prob_maligno"],
                            "prob_benigno": json_entry["prob_benigno"],
                            "diagnostico": json_entry["diagnostico"],
                            "confianza": json_entry["confianza"],
                            "cached_from_mode": "json-store",
                        },
                    )

                results[idx] = {
                    "indice": idx,
                    "filename": fname,
                    "fuente": "JSON-HIT",
                    "diagnostico": json_entry["diagnostico"],
                    "prob_maligno": json_entry["prob_maligno"],
                    "prob_benigno": json_entry["prob_benigno"],
                    "confianza": json_entry["confianza"],
                    "sha256": json_entry["sha256"],
                    "tiempo_ms": round(j_read_ms, 4),
                }
                continue

        # --- NIVEL 3: Pendiente de descarga en Chord + inferencia CNN ---
        tier3_chord_misses += 1
        chord_pending.append((idx, fname))

    chord_download_total_ms = 0.0
    chord_node_hits = 0
    valid_hops: list[int] = []
    infer_elapsed_ms = 0.0
    json_write_ms = 0.0
    t_buf = t_w = t_r = t_end = time.perf_counter()

    if chord_pending:
        # Deduplicar nombres dentro del mismo lote para no descargar dos veces en una misma petición
        unique_chord_names = list(dict.fromkeys(fname for _, fname in chord_pending))

        try:
            downloaded_items = descargar_lote_chord(
                filenames=unique_chord_names,
                chord_url=payload.chord_url,
                cache_policy=payload.chord_cache_policy,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Error al recuperar imágenes desde Chord: {exc}",
            ) from exc

        chord_download_total_ms = sum(item.download_ms for item in downloaded_items)
        chord_node_hits = sum(1 for item in downloaded_items if item.cache_hit)
        valid_hops = [item.hops for item in downloaded_items if item.hops >= 0]

        miss_raw_files = [(item.filename, item.content) for item in downloaded_items]
        miss_hashes = [compute_sha256(item.content) for item in downloaded_items]

        # Staging en Kax (RAM o Disco) + Inferencia CNN
        t_buf = time.perf_counter()
        t_r = t_buf
        try:
            if payload.buffer_mode == "ram":
                handle = kax_buf.write_ram_buffer(miss_raw_files)
                t_w = time.perf_counter()
                try:
                    raw_list = kax_buf.read_ram_buffer(handle)
                    t_r = time.perf_counter()
                finally:
                    kax_buf.cleanup_ram_buffer(handle)
            else:
                handle = kax_buf.write_disk_buffer(miss_raw_files)
                t_w = time.perf_counter()
                try:
                    raw_list = kax_buf.read_disk_buffer(handle)
                    t_r = time.perf_counter()
                finally:
                    kax_buf.cleanup_disk_buffer(handle)
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail=f"Error en buffer Kax ({payload.buffer_mode}): {exc}"
            ) from exc
        t_end = time.perf_counter()

        try:
            batch_tensor = np.stack(
                [preprocess_image_bytes(r) for r in raw_list], axis=0
            )
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Imagen inválida descargada de Chord: {exc}"
            ) from exc

        preds = model.predict(batch_tensor, verbose=0).reshape(-1)
        infer_elapsed_ms = (time.perf_counter() - t_buf) * 1000.0
        per_item_infer_ms = infer_elapsed_ms / max(len(downloaded_items), 1)

        computed_by_name: dict[str, dict] = {}
        new_json_entries: dict[str, dict] = {}

        for dl_item, sha256, prob in zip(downloaded_items, miss_hashes, preds):
            pred_payload = build_prediction_payload(
                filename=dl_item.filename,
                sha256=sha256,
                raw_prob=float(prob),
                mode=f"chord-kax-{payload.buffer_mode}",
                elapsed_ms=dl_item.download_ms + per_item_infer_ms,
                cache_status="MISS",
            )
            pred_payload["chord_owner"] = dl_item.owner
            pred_payload["chord_hops"] = dl_item.hops
            pred_payload["chord_cache_hit"] = dl_item.cache_hit
            pred_payload["chord_download_ms"] = round(dl_item.download_ms, 4)

            computed_by_name[dl_item.filename] = pred_payload
            new_json_entries[dl_item.filename] = {
                "filename": dl_item.filename,
                "sha256": sha256,
                "prob_maligno": pred_payload["prob_maligno"],
                "prob_benigno": pred_payload["prob_benigno"],
                "diagnostico": pred_payload["diagnostico"],
                "confianza": pred_payload["confianza"],
                "chord_owner": dl_item.owner,
                "chord_hops": dl_item.hops,
            }

            if payload.use_local_cache:
                prediction_cache.put(
                    f"chord:{dl_item.filename}",
                    cacheable_entry(pred_payload),
                )

        # Guardar nuevas predicciones en la carpeta local (sin subir a Pedro)
        if payload.use_json_store:
            json_write_ms = local_json_store.put_many(new_json_entries)

        for orig_idx, fname in chord_pending:
            info = computed_by_name[fname]
            results[orig_idx] = {
                "indice": orig_idx,
                "filename": fname,
                "fuente": "CHORD-CNN",
                "diagnostico": info["diagnostico"],
                "prob_maligno": info["prob_maligno"],
                "prob_benigno": info["prob_benigno"],
                "confianza": info["confianza"],
                "sha256": info["sha256"],
                "chord_owner": info["chord_owner"],
                "chord_hops": info["chord_hops"],
                "chord_cache_hit": info["chord_cache_hit"],
                "chord_download_ms": info["chord_download_ms"],
                "tiempo_ms": info["tiempo_ms"],
            }

    total_end_to_end_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)

    return {
        "total_consultas": total_count,
        "tiempo_total_ms": total_end_to_end_ms,
        "jerarquia_metricas": {
            "nivel1_cache_ram_hits": tier1_cache_hits,
            "nivel1_cache_ram_hit_pct": round((tier1_cache_hits / total_count) * 100.0, 2),
            "nivel1_read_ms": round(tier1_read_ms, 4),
            "nivel2_json_local_hits": tier2_json_hits,
            "nivel2_json_local_hit_pct": round((tier2_json_hits / total_count) * 100.0, 2),
            "nivel2_read_ms": round(tier2_read_ms, 4),
            "nivel2_write_ms": round(json_write_ms, 4),
            "nivel2_total_registros_json": local_json_store.count(),
            "nivel2_ruta_json": str(local_json_store.json_path),
            "nivel3_chord_misses": tier3_chord_misses,
            "nivel3_chord_download_ms": round(chord_download_total_ms, 2),
            "nivel3_chord_node_hits": chord_node_hits,
            "nivel3_chord_avg_hops": round(sum(valid_hops) / len(valid_hops), 4) if valid_hops else 0.0,
            "nivel3_inferencia_cnn_ms": round(infer_elapsed_ms, 2),
            "buffer_kax_ms": {
                "write": round((t_w - t_buf) * 1000, 2),
                "read": round((t_r - t_w) * 1000, 2),
                "cleanup": round((t_end - t_r) * 1000, 2),
                "total": round((t_end - t_buf) * 1000, 2),
            },
        },
        "cache_stats": prediction_cache.get_stats(),
        "resultados": results,
    }