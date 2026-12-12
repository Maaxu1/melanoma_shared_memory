"use client";

import React from "react";
import {
  BatchCacheRunMetrics,
  BufferMetricsMs,
  CachePolicyMode,
  CacheStats,
  ImageTimeStats,
} from "./types";

interface ReportModalProps {
  isOpen: boolean;
  onClose: () => void;
  isBufferReport: boolean;
  bufferStorage: "ram" | "disk";
  cachePolicy: CachePolicyMode;
  totalImages: number;
  totalWeightMb: number;
  batchTotalMs: number | null;
  batchCacheMetrics: BatchCacheRunMetrics | null;
  cacheStats: CacheStats | null;
  hashComputeMs: number;
  bufferMetrics: BufferMetricsMs | null;
  imageStats: ImageTimeStats;
  textReport: string;
  copiedReport: boolean;
  onCopy: () => void;
  onDownload: (format: "txt" | "json") => void;
}

export default function ReportModal({
  isOpen,
  onClose,
  isBufferReport,
  bufferStorage,
  cachePolicy,
  totalImages,
  totalWeightMb,
  batchTotalMs,
  batchCacheMetrics,
  cacheStats,
  hashComputeMs,
  bufferMetrics,
  imageStats,
  textReport,
  copiedReport,
  onCopy,
  onDownload,
}: ReportModalProps) {
  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="report-modal-title"
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 p-6 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="report-modal-title" className="text-lg font-semibold">
              Reporte de inferencia y política de caché
            </h2>
            <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
              {cachePolicy === "NONE"
                ? "Ejecución de línea base sin caché (SHA-256)."
                : `Resumen del lote y métricas de Caché ${cachePolicy} (SHA-256).`}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar reporte"
            className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100 dark:hover:bg-neutral-800 hover:text-neutral-900 dark:hover:text-neutral-100"
          >
            ✕
          </button>
        </div>

        {/* Resumen del lote */}
        <div className="mt-4">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
            Resumen del lote
          </h3>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 font-(family-name:--font-geist-mono)">
            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
              <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                Modo ejecución
              </div>
              <div className="mt-1 truncate text-xs font-semibold">
                {isBufferReport ? `buffer-${bufferStorage}` : "no-buffer"}
              </div>
            </div>

            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
              <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                Política caché
              </div>
              <div className="mt-1 truncate text-xs font-semibold">
                {cachePolicy === "NONE" ? "Sin Caché" : cachePolicy}
              </div>
            </div>

            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
              <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                Total imágenes
              </div>
              <div className="mt-1 text-sm font-semibold">{totalImages}</div>
            </div>

            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
              <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                Peso total
              </div>
              <div className="mt-1 text-sm font-semibold">
                {totalWeightMb} MB
              </div>
            </div>

            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
              <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                Tiempo total lote
              </div>
              <div className="mt-1 text-sm font-semibold">
                {batchTotalMs !== null ? `${batchTotalMs} ms` : "N/A"}
              </div>
            </div>
          </div>
        </div>

        {/* Métricas de Caché */}
        {cachePolicy !== "NONE" && (
          <div className="mt-4">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
              Métricas de Caché {cachePolicy} (SHA-256)
            </h3>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-(family-name:--font-geist-mono)">
              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Cache Hits
                </div>
                <div className="mt-1 text-sm font-semibold text-sky-600 dark:text-sky-400">
                  {batchCacheMetrics ? batchCacheMetrics.hits : 0}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Cache Misses
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics ? batchCacheMetrics.misses : 0}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Tasa de aciertos
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics
                    ? `${batchCacheMetrics.hitRatePct}%`
                    : "0.00%"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Ocupación / Capacidad
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics
                    ? `${batchCacheMetrics.fifoSize} / ${batchCacheMetrics.fifoCapacity}`
                    : cacheStats
                      ? `${cacheStats.size} / ${cacheStats.capacity}`
                      : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Cálculo SHA-256
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics
                    ? `${batchCacheMetrics.hashComputeMs} ms`
                    : `${hashComputeMs} ms`}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Consulta caché
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics ? `${batchCacheMetrics.lookupMs} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Lectura hits (RAM)
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics ? `${batchCacheMetrics.readMs} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Escritura misses (RAM)
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {batchCacheMetrics ? `${batchCacheMetrics.writeMs} ms` : "N/A"}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Métricas específicas según modo */}
        <div className="mt-4">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
            {isBufferReport
              ? "Métricas del buffer"
              : "Estadísticos de tiempo por imagen"}
          </h3>

          {isBufferReport ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-(family-name:--font-geist-mono)">
              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Write
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {bufferMetrics ? `${bufferMetrics.write} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Read
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {bufferMetrics ? `${bufferMetrics.read} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Cleanup
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {bufferMetrics ? `${bufferMetrics.cleanup} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Total buffer
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {bufferMetrics ? `${bufferMetrics.total} ms` : "N/A"}
                </div>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 font-(family-name:--font-geist-mono)">
              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Promedio
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {imageStats.mean !== null ? `${imageStats.mean} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Mediana
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {imageStats.median !== null
                    ? `${imageStats.median} ms`
                    : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Mínimo
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {imageStats.min !== null ? `${imageStats.min} ms` : "N/A"}
                </div>
              </div>

              <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-950 p-3">
                <div className="font-sans text-[11px] text-neutral-500 dark:text-neutral-400">
                  Máximo
                </div>
                <div className="mt-1 text-sm font-semibold">
                  {imageStats.max !== null ? `${imageStats.max} ms` : "N/A"}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Vista previa del reporte en texto */}
        <pre className="mt-4 max-h-60 overflow-auto rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-950 p-3.5 font-(family-name:--font-geist-mono) text-xs text-neutral-200">
          {textReport}
        </pre>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onCopy}
              className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-800 px-3.5 py-2 text-xs font-semibold text-neutral-800 dark:text-neutral-100 transition hover:bg-neutral-100 dark:hover:bg-neutral-700"
            >
              {copiedReport ? "¡Copiado!" : "Copiar texto"}
            </button>
            <button
              type="button"
              onClick={() => onDownload("txt")}
              className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-800 px-3.5 py-2 text-xs font-semibold text-neutral-800 dark:text-neutral-100 transition hover:bg-neutral-100 dark:hover:bg-neutral-700"
            >
              Descargar .TXT
            </button>
            <button
              type="button"
              onClick={() => onDownload("json")}
              className="rounded-lg border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-800 px-3.5 py-2 text-xs font-semibold text-neutral-800 dark:text-neutral-100 transition hover:bg-neutral-100 dark:hover:bg-neutral-700"
            >
              Descargar .JSON
            </button>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-neutral-900 dark:bg-neutral-100 px-4 py-2 text-xs font-semibold text-white dark:text-neutral-950 transition hover:bg-neutral-800 dark:hover:bg-neutral-200"
          >
            Cerrar
          </button>
        </div>
      </div>
    </div>
  );
}