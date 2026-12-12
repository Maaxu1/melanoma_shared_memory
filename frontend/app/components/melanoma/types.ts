export type CachePolicyMode = "FIFO" | "LRU" | "NONE";

export interface PredictionItem {
  id: string;
  filename: string;
  sha256: string;
  cache_status: "HIT" | "MISS" | "NO-CACHE";
  mode: string;
  prob_maligno: number;
  prob_benigno: number;
  diagnostico: string;
  confianza: number;
  tiempo_ms: number;
  indice?: number;
  previewUrl: string;
}

export interface BufferMetricsMs {
  write: number;
  read: number;
  cleanup: number;
  total: number;
}

export interface ImageTimeStats {
  mean: number | null;
  median: number | null;
  min: number | null;
  max: number | null;
}

export interface CacheStats {
  policy: "FIFO" | "LRU";
  size: number;
  capacity: number;
  usage_pct: number;
  total_hits: number;
  total_misses: number;
  total_evictions: number;
  global_hit_rate_pct: number;
  total_read_ms: number;
  avg_read_ms: number;
  total_write_ms: number;
  avg_write_ms: number;
}

export interface BatchCacheRunMetrics {
  policy: CachePolicyMode;
  hits: number;
  misses: number;
  hitRatePct: number;
  hashComputeMs: number;
  lookupMs: number;
  readMs: number;
  writeMs: number;
  fifoSize: number;
  fifoCapacity: number;
}

export interface CachedPredictionEntry {
  sha256: string;
  prob_maligno: number;
  prob_benigno: number;
  diagnostico: string;
  confianza: number;
  cached_from_mode?: string;
}