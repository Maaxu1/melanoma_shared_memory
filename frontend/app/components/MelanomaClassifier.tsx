"use client";

import React, { useState, useEffect, useRef, useMemo } from "react";
import DetailModal from "./melanoma/DetailModal";
import PredictionCard from "./melanoma/PredictionCard";
import ReportModal from "./melanoma/ReportModal";
import {
  BatchCacheRunMetrics,
  BufferMetricsMs,
  CachedPredictionEntry,
  CachePolicyMode,
  CacheStats,
  PredictionItem,
} from "./melanoma/types";
import {
  buildReportData,
  computeFileSha256,
  computeImageStats,
} from "./melanoma/utils";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

async function getCacheStats(): Promise<CacheStats | null> {
  try {
    const res = await fetch(`${API_BASE}/cache/stats`);
    if (!res.ok) return null;
    return (await res.json()) as CacheStats;
  } catch {
    return null;
  }
}

export default function MelanomaClassifier() {
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [fileHashes, setFileHashes] = useState<string[]>([]);
  const [hashComputeMs, setHashComputeMs] = useState<number>(0);
  const [isHashing, setIsHashing] = useState(false);
  const hashingPromiseRef = useRef<Promise<{
    hashes: string[];
    hashMs: number;
  }> | null>(null);

  const [previews, setPreviews] = useState<Record<string, string>>({});
  const previewUrls = useRef<string[]>([]);
  const isMountedRef = useRef(true);

  const [executionMode, setExecutionMode] = useState<"buffer" | "no-buffer">(
    "buffer",
  );
  const [bufferStorage, setBufferStorage] = useState<"ram" | "disk">("ram");
  const [cachePolicy, setCachePolicy] = useState<CachePolicyMode>("FIFO");
  const [executedMode, setExecutedMode] = useState<{
    executionMode: "buffer" | "no-buffer";
    bufferStorage: "ram" | "disk";
    cachePolicy: CachePolicyMode;
  } | null>(null);

  const [predictions, setPredictions] = useState<PredictionItem[]>([]);
  const [selectedCard, setSelectedCard] = useState<PredictionItem | null>(null);
  const [batchTotalMs, setBatchTotalMs] = useState<number | null>(null);
  const [bufferMetrics, setBufferMetrics] = useState<BufferMetricsMs | null>(
    null,
  );
  const [cacheStats, setCacheStats] = useState<CacheStats | null>(null);
  const [batchCacheMetrics, setBatchCacheMetrics] =
    useState<BatchCacheRunMetrics | null>(null);
  const [showReportModal, setShowReportModal] = useState(false);
  const [copiedReport, setCopiedReport] = useState(false);
  const [clearingCache, setClearingCache] = useState(false);
  const [isRefreshingCache, setIsRefreshingCache] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const syncBackendPolicy = async (nextPolicy: "FIFO" | "LRU") => {
    try {
      const res = await fetch(`${API_BASE}/cache/policy`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ policy: nextPolicy }),
      });
      if (!res.ok) return;
      const data = await res.json();
      if (isMountedRef.current && data.cache_stats) {
        setCacheStats(data.cache_stats);
      }
    } catch {
      // Silencioso si el backend aún no responde
    }
  };

  const handlePolicyChange = async (nextPolicy: CachePolicyMode) => {
    setCachePolicy(nextPolicy);
    if (nextPolicy === "FIFO" || nextPolicy === "LRU") {
      await syncBackendPolicy(nextPolicy);
    }
  };

  const handleRefreshCacheStats = async () => {
    setIsRefreshingCache(true);
    try {
      const stats = await getCacheStats();
      if (isMountedRef.current && stats) {
        setCacheStats(stats);
        if (cachePolicy !== "NONE" && stats.policy) {
          setCachePolicy(stats.policy);
        }
      }
    } finally {
      if (isMountedRef.current) {
        setIsRefreshingCache(false);
      }
    }
  };

  useEffect(() => {
    isMountedRef.current = true;

    getCacheStats().then((stats) => {
      if (isMountedRef.current && stats) {
        setCacheStats(stats);
        if (stats.policy) {
          setCachePolicy(stats.policy);
        }
      }
    });

    return () => {
      isMountedRef.current = false;
      previewUrls.current.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedCard(null);
        setShowReportModal(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const totalWeightMb = useMemo(() => {
    if (!selectedFiles.length) return 0;
    const totalBytes = selectedFiles.reduce((acc, file) => acc + file.size, 0);
    return Number((totalBytes / (1024 * 1024)).toFixed(2));
  }, [selectedFiles]);

  const imageStats = useMemo(() => {
    const times = predictions
      .map((p) => p.tiempo_ms)
      .filter((t): t is number => typeof t === "number" && !Number.isNaN(t));
    return computeImageStats(times);
  }, [predictions]);

  const reportExecutionMode = executedMode?.executionMode ?? executionMode;
  const reportBufferStorage = executedMode?.bufferStorage ?? bufferStorage;
  const reportCachePolicy = executedMode?.cachePolicy ?? cachePolicy;
  const isBufferReport = reportExecutionMode === "buffer";

  const reportData = useMemo(
    () =>
      buildReportData({
        isBufferReport,
        bufferStorage: reportBufferStorage,
        cachePolicy: reportCachePolicy,
        predictions,
        totalWeightMb,
        batchTotalMs,
        batchCacheMetrics,
        cacheStats,
        hashComputeMs,
        bufferMetrics,
        imageStats,
      }),
    [
      isBufferReport,
      reportBufferStorage,
      reportCachePolicy,
      predictions,
      totalWeightMb,
      batchTotalMs,
      batchCacheMetrics,
      cacheStats,
      hashComputeMs,
      bufferMetrics,
      imageStats,
    ],
  );

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    previewUrls.current.forEach((url) => URL.revokeObjectURL(url));

    const objectUrls: Record<string, string> = {};
    const nextUrls: string[] = [];
    files.forEach((file, index) => {
      const url = URL.createObjectURL(file);
      objectUrls[`${file.name}-${index}`] = url;
      nextUrls.push(url);
    });

    previewUrls.current = nextUrls;
    setPreviews(objectUrls);
    setSelectedFiles(files);
    setFileHashes([]);
    setHashComputeMs(0);
    setExecutedMode(null);
    setPredictions([]);
    setSelectedCard(null);
    setBatchTotalMs(null);
    setBufferMetrics(null);
    setBatchCacheMetrics(null);
    setCopiedReport(false);
    setErrorMsg("");

    if (files.length === 0) {
      hashingPromiseRef.current = null;
      setIsHashing(false);
      return;
    }

    setIsHashing(true);
    let promise: Promise<{ hashes: string[]; hashMs: number }> | null = null;
    promise = (async () => {
      const tHashStart = performance.now();
      const computed = await Promise.all(
        files.map((file) => computeFileSha256(file)),
      );
      const elapsedHashMs = Number((performance.now() - tHashStart).toFixed(2));

      if (!isMountedRef.current || hashingPromiseRef.current !== promise) {
        return { hashes: computed, hashMs: elapsedHashMs };
      }

      setFileHashes(computed);
      setHashComputeMs(elapsedHashMs);
      setIsHashing(false);
      return { hashes: computed, hashMs: elapsedHashMs };
    })();

    hashingPromiseRef.current = promise;
  };

  const handleClearCache = async () => {
    setClearingCache(true);
    setErrorMsg("");
    try {
      const res = await fetch(`${API_BASE}/cache/clear`, { method: "POST" });
      if (!res.ok) {
        throw new Error("No se pudo limpiar la caché.");
      }
      const data = await res.json();
      if (isMountedRef.current && data.cache_stats) {
        setCacheStats(data.cache_stats);
      }
    } catch (err: unknown) {
      if (isMountedRef.current) {
        const message =
          err instanceof Error ? err.message : "Error al limpiar caché.";
        setErrorMsg(message);
      }
    } finally {
      if (isMountedRef.current) {
        setClearingCache(false);
      }
    }
  };

  const handleProcessBatch = async () => {
    if (selectedFiles.length === 0) {
      setErrorMsg("Selecciona al menos una imagen desde tu explorador.");
      return;
    }

    const runExecutionMode = executionMode;
    const runBufferStorage = bufferStorage;
    const runCachePolicy = cachePolicy;
    const useCache = runCachePolicy !== "NONE";

    setLoading(true);
    setExecutedMode(null);
    setPredictions([]);
    setSelectedCard(null);
    setBatchTotalMs(null);
    setBufferMetrics(null);
    setBatchCacheMetrics(null);
    setCopiedReport(false);
    setErrorMsg("");

    const pipelineStart = performance.now();

    try {
      // Asegurar hashes SHA-256
      let currentHashes = fileHashes;
      let currentHashMs = hashComputeMs;

      if (currentHashes.length !== selectedFiles.length) {
        if (hashingPromiseRef.current) {
          const resHash = await hashingPromiseRef.current;
          currentHashes = resHash.hashes;
          currentHashMs = resHash.hashMs;
        } else {
          const tHashStart = performance.now();
          currentHashes = await Promise.all(
            selectedFiles.map((f) => computeFileSha256(f)),
          );
          currentHashMs = Number((performance.now() - tHashStart).toFixed(2));
          if (isMountedRef.current) {
            setFileHashes(currentHashes);
            setHashComputeMs(currentHashMs);
          }
        }
      }

      // Escenario Sin Caché: línea base sin lookup ni almacenamiento en caché
      if (!useCache) {
        const formData = new FormData();
        selectedFiles.forEach((file) => {
          formData.append("files", file);
        });
        formData.append("use_cache", "false");

        if (runExecutionMode === "buffer") {
          formData.append("buffer_mode", runBufferStorage);
          const res = await fetch(`${API_BASE}/predict/batch-buffer`, {
            method: "POST",
            body: formData,
          });

          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(
              err.detail || "Error al procesar el lote sin caché.",
            );
          }

          const data = await res.json();
          if (isMountedRef.current) {
            setBufferMetrics(data.buffer_ms ?? null);
            if (data.cache_stats) setCacheStats(data.cache_stats);

            const items: PredictionItem[] = (data.resultados || []).map(
              (
                item: Omit<PredictionItem, "id" | "previewUrl">,
                idx: number,
              ) => {
                const origFile = selectedFiles[idx];
                return {
                  ...item,
                  filename: origFile.name,
                  sha256: item.sha256 || currentHashes[idx],
                  cache_status: "NO-CACHE",
                  id: `${origFile.name}-${idx}`,
                  indice: idx,
                  previewUrl: previews[`${origFile.name}-${idx}`] || "",
                };
              },
            );
            setPredictions(items);
          }
        } else {
          const res = await fetch(`${API_BASE}/predict/batch-stream`, {
            method: "POST",
            body: formData,
          });

          if (!res.ok || !res.body) {
            throw new Error(
              "Error en el procesamiento secuencial sin buffer ni caché.",
            );
          }

          const reader = res.body.getReader();
          const decoder = new TextDecoder("utf-8");
          let buffer = "";
          let streamCounter = 0;
          const orderedResults: (PredictionItem | null)[] = new Array(
            selectedFiles.length,
          ).fill(null);

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split("\n");
            buffer = lines.pop() || "";

            for (const line of lines) {
              if (!line.trim()) continue;
              const parsed = JSON.parse(line);

              if (parsed.done) {
                if (parsed.cache_stats && isMountedRef.current) {
                  setCacheStats(parsed.cache_stats);
                }
                continue;
              }

              if (parsed.error) {
                streamCounter += 1;
                continue;
              }

              const idx = parsed.indice ?? streamCounter;
              streamCounter += 1;
              const origFile = selectedFiles[idx];

              if (origFile) {
                orderedResults[idx] = {
                  ...parsed,
                  filename: origFile.name,
                  sha256: parsed.sha256 || currentHashes[idx],
                  cache_status: "NO-CACHE",
                  id: `${origFile.name}-${idx}`,
                  indice: idx,
                  previewUrl: previews[`${origFile.name}-${idx}`] || "",
                };

                if (isMountedRef.current) {
                  setPredictions(
                    orderedResults.filter(
                      (item): item is PredictionItem => item !== null,
                    ),
                  );
                }
              }
            }
          }
        }

        const totalEndToEndMs = Number(
          (performance.now() - pipelineStart).toFixed(2),
        );
        if (isMountedRef.current) {
          setExecutedMode({
            executionMode: runExecutionMode,
            bufferStorage: runBufferStorage,
            cachePolicy: "NONE",
          });
          setBatchTotalMs(totalEndToEndMs);
        }
        return;
      }

      // Escenario Con Caché (FIFO o LRU): sincronizar política activa
      await syncBackendPolicy(runCachePolicy);

      const prevReadMs = cacheStats?.total_read_ms ?? 0;
      const prevWriteMs = cacheStats?.total_write_ms ?? 0;

      // Fase 2: Consultar hashes SHA-256 contra /cache/lookup
      const tLookupStart = performance.now();
      const lookupRes = await fetch(`${API_BASE}/cache/lookup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ hashes: currentHashes }),
      });

      if (!lookupRes.ok) {
        throw new Error("Error al consultar la caché (/cache/lookup).");
      }

      const lookupData: {
        hits: Record<string, CachedPredictionEntry>;
        misses: string[];
        hits_count: number;
        misses_count: number;
        hit_rate_pct: number;
        lookup_ms?: number;
        read_ms?: number;
        cache_stats: CacheStats;
      } = await lookupRes.json();

      const clientLookupMs = Number(
        (performance.now() - tLookupStart).toFixed(2),
      );
      const effectiveLookupMs =
        typeof lookupData.lookup_ms === "number"
          ? lookupData.lookup_ms
          : clientLookupMs;

      if (lookupData.cache_stats && isMountedRef.current) {
        setCacheStats(lookupData.cache_stats);
      }

      // Separar Cache HITs y deduplicar Cache MISSes por SHA-256 dentro del mismo lote
      const orderedResults: (PredictionItem | null)[] = new Array(
        selectedFiles.length,
      ).fill(null);
      const missIndicesByHash = new Map<string, number[]>();
      const uniqueMissOriginalIndices: number[] = [];

      selectedFiles.forEach((file, idx) => {
        const sha = currentHashes[idx];
        const cachedEntry = lookupData.hits[sha];
        if (cachedEntry) {
          orderedResults[idx] = {
            id: `${file.name}-${idx}`,
            filename: file.name,
            sha256: sha,
            cache_status: "HIT",
            mode: `cache-${runCachePolicy.toLowerCase()}`,
            prob_maligno: cachedEntry.prob_maligno,
            prob_benigno: cachedEntry.prob_benigno,
            diagnostico: cachedEntry.diagnostico,
            confianza: cachedEntry.confianza,
            tiempo_ms: 0,
            indice: idx,
            previewUrl: previews[`${file.name}-${idx}`] || "",
          };
        } else {
          const existingGroup = missIndicesByHash.get(sha);
          if (existingGroup) {
            existingGroup.push(idx);
          } else {
            missIndicesByHash.set(sha, [idx]);
            uniqueMissOriginalIndices.push(idx);
          }
        }
      });

      const initialHits = orderedResults.filter(
        (item): item is PredictionItem => item !== null,
      );
      if (initialHits.length > 0 && isMountedRef.current) {
        setPredictions(initialHits);
      }

      let latestCacheStats = lookupData.cache_stats;

      // Fase 3: Subir únicamente 1 representante por cada SHA-256 único con Cache MISS
      if (uniqueMissOriginalIndices.length > 0) {
        const formData = new FormData();
        uniqueMissOriginalIndices.forEach((originalIdx) => {
          formData.append("files", selectedFiles[originalIdx]);
        });
        formData.append("use_cache", "true");

        if (runExecutionMode === "buffer") {
          formData.append("buffer_mode", runBufferStorage);
          const res = await fetch(`${API_BASE}/predict/batch-buffer`, {
            method: "POST",
            body: formData,
          });

          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(
              err.detail || "Error al procesar el lote con buffer.",
            );
          }

          const data = await res.json();
          if (isMountedRef.current) {
            setBufferMetrics(data.buffer_ms ?? null);
          }
          if (data.cache_stats) {
            latestCacheStats = data.cache_stats;
            if (isMountedRef.current) {
              setCacheStats(data.cache_stats);
            }
          }

          (data.resultados || []).forEach(
            (
              item: Omit<PredictionItem, "id" | "previewUrl">,
              missPos: number,
            ) => {
              const repIdx = uniqueMissOriginalIndices[missPos];
              const sha = item.sha256 || currentHashes[repIdx];
              const targetIndices = missIndicesByHash.get(sha) || [repIdx];

              targetIndices.forEach((targetIdx) => {
                const origFile = selectedFiles[targetIdx];
                orderedResults[targetIdx] = {
                  ...item,
                  filename: origFile.name,
                  sha256: sha,
                  cache_status: "MISS",
                  id: `${origFile.name}-${targetIdx}`,
                  indice: targetIdx,
                  previewUrl: previews[`${origFile.name}-${targetIdx}`] || "",
                };
              });
            },
          );

          if (isMountedRef.current) {
            setPredictions(
              orderedResults.filter(
                (item): item is PredictionItem => item !== null,
              ),
            );
          }
        } else {
          const res = await fetch(`${API_BASE}/predict/batch-stream`, {
            method: "POST",
            body: formData,
          });

          if (!res.ok || !res.body) {
            throw new Error("Error en el procesamiento secuencial sin buffer.");
          }

          const reader = res.body.getReader();
          const decoder = new TextDecoder("utf-8");
          let buffer = "";
          let streamCounter = 0;

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split("\n");
            buffer = lines.pop() || "";

            for (const line of lines) {
              if (!line.trim()) continue;
              const parsed = JSON.parse(line);

              if (parsed.done) {
                if (parsed.cache_stats) {
                  latestCacheStats = parsed.cache_stats;
                  if (isMountedRef.current) {
                    setCacheStats(parsed.cache_stats);
                  }
                }
                continue;
              }

              if (parsed.error) {
                streamCounter += 1;
                continue;
              }

              const missPos = parsed.indice ?? streamCounter;
              streamCounter += 1;
              const repIdx = uniqueMissOriginalIndices[missPos];

              if (typeof repIdx === "number") {
                const sha = parsed.sha256 || currentHashes[repIdx];
                const targetIndices = missIndicesByHash.get(sha) || [repIdx];

                targetIndices.forEach((targetIdx) => {
                  const origFile = selectedFiles[targetIdx];
                  orderedResults[targetIdx] = {
                    ...parsed,
                    filename: origFile.name,
                    sha256: sha,
                    cache_status: "MISS",
                    id: `${origFile.name}-${targetIdx}`,
                    indice: targetIdx,
                    previewUrl: previews[`${origFile.name}-${targetIdx}`] || "",
                  };
                });

                if (isMountedRef.current) {
                  setPredictions(
                    orderedResults.filter(
                      (item): item is PredictionItem => item !== null,
                    ),
                  );
                }
              }
            }
          }
        }
      }

      const totalEndToEndMs = Number(
        (performance.now() - pipelineStart).toFixed(2),
      );
      const runReadMs =
        typeof lookupData.read_ms === "number"
          ? lookupData.read_ms
          : Number(
              Math.max(
                0,
                (latestCacheStats?.total_read_ms ?? 0) - prevReadMs,
              ).toFixed(6),
            );
      const runWriteMs = Number(
        Math.max(
          0,
          (latestCacheStats?.total_write_ms ?? 0) - prevWriteMs,
        ).toFixed(6),
      );

      if (isMountedRef.current) {
        setExecutedMode({
          executionMode: runExecutionMode,
          bufferStorage: runBufferStorage,
          cachePolicy: runCachePolicy,
        });
        setBatchTotalMs(totalEndToEndMs);
        setBatchCacheMetrics({
          policy: runCachePolicy,
          hits: lookupData.hits_count,
          misses: lookupData.misses_count,
          hitRatePct: lookupData.hit_rate_pct,
          hashComputeMs: currentHashMs,
          lookupMs: effectiveLookupMs,
          readMs: runReadMs,
          writeMs: runWriteMs,
          fifoSize: latestCacheStats?.size ?? 0,
          fifoCapacity: latestCacheStats?.capacity ?? 1000,
        });
      }
    } catch (err: unknown) {
      if (isMountedRef.current) {
        const message =
          err instanceof Error ? err.message : "Ocurrió un error inesperado.";
        setErrorMsg(message);
      }
    } finally {
      if (isMountedRef.current) {
        setLoading(false);
      }
    }
  };

  const handleCopyReport = async () => {
    try {
      await navigator.clipboard.writeText(reportData.textReport);
      setCopiedReport(true);
      setTimeout(() => {
        if (isMountedRef.current) setCopiedReport(false);
      }, 2000);
    } catch {
      setErrorMsg("No se pudo copiar el reporte al portapapeles.");
    }
  };

  const handleDownloadReport = (format: "txt" | "json") => {
    const payload =
      format === "json"
        ? { generated_at: new Date().toISOString(), ...reportData.jsonReport }
        : null;

    const content =
      format === "txt"
        ? reportData.textReport
        : JSON.stringify(payload, null, 2);
    const mime =
      format === "txt"
        ? "text/plain;charset=utf-8"
        : "application/json;charset=utf-8";
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `reporte-melanoma-${Date.now()}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const canGenerateReport = predictions.length > 0 || batchTotalMs !== null;

  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:px-8 font-(family-name:--font-geist-sans)">
      {/* Encabezado */}
      <header className="mb-7 flex flex-col gap-3 border-b border-neutral-200 dark:border-neutral-800 pb-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <span className="inline-flex items-center rounded-full bg-neutral-100 dark:bg-neutral-800/80 px-3 py-1 text-xs font-medium text-neutral-700 dark:text-neutral-300">
            TensorFlow · Kax SHM · Caché FIFO / LRU (SHA-256) · 128×128
          </span>
          <h1 className="mt-2 text-2xl sm:text-3xl font-semibold tracking-tight">
            Clasificador de Melanoma
          </h1>
          <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
            Deduplicación por hash SHA-256 con políticas FIFO/LRU y
            procesamiento con o sin buffer compartido.
          </p>
        </div>

        {/* Estado de caché + tiempo total del lote + botón generar reporte */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 px-3 py-2 text-xs text-neutral-600 dark:text-neutral-400">
            <span>
              Caché{" "}
              <strong className="font-mono text-neutral-900 dark:text-neutral-100">
                {cacheStats ? cacheStats.policy : cachePolicy}
              </strong>
              :{" "}
              <strong className="font-mono text-neutral-900 dark:text-neutral-100">
                {cacheStats
                  ? `${cacheStats.size} / ${cacheStats.capacity}`
                  : "—"}
              </strong>
            </span>
            <button
              type="button"
              onClick={handleRefreshCacheStats}
              disabled={isRefreshingCache}
              title="Sincronizar ocupación de caché con el servidor"
              className="rounded px-1.5 py-0.5 text-[11px] font-medium text-neutral-600 dark:text-neutral-300 hover:bg-neutral-200/70 dark:hover:bg-neutral-800 disabled:opacity-50"
            >
              <span
                className={
                  isRefreshingCache
                    ? "inline-block animate-spin"
                    : "inline-block"
                }
              >
                ↻
              </span>
            </button>
            <button
              type="button"
              onClick={handleClearCache}
              disabled={clearingCache || loading}
              className="rounded border border-neutral-300 dark:border-neutral-700 px-2 py-0.5 text-[11px] font-medium text-neutral-700 dark:text-neutral-300 transition hover:bg-neutral-200/70 dark:hover:bg-neutral-800 disabled:opacity-45"
            >
              {clearingCache ? "Limpiando..." : "Limpiar caché"}
            </button>
          </div>

          {batchTotalMs !== null && (
            <div className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 px-3.5 py-2 text-xs text-neutral-600 dark:text-neutral-400">
              Tiempo total del lote:{" "}
              <span className="font-mono font-semibold text-neutral-900 dark:text-neutral-100">
                {batchTotalMs} ms
              </span>
            </div>
          )}

          <button
            type="button"
            onClick={() => setShowReportModal(true)}
            disabled={!canGenerateReport || loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-900 px-3.5 py-2 text-xs font-semibold text-neutral-800 dark:text-neutral-200 shadow-2xs transition hover:bg-neutral-100 dark:hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-45"
          >
            Generar reporte
          </button>
        </div>
      </header>

      {/* Panel de controles */}
      <section className="mb-6 rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50/80 dark:bg-neutral-900/60 p-4 shadow-2xs">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
            <label className="group relative inline-flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 px-3.5 py-2 text-sm text-neutral-700 dark:text-neutral-300 transition hover:border-neutral-400 dark:hover:border-neutral-600">
              <span className="font-medium">Seleccionar imágenes</span>
              <span className="rounded bg-neutral-100 dark:bg-neutral-800 px-1.5 py-0.5 font-mono text-xs text-neutral-600 dark:text-neutral-400">
                {selectedFiles.length}
              </span>
              <input
                type="file"
                accept="image/*"
                multiple
                onChange={handleFileChange}
                className="sr-only"
              />
            </label>

            <select
              value={cachePolicy}
              onChange={(e) =>
                handlePolicyChange(e.target.value as CachePolicyMode)
              }
              aria-label="Política de caché"
              className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 px-3 py-2 text-sm font-medium text-neutral-800 dark:text-neutral-200 focus:border-neutral-500 focus:outline-none"
            >
              <option value="FIFO">Caché FIFO</option>
              <option value="LRU">Caché LRU</option>
              <option value="NONE">Sin Caché</option>
            </select>

            <select
              value={executionMode}
              onChange={(e) =>
                setExecutionMode(e.target.value as "buffer" | "no-buffer")
              }
              aria-label="Modo de procesamiento"
              className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 px-3 py-2 text-sm font-medium text-neutral-800 dark:text-neutral-200 focus:border-neutral-500 focus:outline-none"
            >
              <option value="buffer">Lote con Buffer (Kax)</option>
              <option value="no-buffer">Sin Buffer (1 a 1)</option>
            </select>

            {executionMode === "buffer" && (
              <select
                value={bufferStorage}
                onChange={(e) =>
                  setBufferStorage(e.target.value as "ram" | "disk")
                }
                aria-label="Tipo de buffer"
                className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 px-3 py-2 text-sm font-medium text-neutral-800 dark:text-neutral-200 focus:border-neutral-500 focus:outline-none"
              >
                <option value="ram">Buffer en RAM</option>
                <option value="disk">Buffer en Disco</option>
              </select>
            )}
          </div>

          <button
            type="button"
            onClick={handleProcessBatch}
            disabled={loading || selectedFiles.length === 0}
            className="inline-flex items-center justify-center rounded-lg bg-neutral-900 dark:bg-neutral-100 px-4 py-2 text-sm font-medium text-white dark:text-neutral-950 transition hover:bg-neutral-800 dark:hover:bg-neutral-200 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {loading
              ? `Procesando (${predictions.length}/${selectedFiles.length})...`
              : isHashing
                ? "Calculando SHA-256..."
                : `Analizar ${selectedFiles.length} imagen(es)`}
          </button>
        </div>

        {selectedFiles.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-neutral-500 dark:text-neutral-400">
            <p className="truncate">
              Archivos listos ({totalWeightMb} MB):{" "}
              {selectedFiles.map((f) => f.name).join(", ")}
            </p>
            <span className="font-mono text-[11px]">
              {isHashing
                ? "Calculando SHA-256..."
                : `SHA-256 listos (${fileHashes.length}) en ${hashComputeMs} ms`}
            </span>
          </div>
        )}
      </section>

      {/* Mensaje de error */}
      {errorMsg && (
        <div
          role="alert"
          className="mb-6 rounded-xl border border-red-300 dark:border-red-900/70 bg-red-50 dark:bg-red-950/50 px-4 py-3 text-sm text-red-800 dark:text-red-200"
        >
          {errorMsg}
        </div>
      )}

      {/* Estado vacío */}
      {predictions.length === 0 && !loading && (
        <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-white/60 dark:bg-neutral-900/40 px-6 py-14 text-center">
          <p className="text-sm font-medium text-neutral-700 dark:text-neutral-300">
            Aún no hay predicciones en el grid
          </p>
          <p className="mt-1 text-xs text-neutral-500 dark:text-neutral-400">
            Carga una o más imágenes, selecciona la política de caché (FIFO,
            LRU o Sin Caché) y analiza el lote.
          </p>
        </div>
      )}

      {/* Grid progresivo de predicciones */}
      {predictions.length > 0 && (
        <section
          aria-label="Resultados de predicción"
          className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4"
        >
          {predictions.map((item) => (
            <PredictionCard
              key={item.id}
              item={item}
              onSelect={setSelectedCard}
            />
          ))}
        </section>
      )}

      <ReportModal
        isOpen={showReportModal}
        onClose={() => setShowReportModal(false)}
        isBufferReport={isBufferReport}
        bufferStorage={reportBufferStorage}
        cachePolicy={reportCachePolicy}
        totalImages={predictions.length}
        totalWeightMb={totalWeightMb}
        batchTotalMs={batchTotalMs}
        batchCacheMetrics={batchCacheMetrics}
        cacheStats={cacheStats}
        hashComputeMs={hashComputeMs}
        bufferMetrics={bufferMetrics}
        imageStats={imageStats}
        textReport={reportData.textReport}
        copiedReport={copiedReport}
        onCopy={handleCopyReport}
        onDownload={handleDownloadReport}
      />

      <DetailModal item={selectedCard} onClose={() => setSelectedCard(null)} />
    </main>
  );
}