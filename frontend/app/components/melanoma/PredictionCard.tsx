"use client";

import React from "react";
import { PredictionItem } from "./types";

interface PredictionCardProps {
  item: PredictionItem;
  onSelect: (item: PredictionItem) => void;
}

export default function PredictionCard({
  item,
  onSelect,
}: PredictionCardProps) {
  const isMalignant = item.prob_maligno >= 0.5;
  const isHit = item.cache_status === "HIT";
  const malignantPct = (item.prob_maligno * 100).toFixed(2);
  const benignPct = (item.prob_benigno * 100).toFixed(2);

  return (
    <article
      onClick={() => onSelect(item)}
      className={`group flex cursor-pointer flex-col overflow-hidden rounded-xl border bg-white dark:bg-neutral-900 shadow-2xs transition duration-150 hover:-translate-y-0.5 hover:shadow-md ${
        isMalignant
          ? "border-red-300 dark:border-red-800/80 hover:border-red-400"
          : "border-emerald-300 dark:border-emerald-800/80 hover:border-emerald-400"
      }`}
    >
      <div className="relative h-40 w-full overflow-hidden bg-neutral-100 dark:bg-neutral-800">
        {item.previewUrl ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={item.previewUrl}
            alt={item.filename}
            className="h-full w-full object-cover transition duration-200 group-hover:scale-[1.02]"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-neutral-400">
            Sin vista previa
          </div>
        )}

        <span
          className={`absolute top-2.5 left-2.5 rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold backdrop-blur-xs ${
            isHit
              ? "bg-sky-600/90 text-white"
              : "bg-neutral-900/80 text-neutral-100"
          }`}
        >
          {item.cache_status}
        </span>

        <span
          className={`absolute top-2.5 right-2.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold backdrop-blur-xs ${
            isMalignant
              ? "bg-red-600/90 text-white"
              : "bg-emerald-600/90 text-white"
          }`}
        >
          {isMalignant ? "Maligno" : "Benigno"}
        </span>
      </div>

      <div className="flex flex-1 flex-col justify-between p-3.5">
        <div>
          <p
            title={item.filename}
            className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100"
          >
            {item.filename}
          </p>
          <p
            title={item.sha256}
            className="mt-0.5 truncate font-mono text-[10px] text-neutral-400"
          >
            SHA-256: {item.sha256.slice(0, 16)}…
          </p>
          <p
            className={`mt-1 text-xs font-semibold ${
              isMalignant
                ? "text-red-600 dark:text-red-400"
                : "text-emerald-700 dark:text-emerald-400"
            }`}
          >
            {item.diagnostico}
          </p>

          <div className="mt-3 space-y-1.5 text-xs font-(family-name:--font-geist-mono)">
            <div className="flex justify-between text-neutral-700 dark:text-neutral-300">
              <span>Maligno</span>
              <span className="font-semibold">{malignantPct}%</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-800">
              <div
                className={`h-full rounded-full ${
                  isMalignant ? "bg-red-500" : "bg-amber-500"
                }`}
                style={{
                  width: `${Math.min(100, Math.max(0, item.prob_maligno * 100))}%`,
                }}
              />
            </div>

            <div className="flex justify-between pt-0.5 text-neutral-600 dark:text-neutral-400">
              <span>Benigno</span>
              <span>{benignPct}%</span>
            </div>
          </div>
        </div>

        <div className="mt-3.5 flex items-center justify-between border-t border-neutral-100 dark:border-neutral-800 pt-2.5 text-[11px] text-neutral-500 dark:text-neutral-400">
          <span className="font-mono">
            {isHit ? "0 ms (caché)" : `${item.tiempo_ms} ms`}
          </span>
          <span className="font-medium text-neutral-700 dark:text-neutral-300 group-hover:underline">
            Ver detalle →
          </span>
        </div>
      </div>
    </article>
  );
}