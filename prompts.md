# Registro de Prompts — Clasificador de Melanoma con Memoria Compartida (Kax) y Caché FIFO / LRU

Registro cronológico de los prompts utilizados durante el desarrollo, modularización, benchmarking y depuración del proyecto.

---

## Etapa 1: Diseño e Implementación Inicial de Caché FIFO (SHA-256)

- **Prompt 1:**
  > "A partir de este prompt ya es otro entregable. Este entregable consiste en implementar caché al proyecto que ya se tenía. Ahora cuando se seleccionen las imágenes en el frontend se pasará a la siguiente fase del pipeline, leer los bytes crudos de cada imagen y calcular el hash (SHA-256) para cada una. Cuando se llegue a un caché miss se seguirá el proceso tal como ya se maneja, haciendo la selección de modo (buffer o sin buffer) y siguiendo con el pipeline hasta arrojar una predicción. Al arrojar la predicción, está se asociará con el hash de la imagen predicha. Cuando haya un caché hit se recuperará la predicción de la imagen para evitar recalcular sus resultados. No se utilizará un algoritmo de reemplazamiento, el caché seguirá simplemente el principio FIFO cuando se llene. También se deberán recuperar los resultados del caché. Estos resultados se deben mostrar en el reporte que ya se genera al terminar el pipeline. Lo que debes de hacer ahora es asimilar los que se quiere hacer y el contexto del proyecto, antes de escribir cualquier código." *(adjuntando el contexto del código del proyecto)*.
  - **Resultado:** Se definieron los requerimientos y la arquitectura de 3 fases para el cálculo SHA-256 en cliente, la caché FIFO en backend y la incorporación de métricas de caché en el reporte.

- **Prompt 2:**
  > "Prefiero que el caché resida en el backend permitiendo que el frontend consulte primero los hashes SHA-256 contra un endpoint /cache/lookup para subir únicamente las imágenes que den cache miss y gestionar el estado desde /cache/stats o /cache/clear. Para la capacidad máxima del caché quiero que tenga un tamaño por defecto de 1000 elementos pero que también sea elegible desde el .env. Sí, además de Cache Hits, Cache Misses, Tasa de aciertos (%), Ocupación / Capacidad FIFO y el detalle por archivo indicando su SHA-256 y origen (HIT / MISS), quiero el tiempo de cálculo de hashes y de la consulta al caché."
  - **Resultado:** Se implementó `FIFOPredictionCache` en `backend/cache_manager.py`, se añadieron los endpoints `/cache/lookup`, `/cache/stats` y `/cache/clear` en `backend/main.py` y se integró la consulta previa de hashes y reportes de caché en `MelanomaClassifier.tsx`.

---

## Etapa 2: Depuración de Hooks y Diseño del Modal de Detalle

- **Prompt 3:**
  > "El entorno me indica este error en el frontend" *(adjuntando el error de ESLint `react-hooks/set-state-in-effect` al llamar `fetchCacheStats()` dentro de `useEffect` en `MelanomaClassifier.tsx`)*.
  - **Resultado:** Se separó la petición HTTP pura (`getCacheStats`) de `setCacheStats` dentro de `.then()`, evitando renderizados en cascada y protegiendo el desmontaje.

- **Prompt 4:**
  > "En el model de detalle acomoda la imagen a la izquierda y los detalles a la derecha y que se pueda hacer scroll por los detalles cuando estos sobrepasen el temaño del modal"
  - **Resultado:** Se reestructuró el modal de detalle en dos columnas (`md:flex-row`) con encabezado y pie fijos y desplazamiento vertical independiente (`overflow-y-auto`) en la columna derecha.

- **Prompt 5:**
  > "La parte de los detalles quedaron muy pegados al scroll, como aumento el tamaño del modal y dejo espacio también para los datos"
  - **Resultado:** Se amplió el modal a `max-w-5xl`, se ajustó el ancho de columnas (`md:w-5/12` y `md:w-7/12`) y se añadió margen interior derecho (`pr-4 sm:pr-5`) al contenedor con *scroll*.

---

## Etapa 3: Validación de Caché FIFO, Duplicados Intra-Lote y Concurrencia

- **Prompt 6:**
  > "Evalúa si está todo correcto" *(adjuntando el código completo de `MelanomaClassifier.tsx`)*.
  - **Resultado:** Se verificó el flujo de 3 fases de la caché FIFO y se detectaron dos casos borde a reforzar: imágenes duplicadas dentro del mismo lote y cambio de archivos durante el cálculo de SHA-256.

- **Prompt 7:**
  > "Para que sirve el botón de refrescado en Caché FIFO? parece no hacer nada. Sobre los dos detalles que comentaste: 1. Imágenes duplicadas dentro del mismo lote: Si el usuario selecciona dos veces el mismo archivo en una misma ejecución cuando aún no está en caché, ambos entran a missIndices y se infieren; en la siguiente ejecución ambos serán HIT. Para pruebas habituales con archivos distintos esto funciona sin problema. 2. Desmontaje durante handleFileChange: Si un usuario selecciona un lote grande y cambia de archivos antes de que termine Promise.all(files.map(computeFileSha256)), una promesa anterior podría actualizar fileHashes después de la nueva selección. Si quieres blindarlo, basta con comparar hashingPromiseRef.current === promise antes de llamar setFileHashes y setHashComputeMs. Dame una solución para ambos"
  - **Resultado:** Se agregó animación de sincronización (`isRefreshingCache`) en el botón `↻`, agrupación de *misses* por SHA-256 (`missIndicesByHash`) para inferir solo un representante por hash único y validación con `isMountedRef` y `hashingPromiseRef`.

---

## Etapa 4: Modularización del Frontend y Corrección de Tipado

- **Prompt 8:**
  > "Así lo tengo, damelo para copiar y pegar. Además, no debería de separarse a otro componente o archivo algo de este código?"
  - **Resultado:** Se dividió `MelanomaClassifier.tsx` creando `types.ts`, `utils.ts`, `PredictionCard.tsx`, `ReportModal.tsx` y `DetailModal.tsx` en `frontend/app/components/melanoma/`.

- **Prompt 9:**
  > "Se me indica ese error en MelanomaClassifier.txt" *(adjuntando captura de pantalla del error `ts(2454): La variable 'promise' se usa antes de asignarla`)*.
  - **Resultado:** Se declaró `let promise` inicializada en `null` antes de asignar la función asíncrona autoejecutable en `handleFileChange`.

---

## Etapa 5: Reportes Consistentes y Documentación (`README.md`)

- **Prompt 10:**
  > "Actualiza el README.md para incluir los cambios que se hicieron y este correcto para este proyecto"
  - **Resultado:** Se actualizó `README.md` documentando el pipeline de caché FIFO con SHA-256, los endpoints `/cache/*` y la estructura modular del frontend.

- **Prompt 11:**
  > "Algunas correcciones: reportData toma executionMode y bufferStorage directamente de los selectores activos de la interfaz. Si ejecutas un lote en buffer-ram y, antes de abrir Generar reporte, cambias el selector a no-buffer o buffer-disk, el reporte mostrará el modo nuevo en lugar del que realmente se ejecutó. En el árbol de Estructura del Repositorio, falta listar backend/cache_manager.py junto a kax_manager.py y main.py. En el bloque de ejemplo de .env, conviene incluir CACHE_MAX_SIZE=1000 para documentar la variable de entorno que ya lee en cache_manager.py."
  - **Resultado:** Se almacenó una instantánea del modo ejecutado (`executedMode`) al iniciar `handleProcessBatch` y se agregaron `backend/cache_manager.py` y `CACHE_MAX_SIZE=1000` en `README.md`.

---

## Etapa 6: Políticas FIFO vs LRU, Línea Base Sin Caché y Benchmark Exponencial

- **Prompt 12:**
  > "Se requiere implementar y comparar dos políticas de reemplazo de caché FIFO y LRU evaluando sus tiempos de lectura en aciertos (hits), tiempos de escritura en fallos (misses) y tiempos generales de respuesta combinados bajo una carga de trabajo generada con una distribución exponencial. Además, las mediciones deben realizarse tanto a nivel local (aislando únicamente el desempeño interno de la estructura de caché en memoria) como a nivel global (midiendo todo el sistema completo desde que se envía una petición hasta que responde), comparando finalmente el rendimiento con caché frente a una ejecución sin caché para determinar qué tan significativa resulta la mejora. Para cumplir con esto en el backend, se debe modificar cache_manager.py para unificar la caché indexada por SHA-256 con soporte intercambiable entre FIFO y LRU, agregando cronómetros internos de alta precisión que registren por separado el tiempo puro de lectura en hits y el tiempo de escritura o expulsión en misses. En main.py, se debe habilitar un endpoint (/cache/policy) que permita cambiar dinámicamente entre FIFO y LRU y ajustar la capacidad máxima para las pruebas, así como añadir un parámetro booleano (use_cache) en los endpoints de inferencia para desactivar la caché y obtener la línea base sin caché. En el frontend (MelanomaClassifier.tsx), se debe incorporar un selector que permita alternar entre Caché FIFO, Caché LRU y Sin Caché, sincronizando la política seleccionada con el backend y registrándola en los reportes exportables. Por último, se debe crear un script de benchmark automatizado que tome un conjunto de imágenes únicas mayor a la capacidad de la caché (para forzar reemplazos) y genere una secuencia de consultas siguiendo una distribución exponencial, ejecutando exactamente la misma traza tanto a nivel local (solo estructura en RAM) como a nivel global (peticiones HTTP completas de extremo a extremo) bajo los escenarios Sin Caché, FIFO y LRU para comparar tasas de aciertos, expulsiones y tiempos totales."
  - **Resultado:** Se unificó `PredictionCache` en `backend/cache_manager.py` con soporte intercambiable FIFO/LRU y cronómetros internos; se añadió `POST /cache/policy` y `use_cache` en `backend/main.py`; se integró el selector `FIFO` / `LRU` / `Sin Caché` en el frontend y se creó el script automatizado `backend/benchmark_cache.py` con carga exponencial a nivel local y global.

---

## Etapa 7: Revisión y Depuración de Módulos de Caché y Reportes

- **Prompt 13:**
  > "Realiza la revisión de utiils.ts" *(adjuntando el código de `frontend/app/components/melanoma/utils.ts`)*.
  - **Resultado:** Se actualizó `buildReportData` en `utils.ts` incorporando `cachePolicy`, diferenciando los reportes entre `FIFO`, `LRU` y `Sin Caché` (`NONE`) e incluyendo los tiempos internos de lectura en *hits* (`readMs`) y escritura en *misses* (`writeMs`).

- **Prompt 14:**
  > "Realiza la revisión de main.py" *(adjuntando el código de `backend/main.py`)*.
  - **Resultado:** Se actualizó `backend/main.py` reemplazando `FIFOPredictionCache` por `PredictionCache`, habilitando `POST /cache/policy` e incorporando `use_cache` y consulta previa (`prediction_cache.get`) en `/predict/batch-buffer` y `/predict/batch-stream` para soportar caché FIFO/LRU y ejecución sin caché.

- **Prompt 15:**
  > "Realiza la revisión de cache_manager.py" *(adjuntando el código de `backend/cache_manager.py`)*.
  - **Resultado:** Se corrigió el doble conteo de `total_misses` en `lookup_many()` mediante `record_misses=False`, se añadió `_get_stats_unlocked()` para obtener estadísticas atómicas dentro del bloqueo y se protegió la lectura de variables de entorno vacías (`CACHE_MAX_SIZE` y `CACHE_POLICY`).

---

## Etapa 8: Batería de 36 Experimentos

- **Prompt 16:**
  > "Realiza un script de python para obtener el resultado de la batería de experimentos. Se deben realizar 3 ejecuciones para cada prueba, se toman en cuenta 2000 imágenes, una distribución exponencial comparando WSL contra docker compose en escalabilidad de carga Q = {1000, 3000, 6000} C = 500, sensibilidad de capacidad C = {250, 500, 1000}, Q = 4000 y nivel local aislado en RAM. También dame un script para analizar los resultados más facilmente y graficarlos."
- **Resultado:** Se adaptó backend/benchmark_cache.py y se creó backend/analizar_resultados.py para automatizar las 36 corridas experimentales (3 repeticiones por escenario con carga exponencial sobre 2,000 imágenes), registrar métricas de latencia, tasa de aciertos (*hit rate*) y expulsiones comparando WSL frente a Docker Compose, y generar las gráficas de escalabilidad de carga (Q) y sensibilidad de capacidad (C).

---