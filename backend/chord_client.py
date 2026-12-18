import os
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote
import requests

DEFAULT_CHORD_URL = os.getenv("CHORD_NODE_URL", "http://148.247.204.174:8000").rstrip("/")


@dataclass
class ChordDownloadResult:
    filename: str
    content: bytes
    size_bytes: int
    owner: str
    hops: int
    cache_hit: bool
    raw_cache_header: str
    download_ms: float


@dataclass
class ChordUploadResult:
    name: str
    size: int
    owner: str
    hops: int
    upload_ms: float


def _parse_bool_header(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "hit", "yes"}


def _parse_int_header(value: str, default: int = -1) -> int:
    try:
        return int(value.strip())
    except (ValueError, AttributeError):
        return default


def descargar_imagen_chord(
    filename: str,
    chord_url: str = DEFAULT_CHORD_URL,
    cache_policy: Optional[str] = None,
    session: Optional[requests.Session] = None,
    timeout: float = 30.0,
) -> ChordDownloadResult:
    """
    Descarga una imagen por nombre desde Chord mediante GET /upload/{name}.
    cache_policy acepta: 'lru', 'fifo', 'none' o None (usa la política por defecto del nodo).
    """
    base_url = chord_url.rstrip("/")
    url = f"{base_url}/upload/{quote(filename)}"
    params = {}
    if cache_policy in {"lru", "fifo", "none"}:
        params["cache"] = cache_policy

    client = session or requests
    t0 = time.perf_counter()
    resp = client.get(url, params=params, timeout=timeout)
    download_ms = (time.perf_counter() - t0) * 1000.0

    if resp.status_code != 200:
        raise RuntimeError(
            f"Error al descargar '{filename}' desde Chord (HTTP {resp.status_code}): {resp.text}"
        )

    raw_cache = resp.headers.get("X-Chord-Cache-Hit", "")
    owner = resp.headers.get("X-Chord-Owner", "desconocido")
    hops = _parse_int_header(resp.headers.get("X-Chord-Hops", ""), default=-1)

    return ChordDownloadResult(
        filename=filename,
        content=resp.content,
        size_bytes=len(resp.content),
        owner=owner,
        hops=hops,
        cache_hit=_parse_bool_header(raw_cache),
        raw_cache_header=raw_cache,
        download_ms=download_ms,
    )


def descargar_lote_chord(
    filenames: list[str],
    chord_url: str = DEFAULT_CHORD_URL,
    cache_policy: Optional[str] = None,
) -> list[ChordDownloadResult]:
    """Descarga secuencialmente una lista de archivos por nombre reutilizando la sesión HTTP."""
    resultados: list[ChordDownloadResult] = []
    with requests.Session() as sesion:
        for name in filenames:
            item = descargar_imagen_chord(
                filename=name,
                chord_url=chord_url,
                cache_policy=cache_policy,
                session=sesion,
            )
            resultados.append(item)
    return resultados


def subir_resultado_chord(
    filename: str,
    contenido_bytes: bytes,
    content_type: str = "application/json",
    chord_url: str = DEFAULT_CHORD_URL,
    session: Optional[requests.Session] = None,
    timeout: float = 30.0,
) -> ChordUploadResult:
    """
    Sube el archivo de resultados (JSON, CSV o TXT) al clúster Chord mediante POST /upload.
    """
    base_url = chord_url.rstrip("/")
    url = f"{base_url}/upload"
    files = {"file": (filename, contenido_bytes, content_type)}

    client = session or requests
    t0 = time.perf_counter()
    resp = client.post(url, files=files, timeout=timeout)
    upload_ms = (time.perf_counter() - t0) * 1000.0

    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"Error al subir resultados '{filename}' a Chord (HTTP {resp.status_code}): {resp.text}"
        )

    data = resp.json()
    return ChordUploadResult(
        name=data.get("name", filename),
        size=int(data.get("size", len(contenido_bytes))),
        owner=data.get("owner", "desconocido"),
        hops=int(data.get("hops", -1)),
        upload_ms=upload_ms,
    )


if __name__ == "__main__":
    # Prueba rápida de descarga y subida contra el nodo Chord
    prueba = descargar_imagen_chord("melanoma_0.jpg", cache_policy="lru")
    print(
        f"Descargada: {prueba.filename} ({prueba.size_bytes} bytes) | "
        f"owner={prueba.owner} | hops={prueba.hops} | "
        f"cache_hit={prueba.cache_hit} ({prueba.raw_cache_header}) | "
        f"tiempo={prueba.download_ms:.2f} ms"
    )