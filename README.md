# Clasificador de Melanoma con Memoria Compartida (Kax), Caché (FIFO / LRU) y Despliegue Contenerizado

Aplicación web para la clasificación de lesiones cutáneas en **melanoma maligno** o **melanoma benigno** mediante una red neuronal convolucional en TensorFlow/Keras (`melanoma_cnn_classifier.keras`), backend en **FastAPI** con integración a **Kax** para memoria compartida, deduplicación por contenido mediante **caché totalmente asociativa indexada por SHA-256** con políticas intercambiables (**FIFO**, **LRU** y **Sin Caché**), frontend modular en **Next.js (App Router) + React + Tailwind CSS** y despliegue reproducible mediante **Docker Compose**.

---

## Estructura del Repositorio

```text
melanoma_shared_memory/
├── backend/
│   ├── cache_manager.py                # Caché totalmente asociativa (FIFO / LRU) indexada por SHA-256
│   ├── kax_manager.py                  # Gestión de memoria compartida (Kax) y staging en disco
│   ├── main.py                         # API FastAPI, gestión de políticas de caché y endpoints de inferencia
│   ├── benchmark_cache.py              # Script automatizado de benchmarks (nivel local y global)
│   ├── analizar_resultados.py          # Script de análisis estadístico (μ ± σ) y generación de gráficas
│   ├── melanoma_cnn_classifier.keras   # Modelo CNN entrenado (entrada 128x128x3)
│   ├── requirements.txt                # Dependencias de Python
│   ├── Dockerfile                      # Imagen del servicio backend FastAPI + TensorFlow
│   ├── .env.example                    # Plantilla de variables de entorno
│   └── run.sh                          # Script de arranque del servidor Uvicorn en entorno nativo
├── frontend/
│   ├── app/
│   │   ├── components/
│   │   │   ├── melanoma/
│   │   │   │   ├── DetailModal.tsx     # Modal de detalle de predicción en 2 columnas
│   │   │   │   ├── PredictionCard.tsx  # Tarjeta individual del grid con insignia HIT/MISS
│   │   │   │   ├── ReportModal.tsx     # Modal de métricas de lote, caché (FIFO/LRU/Sin Caché) y exportación
│   │   │   │   ├── types.ts            # Interfaces y tipos TypeScript compartidos
│   │   │   │   └── utils.ts            # Cálculo SHA-256, estadísticos y generador de reportes
│   │   │   └── MelanomaClassifier.tsx  # Orquestador del flujo SHA-256, políticas de caché y lotes
│   │   ├── globals.css                 # Estilos globales
│   │   ├── layout.tsx                  # Layout raíz de Next.js
│   │   └── page.tsx                    # Página principal de la aplicación
│   ├── public/                         # Recursos estáticos
│   ├── Dockerfile                      # Imagen del cliente web Next.js
│   └── package.json                    # Dependencias y scripts de Node.js
├── ejecuciones/                        # Resultados experimentales (JSON/TXT) y gráficas generadas
├── docker-compose.yml                  # Orquestación de contenedores con memoria compartida (ipc: host)
├── prompts.md                          # Registro cronológico de prompts utilizados durante el desarrollo
└── README.md                           # Guía de instalación, arquitectura, benchmarks y uso
```

---

## Arquitectura General y Gestión de Memoria

El proyecto integra jerarquía de memoria, memoria compartida, *buffering* productor-consumidor y almacenamiento en caché por contenido sobre un pipeline de inferencia médica:

- **Jerarquía de memoria y localidad:** Las imágenes cargadas pasan de la memoria de aplicación a una capa intermedia de almacenamiento (`buffer-ram` en memoria compartida o `buffer-disk` en sistema de archivos local) antes de apilarse en un tensor contiguo $(N, 128, 128, 3)$ en RAM para aprovechar la localidad espacial y temporal durante la inferencia vectorizada en CPU.
- **Memoria compartida (`Kax`) y soporte en contenedores:** En modo `ram`, `KaxBufferManager` registra los recursos en memoria compartida mediante `load_res`, los recupera por hash con `getRes` y libera los segmentos al finalizar con `removeShm`. En el despliegue contenerizado (`docker-compose.yml`), se utiliza `ipc: host` y `shm_size: "1gb"` para que el contenedor backend comparta directamente `/dev/shm` con el anfitrión sin copias adicionales de memoria.
- **Pipeline de Caché (SHA-256) con Políticas FIFO y LRU:**
  1. **Hashing en cliente (Fase 1):** Al seleccionar imágenes, el frontend lee los bytes crudos y calcula su firma **SHA-256** mediante Web Crypto (`crypto.subtle.digest`, con implementación de respaldo en JavaScript), registrando el tiempo de cómputo (`hashComputeMs`) y descartando cálculos obsoletos si el lote cambia antes de concluir.
  2. **Consulta previa y deduplicación intra-lote (Fase 2):** Cuando la caché está activa (`FIFO` o `LRU`), el frontend consulta `POST /cache/lookup` antes de subir archivos. Los aciertos (**`HIT`**) se devuelven desde RAM en microsegundos sin subir bytes ni ejecutar la CNN; los fallos (**`MISS`**) se agrupan por SHA-256 en el cliente para enviar e inferir únicamente un representante por imagen única dentro del lote.
  3. **Inferencia de misses y reemplazo en `PredictionCache` (Fase 3):** Los archivos con **`MISS`** único se envían al backend (`PredictionCache` en `backend/cache_manager.py`), implementado como una caché totalmente asociativa sobre `collections.OrderedDict` protegida con `threading.Lock` y temporizadores internos de alta precisión (`time.perf_counter()`):
     - **FIFO:** Mantiene el orden de llegada; un *hit* no altera la posición y un *miss* con caché llena expulsa la entrada más antigua (`popitem(last=False)`).
     - **LRU:** Explota la localidad temporal moviendo cada *hit* al final (`move_to_end(sha256)`), expulsando siempre la imagen con mayor tiempo sin consultarse.
     - **Sin Caché:** Desactiva la consulta y almacenamiento (`use_cache=false`) para medir la línea base del sistema.
- **Buffering (Productor-Consumidor):**
  - `POST /predict/batch-buffer`: Desacopla la recepción del lote de la inferencia. Almacena temporalmente las imágenes en el buffer (`ram` o `disk`), mide los tiempos de `write`, `read`, `cleanup` y `total`, ejecuta una inferencia vectorizada por lote y registra las predicciones en caché.
  - `POST /predict/batch-stream`: Ejecuta el flujo sin buffer compartido (`no-buffer`), procesando, infiriendo, cacheando y transmitiendo cada imagen secuencialmente en formato **NDJSON** (`StreamingResponse`).
- **Modelo (`.keras`):** Recibe tensores de forma `(128, 128, 3)` normalizados en $[0.0, 1.0]$ y devuelve la probabilidad de **melanoma maligno** en $[0, 1]$. La probabilidad de **melanoma benigno** se calcula como $1 - p_{\text{maligno}}$.

---

## Requisitos Previos y Dataset

- **Sistema operativo:** Linux o Windows con **WSL 2** (recomendado Ubuntu). *Nota: No es compatible con Windows nativo sin WSL 2 debido al uso de `multiprocessing` con método `fork`.*
- **Python:** **3.14** y `pip` (para ejecución nativa y scripts de benchmark).
- **Node.js:** 18+ y `npm` (para ejecución nativa del frontend).
- **Docker:** Docker Engine / Docker Desktop con backend WSL 2 y **Docker Compose v2** (para ejecución contenerizada).
- **Servicios de Kax:** Instancia activa de registro (puerto `5060`), almacenamiento (puerto `5070`) y broker MQTT (puerto `1883`), o configuración equivalente en `.env`.
- **Imágenes de prueba:** El conjunto de imágenes dermatoscópicas puede obtenerse desde Kaggle en [Melanoma Skin Cancer Dataset of 10000 Images](https://www.kaggle.com/datasets/hasnainjaved/melanoma-skin-cancer-dataset-of-10000-images).

---

## Instalación y Ejecución

### Opción A: Despliegue Contenerizado con Docker Compose (Recomendado)

1. **Configura las variables de entorno en `backend/.env`:**

   ```bash
   cp backend/.env.example backend/.env
   ```

2. **Construye y levanta los servicios desde la raíz del repositorio:**

   ```bash
   docker compose up --build -d
   ```

   La configuración en `docker-compose.yml` habilita `ipc: host` y `shm_size: "1gb"` para compartir el espacio `/dev/shm` con los servicios de Kax en el anfitrión.
   - **Frontend:** `http://localhost:3000`
   - **Backend API / Swagger:** `http://localhost:8000/docs`

3. **Detener los contenedores:**

   ```bash
   docker compose down
   ```

---

### Opción B: Ejecución Nativa (Ubuntu / WSL 2)

#### 1. Backend (FastAPI)

```bash
cd backend
python3.14 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Ejemplo de configuración en `backend/.env`:

```env
# KAX_STORE_DIR=/tmp/kax_store
# MODEL_PATH=melanoma_cnn_classifier.keras
CACHE_MAX_SIZE=1000
CACHE_POLICY=LRU
KAX_REGISTRY_URL=http://localhost:5060/api
KAX_STORAGE_URL=http://localhost:5070/api
KAX_BROKER=localhost
KAX_PORT=1883
KAX_WORKERS=1
KAX_CHUNK_SIZE=2
```

Inicia el servidor FastAPI:

```bash
chmod +x run.sh
./run.sh
```

#### 2. Frontend (Next.js)

En otra terminal:

```bash
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

Abre `http://localhost:3000` en el navegador.

---

## Endpoints del Backend

### `POST /cache/lookup`

- **Cuerpo (`application/json`):** `{"hashes": ["<sha256_1>", "<sha256_2>", ...]}`
- **Respuesta (`application/json`):** Devuelve `hits` con las predicciones almacenadas, `misses`, `hits_count`, `misses_count`, `hit_rate_pct`, `lookup_ms`, `read_hits_ms` (tiempo interno en RAM) y el estado actualizado `cache_stats`.

### `POST /cache/policy`

- **Cuerpo (`application/json`):** `{"policy": "LRU", "capacity": 500}` (`policy` acepta `"FIFO"` o `"LRU"`; `capacity` es opcional).
- **Respuesta (`application/json`):** Actualiza dinámicamente la política de reemplazo y/o capacidad máxima de la caché en memoria y devuelve `cache_stats`.

### `GET /cache/stats`

- **Respuesta (`application/json`):** Devuelve las métricas globales de la caché (`policy`, `size`, `capacity`, `usage_pct`, `total_hits`, `total_misses`, `total_evictions`, `global_hit_rate_pct`, `avg_hit_read_us` y `avg_miss_write_us`).

### `POST /cache/clear`

- **Respuesta (`application/json`):** Vacía todas las entradas almacenadas en la caché, reinicia sus contadores y devuelve `cache_stats`.

### `POST /predict/batch-buffer`

- **Parámetros (`multipart/form-data`):**
  - `files`: Lista de archivos de imagen (únicamente los `MISS` únicos tras la consulta a caché).
  - `buffer_mode`: `"ram"` (por defecto) o `"disk"`.
  - `use_cache`: `"true"` (por defecto) o `"false"` para ejecutar sin caché.
- **Respuesta (`application/json`):** Incluye `buffer_mode`, `total_imagenes`, `tiempo_total_ms`, `buffer_ms` (`write`, `read`, `cleanup`, `total`), `write_misses_ms`, `cache_stats` y `resultados` con `sha256`, `cache_status`, `prob_maligno`, `prob_benigno`, `diagnostico`, `confianza` y `tiempo_ms`.

### `POST /predict/batch-stream`

- **Parámetros (`multipart/form-data`):**
  - `files`: Lista de archivos de imagen.
  - `use_cache`: `"true"` (por defecto) o `"false"`.
- **Respuesta (`application/x-ndjson`):** Emite una línea JSON por cada imagen procesada secuencialmente y una línea final `{"done": true, "tiempo_total_ms": ..., "cache_stats": ...}`.

---

## Benchmarks Automatizados y Resultados Experimentales

El repositorio incluye el script de benchmarking `backend/benchmark_cache.py` y el analizador estadístico `backend/analizar_resultados.py`.

### 1. Ejecución de una prueba individual

Con el backend activo (en modo Nativo WSL 2 o Docker Compose) y apuntando a la carpeta con las imágenes de prueba:

```bash
cd backend
source .venv/bin/activate
python benchmark_cache.py \
  --images-dir /ruta/a/imagenes_prueba \
  --num-unique 2000 \
  --capacity 500 \
  --num-queries 3000 \
  --exp-scale 300 \
  --seed 42 \
  --batch-size 50 \
  --buffer-mode ram \
  --api-url http://localhost:8000 \
  --output-dir ../ejecuciones/prueba_individual
```

### 2. Reproducción de la batería completa (36 ejecuciones) y gráficas

Para replicar las 36 corridas del reporte (3 semillas `42, 43, 44` en entorno `nativo` y `docker`), ejecuta los siguientes bloques cambiando `ENTORNO="nativo"` o `ENTORNO="docker"` según el despliegue activo:

```bash
ENTORNO="nativo"   # Cambiar a "docker" al evaluar Docker Compose
IMGS="/ruta/a/imagenes_prueba"

# Bloque 1: Escalabilidad de carga (C = 500, Q = 1000, 3000, 6000)
for Q in 1000 3000 6000; do
  for SEED in 42 43 44; do
    python benchmark_cache.py --images-dir "$IMGS" --num-unique 2000 --capacity 500 \
      --num-queries $Q --exp-scale 300 --seed $SEED --batch-size 50 --buffer-mode ram \
      --output-dir "../ejecuciones/$ENTORNO/bloque1_q${Q}"
  done
done

# Bloque 2: Sensibilidad de capacidad (Q = 4000, C = 250, 500, 1000)
for C in 250 500 1000; do
  for SEED in 42 43 44; do
    python benchmark_cache.py --images-dir "$IMGS" --num-unique 2000 --capacity $C \
      --num-queries 4000 --exp-scale 300 --seed $SEED --batch-size 50 --buffer-mode ram \
      --output-dir "../ejecuciones/$ENTORNO/bloque2_c${C}"
  done
done
```

Una vez recolectados los resultados de ambos entornos en `ejecuciones/`, genera los resúmenes estadísticos y gráficas en `ejecuciones/graficas/`:

```bash
python analizar_resultados.py
```

### 3. Resumen de Resultados (36 Ejecuciones, μ ± σ)

Las pruebas evalúan un catálogo fijo de **U = 2,000 imágenes únicas** muestreadas bajo una **distribución exponencial (β = 300, 95 % del tráfico en 900 imágenes)** en lotes HTTP de **B = 50 imágenes** con buffer **Kax RAM** y **3 semillas aleatorias (`42, 43, 44`)**:

| Entorno | Política (C = 500, Q = 6,000) | Hit Rate (%) | Item Hit (ms) | Item Miss (ms) | Tiempo Total (ms) | Speedup |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Nativo (WSL 2)** | Sin Caché | 0.00 ± 0.00 | — | 3.78 ± 0.08 | 23579.1 ± 505.8 | 1.00× |
| **Nativo (WSL 2)** | Caché FIFO | 58.50 ± 0.41 | 0.001 ± 0.000 | 6.24 ± 0.21 | 16353.5 ± 438.6 | 1.44× |
| **Nativo (WSL 2)** | Caché LRU | 63.99 ± 0.22 | 0.001 ± 0.000 | 6.93 ± 0.08 | 15811.9 ± 276.4 | 1.49× |
| **Docker Compose** | Sin Caché | 0.00 ± 0.00 | — | 3.77 ± 0.02 | 23573.1 ± 135.6 | 1.00× |
| **Docker Compose** | Caché FIFO | 58.50 ± 0.41 | 0.001 ± 0.000 | 6.25 ± 0.06 | 16454.1 ± 231.1 | 1.43× |
| **Docker Compose** | Caché LRU | 63.99 ± 0.22 | 0.001 ± 0.000 | 7.00 ± 0.19 | 16024.6 ± 460.4 | 1.47× |

- **Costo aislado en RAM (Q = 4,000):** Calcular `SHA-256` toma ~6.5 µs/imagen y gestionar todas las lecturas/escrituras en el `OrderedDict` toma < 1.7 ms acumulados en total.
- **LRU vs. FIFO:** Bajo restricción de capacidad (C = 250 y C = 500), LRU supera a FIFO al conservar las imágenes recurrentes; al ampliar a C = 1,000, ambos empatan en 76.39 % de aciertos (0 expulsiones).
- **Nativo vs. Docker Compose:** Gracias a `ipc: host` sobre el kernel Linux de WSL 2, el despliegue en Docker conserva exactamente la misma tasa de aciertos con menos de 1.4 % de diferencia en tiempo total.

---

## Reporte en el Frontend

Junto al selector de política (**Caché FIFO**, **Caché LRU** o **Sin Caché**) y al indicador de **Tiempo total del lote**, el botón **Generar reporte** abre un modal con:

- **Resumen del lote:** Modo de ejecución capturado al iniciar el lote, política de caché activa, total de imágenes, peso total (`MB`), tiempo total extremo a extremo y detalle por archivo (`HIT`/`MISS` y `SHA-256`).
- **Métricas de Caché (SHA-256):** `Cache Hits`, `Cache Misses`, `Tasa de aciertos (%)`, `Ocupación / Capacidad`, tiempo de cálculo `SHA-256` en cliente, tiempo de consulta al endpoint de caché y latencias internas en RAM de lectura en *hits* y escritura en *misses*.
- **Métricas de Buffer / Streaming:** Desglose de `write`, `read`, `cleanup` y `total` en modo con buffer, o promedio, mediana, mínimo y máximo por imagen en modo `no-buffer`.
- **Exportación:** Copiar al portapapeles o descargar en formato `.TXT` o `.JSON`.

---

## Notas Técnicas

- **Inferencia en CPU:** TensorFlow bajo Python 3.14 en este entorno ejecuta la inferencia en CPU automáticamente para mantener igualdad de condiciones entre ejecución nativa y contenerizada.
- **Umbral de clasificación:** Se clasifica como **Melanoma maligno** cuando `prob_maligno >= 0.5` y **Melanoma benigno** en caso contrario.