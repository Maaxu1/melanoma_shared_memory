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