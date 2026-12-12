"use client";

import React from "react";
import { PredictionItem } from "./types";

interface DetailModalProps {
  item: PredictionItem | null;
  onClose: () => void;
}

export default function DetailModal({ item, onClose }: DetailModalProps) {
  if (!item) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-modal-title"
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 sm:p-6 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-2xl border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 p-6 sm:p-7 shadow-2xl"
      >
        {/* Encabezado fijo */}
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-neutral-100 dark:border-neutral-800 pb-4">
          <div>
            <h2
              id="detail-modal-title"
              className="text-lg sm:text-xl font-semibold"
            >
              Detalle de predicción
            </h2>
            <p className="mt-0.5 break-all text-xs text-neutral-500 dark:text-neutral-400">
              {item.filename}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar modal"
            className="rounded-lg p-1.5 text-neutral-500 hover:bg-neutral-100 dark:hover:bg-neutral-800 hover:text-neutral-900 dark:hover:text-neutral-100"
          >
            ✕
          </button>
        </div>

        {/* Cuerpo en 2 columnas: imagen a la izquierda, detalles con scroll a la derecha */}
        <div className="mt-5 flex min-h-0 flex-1 flex-col gap-6 overflow-hidden md:flex-row lg:gap-8">
          {/* Columna izquierda: Imagen */}
          <div className="flex shrink-0 items-center justify-center overflow-hidden rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-100 dark:bg-neutral-950 p-4 md:w-5/12">
            {item.previewUrl ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={item.previewUrl}
                alt={item.filename}
                className="max-h-56 w-auto rounded-lg object-contain md:max-h-[60vh]"
              />
            ) : (
              <span className="text-xs text-neutral-400">Sin vista previa</span>
            )}
          </div>

          {/* Columna derecha: Detalles con margen interior respecto al scroll */}
          <div className="min-h-0 flex-1 overflow-y-auto pr-4 sm:pr-5 md:w-7/12">
            <dl className="divide-y divide-neutral-100 dark:divide-neutral-800 text-sm">
              <div className="flex items-center justify-between gap-4 py-3 first:pt-0">
                <dt className="text-neutral-500 dark:text-neutral-400">
                  Diagnóstico
                </dt>
                <dd
                  className={`text-right font-semibold ${
                    item.prob_maligno >= 0.5
                      ? "text-red-600 dark:text-red-400"
                      : "text-emerald-700 dark:text-emerald-400"
                  }`}
                >
                  {item.diagnostico}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-4 py-3">
                <dt className="text-neutral-500 dark:text-neutral-400">
                  Origen en caché
                </dt>
                <dd
                  className={`rounded px-2.5 py-0.5 font-mono text-xs font-semibold ${
                    item.cache_status === "HIT"
                      ? "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300"
                      : "bg-neutral-100 text-neutral-800 dark:bg-neutral-800 dark:text-neutral-200"
                  }`}
                >
                  {item.cache_status}
                </dd>
              </div>

              <div className="flex flex-col gap-1.5 py-3">
                <dt className="text-neutral-500 dark:text-neutral-400">
                  Hash SHA-256
                </dt>
                <dd className="break-all rounded-lg bg-neutral-100 dark:bg-neutral-800 px-3 py-2 font-mono text-xs leading-relaxed">
                  {item.sha256}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-4 py-3 font-(family-name:--font-geist-mono)">
                <dt className="font-sans text-neutral-500 dark:text-neutral-400">
                  Prob. Melanoma Maligno
                </dt>
                <dd className="font-semibold text-red-600 dark:text-red-400">
                  {(item.prob_maligno * 100).toFixed(4)}%
                </dd>
              </div>

              <div className="flex items-center justify-between gap-4 py-3 font-(family-name:--font-geist-mono)">
                <dt className="font-sans text-neutral-500 dark:text-neutral-400">
                  Prob. Melanoma Benigno
                </dt>
                <dd className="font-semibold text-emerald-700 dark:text-emerald-400">
                  {(item.prob_benigno * 100).toFixed(4)}%
                </dd>
              </div>

              <div className="flex items-center justify-between gap-4 py-3">
                <dt className="text-neutral-500 dark:text-neutral-400">
                  Modo de ejecución
                </dt>
                <dd className="rounded bg-neutral-100 dark:bg-neutral-800 px-2.5 py-0.5 font-mono text-xs">
                  {item.mode}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-4 py-3 last:pb-0">
                <dt className="text-neutral-500 dark:text-neutral-400">
                  Tiempo de proceso
                </dt>
                <dd className="font-mono text-xs font-medium">
                  {item.tiempo_ms} ms
                </dd>
              </div>
            </dl>
          </div>
        </div>

        {/* Pie fijo */}
        <div className="mt-5 flex shrink-0 justify-end border-t border-neutral-100 dark:border-neutral-800 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-neutral-900 dark:bg-neutral-100 px-4 py-2 text-sm font-medium text-white dark:text-neutral-950 transition hover:bg-neutral-800 dark:hover:bg-neutral-200"
          >
            Cerrar
          </button>
        </div>
      </div>
    </div>
  );
}