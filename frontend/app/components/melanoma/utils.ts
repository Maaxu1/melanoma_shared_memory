import {
  BatchCacheRunMetrics,
  BufferMetricsMs,
  CachePolicyMode,
  CacheStats,
  ImageTimeStats,
  PredictionItem,
} from "./types";

function bufferToHex(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let hex = "";
  for (let i = 0; i < bytes.length; i += 1) {
    hex += bytes[i].toString(16).padStart(2, "0");
  }
  return hex;
}

function sha256Fallback(buffer: ArrayBuffer): string {
  const K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
    0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
    0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];
  const H = [
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c,
    0x1f83d9ab, 0x5be0cd19,
  ];

  const msg = new Uint8Array(buffer);
  const bitLen = msg.length * 8;
  const padLen = (((msg.length + 8) >> 6) + 1) * 64;
  const padded = new Uint8Array(padLen);
  padded.set(msg);
  padded[msg.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(padLen - 4, bitLen >>> 0, false);

  const w = new Uint32Array(64);
  const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));

  for (let offset = 0; offset < padLen; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }

    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 64; i += 1) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;

      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }

    H[0] = (H[0] + a) >>> 0;
    H[1] = (H[1] + b) >>> 0;
    H[2] = (H[2] + c) >>> 0;
    H[3] = (H[3] + d) >>> 0;
    H[4] = (H[4] + e) >>> 0;
    H[5] = (H[5] + f) >>> 0;
    H[6] = (H[6] + g) >>> 0;
    H[7] = (H[7] + h) >>> 0;
  }

  return H.map((v) => v.toString(16).padStart(8, "0")).join("");
}

export async function computeFileSha256(file: File): Promise<string> {
  const rawBuffer = await file.arrayBuffer();
  if (typeof window !== "undefined" && window.crypto?.subtle) {
    const digest = await window.crypto.subtle.digest("SHA-256", rawBuffer);
    return bufferToHex(digest);
  }
  return sha256Fallback(rawBuffer);
}

export function computeImageStats(values: number[]): ImageTimeStats {
  if (!values.length) {
    return { mean: null, median: null, min: null, max: null };
  }

  const sum = values.reduce((acc, v) => acc + v, 0);
  const mean = Number((sum / values.length).toFixed(2));

  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const medianRaw =
    sorted.length % 2 !== 0 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  const median = Number(medianRaw.toFixed(2));
  const min = Number(sorted[0].toFixed(2));
  const max = Number(sorted[sorted.length - 1].toFixed(2));

  return { mean, median, min, max };
}

interface BuildReportParams {
  isBufferReport: boolean;
  bufferStorage: "ram" | "disk";
  cachePolicy: CachePolicyMode;
  predictions: PredictionItem[];
  totalWeightMb: number;
  batchTotalMs: number | null;
  batchCacheMetrics: BatchCacheRunMetrics | null;
  cacheStats: CacheStats | null;
  hashComputeMs: number;
  bufferMetrics: BufferMetricsMs | null;
  imageStats: ImageTimeStats;
}

export function buildReportData({
  isBufferReport,
  bufferStorage,
  cachePolicy,
  predictions,
  totalWeightMb,
  batchTotalMs,
  batchCacheMetrics,
  cacheStats,
  hashComputeMs,
  bufferMetrics,
  imageStats,
}: BuildReportParams) {
  const activeModeLabel = isBufferReport
    ? `buffer-${bufferStorage}`
    : "no-buffer";

  const policyLabel =
    cachePolicy === "NONE" ? "Sin Caché (NO-CACHE)" : `Caché ${cachePolicy}`;

  const cacheTextLines =
    cachePolicy === "NONE"
      ? [
          "POLÍTICA DE CACHÉ (SHA-256)",
          "  Política activa          : Sin Caché (NO-CACHE)",
          `  Tiempo cálculo SHA-256   : ${hashComputeMs} ms`,
          "  Estado                   : Caché omitida para línea base",
        ]
      : [
          `MÉTRICAS DE CACHÉ ${cachePolicy} (SHA-256)`,
          `  Política de reemplazo    : ${cachePolicy}`,
          `  Cache Hits               : ${batchCacheMetrics ? batchCacheMetrics.hits : 0}`,
          `  Cache Misses             : ${batchCacheMetrics ? batchCacheMetrics.misses : 0}`,
          `  Tasa de aciertos (%)     : ${batchCacheMetrics ? `${batchCacheMetrics.hitRatePct}%` : "0.00%"}`,
          `  Ocupación / Capacidad    : ${
            batchCacheMetrics
              ? `${batchCacheMetrics.fifoSize} / ${batchCacheMetrics.fifoCapacity}`
              : cacheStats
                ? `${cacheStats.size} / ${cacheStats.capacity}`
                : "N/A"
          }`,
          `  Tiempo cálculo SHA-256   : ${
            batchCacheMetrics
              ? `${batchCacheMetrics.hashComputeMs} ms`
              : `${hashComputeMs} ms`
          }`,
          `  Tiempo consulta caché    : ${batchCacheMetrics ? `${batchCacheMetrics.lookupMs} ms` : "N/A"}`,
          `  Lectura interna hits     : ${batchCacheMetrics ? `${batchCacheMetrics.readMs} ms` : "N/A"}`,
          `  Escritura interna misses : ${batchCacheMetrics ? `${batchCacheMetrics.writeMs} ms` : "N/A"}`,
        ];

  const modeSpecificTextLines = isBufferReport
    ? [
        "TIEMPOS DE BUFFER (ms)",
        `  write   : ${bufferMetrics ? `${bufferMetrics.write} ms` : "N/A (100% Cache Hit)"}`,
        `  read    : ${bufferMetrics ? `${bufferMetrics.read} ms` : "N/A (100% Cache Hit)"}`,
        `  cleanup : ${bufferMetrics ? `${bufferMetrics.cleanup} ms` : "N/A (100% Cache Hit)"}`,
        `  total   : ${bufferMetrics ? `${bufferMetrics.total} ms` : "N/A (100% Cache Hit)"}`,
      ]
    : [
        "ESTADÍSTICAS DE TIEMPO POR IMAGEN (ms)",
        `  Promedio : ${imageStats.mean !== null ? `${imageStats.mean} ms` : "N/A"}`,
        `  Mediana  : ${imageStats.median !== null ? `${imageStats.median} ms` : "N/A"}`,
        `  Mínimo   : ${imageStats.min !== null ? `${imageStats.min} ms` : "N/A"}`,
        `  Máximo   : ${imageStats.max !== null ? `${imageStats.max} ms` : "N/A"}`,
      ];

  const textReport = [
    "REPORTE DE INFERENCIA — CLASIFICADOR DE MELANOMA (128x128)",
    "============================================================",
    `Modo de ejecución : ${activeModeLabel}`,
    `Política de caché : ${policyLabel}`,
    `Total de imágenes : ${predictions.length}`,
    `Peso total (MB)   : ${totalWeightMb} MB`,
    `Tiempo total lote : ${batchTotalMs !== null ? `${batchTotalMs} ms` : "N/A"}`,
    "",
    ...cacheTextLines,
    "",
    ...modeSpecificTextLines,
    "",
    "DETALLE POR ARCHIVO",
    ...predictions.map(
      (item, idx) =>
        `  ${idx + 1}. [${item.cache_status}] ${item.filename} | SHA-256: ${item.sha256} | ${item.diagnostico} | Maligno: ${(item.prob_maligno * 100).toFixed(2)}% | Benigno: ${(item.prob_benigno * 100).toFixed(2)}% | ${item.tiempo_ms} ms`,
    ),
  ].join("\n");

  const jsonReport = {
    execution_mode: activeModeLabel,
    cache_policy: cachePolicy,
    total_imagenes: predictions.length,
    peso_total_mb: totalWeightMb,
    tiempo_total_lote_ms: batchTotalMs,
    cache_metrics:
      cachePolicy === "NONE"
        ? {
            policy: "NONE",
            enabled: false,
            tiempo_calculo_sha256_ms: hashComputeMs,
          }
        : {
            policy: cachePolicy,
            enabled: true,
            cache_hits: batchCacheMetrics?.hits ?? 0,
            cache_misses: batchCacheMetrics?.misses ?? 0,
            tasa_aciertos_pct: batchCacheMetrics?.hitRatePct ?? 0,
            ocupacion_cache:
              batchCacheMetrics?.fifoSize ?? cacheStats?.size ?? 0,
            capacidad_cache:
              batchCacheMetrics?.fifoCapacity ?? cacheStats?.capacity ?? 1000,
            tiempo_calculo_sha256_ms:
              batchCacheMetrics?.hashComputeMs ?? hashComputeMs,
            tiempo_consulta_cache_ms: batchCacheMetrics?.lookupMs ?? null,
            tiempo_lectura_hits_ms: batchCacheMetrics?.readMs ?? null,
            tiempo_escritura_misses_ms: batchCacheMetrics?.writeMs ?? null,
          },
    ...(isBufferReport
      ? {
          buffer_ms: bufferMetrics,
        }
      : {
          tiempos_imagenes_ms: {
            promedio: imageStats.mean,
            mediana: imageStats.median,
            minimo: imageStats.min,
            maximo: imageStats.max,
          },
        }),
    resultados: predictions.map(({ previewUrl, ...rest }) => {
      void previewUrl;
      return rest;
    }),
  };

  return { textReport, jsonReport };
}