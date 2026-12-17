# Bitácora · Maximiliano

## 2026-12-16 - feat(api): integrate offline RapidOCR + Tier 0 worker and retire Ollama

**Qué hice:** Implementé T3 en `apps/api` integrando el worker offline `apps/ocr-worker/worker_cli.py` y retirando `Ollama`/`GLM-OCR` (`ollama.ts`, `memory.ts` y sus pruebas eliminados): `bridge.ts` expone `extractAndParse` y `composeHomography3x3`, valida sub-cajas `characters` y ángulos `0/90/180/270` y configura `OCR_THREADS` sin requerir `OCR_CACHE_DIR`; `pipeline.ts` compone `toOriginal @ rotationToPrepared` en `geometry`, corta antes de E5 cuando el OCR cae debajo del umbral, persiste el sobre `{ ticket, tier0 }` intacto en `model_attempts` y emite `versions` rev. 2 (`pipeline: "2.0.0"`, `ocr_runtime`, `ocr_modelos`, `parser`); `queue.ts`, `schema.ts`, `timeouts.ts`, `app.ts` y `main.ts` operan sin Ollama registrando `memory.ollama = null` y `workerWorking`; `retention.ts` depura `descuentos_detalle` en la purga a 30 días. La prueba en vivo sin mocks (`createPythonBridge` -> `worker_cli.py` -> modelos ONNX pinneados -> `executeTicket` sobre `legible.png`) detectó y permitió corregir con TDD el manejo de tickets cortos alineados a la izquierda en `spatial_parser.py`, manteniendo intacta la paridad sobre las 21 fotos reales (8/8 aceptados, 4/4 rechazados, 0 falsos aceptados). Verificación completa en verde: `pnpm -r typecheck` 3/3, `@tuki/domain` 173/173, `@tuki/api` 31/31 (incluyendo PostgreSQL 16 real con Testcontainers y smoke ONNX en vivo), `@tuki/contributor-web` 17/17 + build y `apps/ocr-worker` 8/8.

**Archivos clave:** `apps/api/src/ingestion/{bridge,pipeline,queue,retention,timeouts}.ts`, `apps/api/src/{app,main}.ts`, `apps/api/src/db/schema.ts`, `apps/api/test/{api,bridge,pipeline,queue,storage-startup,synthetic,timeouts}.test.ts`, `apps/ocr-worker/tuki_ocr/spatial_parser.py`, `apps/ocr-worker/tests/test_worker.py` y `odd/tasks/ticket-pipeline-v2.md`.

**Próximo paso:** esperar revisión/fusión de `feat/ticket-pipeline-v2` y autorización remota explícita para T4 (despliegue en la VM de staging retirando Ollama).

## 2026-12-16 - feat(api): add offline RapidOCR + Tier 0 production worker

**Qué hice:** Implementé T2 en `apps/ocr-worker/` como worker offline independiente (`Dockerfile` sobre `python:3.12-slim` sin privilegios, `worker_cli.py` por JSON-lines en stdin/stdout con `prepare`, `extract_and_parse` y `extract`, verificación SHA-256 de modelos ONNX, bloqueo de sockets, silenciamiento de descriptores 1/2 verificado en 0 bytes de stderr con modelos ONNX reales, auto-rotación `90°/180°/270°` con homografía inversa exacta `rotationToPrepared` y proyector determinista `ticket.v1` + `tier0`). La validación cruzada real (Python `apps/ocr-worker` -> Node `packages/domain` `processTicket()`) sobre las 21 fotos reales fuera de Git expuso cuatro causas raíz que se corrigieron con TDD: emisión de filas físicas `OcrLine` con sub-cajas `characters` (`ticket_projector.py`), normalización de precios unitarios fiscales de 4 decimales (`normalize.ts`), exclusión de etiquetas de alícuota IVA `(21,00)`/`21,00%` en `contiene_importe` (`ar.ts`), cobertura de líneas de descuento respaldadas en `tier0.descuentos_detalle` (`score.ts`) y rechazo de años de 3 dígitos en `_DATE_RE`. Tras las correcciones: 8/8 tickets completos que superaron E1 quedaron en `Aceptado` (`V4/V5/V6 ok`, 100 % de cajas dentro de los límites originales, incluidas las 3 fotos rotadas), 4/4 no aceptables en `Rechazado` (0 falsos aceptados) y 9 rechazados en E1 bajo los umbrales por defecto (`min_side=600`, `min_sharpness=100`). Suites en verde: `apps/ocr-worker` 7/7, `@tuki/domain` 173/173 y `pnpm -r typecheck` 3/3.

**Archivos clave:** `apps/ocr-worker/{Dockerfile,worker_cli.py}`, `apps/ocr-worker/tuki_ocr/{__init__,rapidocr_engine,spatial_parser,ticket_projector}.py`, `apps/ocr-worker/tests/test_worker.py`, `packages/domain/src/{normalize,score,countries/ar}.ts`, `packages/domain/test/tier0-gates.test.ts` y `odd/tasks/ticket-pipeline-v2.md`.

**Próximo paso:** implementar T3 en `apps/api` (`bridge.ts`, `pipeline.ts`, `queue.ts`, `retention.ts`, `main.ts` y pruebas con PostgreSQL 16 real) para ejecutar E4+E5 con el worker offline retirando Ollama.

## 2026-12-16 - feat(domain): enforce exact V4 and Tier 0 acceptance gates (rev 2)

**Qué hice:** Creé la rama `feat/ticket-pipeline-v2` desde `cb1d0f4` e implementé T1 en `packages/domain` con TDD (RED→GREEN en `test/tier0-gates.test.ts`): `AR 2.0.0` con `tolerancia_total = "0.00"` por defecto y normalización de importes decimales inequívocos con punto (`833.98`, `1,234.56`) sin relajar cadenas ambiguas; invariante de importes netos no negativos en `V4`; cierre definitivo de la brecha en `scoreTicket` y `createDatasetRecord` exigiendo `V4 == ok` y cero motivos bloqueantes de `tier0` para aceptar; `V3` estrictamente diagnóstico para redondeos legítimos por paquete; validación estricta de sobres `{ ticket, tier0 }` (`parseTier0Extraction`) y soporte de `versions` rev. 2 (`ocr_runtime`, `ocr_modelos`, `parser`) conservando retrocompatibilidad. Verificación: `pnpm -r typecheck` 3/3, `@tuki/domain` 170/170 y `@tuki/contributor-web` 17/17 en verde.

**Archivos clave:** `packages/domain/src/{types,schema,normalize,validate,score,dataset,pipeline,countries/ar}.ts`, `packages/domain/test/tier0-gates.test.ts`, `packages/domain/test/{normalization,pipeline,score,validation}.test.ts` y `odd/tasks/ticket-pipeline-v2.md`.

**Próximo paso:** implementar T2 (`apps/ocr-worker/` offline con `RapidOCR ONNX`, composición de homografía por auto-rotación y proyector determinista `ticket.v1` + pruebas unitarias e integración).

## 2026-12-16 - docs(specs): update ticket-pipeline to RapidOCR + Tier 0 (ADR 0007)

**Qué hice:** Registré [ADR 0007](../../adr/0007-rapidocr-spatial-tier0-worker.md) (sustituyendo parcialmente a ADR 0005 en los runtimes E4/E5, la compuerta exacta V4 y el presupuesto de RAM del worker) y actualicé la especificación normativa `odd/specs/ticket-pipeline.md` a la revisión 2 para migrar el worker productivo desde `PaddleOCR 3.7.0 + GLM-OCR (Ollama)` hacia `RapidOCR ONNX (PP-OCRv6_small) + parser espacial determinista Tier 0` offline. Se incorporaron explícitamente: auto-rotación acotada `90°/180°/270°` con composición en `geometry.toOriginal`, verificación SHA-256 de modelos ONNX con bloqueo de red, conciliación `V4` exacta (tolerancia `0,00`) como compuerta dura de aceptación cerrando la brecha anterior de puntaje, `V3` estrictamente diagnóstico (redondeo por paquete), bloque `tier0` con descuentos en 4 estados y motivos de abstención, presupuesto `<= 1,5 GB` pico de RAM retirando Ollama de la VM, y plan incremental en cuatro unidades (`odd/tasks/ticket-pipeline-v2.md`). Se mantuvieron intactos los tres estados finales, la privacidad del dataset (`HMAC` `comercio_id`, `tipo_emisor`, purga a 30 días), los módulos congelados y el código actual hasta ejecutar T1–T3.

**Archivos clave:** `docs/adr/0007-rapidocr-spatial-tier0-worker.md`, `docs/adr/0005-automatic-ticket-pipeline.md`, `odd/specs/ticket-pipeline.md`, `odd/specs/README.md` y `odd/tasks/ticket-pipeline-v2.md`.

**Próximo paso:** implementar T1 (`packages/domain`: compuerta dura V4 en cero épsilon, V3 diagnóstico, motivos bloqueantes `tier0` y metadatos `versions` con TDD), seguido de T2 (`apps/ocr-worker/` con proyector determinista `ticket.v1`) y T3 (`apps/api` sin Ollama).

## 2026-12-16 - feat(specs): validate offline RapidOCR + Tier 0 in Linux 4GB container

**Qué hice:** Construí y ejecuté la validación reproducible en contenedor Linux (`docker/Dockerfile.rapidocr-cpu` basado en `python:3.12-slim`, `764 MB` desempaquetados / `205 MB` comprimidos, usuario sin privilegios `worker`, versiones pinneadas `rapidocr==3.10.1` + `onnxruntime==1.32.0`) bajo aislamiento equivalente a VPS: `--network=none --cpus=2 --memory=4g --memory-swap=4g --read-only --tmpfs /tmp:rw,size=128m` (Linux 6.6.87.2 x86_64 glibc 2.41, cero swap, modelos ONNX verificados por SHA-256 y fotos montados de solo lectura fuera de Git). La corrida detectó y permitió corregir dos detalles reales de empaquetado Linux en `spatial_eval.py` (resolución segura de `REPO` fuera del monorepo y lectura real de `VmRSS` en `/proc/self/status`). Resultados verificados: arranque en frío `1,09 s` (`50,25 MiB` cgroup); ticket largo de 40 ítems `40/40` exactos en `3,87 s` OCR / `12,86 ms` parser (`331,27 MiB` pico cgroup); 21 fotos reales con paridad exacta 100 % respecto a Windows (`12/12` tickets completos aceptados, `35/35` ítems exactos, `0/21` falsos aceptados, `9/9` abstenidos y `3/3` rotados automáticamente) en `1,92 s` p50 OCR derechas (`2,04 s` p50 global), `5,73 ms` p50 de parser y `160,92 MiB` cgroup residente / `903,30 MiB` pico cgroup (`960,43 MiB` VmHWM, 22,1 % de 4 GB); soak de 50 iteraciones en `86,38 s` (`1,60 s` p50, `2,94 s` p95), cgroup estable `152,12 -> 179,24 MiB`, pico plano en `903,30 MiB` y `0` OOM. Limpié `677,7 MB` de caché temporal de build; suites `25/25`, `97/97` y `44/44` en verde; módulos congelados y spec productiva intactos.

**Archivos clave:** `spikes/receipt-corpus/docker/Dockerfile.rapidocr-cpu`, `spikes/receipt-corpus/docker/run_linux_bench.py`, `spikes/receipt-corpus/receipt_lab/spatial_eval.py`, `spikes/receipt-corpus/README.md` y `odd/tasks/receipt-learning-lab.md`. Resumen de corrida fuera de Git.

**Próximo paso:** decidir la actualización de `odd/specs/ticket-pipeline.md` para reemplazar el motor `PaddleOCR + GLM-OCR` por el worker offline `RapidOCR ONNX + Tier 0` (con revisión humana para `needs_review`) o ampliar primero el conjunto real argentino etiquetado.

## 2026-12-16 - feat(specs): harden RapidOCR rotation and multi-country Tier 0 parser

**Qué hice:** Evalué en solo lectura el adaptador offline `RapidOCREngine` + parser espacial Tier 0 sobre 21 fotos reales diversas fuera de Git (Argentina, México, España/catalán y Francia; 10 superpuestas con el lote anterior y 11 nuevas). La línea base aceptó 3/12 tickets completos con 0/21 falsos aceptados y expuso 3 fotos rotadas 90°/270° sin EXIF y patrones POS reales/multi-país. Implementé con TDD sintético (RED→GREEN) recuperación acotada de orientación (`90°/180°/270°`, cero reintentos si la foto está derecha) en `rapidocr_adapter.py` y endurecí `spatial_parser.py` (DAG post-`TOTAL` estrictamente acíclico con `POST_TAX_INFO`/`POST_INFO_DISC`, descuentos negativos de billeteras por encima de lexemas de medio de pago, metadatos de pago/fecha en encabezado, filas tabulares de 5 columnas con IVA, multiplicadores de 4 decimales y barra `/` sobre códigos PLU, eco de precio unitario a la izquierda verificado contra el ítem previo, exclusión de etiquetas promocionales en cero según `EXTRACTOR-CONTRACT.md` y desduplicación léxico-estructural de resúmenes plurales de promociones tras `SUBTOTAL`). En la reevaluación aceptó 12/12 tickets completos legibles (9 AR, 2 ES, 1 FR; 3/3 fotos de costado recuperadas; 35/35 importes de ítems auditados exactos y 0/21 falsos aceptados) y se abstuvo en los 9 no aceptables (2 comprobantes de pago, 5 recortados/parciales y 2 con corrupción OCR) en 1,88 s p50 OCR derechas (1,96 s p50 global), 5,16 ms p50 de parser y 137,9 MiB de RAM residente (861,7 MiB pico en fotos de 4 MP). Módulos congelados, contrato productivo y 101 casos de `test` intactos; sin textos ni rutas privadas en Git.

**Archivos clave:** `spikes/receipt-corpus/receipt_lab/rapidocr_adapter.py`, `spikes/receipt-corpus/receipt_lab/spatial_parser.py`, `spikes/receipt-corpus/tests/test_rapidocr_adapter.py`, `spikes/receipt-corpus/tests/test_spatial_pipeline.py`, `spikes/receipt-corpus/README.md` y `odd/tasks/receipt-learning-lab.md`. Fotos reales y salidas JSON fuera de Git.

**Próximo paso:** validar el stack offline RapidOCR + Tier 0 en un contenedor Linux de 4 GB / 2 vCPU, limpiar el pequeño sangrado de una línea de encabezado en dos tickets europeos sin tabla de columnas y ampliar el conjunto real argentino etiquetado antes de modificar `odd/specs/ticket-pipeline.md`.

## 2026-12-16 - feat(specs): add offline RapidOCR ONNX adapter and real-photo eval

**Qué hice:** Implementé de forma aditiva el adaptador offline pinneado por SHA-256 `rapidocr_adapter.py` (`RapidOCREngine`, verificación estricta de pesos ONNX antes de cargar sesión, bloqueo de sockets `python_network_offline` durante init e inferencia, orientación/limpieza EXIF, tope `<= 4 MP` y salida `OCRDocument` inmutable conectada a `parse_spatial_receipt`) con TDD (90/90 pruebas del lab, 18/18 con Pillow/RapidOCR y 44/44 en `qwen-text`). Preparé los pesos ONNX verificados fuera de Git, probé ejecución 100 % sin red y corrí la evaluación cabeza a cabeza en solo lectura sobre las 10 fotos reales locales: paridad exacta con `PaddleOCR 3.7.0` (2/3 tickets argentinos completos aceptados, 4/5 montos exactos, 3/3 descripciones `1.000` en el ticket de 3 ítems y 0/10 falsos aceptados) bajando la latencia real a 1,33 s p50 (1,78 s max), parser 3,70 ms p50 y 136 MiB de RAM residente (346 MiB pico).

**Archivos clave:** `spikes/receipt-corpus/receipt_lab/rapidocr_adapter.py`, `spikes/receipt-corpus/tests/test_rapidocr_adapter.py`, `spikes/receipt-corpus/README.md` y `odd/tasks/receipt-learning-lab.md`. Pesos ONNX pinneados y fotos reales fuera de Git.

**Próximo paso:** juntar y etiquetar 30–50 tickets físicos argentinos variados fuera de Git y validar el adaptador RapidOCR + Tier 0 dentro de un contenedor Linux de 4 GB / 2 vCPU antes de proponer cambios a `odd/specs/ticket-pipeline.md` o evaluar Tier 1 (`CRF + LightGBM`).

## 2026-12-16 - feat(specs): benchmark PaddleOCR vs RapidOCR ONNX CPU

**Qué hice:** Agregué el generador de ticket largo de 40 ítems, el adaptador `RapidOCR >= 3.10` (`ONNX Runtime CPU`) y el arnés de soak test de memoria con TDD (86/86 pruebas aprobadas; 14/14 con Pillow/RapidOCR), y ejecuté la comparativa de 2 brazos en CPU (2 hilos, mismo `PP-OCRv6_small`, `<= 4 MP`) fuera de Git. `RapidOCR 3.10.1` + `onnxruntime 1.32.0` (`enable_cpu_mem_arena=False`) igualó 28/28 (0 falsos aceptados) en los 32 tickets sin etiquetas bajando la mediana caliente de 4,36 s a 1,16 s (3,74× más rápido) y el pico RSS de 684 MiB a 325 MiB. En el ticket largo de 40 ítems (97 regiones, 40/40 exactos en ambos) bajó de 14,95 s / 808 MiB pico a 3,60 s / 363 MiB pico (137 MiB residentes). En el soak test de 100 iteraciones mantuvo 1,22 s p50, 2,40 s p95 y RSS estable de 130,7 a 136,2 MiB (+5,5 MiB, 0 OOM). Se registraron los SHA-256 de los pesos ONNX; el entorno congelado de PaddleOCR y los módulos ligados al corpus siguen intactos.

**Archivos clave:** `spikes/receipt-corpus/receipt_lab/unlabeled_gen.py`, `spikes/receipt-corpus/receipt_lab/spatial_eval.py`, `spikes/receipt-corpus/tests/test_spatial_pipeline.py`, `spikes/receipt-corpus/README.md` y `odd/tasks/receipt-learning-lab.md`. Venv RapidOCR y artefactos de benchmark fuera de Git.

**Próximo paso:** ampliar el dev set real consentido fuera de Git a 30–50 tickets argentinos físicos, validar paridad de `RapidOCR` ONNX en fotos reales degradadas y en contenedor Linux 4 GB / 2 vCPU antes de decidir la migración del worker OCR o Tier 1 (`CRF + LightGBM`).

## 2026-12-16 - feat(specs): add label-free spatial receipt parser prototype

**Qué hice:** Realicé investigación con fuentes primarias sobre parseo espacial 2D en CPU sin LLM e implementé de forma aditiva el generador sintético sin etiquetas `ar_unlabeled_v1`, el prototipo determinístico Tier 0 (deskew por polígonos, encadenamiento local por pendiente, Viterbi monotónico de 16 estados y contabilidad entera atómica exacta según `EXTRACTOR-CONTRACT.md` rev. 2) y el arnés de evaluación con `PP-OCRv6_small` en caliente. En el piloto local de 32 tickets sintéticos sin etiquetas aceptó 28/28 válidos (14 limpios y 14 rotados/curvados) con 0 falsos aceptados en 2,49 ms p50 (OCR caliente 4,36 s p50, ~684 MiB RSS). Tras validar en solo lectura contra los 10 OCR reales locales y corregir con TDD cinco fallas generales (footer post-TOTAL, volúmenes en descripción, marca `OFF!`, subtítulos sin precio y miles con coma), aceptó 2/3 tickets argentinos completos en 3,22–5,13 ms (4/5 montos exactos; el 3.º se abstuvo por error de OCR en la coma) con 0/10 falsos aceptados. Suite completa: 84/84 pruebas aprobadas (12/12 con Pillow real), sin tocar módulos congelados ni los 101 casos reservados de test.

**Archivos clave:** `spikes/receipt-corpus/SPATIAL-PARSER-RESEARCH.md`, `spikes/receipt-corpus/recipes/ar_unlabeled_v1.json`, `spikes/receipt-corpus/receipt_lab/unlabeled_gen.py`, `spikes/receipt-corpus/receipt_lab/spatial_parser.py`, `spikes/receipt-corpus/receipt_lab/spatial_eval.py`, `spikes/receipt-corpus/tests/test_spatial_pipeline.py`, `spikes/receipt-corpus/README.md` y `odd/tasks/receipt-learning-lab.md`. Artefactos OCR y tickets reales fuera de Git.

**Próximo paso:** ampliar el conjunto real etiquetado fuera de Git a 30–50 tickets argentinos variados para medir cobertura real de Tier 0 antes de decidir si hace falta Tier 1 (`CRF + LightGBM`) y, si se requiere menor latencia/RAM OCR, correr el benchmark de 2 brazos `PaddleOCR 3.7.0` vs. `RapidOCR >= 3.10` ONNX.

## 2026-12-16 - feat(specs): compare literal and compact receipt schemas

**Qué hice:** Proyecté 1.000 ejemplos y comparé solo los 98 de validación con Qwen 0.8B local. La salida compacta fue más rápida pero menos exacta. Se conservaron ambos cortes y se aprobaron 72 pruebas.

**Archivos clave:** cloud/paired.py, tests/test_cloud_training.py y README del laboratorio. Predicciones fuera de Git.

**Próximo paso:** conservar el esquema literal como referencia y aislar fallas de descripción y cantidad antes del entrenamiento.

## 2026-12-15 - feat(specs): add v2 diagnostic runner with partial capture

**Qué hice:** Agregué el runner diagnóstico `run_v2.py`, su suite `test_run_v2.py` y el documento `LITERAL-V2-DESIGN.md`. Llama directo al endpoint OpenAI-compatible con `response_format` estricto (`SimplifiedLiteralReceipt`) y `repeat_penalty` configurable (por defecto `1.15`), capturando `raw_content` cuando `finish_reason == "length"` o hay fallo de validación para diagnosticar bucles de repetición, y reensambla `LiteralReceipt` para puntuar contra el evaluador congelado v1. Inferencia en vivo todavía no ejecutada.

**Archivos clave:** `spikes/qwen-text/run_v2.py`, `spikes/qwen-text/test_run_v2.py`, `spikes/qwen-text/LITERAL-V2-DESIGN.md`. Pruebas focales v2: 15/15 OK.

**Próximo paso:** correr el diagnóstico en vivo con `run_v2.py` contra Qwen3.5-0.8B Q8_0 para observar salidas parciales y tasa de completitud, e iniciar el spike de `PaymentRail` en `stellar:testnet`.

## 2026-12-15 - feat(specs): add deterministic totals and line matcher for v2

**Qué hice:** Implementé `deterministic_v2.py` para sacar del LLM la responsabilidad de totales, descuentos y `line_ids`: extrae `total_raw` y `descuentos_raw` desde OCR (respetando `[ILEGIBLE]`, `0,00` e ignorando inyecciones `NOTA:`), filtra filas contables alucinadas (`TOTAL`, `DESCUENTO`), reconstruye `line_ids` (incluyendo ítems multilínea) y ensambla un `LiteralReceipt` compatible con el evaluador congelado v1.

**Archivos clave:** `spikes/qwen-text/deterministic_v2.py`, `spikes/qwen-text/test_deterministic_v2.py`. Pruebas focales v2: 11/11 OK.

**Próximo paso:** agregar el runner diagnóstico `run_v2.py` con `repeat_penalty` configurable y captura de salida parcial cruda para diagnosticar cortes por `max_tokens`.

## 2026-12-15 - feat(specs): add simplified receipt schema v2 and tests

**Qué hice:** Creé el contrato aditivo simplificado `SimplifiedLiteralReceipt` (solo `items[]` con `descripcion`, `cantidad_raw`, `precio_unitario_raw`, `importe_raw`, sin `line_ids`, `descuentos_raw` ni `total_raw`) y el prompt `literal-v2-prompt.txt` sin valores de ejemplo que contaminen respuestas faltantes. Preservé intacto `LiteralReceipt` v1 (hash congelado verificado por test).

**Archivos clave:** `spikes/qwen-text/literal_v2.py`, `spikes/qwen-text/literal-v2-prompt.txt`, `spikes/qwen-text/test_literal_v2.py`. Pruebas focales: 5/5 OK.

**Próximo paso:** implementar la extracción determinística de totales/descuentos, filtrado de filas no-producto y reconstrucción de `line_ids` para el esquema v2.

## 2026-12-15 - chore(repo): add stellar dev skills and refresh skill index

**Qué hice:** Sincronicé `main` local con `origin/main` (`f4e2fc6`), audité los directorios de skills locales y globales para confirmar que no hubiera ninguna skill de Base instalada (0 encontradas) e instalé el paquete `stellar/stellar-dev-skill` (8 skills: `agentic-payments`, `assets`, `cross-chain`, `dapp`, `data`, `smart-contracts`, `standards`, `zk-proofs`) actualizando el índice `.atl/skill-registry.md`.

**Archivos clave:** `skills-lock.json`, `.atl/skill-registry.md`, `docs/miembros/maximiliano/{bitacora,estado}.md`.

**Próximo paso:** registrar la decisión de migración a Stellar en un ADR y construir el esquema simplificado aditivo `v2` con extracción determinística y captura diagnóstica para Qwen 0.8B sin alterar los contratos congelados `v1`.

## 2026-12-06 - feat(specs): prepare portable receipt training handoff

**Qué hice:** Alcancé 1.000 comprobantes sintéticos elegibles con 2.094 ítems, particiones 801/98/101 y sin duplicados ni cruces. Se reutilizaron 90 observaciones ya terminadas; los cortes previos de RAM/disco quedaron auditados. Tras comprobar recursos recuperados, la continuación terminó en 6.190,117 segundos dentro del mismo plazo de cuatro horas. No bajé límites ni alteré etiquetas. Revisión nativa omitida por pedido explícito del usuario.

**Archivos clave:** cloud_bundle.py, cloud/, CLI, pruebas y documentación del laboratorio. Datos/paquete v2 fuera de Git con reproducción completa por hashes y validación standalone; ZIP de 320.470 bytes y checksum verificado. Se conservaron los exports originales y el paquete anterior de 379. Pruebas e investigación de software previas conservadas: no hubo cambios de código durante la ejecución ni otra revisión.

**Publicación confirmada:** código/documentación en 99be895, staging y main verificados; main local del otro worktree y registro de skills ajeno intactos. Dataset y ZIP no publicados.

**Próximo paso:** usar el paquete local para el experimento manual en nube. El usuario ejecuta check y preflight en su entorno Linux/GPU antes de entrenar. Longitudes con tokenizer real, entrenamiento y embeddings todavía no ejecutados; no se suben datos ni se usa nube por el agente.

## 2026-12-01 - feat(specs): prepare portable receipt training handoff

**Qué hice:** Preparé agregación sintética con evidencia, esquema literal y particiones verificables, más scripts manuales de entrenamiento Linux/GPU sin subir datos ni cargar el modelo. El corpus agregado tiene 379 comprobantes/808 ítems (84 previos y 295 nuevos), no 1.000. El cuarto lote frenó por el piso de RAM; se preservan sus observaciones parciales sin contarlas como elegibles.

**Archivos clave:** cloud_bundle.py, cloud/, CLI, pruebas y specs. Suite propia de 70 pruebas aprobada; dos renders optativos omitidos en esta corrida ya tenían prueba explícita. Cinco defectos de privacidad, asociación de renglones, bytecode, rutas y entorno distribuido corregidos con RED/GREEN; recheck independiente y repetición focal del padre aprobados. Paquete y datos reproducidos con hashes idénticos, fuentes intactas y validación standalone de solo lectura.

**Próximo paso:** cerrar revisión/commit/publicación del código seguro. El usuario debe ejecutar check y preflight en su GPU antes de entrenar; el stack Linux, longitudes reales y entrenamiento no están probados. Recuperar margen de RAM antes de considerar más OCR; embeddings siguen separados y pendientes. Sin promesa de calidad real ni transferencia privada.

## 2026-12-01 - feat(specs): add versioned diverse receipt batches

**Qué hice:** Adopté la preparación local de datos y entrega para entrenamiento manual en nube. Agregué una receta nueva por lotes, sin cambiar archivos ligados al corpus anterior: 48 productos comunes, seis a granel, siete diseños compatibles, cantidades/importes variados y ausencias explícitas. No se generaron todavía nuevas etiquetas con OCR.

**Archivos clave:** generate_diverse.py, receta ar_diverse_v1, CLI, pruebas, README y spec de entrega. Cuatro controles focales y 56 pruebas aprobados con render real; 11 diferenciales de CLI y validación del corpus congelado aprobados. Se corrigió con prueba RED/GREEN un ciclo de índices que omitía cuatro nombres a granel.

**Próximo paso:** piloto OCR, agregado portátil y script reproducible de nube. Meta de 1.000 ejemplos elegibles dentro de límites declarados; sin subir datos, iniciar GPU remota o entrenar localmente.

## 2026-12-01 - docs(specs): record verified Qwen weight acquisition

**Qué hice:** Reanudé únicamente los pesos con autorización de hasta 90 minutos. La respuesta HTTP 206 entregó el tramo exacto restante en 114,265 segundos; archivo completo de 1.746.942.600 bytes verificado por SHA-256 antes de publicarlo en la ubicación privada. El parcial original sigue intacto y los nueve archivos del modelo fueron verificados nuevamente por el coordinador.

**Archivos clave:** README del laboratorio, odd/tasks/receipt-learning-lab.md y estado propio; pesos, parcial y auditorías fuera de Git. No cambiaron código, paquetes, corpus ni entornos anteriores.

**Próximo paso:** disponer de RAM suficiente antes del preflight. Se observaron unos 4,25 GiB disponibles; pesos de lenguaje float32 y reserva ya requieren unos 5,8 GiB, sin otras asignaciones. Faltan pruebas de longitudes y padding; no se cargó el modelo ni se inició entrenamiento o embeddings.

## 2026-12-01 - docs(specs): record isolated Qwen environment acquisition

**Qué hice:** Con autorización explícita, adquirí y verifiqué 62 wheels y ocho archivos pequeños del modelo en un entorno nuevo. Instalación offline y pip check aprobados. La transferencia de pesos agotó su límite de 30 minutos; se conservan 595.329.024 bytes parciales, todavía sin integridad completa. El CDN oficial faltante se verificó antes de corregir la lista de hosts.

**Archivos clave:** README del laboratorio, odd/tasks/receipt-learning-lab.md y estado propio; entornos, descargas, auditorías y parciales fuera de Git. No cambió código de extracción, corpus ni entornos anteriores.

**Próximo paso:** resolver el límite de transferencia y disponer de RAM suficiente antes de cargar pesos. Las seis bibliotecas importaron tras configurar una caché propia de Torch; verificación independiente y control repetido aprobados para instalación. Dos máscaras sin padding pasan: la aserción histórica comparaba contenedores distintos, no tokens distintos. Faltan longitudes reales/padding; se conserva una advertencia de multiprocess. Sin entrenamiento, embeddings ni lock certificado. Temporales nuevos conservados tras denegación de limpieza, con copia durable verificada.

## 2026-12-01 - docs(specs): audit Qwen CPU training prerequisites

**Qué hice:** Audité el checkpoint original Qwen3.5-0.8B, no el GGUF, y una selección de releases para CPU/Python 3.12. Metadatos primarios: nueve archivos del modelo, unos 1,648 GiB; 62 wheels con 111 dependencias activas verificadas, unos 195,3 MiB. Se comprobaron revisión, hashes declarados, tamaños, plataformas y restricciones; no se descargaron pesos, tokenizer ni paquetes. El loader textual y los fallbacks requieren prueba real, no se declararon compatibles por documentación solamente.

**Archivos clave:** README del laboratorio y odd/tasks/receipt-learning-lab.md; plan completo y auditoría fuera de Git. Código, corpus y entornos anteriores intactos. El snapshot de RAM no habilita asumir capacidad para entrenar.

**Próximo paso:** autorización del plan de adquisición limitado y entorno aislado; después probar máscaras, carga completa del lenguaje y forward/backward/update/reload con límites. No entrenamiento, embeddings, credenciales, subidas privadas ni cambios del extractor en esta etapa.

## 2026-12-01 - docs(specs): close first synthetic receipt corpus

**Qué hice:** Completé el lote de 100 imágenes con el controlador aprobado: 100 OCR correctos, 92 ejecuciones nuevas y ocho reutilizadas. La alineación conservadora aceptó 84 comprobantes con 192 ítems y excluyó 16 casos sin inventar etiquetas. Export congelado en 66/8/10, con 42 grupos y siete familias aceptadas; ocho cantidades y diez precios unitarios quedan nulos.

**Archivos clave:** README del laboratorio, odd/tasks/receipt-learning-lab.md y estado propio. Dataset, salidas OCR y auditoría fuera de Git. Validación real y spot check del padre aprobados, cero cruces conocidos entre particiones; los ocho archivos del replay coinciden byte por byte y los anteriores permanecen intactos.

**Próximo paso:** semántica exacta/alias y preflight medido de entrenamiento en CPU. No hubo cambios de código, nuevas revisiones, fuentes externas, entrenamiento ni embeddings. El cierre corresponde al primer corpus sintético, no a calidad productiva sobre tickets reales.

## 2026-12-01 - docs(specs): record bounded OCR memory stop

**Qué hice:** Reanudé el piloto real con el controlador aprobado, sin cambiar código ni repetir revisión. Una imagen terminó correctamente y quedó preservada; la segunda activó el límite de RAM al caer la memoria disponible a861 MiB desde unos2 GiB iniciales. Se conservan el intento fallido y todos los archivos anteriores. No se lanzó la tanda de100 ni se cerró el corpus.

**Archivos clave:** odd/tasks/receipt-learning-lab.md, estado propio y auditoría privada fuera de Git. Spot check del padre: runs íntegros y export v4 válido en5/1/1, sin nuevos ejemplos únicos.

**Próximo paso:** liberar memoria del equipo antes de otro intento manual. No bajar el piso1 GiB ni cerrar aplicaciones ajenas. Sin entrenamiento, embeddings, cambios de fuentes o nueva revisión.

## 2026-11-30 - fix(specs): harden receipt corpus cache and output boundaries

**Qué hice:** Con revisión nativa autorizada, reproduje cinco problemas: probe fuera del presupuesto, modelos omitidos al reutilizar caché, fallos que impedían reanudar, texto adyacente absorbido por productos y reportes con texto libre. Corregí dentro del único plan de 200 líneas: reloj completo, verify_models existente, caché de éxitos e intentos inmutables, atestación estricta del producto y allowlist de agregados. RED/GREEN observado; suites propias 52/52 y 29/29.

**Archivos clave:** receipt_lab/{ocr,align,report}.py, tests/test_ocr.py y tests/test_exports.py, con README y logbook.

**Próximo paso:** verificación independiente acotada y validación nativa del árbol corregido, sin nueva revisión completa. Los 100 OCR siguen bloqueados por RAM; no inferencia nueva, entrenamiento, embeddings ni publicación en este paso.

**Verificación:** cinco temas aprobados independientemente, baseline 7 fallos/1 error y candidato 4/4; spot check propio 4/4. Probe real contra modelos vacíos rechazado en 0,388 s sin inferencia. Export privado v4 conserva 5/1/1 y valida; resta validación nativa del commit corregido.

**Cierre:** corrección `afd1132`, 175 líneas dentro de las 200 admitidas, validada y reconocida por el protocolo nativo; autoridad consumida, sin otra revisión. Advertencia R1-003 solo informativa. Publicado sin force en staging y luego main, ambas verificadas en `afd1132`; main local/otro worktree intactos. Los datos siguen privados y el OCR completo pendiente de RAM.

## 2026-11-30 - feat(specs): add synthetic receipt OCR corpus pipeline

**Qué hice:** Implementé generación reproducible de tickets argentinos, OCR real secuencial y reanudable, alineación conservadora por geometría, proyección sintética y export JSONL separado de auditoría. Generadas 100 imágenes/50 grupos; plan 80/10/10 sin cruces de formato o pares. Piloto real: ocho OCR, siete comprobantes aceptados y uno excluido por descripción multirregión; export diagnóstico 5/1/1. La tanda de 100 se detuvo tras cuatro chunks al bajar la RAM disponible de 1 GiB. Corregí la medición del launcher de Windows mediante regresión RED/GREEN para incluir y terminar descendientes; no recalifiqué la evidencia histórica.

**Archivos clave:** spikes/receipt-corpus/receipt_lab/{generate,render,ocr,align,splits,exports,report}.py, workspace.py, cli.py, recipes/ar_core.json y pruebas/documentación.

**Próximo paso:** verificación independiente y evaluación/publicación del avance seguro. Liberar RAM antes de reanudar los 100 OCR; no reintentos automáticos, entrenamiento ni embeddings. Pruebas propias 48/48 más 29/29 existentes; fuentes, datos generados, etiquetas y pesos fuera de Git. Commit/publicación pendientes, sin afirmar aprobación nativa ni corpus completo.

**Corrección:** el verificador reprodujo un hijo activo tras la salida prematura del launcher. Regresión RED/GREEN y Job Objects de Windows para asignar antes de ejecutar, esperar y terminar el grupo completo. Pruebas propias corregidas: 49/49 y 29/29; revalidación independiente limitada pendiente. No se volvió a ejecutar OCR real con ese control nuevo por el bloqueo de RAM.

**Verificación:** revalidación limitada aprobada; timeout124 con hijo terminado en ambos casos y control de RSS correcto. Spot check propio 2/2. Export privado final 5/1/1 validado sin cambiar hashes. Evaluación nativa high/due; no aprobación ni publicación de este candidato todavía.

**Commit:** avance `012c3f0` guardado en la rama experimental con hooks/scanner activos. Evaluación exacta del commit: high/due; elección nativa del candidato pendiente. No se publicó ni se tocó main local; staging/main siguen en su último estado verificado `c4692ca`.

## 2026-11-30 - feat(specs): inspect receipt source annotations offline

**Qué hice:** Implementé adaptadores offline de CORD y Synthetic Receipts OCR y un informe CLI de cobertura/exclusiones. No convierten anotaciones ni cajas del generador en OCR real; tampoco completan cantidades o copian source_title. RED/GREEN observado; 32 pruebas del laboratorio y 29 existentes aprobadas también por verificador independiente. Seis controles previos conservan salidas/códigos exactos. Diez casos inventados por fuente auditados, cero ejemplos habilitados para entrenamiento; privacidad/errores y hashes sin cambios verificados.

**Archivos clave:** spikes/receipt-corpus/receipt_lab/adapters/, sources.py, cli.py, tests/test_sources.py, fixtures y sources.yaml.

**Próximo paso:** evaluar y publicar el avance seguro; luego generación argentina y OCR. La adquisición real y el muestreo de fuentes siguen pendientes de sus gates, sin descargas de tickets ni modelos.

**Cierre:** código `6aa1d08` sincronizado sin force por staging y luego main, con referencias verificadas. Evaluación medium/under_budget sin nueva revisión requerida; scanner y alcance de 13 archivos aprobados. Corpus privado, producción/Qwen, registros, workspace y dependencias intactos. Siguiente T3, no un modelo entrenado.

## 2026-11-30 - fix(specs): skip non-executable Git candidates

**Qué hice:** Con autorización puntual y sin otra revisión nativa completa del candidato, agregué el requisito X_OK para elegir Git y una regresión del primer candidato no ejecutable. RED/GREEN observado; 20 pruebas del laboratorio y 29 existentes aprobadas. Verificación independiente limitada 4/4 y spot check del coordinador 3/3 aprobados, sin diferencias no pedidas. En Windows se inyecta únicamente el resultado POSIX de permiso; Docker local no está disponible para una corrida Linux real.

**Archivos clave:** spikes/receipt-corpus/receipt_lab/workspace.py, tests/test_cli.py y README.md.

**Próximo paso:** sincronizar el avance seguro a staging/main. Las revisiones globales no se desactivan y los estados históricos escalados se conservan.

**Cierre:** `df68570` publicado sin force por staging y luego main, con ambas referencias verificadas. Scanner de ocho commits y alcance de 15 archivos aprobados; producción/Qwen/corpus privado intactos. Evaluación medium/under_budget, sin otra revisión nativa del candidato por autorización puntual. Próximo trabajo: T2; todavía no hay entrenamiento ni embeddings.

## 2026-11-30 - fix(specs): constrain Git probe execution and storage access

**Qué hice:** Reproduje los bloqueos de la revisión autorizada y acoté la selección del ejecutable y el acceso a objects; 19 pruebas del laboratorio y 29 existentes aprobadas. Verificación independiente limitada aprobada; validación nativa pendiente.
**Archivos clave:** spikes/receipt-corpus/receipt_lab/workspace.py, tests/test_cli.py y README.md.
**Próximo paso:** completar validación dirigida sin reabrir revisiones anteriores ni publicar datos privados.

**Resultado posterior:** la validación nativa de `f01d2b5` confirmó los tres arreglos, pero detectó TV-REG-001 (selección POSIX de archivo git no ejecutable). No se midió POSIX en esta PC. Revisión escalada sin aprobación ni publicación; pendiente decisión sobre arreglo puntual y alcance de la revisión del siguiente candidato.

## 2026-11-30 - fix(specs): distinguish Git storage from ordinary directories

**Qué hice:** Con autorización puntual del usuario, reproduje TV-001 y reemplacé la inferencia por nombres con una validación local acotada de Git. La carpeta común vuelve a servir para init/audit; repositorios bare, worktrees y junctions siguen rechazados. RED/GREEN observado; 19 pruebas del laboratorio y 29 existentes aprobadas. Verificación independiente limitada 6/6, diferencial sin cambios no pedidos y spot check del coordinador 3/3 aprobados. Sin cambios de corpus, modelos ni paquetes.

**Archivos clave:** spikes/receipt-corpus/receipt_lab/workspace.py, tests/test_cli.py, README.md y odd/tasks/receipt-learning-lab.md.

**Próximo paso:** evaluación del candidato nuevo y sincronización autorizada staging/main. La revisión anterior queda escalada, sin fingir aprobación ni reabrir su tanda agotada.

## 2026-11-30 - fix(specs): harden receipt lab input boundaries

**Qué hice:** Reproduje los tres bloqueos de revisión nativa de T1 y apliqué una única corrección acotada: rechazar almacenamiento Git bare, aislar IDs de fuente inválidos y convertir NaN en error seguro sin modificar el registro. RED observado; 17 pruebas del laboratorio y 29 existentes aprobadas. Recheck funcional independiente limitado 3/3 aprobado, con regresiones reproducidas en la base y repetidas por el coordinador. Validación nativa pendiente.

**Archivos clave:** spikes/receipt-corpus/receipt_lab/{workspace,sources,records}.py, pruebas públicas y README; odd/tasks/receipt-learning-lab.md.

**Próximo paso:** completar la validación dirigida de estos tres hallazgos y sincronizar el avance autorizado. Sin entrenamiento, datos reales ni descargas.

**Resultado posterior:** la validación nativa confirmó los tres arreglos, pero rechazó `5f73538` por TV-001, un falso positivo de Git bare reproducido por el coordinador contra `79a28ba`. La tanda nativa está agotada: revisión escalada sin aprobación ni publicación. Pendiente decisión humana sobre corrección puntual adicional; commits y datos intactos.

## 2026-11-30 - feat(specs): add offline receipt corpus lab foundation

**Qué hice:** Implementé T1 con CLI local, workspace nuevo fuera de Git, registro de diez fuentes pendientes y envelopes estrictos que reutilizan LiteralReceipt sin modificarlo. Conserva texto/importes literales y distingue cero, faltante y anotación desconocida. RED/GREEN observado; 14 pruebas nuevas y 29 existentes aprobadas. Verificación independiente aprobada tras corregir la captura de RecursionError al leer JSON anidado; recheck limitado y probe del padre aprobados. Evaluación nativa/publicación pendientes; no hay entrenamiento, adquisición ni datos reales nuevos.

**Archivos clave:** spikes/receipt-corpus/, odd/tasks/receipt-learning-lab.md y odd/specs/receipt-corpus.md.

**Próximo paso:** cerrar verificación T1 y publicar el avance seguro por staging/main; después adaptadores y generación, sin tocar el corpus privado. Engram pendiente de identidad del host.

## 2026-11-30 - chore(repo): preserve local tooling and experiment brief

**Qué hice:** Conservé el índice de skills, lock, ignores, README del junction local y brief original, sin reinstalar ni actualizar herramientas. Los cinco archivos coinciden por hash con la auditoría inicial; lock JSON válido. El junction .agents/skills sigue ignorado y no se incorpora a Git.

**Archivos clave:** .atl/skill-registry.md, skills-lock.json, .gitignore, .agents/README.md y concepts_brief.md.

**Próximo paso:** auditoría independiente del candidato final y sincronizar las ramas autorizadas sin modificar main. Sin datos reales ni pesos de modelos en Git.

## 2026-11-30 - docs(demo): preserve local design and review artifacts

**Qué hice:** Conservé fuentes, recursos sintéticos, frames y estado local de diseño sin modificar sus bytes. Acompañé las tres fuentes con licencias completas y documenté que los checks guardados no equivalen a una verificación nueva. JSON y hashes verificados; la auditoría independiente anterior inspeccionó imágenes y fuentes. No se ejecutó HyperFrames por sus efectos de telemetría/actualización.

**Archivos clave:** design/slides/, design/video/, design/PUBLICATION-STATUS.md y .impeccable/review/.

**Próximo paso:** conservar herramientas locales y completar la verificación final de privacidad antes del push autorizado; sin cambios a main.

## 2026-11-30 - fix(domain): integrate reviewed Qwen harness corrections

**Qué hice:** Integré hacia adelante los bytes ya revisados en el worktree aislado, sin merge, rebase ni reescritura de commits. Se incorporan correcciones de diagnóstico/checkpoint, evidencia de cantidades y opciones de adquisición, con sus pruebas y guías. Los 42 resultados históricos siguen intactos; se preservan ambas bitácoras propias.

**Archivos clave:** spikes/qwen-text/{run.py,literal.py,compare_2b.py,test_*.py,*HARNESS.md,EVIDENCE-INDEX.md} y odd/tasks/publish-local-progress.md.

**Próximo paso:** 29/29 controles aprobados en la rama original; empaquetar diseño/herramientas y verificar privacidad antes del push autorizado. Sin cambios a main.

## 2026-11-30 - docs(domain): preserve comparison evidence and research

**Qué hice:** Conservé los cinco archivos originales restantes: evidencia 2B completa (14 respuestas, 3/7 y 5/7 pases), README, investigación y estado agregado del piloto privado. Agregué un índice para distinguir informes históricos de guías actuales y correcciones posteriores. JSON, conteos, hashes y enlaces locales verificados; sin repetir modelos ni incluir datos privados.

**Archivos clave:** spikes/qwen-text/EVIDENCE-INDEX.md, compare-2b-results.json, QWEN2B-RESULTS.md, README.md, TRAINING-SEMANTICS-RESEARCH.md y PRIVATE-PILOT-STATUS.md.

**Próximo paso:** integrar la cadena revisada hacia la rama experimental y empaquetar diseño/herramientas pendientes; verificación final de privacidad antes del push autorizado. Main sin cambios.

## 2026-11-30 - docs(domain): preserve literal experiment evidence

**Qué hice:** Conservé completos e idénticos al original el informe y 14 registros literales: 3/7 respuestas completas en desarrollo y 2/7 en el desafío, ambos con 0 pases estrictos. JSON, conteos y hashes verificados. Son resultados históricos, no recalificados ni repetidos.

**Archivos clave:** spikes/qwen-text/LITERAL-RESULTS.md y literal-results.json.

**Próximo paso:** completar evidencia 2B e informe de investigación; sin entrenamiento, push ni cambios a main.

## 2026-11-30 - docs(domain): preserve initial synthetic Qwen results

**Qué hice:** Conservé completos el informe y JSON iniciales, con hash idéntico al original: 14 respuestas sintéticas, 0/7 pases estrictos por brazo. No se recalculan con el evaluador corregido ni se repiten inferencias. Q3 aprobado y acknowledgement consumido en 19f0b6f.

**Archivos clave:** spikes/qwen-text/RESULTS.md y results.json.

**Próximo paso:** conservar las otras evidencias completas; revisión/evaluación nativa del nuevo rango según corresponda. Sin push ni cambios a main.

## 2026-11-30 - fix(domain): reject unused acquisition options

**Qué hice:** Corregí R2-001/R3-001/R4-001: --acquire rechaza --output, --split y --freeze antes de descargar o escribir, incluso si --split explicita development. Reproduje cuatro fallos RED y luego 8/8 controles y 29/29 pruebas GREEN. Adquisición válida y split implícito/explicito conservados; sin modelos ni red.

**Archivos clave:** spikes/qwen-text/compare_2b.py, test_compare_2b.py y COMPARISON-HARNESS.md.

**Próximo paso:** verificación funcional y validación nativa dirigida del mismo lote; sin push ni cambios a main.

## 2026-11-30 - test(domain): preserve isolated Qwen 2B comparison

**Qué hice:** Conservé los tres archivos originales de comparación 2B sin cambiar sus bytes y documenté adquisición opcional, límite de memoria y freeze histórico. Pasaron 5/5 controles focales y 26/26 totales, sin descargas ni inferencia. La unidad literal anterior quedó aprobada con acknowledgement consumido.

**Archivos clave:** spikes/qwen-text/compare_2b.py, test_compare_2b.py, compare-2b-freeze.json y COMPARISON-HARNESS.md.

**Próximo paso:** verificación funcional independiente y consentimiento/revisión nativa del bloque 2B; sin push ni cambios a main.

## 2026-11-30 - fix(domain): reject description numbers as purchase quantities

**Qué hice:** Reproduje R3-001: una cantidad copiada del nombre del producto pasaba por equivalencia numérica. El evaluador ahora excluye la descripción esperada de la evidencia de cantidad; el texto esperado proviene del fixture, no del modelo. Una prueba RED y luego 9/9 focales y 21/21 totales GREEN; sin inferencia ni cambios de datos históricos.

**Archivos clave:** spikes/qwen-text/literal.py, test_literal.py y LITERAL-HARNESS.md.

**Próximo paso:** verificación funcional independiente por el consumidor compartido y validación nativa dirigida del único hallazgo; sin push ni cambios a main.

## 2026-11-30 - test(domain): preserve literal extraction experiment

**Qué hice:** Conservé los seis archivos originales del experimento literal sin cambiar sus bytes. Agregué una guía que separa pruebas deterministas, inferencia y evidencia histórica; el freeze original no se regenera. La unidad previa quedó aprobada y su autoridad fue consumida. Pruebas: 8/8 focales y 20/20 de suite; no se repitieron inferencias ni descargas.

**Archivos clave:** spikes/qwen-text/literal.py, normalize.mts, test_literal.py y LITERAL-HARNESS.md.

**Próximo paso:** revisión nativa de esta unidad y luego comparación 2B; sin push ni cambios a main.

## 2026-11-30 - test(domain): cover failed fixture checkpoint recovery

**Qué hice:** Incorporé al test la variante de primer fixture fallido, comprobada de forma independiente: se preservan bytes, estado y mensaje de error ante falta de espacio. La verificación funcional aprobó R3/R4 y mantiene los campos previos del evaluador; no hay aprobación nativa todavía.

**Archivos clave:** spikes/qwen-text/test_evaluator.py.

**Próximo paso:** cerrar la validación nativa dirigida del mismo lote de corrección, sin nueva revisión general.

## 2026-11-30 - fix(domain): separate scoring errors and preserve checkpoints

**Qué hice:** Corregí los hallazgos R3-001 y R4-001 del arnes: diagnósticos separados de formato/valor y checkpoints atómicos. Observé RED antes de cada corrección y GREEN con 12 pruebas, sin modelos ni llamadas externas.

**Archivos clave:** spikes/qwen-text/run.py, test_evaluator.py y HARNESS.md.

**Próximo paso:** verificación funcional independiente y validación nativa dirigida; sin push ni cambios a main.

## 2026-11-30 - test(domain): preserve Qwen receipt extraction experiments

**Qué hice:** Conserve los experimentos existentes y sus resultados sinteticos, con 21 pruebas aprobadas. Agregue un resumen agregado del piloto privado, sin copiar tickets ni ejemplos. No se ejecuto entrenamiento.

**Archivos clave:** spikes/qwen-text/, odd/tasks/publish-local-progress.md

**Próximo paso:** Completar la auditoria final y los commits de diseno y herramientas; publicar ambas ramas sin cambiar main.

Una entrada por commit que toca código, la más nueva arriba.

## 2026-11-20 · test(domain): add isolated Qwen receipt experiment harness
- **Qué hice:** guardé la primera unidad del experimento sintético en una rama experimental, sin integrar Qwen al pipeline. Se conservan los bytes del arnés, la adquisición con hashes y los ocho controles ya verificados; no se repiten inferencias ni descargas. La revisión completa anterior no pudo iniciar por límite de contexto.
- **Archivos clave:** `spikes/qwen-text/run.py`, `acquire.py`, `test_evaluator.py`, `requirements.lock.txt` y `HARNESS.md`.
- **Próximo paso:** revisar esta unidad y guardar por separado los resultados y los experimentos literal/2B. Sin push, merge ni cambios en main.

## 2026-11-18 · feat(web): show automatic ticket results read-only
- **Qué hice:** T9 (S9, S13). La PWA usa la API de T8: subida con país (AR) y consentimiento servido por la API, procesamiento con consulta cada 2,5 s hasta el estado final, resultado de solo lectura (estado, motivo en castellano, puntaje con umbral y subpuntajes, campos con su estado de anclaje y la región marcada sobre la imagen con recorte para móvil, texto no interpretado) e historial filtrable. Se eliminó el editor de revisión manual. Colores de estado tomados de la paleta existente.
- **Archivos clave:** `apps/contributor-web/src/` (`App.tsx`, `TicketView.tsx`, `ticket.ts`, `api.ts`, `Upload.tsx`), `apps/contributor-web/test/`, informe `odd/tasks/m3-t9-web-report.md`.
- **Próximo paso:** brechas de la API (consentimiento solo en inglés, sin login ni historial por usuario, sin lista de países); actualizar el mapa de colores de `DESIGN.md`; deploy T4 (requiere autorización) para medir RAM en la VM.


## 2026-11-18 · docs: align normative docs with the ticket pipeline
- **Qué hice:** T10 (S14). Notas fechadas al inicio de cada documento normativo que describía la revisión manual: el flujo queda reemplazado por `odd/specs/ticket-pipeline.md` (estados Aceptado/Rechazado/Error de procesamiento, sin edición manual). Nuevo ADR 0005 del pipeline automático con la decisión de E5 (GLM-OCR Q4_K_M GGUF en Ollama), la limpieza de la alícuota de IVA y la RAM en la VM aún sin probar; notas en los ADR 0002 y 0004. Los registros históricos (bitácoras, informes, notas del spike) quedan como historia.
- **Archivos clave:** `docs/adr/0005-automatic-ticket-pipeline.md`, `DESIGN.md`, `docs/03`–`17`, `odd/specs/mvp-p0.md`, `m2-domain-api-mode-a.md`, `m3-ingestion.md`, `spikes/s3-extraction/demo/PRODUCT.md` y `DESIGN.md`.
- **Próximo paso:** T9, web de solo lectura sobre la API nueva.


## 2026-11-18 · fix(api): count model timeouts as failed attempts
- **Qué hice:** corrección única tras la verificación independiente de T8. Bloqueante B1: un timeout por inferencia o el límite de 2 MiB de salida ahora son un intento fallido de modelo (se guarda con `complete=false` y motivo, se hace el segundo intento y termina en «Error de procesamiento» con `extraccion_invalida`, sin volver a la cola); antes la cola lo trataba como falla de infraestructura. `JOB_TIMEOUT_MS` por defecto alcanza para OCR + dos intentos (390 s). La regla de la alícuota de IVA pasa al módulo AR; el proceso Python recibe un entorno mínimo sin `DATASET_HMAC_KEY` ni `DATABASE_URL`; las pruebas de la API limpian su temporal. Migración aditiva `0002_model_attempt_reason.sql`.
- **Archivos clave:** `apps/api/src/ingestion/` (`ollama.ts`, `pipeline.ts`, `queue.ts`, `bridge.ts`, `timeouts.ts`), `packages/domain/src/countries/ar.ts`, `apps/api/test/model-attempts.test.ts`, `odd/tasks/m3-t8-api-report.md`.
- **Próximo paso:** cerrar T10 (alineación de docs) y T9 (web de solo lectura).


## 2026-11-17 · feat(api): run tickets through the automatic pipeline
- **Qué hice:** T8. La API reemplaza la revisión manual por el pipeline automático de `odd/specs/ticket-pipeline.md`: subida con país declarado e imagen original inmutable con SHA-256; cola `jobs` en Postgres con `FOR UPDATE SKIP LOCKED`, concurrencia 1, timeout y hasta 2 reintentos de infraestructura; E1–E4 en el worker Python (filtros, preproceso, QR de ARCA, PP-OCRv6); E5 con GLM-OCR Q4_K_M vía Ollama por HTTP local, esquema forzado y salida cruda guardada por intento; E6–E9 con el dominio; persistencia de artefactos, versiones, duraciones por etapa y RAM; tabla de dataset aparte con rol lector propio; purga a 30 días (también de los datos de revisión manual anteriores). Migración aditiva `0001_automatic_pipeline.sql`. API de solo lectura para T9; endpoints de revisión retirados.
- **Archivos clave:** `apps/api/src/ingestion/` (`queue.ts`, `pipeline.ts`, `ollama.ts`, `retention.ts`, `memory.ts`), `apps/api/src/db/schema.ts`, `apps/api/drizzle/0001_automatic_pipeline.sql`, `spikes/s3-extraction/ocr-worker/pipeline_worker.py`, informe `odd/tasks/m3-t8-api-report.md`.
- **Próximo paso:** verificación independiente (riesgos 1–4) y T9 (web de solo lectura). Pendientes: RAM en la VM, calidad con fotos reales, HEIC.


## 2026-11-17 · feat(domain): strip VAT rate suffix and observe stages
- **Qué hice:** E6 quita del `valor` de cada descripción una única alícuota de IVA final como `(21,00)`; el `raw` queda literal y es lo que se ancla en E7, porque la línea OCR trae la misma alícuota. Observador opcional de etapas E6–E9 (no-op por defecto, reloj inyectado) para que la API mida cada etapa sin duplicar lógica.
- **Archivos clave:** `packages/domain/src/normalize.ts`, `pipeline.ts`, `test/vat-pipeline.test.ts`, `test/instrumentation.test.ts`, `test/normalization.test.ts`.
- **Próximo paso:** commit de T8 en la API y verificación independiente.


## 2026-11-17 · test(repo): rescore items with VAT cleanup and anchoring
- **Qué hice:** T6e, re-puntaje offline de las 120 salidas guardadas tras la revisión local del dueño (sin texto privado en el repo). La limpieza diagnóstica E6 ahora quita la alícuota de IVA `(NN,NN)` del final de la descripción; un anclaje diagnóstico E7 toma el importe de la evidencia OCR solo si el modelo lo dejó vacío. Mejor GLM: descripciones privadas 4/5 (E7 ≥0,85); pares 1/5 solo con el campo, 2/5 con evidencia; de los 2 importes anclados evaluados, 1 es incorrecto. Qwen 0.8B: 0/5 (copia el encabezado del comercio en cada ítem).
- **Archivos clave:** `spikes/ticket-pipeline/retry_metrics.py` y su prueba, `collect_extended.py`, `README.md`, `ASSUMPTIONS.md`, `measurements.json`.
- **Próximo paso:** decisión del dueño sobre E5: GLM lee bien las descripciones pero no los importes en ítems de varias líneas; RAM de Q4 (3,4–4,3 GB) sigue abierta frente al objetivo de 3 GB.


## 2026-11-17 · test(repo): compare Qwen text and GLM-OCR levers
- **Qué hice:** T6c/T6d del spike. (A) Qwen3.5-0.8B Q8 publicado, solo texto de PP-OCRv6 small con `line_id`, razonamiento apagado y esquema forzado: JSON 12/13, total privado 2/3, p50 20 s, RSS 2,3 GB. (B) GLM-OCR Q4/Q8 con contexto 16384 (sin truncamiento, máx. 2202 tokens), prototipo E2 (cayó a solo EXIF en las 13 imágenes) y lado largo 1600 px (Q4 parcial, 7/10 privadas, por la guarda de disco): ninguna mejora. (C) BF16 oficial en CPU, 6 imágenes: reproduce las fallas (p50 privado 165 s, RSS 2,8 GB). Re-puntaje offline: los modelos copian la línea entera (`2 x 1.250,00 LECHE 2.500,00`) en `descripcion`; con limpieza determinística las descripciones sintéticas suben a 3/6 (GLM) y 4/6 (Qwen), pero los pares privados siguen en 0/5 en todas las variantes.
- **Archivos clave:** `spikes/ticket-pipeline/extended_spike.py`, `bf16_reference.py`, `collect_extended.py`, `prompt-qwen-text-v1.txt`, `retry_metrics.py` y su prueba, `README.md`, `ASSUMPTIONS.md`, `measurements.json`.
- **Próximo paso:** decisión del dueño sobre la extracción de ítems (E5); T8 sigue bloqueado.


## 2026-11-17 · test(repo): measure GLM-OCR with schema-constrained output
- **Qué hice:** reintento aprobado de T6 con el esquema `ticket.v1` forzado en el campo `format` de Ollama, temperatura 0 y el mismo prompt. Q4_K_M y Q8_0 publicados: JSON válido 13/13 en ambos, total correcto 3/3 en los tickets privados anotados, pero ítems 0/5 pares descripción+importe (1/5 importes) y 0/6 en sintéticos; Q4 emite 3 filas TOTAL/SUBTOTAL como ítems. Latencia p50 ~30 s, máx ~90 s; RSS pico 3,4 GB (Q4) y 4,1 GB (Q8).
- **Archivos clave:** `spikes/ticket-pipeline/quality_retry.py`, `retry_metrics.py` y su prueba, `ticket-v1-format.schema.json`, `ASSUMPTIONS.md` (filas 1, 2 y 4), `measurements.json`.
- **Próximo paso:** decisión del dueño: GLM-OCR no completa los ítems y Q8 no entra en el presupuesto de 3 GB de la VM.


## 2026-11-17 · test(repo): record ticket pipeline assumption spike
- **Qué hice:** spike T6 de los supuestos de la sección 11 de `odd/specs/ticket-pipeline.md`, local y solo CPU. GLM-OCR Q4_K_M vía Ollama (distribución recomendada por el autor): 0/13 respuestas JSON válidas con el prompt exacto (decimales con coma sin comillas, importes vacíos, TOTAL como ítem); p50 73 s y máximo 211 s por imagen en esta PC; RSS pico ~2,5 GB. Referencia BF16 abortada a los 680 s sin resultados. PP-OCRv6 cubre español (confirmado); small p50 13 s vs medium 55 s; las cajas son por palabra, no por carácter. Formato QR de ARCA confirmado; 0 QR decodificados en 10 fotos privadas.
- **Archivos clave:** `spikes/ticket-pipeline/ASSUMPTIONS.md`, `README.md`, `measurements.json` (solo agregados), `arca_qr.py` y su prueba sintética.
- **Próximo paso:** decisión del dueño sobre cómo seguir con GLM-OCR, porque el supuesto 2 falló y el 4 no se cumple en esta PC. Scratch fuera del repo: `C:/Users/Usuario/AppData/Local/tuki-pipeline-spike/`.


## 2026-11-17 · feat(domain): add automatic ticket pipeline core
- **Qué hice:** reemplazar el dominio de revisión manual por el núcleo puro de `odd/specs/ticket-pipeline.md` §5–§8 y §12: esquema `ticket.v1` estricto, normalización E6 con decimales exactos, anclaje E7 con desempates y texto no interpretado, validaciones V1–V8, subpuntajes configurables con tope 0,50, estados Aceptado/Rechazado/Error de procesamiento, registro del dataset con `comercio_id` HMAC por clave recibida, privacidad por `tipo_emisor` y filtro final de datos personales; módulo de país AR con lector del QR de ARCA.
- **Archivos clave:** `packages/domain/src/` (`pipeline.ts`, `anchor.ts`, `validate.ts`, `score.ts`, `dataset.ts`, `countries/ar.ts`), `packages/domain/test/`, informe `odd/tasks/m3-t7-domain-report.md`.
- **Próximo paso:** T8 (API) y T9 (web) migran los consumidores que hoy no compilan contra el dominio nuevo (diagnósticos exactos en el informe). RED/GREEN por etapa; 144 pruebas sintéticas y typecheck del dominio aprobados. Riesgos 2 y 3: privacidad del dataset y retiro de exportaciones de revisión manual; verificación independiente pendiente.


## 2026-11-17 · test(api): run storage startup checks in process
- **Qué hice:** estabilizar la regresión B2 de `STORAGE_DIR`, que pasaba sola (~19-24 s) pero excedía 30 s en la suite completa. Ahora ejerce el arranque real y la validación canónica en proceso, con base, OCR y listener simulados; conserva los cuatro casos (`..media`, junction hacia el repo, directorio interno rechazado, externo aceptado).
- **Archivos clave:** `apps/api/test/storage-startup.test.ts`.
- **Próximo paso:** repetir las 6 integraciones PostgreSQL cuando Docker Desktop vuelva a estar disponible (hoy omitidas: el pipe del motor no existe). Los 4 tests sin base de la API pasan y el typecheck también.


## 2026-11-17 · docs(specs): adopt automatic ticket pipeline spec
- **Qué hice:** guardar la spec del dueño del producto `odd/specs/ticket-pipeline.md` (PP-OCRv6 como evidencia + GLM-OCR con esquema fijo, anclaje, puntaje y estados Aceptado/Rechazado/Error de procesamiento, sin revisión humana), indexarla y alinear `PRODUCT.md`, que reemplaza el flujo de revisión manual.
- **Archivos clave:** `odd/specs/ticket-pipeline.md`, `odd/specs/README.md`, `PRODUCT.md`.
- **Próximo paso:** alinear el resto de la documentación normativa, rehacer M3 como pipeline automático y confirmar los supuestos de la sección 11 con las 15 fotos. La comparación Qwen/LFM/Laya se detuvo.


## 2026-11-15 · fix(api): clean OCR timeouts and canonicalize storage paths
- **Qué hice:** corregir juntos B1 (S5) y B2 (S6) del verificador independiente. La API ahora crea y elimina su propio directorio temporal después de terminar el árbol del proceso; Python solo anida evidencia dentro de ese directorio. El guard de STORAGE_DIR usa rutas físicas y límite por componente, resolviendo ancestros existentes y junctions; los alias rotos fallan de forma cerrada.
- **Archivos clave:** `apps/api/src/ingestion/bridge.ts`, `src/storage/directory.ts`, `src/main.ts`, pruebas de timeout/arranque, `spikes/s3-extraction/demo/extract_cli.py` y su prueba CLI. No se modificó ni borró el scratch del verificador.
- **Próximo paso:** recheck independiente limitado a B1/B2 por el coordinador. RED observado: timeout dejó `tuki-api-ocr-*`; `..media` y junction hacia adentro llegaron a listen con exit 0. GREEN: ambos regresores pasan; suite completa 25 Vitest (10 dominio, 10 API, 5 web; PostgreSQL16 real), typecheck y 19 Python pasan. Riesgos 2/4: contención física y limpieza tras terminación. Sin push, R2, .env ni trabajo remoto.


## 2026-11-15 · feat(web): add contributor PWA with persisted review flow
- **Qué hice:** portar Tira térmica y fuentes propias a la PWA real: panel, carga/arrastre/vista previa, procesamiento, error/reintento, revisión con procedencia y recorte OCR fijo, detalle, historial filtrado y once módulos sin funcionalidad simulada. API relativa /api, caché solo del shell, ejemplos sintéticos procesados por OCR real.
- **Archivos clave:** `apps/contributor-web/`, lock raíz y seguimiento M3. RED inicial por App ausente; segundo RED reprodujo el bloqueo de completar tras guardar: comparar JSON crudo confundía orden de claves con cambios. GREEN compara valores de campos en orden canónico y conserva el orden de líneas.
- **Próximo paso:** coordinador verifica riesgos y decide T4 por separado; sin despliegue, R2, .env, push ni PR. Pruebas finales: 10 dominio + 8 API (6 PostgreSQL 16 real/Testcontainers) + 5 web; typecheck, build y 18 Python aprobados. Flujo real navegador → API → OCR → edición → guardado → validación fiscal pendiente aprobado. Ejemplo con errores devuelve advertencia total_mismatch y cinco líneas sin clasificar. A 390/1366 px no hubo desborde horizontal. Instalación PWA nativa no verificada. Riesgos 2/5: frontera de datos/caché y dependencias; revisión independiente a cargo del coordinador.


## 2026-11-15 · feat(api): persist contribution review and bridge local OCR
- **Qué hice:** crear Hono + PostgreSQL 16/Drizzle, migración, carga normalizada/dedupe, evidencia inmutable, revisión con procedencia, historial, panel y reintento; reutilizar parser/normalización/worker Python mediante CLI con salida acotada y errores estables. Agregué puerto MediaStorage local para futura integración R2, sin leer .env ni contactar servicios.
- **Archivos clave:** `apps/api/`, `spikes/s3-extraction/demo/extract_cli.py`, `spikes/s3-extraction/demo/tests/test_extract_cli.py`, lock raíz.
- **Próximo paso:** T3, PWA React. RED observado por API/CLI ausentes; GREEN: dominio 10, API 8 (6 integración con PostgreSQL 16 real vía Testcontainers), Python 18, typecheck. Docker fue habilitado por el usuario durante la tarea; la integración real pasó. Build web aún no aplicable. Riesgos 2/4/5: privacidad, exclusión OCR y dependencias; revisión independiente queda a cargo del coordinador.


## 2026-11-15 · feat(domain): bootstrap workspace and receipt review domain
- **Qué hice:** crear workspace pnpm raíz y portar dinero atómico, procedencia y revisión pura desde la demo; agregar etiquetas exactas y advertencias aritméticas sin corrección automática. RED observado por módulo inexistente; GREEN: 10 pruebas y typecheck. Build web aún no aplicable: paquete de T3 inexistente.
- **Archivos clave:** `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `tsconfig.base.json`, `packages/domain/`.
- **Próximo paso:** implementar API y persistencia PostgreSQL en T2. Riesgo 5: bootstrap y dependencias fijadas.


## 2026-11-15 · feat(demo): apply thermal strip design to review PWA
- **Qué hice:** aplicar la dirección "Tira térmica" a la demo de revisión de tickets sin cambiar API, parser, errores, privacidad ni caché offline. Cada valor muestra su procedencia (extraído, corregido, no detectado) con contadores; enfocar un campo resalta su fragmento OCR y fija un recorte arriba del formulario; carga por arrastrar y soltar. Fuentes propias en WOFF2 porque el CSP del servidor es `default-src 'self'`.
- **Archivos clave:** `spikes/s3-extraction/demo/src/` (`main.tsx`, `style.css`, `review.ts` con `provenance()`, `fonts/`), `server.py` (sirve `.woff2` como `font/woff2`; otros tipos siguen bloqueados), pruebas, `DESIGN.md`, README y manifiesto. RED/GREEN observado: 3 pruebas de procedencia y 1 de fuentes. Pruebas: 7 Vitest, 15 Python, typecheck y build. OCR real de "Impresión defectuosa" e "Incompleto" en una segunda instancia local (:8766); 390 px sin desborde. Instalación PWA nativa y teléfono físico no verificados.
- **Próximo paso:** sumar Panel e Historial del prototipo a la app. Riesgo 3 acotado: el shell sirve un tipo de archivo más, con prueba que mantiene bloqueados los demás.

## 2026-11-15 · docs(repo): add contributor PWA design direction
- **Qué hice:** registrar el diseño de la PWA de contribuyentes: contexto de producto, sistema visual "Tira térmica" y prototipo navegable con datos sintéticos (panel, carga, procesamiento, error, revisión, detalle, historial y módulos "En desarrollo").
- **Archivos clave:** `PRODUCT.md`, `DESIGN.md`, `.impeccable/design.json`, `.impeccable/surfaces/`, `design/contributor-pwa/index.html`. Revisión de diseño independiente en dos rondas; la última corrección (sticker sobre la etiqueta sintética) solo se verificó midiendo a 390 px. Stack resuelto según `mvp-p0` Q10: React + Vite.
- **Próximo paso:** llevar el diseño a la demo existente. Alexxe ya no forma parte del equipo; `docs/tareas/README.md` y `docs/equipo.md` siguen sin actualizar.

## 2026-11-15 · feat(demo): add local receipt review PWA
- **Qué hice:** implementar una demo aislada de imagen sintética → OCR real → parser conservador → borrador editable, responsive y mobile-first. El servidor escucha solo en esta PC; no hay cámara, marketplace, pago, datos aceptados ni despliegue. La revisión mantiene validación fiscal pendiente y uso comercial bloqueado.
- **Archivos clave:** `spikes/s3-extraction/demo/` (puente Python al worker existente, parser, ejemplos sintéticos, React/Vite, manifiesto e interfaz offline). RED/GREEN observado en parser, agrupación de fragmentos, carga HTTP, guardas de origen, edición y caché. Pruebas: 14 Python, 4 de frontend, build/typecheck, 31 del worker; suite del spike 235 (231 previas + 4 nuevas). Verificador independiente sin bloqueos y probe repetido por el padre. OCR real de los tres casos: legible correcto; campos desconocidos en defectuoso; sin importes inventados en incompleto. Vistas de 390/1366 px sin desborde; shell offline con servidor detenido y sin datos de tickets en caché.
- **Próximo paso:** cerrar el commit y la evaluación/revisión nativa de esta unidad. Riesgos 2, 4 y 5 por frontera local de carga/caché, exclusión mutua del OCR y dependencias. Instalación PWA nativa y auditoría de vulnerabilidades no verificadas. Revertir elimina únicamente la demo y sus notas, no el worker/checker ni el corpus privado. Engram fuera de la demo por indicación del usuario; sin push, PR, LAN ni servicios externos de extracción.

## 2026-11-15 · docs(specs): close partial OCR evidence review
- **Qué hice:** cerrar la revisión de `ef40329`: recheck privado independiente y repetición del padre aprobados; revisión nativa de riesgo, legibilidad y confiabilidad sin hallazgos, acknowledgement confirmado y autoridad consumida.
- **Archivos clave:** reporte agregado, recuperación y estado. Corregí el conteo del próximo paso: tres registros argentinos completos de ítems/importes dejan una brecha de diecisiete para el piloto de veinte, además de completar/congelar verdad fiscal y privacidad. Solo lectura estructural aplicable; no se repitió OCR ni cambió código.
- **Próximo paso:** reunir/completar esas entradas antes de un benchmark calificable. Sin push, PR, proveedor externo ni despliegue; Engram sigue pendiente por registro del host. Revertir elimina solo este cierre documental.

## 2026-11-15 · docs(specs): record partial local OCR calibration
- **Qué hice:** registrar consentimiento y procedencia confirmados por el usuario, excluir los ejemplos web conocidos, anotar manualmente antes de OCR y ejecutar localmente los diez candidatos sin servicios externos. Los artefactos sensibles permanecen fuera del repositorio.
- **Archivos clave:** spec M2b, reporte agregado, tarea de recuperación y estado propio. El worker completó 10/10 entradas con hashes de origen intactos y stderr vacío; 150,185 s totales, p50 15,345 s y p95 18,132 s. Las señales 10/16 de descripciones y 43/47 de importes son diagnósticos de OCR crudo. La verificación independiente invalidó el solape PII inicial por cajas defectuosas; se corrigieron en privado, pero el resultado posterior no cuenta como evidencia pre-OCR ni de redacción.
- **Próximo paso:** completar al menos diez tickets argentinos íntegros para cerrar el piloto de 20, resolver verdad fiscal QR y recién después congelar umbrales. No hay held-out, proveedor, Fluence, M3, credenciales ni veredicto M2b. Riesgo 2 por tratamiento local de tickets privados; revertir esta unidad elimina solo evidencia pública agregada, no los artefactos privados.

## 2026-11-15 · feat(repo): add bounded local CPU OCR protocol
- **Qué hice:** reconstruir el CLI OCR local, sus pruebas públicas y el smoke real sintético con los mismos bytes del worker originalmente verificado; cerrar specs/reporte sin procesar tickets reales ni implementar M3.
- **Archivos clave:** `worker.py`, `tests/test_worker.py`, `tests/smoke_engine.py`, README, spec M2b, reporte y coordinación. Verificación: 31 pruebas normales y optimizadas, 8 archivos AST, smoke CPU exacto `TUKI 12345` (una región, stderr vacío, entrada intacta), 231 pruebas del checker y typecheck. Árbol final del worker debe igualar `6a3150a`.
- **Próximo paso:** registrar el hash final y confirmar identidad del árbol. Riesgos 2 y 5; evidencia independiente previa aplica a bytes idénticos. Sin tickets reales, Fluence, credenciales, push ni PR. Revertir esta unidad elimina CLI/smoke/documentación dependiente, conservando entorno y adquisición.

## 2026-11-15 · feat(repo): add verified OCR model acquisition
- **Qué hice:** reconstruir como unidad usable la adquisición explícita de los seis archivos de modelos oficiales, con manifiesto, hashes, límites, rutas privadas y errores controlados; código y pruebas son idénticos al original verificado.
- **Archivos clave:** `assets.py`, `fetch_models.py`, `models.json`, fixtures y pruebas de adquisición/ciclo de vida, más README y recuperación. Verificación: 11+1 pruebas normales y optimizadas aprobadas; los modelos privados existentes devolvieron `ready` sin descarga. Una invocación inicial por nombre de módulo no agregó `tests` al import path; el discovery documentado pasó sin cambios.
- **Próximo paso:** evaluación/revisión propia y luego reconstruir el CLI OCR con su smoke sintético. Riesgos 2 y 5; sin nuevas descargas, tickets, Fluence, push ni PR. Revertir esta unidad elimina adquisición y sus pruebas después del CLI dependiente, nunca los modelos privados.

## 2026-11-15 · build(repo): pin private CPU OCR environment
- **Qué hice:** separar el perfil reproducible de entorno del último commit local, con autorización y rama de respaldo `backup/m2b-ocr-before-split-6a3150a`. Se conserva íntegro el lock; adquisición e inferencia siguen en las unidades dependientes.
- **Archivos clave:** requirements.in, requirements.lock, .gitignore y README dentro de `spikes/s3-extraction/ocr-worker/`. Verificación: 72 paquetes, 2.222 hashes, pines originales y `uv pip check` aprobados; evidencia independiente previa de instalación offline conservada. No cambia comportamiento ni aplica un nuevo RED/GREEN.
- **Próximo paso:** revisión propia de este candidato y reconstruir adquisición con sus pruebas. Riesgo 5 por dependencias; sin push, PR, descarga nueva, tickets ni cambios ajenos. Revertir solo el perfil, nunca el entorno privado.

## 2026-11-15 · docs(specs): close synthetic checker verification
- **Qué hice:** cerrar las notas de la revisión 2 (`6272cc8`) y del checker sintético (`d6947c3`). El usuario autorizó la revisión de cada candidato por separado. Los cuatro enfoques del checker no encontraron hallazgos; acknowledgement exacto confirmado y autoridad consumida, sin correcciones.
- **Archivos clave:** reporte S3, documento de recuperación, lista propia y estado. Evidencia ejecutable: 231 pruebas, typecheck y 79 aserciones independientes aprobadas, con repetición del probe y smoke en Node. Esta unidad final solo documenta resultados: lectura estructural y enlaces, sin cambios de código ni RED aplicable. No se ejecutó un escáner de vulnerabilidades.
- **Próximo paso:** obtener corpus consentido y verdad de referencia; acordar proveedor, cuenta, presupuesto y coordenadas PII antes del experimento real. Corpus elegible cero; M2b no demuestra viabilidad y M3 no está implementado. Temporales conservados fuera del repo tras rechazo de limpieza; sin reintento ni bypass. Engram pendiente por falta de registro. Sin push, PR, merge ni despliegue. Revertir este cierre solo elimina notas pasivas; riesgo ninguno para esta unidad documental.

## 2026-11-15 · feat(domain): add synthetic receipt accounting checker
- **Qué hice:** implementar `checkAccounting` puro y aislado con enteros `BigInt`, cantidades decimales canónicas y totales impresos. Validar contexto/QR, descuentos y referencias; descontar solo efectos adicionales, impedir negativos y devolver consistencia o revisión con códigos sin datos originales. No es un extractor ni una aceptación de M3.
- **Archivos clave:** `spikes/s3-extraction/{src,test,package.json,pnpm-lock.yaml,tsconfig.json,README.md}`, reporte y recuperación. Pruebas primero por regla: RED/GREEN observado; 231 pruebas inventadas pasan, incluidos los diez ejemplos, montos grandes, entradas inválidas e inmutabilidad. Typecheck independiente del runner aprobado. Paquete privado con herramientas exactas y sin dependencia de runtime; Node/pnpm coinciden y el registro confirma los pins. Verificación independiente de riesgo 5 aprobada en snapshot TEMP: instalación offline con cero descargas, 231 pruebas y typecheck aprobados, más 79 aserciones sobre el seam y la estructura. Repetición del probe y smoke en Node aprobados; sin correcciones del candidato.
- **Próximo paso:** guardar la unidad verificada y evaluar revisión nativa específica sin reutilizar consentimiento. Revertir esta unidad elimina solo el checker y su configuración local, sin modificar el contrato pareado `6272cc8`, M1, S0 ni datos persistidos. Corpus elegible: cero; proveedor, presupuesto, coordenadas PII y mediciones reales pendientes. Sin imágenes, APIs, `.env`, push, PR ni despliegue. Engram sigue bloqueado por registro de sesión.

## 2026-11-15 · docs(specs): define discount-aware extractor contract
- **Qué hice:** definir la revisión 2 autorizada de M2b/M3 en conjunto: conservar cantidades exactas, precios y totales impresos; clasificar descuentos adicionales, incluidos, informativos o desconocidos; conciliar sin inventar ajustes ni duplicar deducciones. Registrar la estrategia aprobada `feature-branch-chain`, con preparación, contrato compartido y checker experimental en unidades separadas.
- **Archivos clave:** `spikes/s3-extraction/EXTRACTOR-CONTRACT.md`, ambas specs, protocolo, reporte y seguimiento propio/compartido. La verificación independiente anterior pasó 110 aserciones sobre diez casos sintéticos y 21 controles; se repite sobre los bytes finales tras actualizar el seguimiento. No existe consumidor ejecutable en la base. RED/GREEN no aplica a este contrato documental; la aritmética se verifica con ejemplos inventados, no con tickets reales.
- **Próximo paso:** cerrar esta unidad y evaluar revisión nativa con riesgo 3 porque M3 consume el contrato; cualquier consentimiento es específico del candidato. Después, implementar `checkAccounting` aislado con pruebas primero. Sin cambios de M1, imágenes, `.env`, APIs, push ni PR. Revertir esta unidad documental revierte el contrato de ambas specs y sus espejos juntos sin afectar datos ni producción. Espejo Engram pendiente por falta de registro de sesión.

## 2026-11-15 · docs(specs): record exploratory web receipt findings
- **What:** inspect the three explicitly authorized web examples in this assistant session without standalone extraction API requests. Record aggregate-only format/coverage observations and exact-decimal arithmetic spot-checks. No images, paths, hashes, raw receipt text, annotations or personal fields are committed; originals are unchanged and the private evidence remains outside the repo. None counts toward the consented real corpus or provider metrics.
- **Evidence:** three distinct files decode (JPEG/WebP/PNG); two supplied frames are cropped, one is a non-Argentine fiscal context and no Argentine QR is visible. Three visible discount/tender arithmetic relationships are consistent; a weighted-line spot-check illustrates a 0.01 aggregate/per-package rounding difference. This is qualitative preparation, not a benchmark or redaction-success rate. Preserve the shared Extractor shape and record its discount/rounding ambiguity as [Pending].
- **Next step:** user decision on the shared M2b/M3 monetary representation gap; real consented receipts/truth and explicit provider/account/retention/budget approval remain required for the actual experiment. Structural/evidence/privacy checks apply; no executable change or meaningful runtime RED. Rollback is documentation-only. No push/PR, `.env` access, paid request or production change.

## 2026-11-15 · docs(specs): prepare S3 sampling and measurement protocol
- **What:** start authorized M2b on `feat/m2b-s3-extraction`, leaving M1's branch intact. Under delegated sample-size choice, target 100 real consented team receipts (20 calibration, 80 held-out). Prepare a selective-redaction/EXIF-aware measurement protocol, report skeleton covering every required metric and unchanged Extractor output shape, and a dated primary-source retention memo for three unapproved API candidates.
- **Key files:** `odd/tasks/m2b-s3-extraction.md`, M2b spec, `spikes/s3-extraction/PROTOCOL.md`, `provider-retention.md`, `reports/s3-extraction.md`; shared task-list coordination note and own status. No production code, receipts, annotations, model calls, charges, credentials or `.env` access. No empirical result or provider approval is invented. Verification: documentation/schema/metric/link readback and scoped whitespace/secret checks; no meaningful runtime RED applies to documentary preparation. Rollback removes only these preparation/progress docs.
- **Next step:** obtain a user-supplied private corpus path; verify consent/ground truth and separately authorize provider/account/mode/retention/budget before any request. No push/PR. Engram mirror remains pending because runtime registration is unavailable.

## 2026-11-15 · docs(specs): close M1 live dispute recovery evidence
- **What:** complete the remaining explicit §5 live scenario from reviewed `94756a9` on Base Sepolia only. Five additional successful transactions open/deliver/dispute a Task, then directly reclaim 2 USDC and release its lock after actual expiry. Valid pre-signed 2-of-2 capture calldata returns exact `DisputeUnresolved` after the window; the read-only rejection consumes no nonce or funds. Only the payer signs transactions after this Task opens, including direct escrow recovery without a verifier resolution.
- **Evidence:** M1 §9 records all 18 public transaction hashes, actual receipt gas and fixed-block accounting. At block 58967043: vault 20.20 USDC free, payer 19.50, fee receiver 0.30; no locks or committed liabilities. Full suite 134 PASS; independent verifier and four native lenses found no blocker, with exact review acknowledgement closed. No production source or `.env` change; private operational artifacts stay outside the repo.
- **Next step:** user-controlled delivery planning, no push/PR. Product pre-approval default, precise donation/delta semantics and physical verifier-key custody remain explicit later decisions, not production guarantees. Rollback is documentation-only; live transactions are immutable and must not be replayed. Risk: items 2 (signatures) and 5 (testnet execution); this commit changes only passive evidence/progress docs. Engram remains unavailable without registered runtime identity.

## 2026-11-15 · test(contracts): add live unresolved dispute recovery tooling
- **What:** cover the remaining explicit M1 §5 live scenario with a separate script against the existing deployment. Pre-sign both verifier decisions before opening the Task; only the payer submits delivery/dispute and later direct escrow reclaim/release. The valid capture calldata is for read-only rejection checks, never broadcast. No production source, ABI, quorum or existing INT-02 phase changes.
- **Key files:** `packages/contracts/script/Int02Dispute.s.sol`, `test/Int02_DisputeScript.t.sol`, contract README and M1 §9. RED: two fixture-only fork tests failed with `Not implemented`; GREEN: both pass, including exact unresolved-dispute error, untouched authorization/nonce/balances, wrong-chain rejection and payer-only expiry recovery. Independent full suite: 134 PASS / 0 failures or skips (222.11 seconds), preserving the previous 132 tests. Fixture-only native dry-run: 18 planned transactions, zero receipts; final five senders are deployer then payer four times. Formatting/whitespace checks pass; production sources and previous tooling are byte-identical.
- **Next step:** independent verification, commit and candidate-scoped native review before five additional authorized Base Sepolia transactions. No live phase has been started for this scenario. Rollback removes only this added script, test and documentation; the previously confirmed 13 transactions must not be repeated. Risk: items 2 (signatures) and 5 (testnet execution tooling).

## 2026-11-15 · docs(specs): record confirmed Base Sepolia INT-02 results
- **What:** execute the explicitly authorized real INT-02 phases from reviewed `39352af`: 13 confirmed Base Sepolia transactions, including contract deployment/funding, 2-of-2 capture, recipient claim and direct payer reclaim/release. Native four-lens review reported no findings and exact acknowledgement closed its authority. Claim/reclaim subprocesses had only the payer key, no `.env` or operator/verifier variables; no Tuki key signed after the second Task opened.
- **Evidence:** M1 §9 records contract addresses, all 13 public hashes, receipt gas, real-RPC negative checks and fixed-block final balances. At block 58950831: fee receiver 0.30 USDC, payer 19.50 USDC, vault 20.20 USDC free; no locks or unclaimed rewards. All 40 initial USDC are accounted for. Source suite remains 132 PASS; no source changed during live execution. Private run artifacts stay outside the repo; key-literal scan found no matches in 80 JSON/TXT files. Existing `.env` is unchanged.
- **Next step:** clarify §5's extra live open-dispute coverage, which was not part of AC16's three named live paths and remains fork-only. Product pre-approval default, donation/delta semantics and physical key-holder independence also remain explicit follow-ups; no design was adapted. No push or PR. Rollback is documentation-only; live transactions are immutable and must not be replayed.

## 2026-11-14 · feat(contracts): add phased Base Sepolia INT-02 tooling
- **What:** remove the incorrectly imposed fresh-key blocker under the user's explicit authorization; verify existing credentials without printing values. Add four chain-guarded script phases for deployment/reserve funding, signed authorization/delivery/root publication, bounded capture, payer-only claim and direct escrow reclaim. Real deadlines are never warped; the recovery Task opens after all verifier signing is complete. Keep broadcast/cache/output artifacts private and outside the repo.
- **Key files:** `packages/contracts/script/Int02.s.sol`, `test/Int02_Script.t.sol`, contract README, M1 §7–§9 and own progress records. Existing `.env` and production contracts are unchanged.
- **Checks:** observed RED then GREEN per phase rule; eight new fork tests PASS. Independent full suite: 132 PASS / 0 failures or skips, including 32 × 50 invariant calls without reverts. Parent focused snapshot spot check and scoped formatting/whitespace passed. Fixture-only native CLI smoke produced eight planned transactions and zero receipts; temporary cache audit found no fixture private-key literals/fields in the tested mode, but artifacts contain sensitive RPC/recovery/signature metadata. Rollback boundary: remove only this script, its tests and matching operational documentation; prior contracts/tests remain intact.
- **Next step:** native review before using real keys for script execution, then the authorized Base Sepolia phases. No real transaction, push or PR yet. Record confirmed public hashes in M1 §9; reconcile partial broadcasts rather than blindly retrying. Rotation is advice, not an artificial runtime prerequisite.

## 2026-11-14 · test(contracts): verify non-vacuous reserve and capture invariants
- **What:** complete AC15's handler-based I10/I1 monitor, seed every financial lifecycle branch and assert coverage/positive transfers so early returns cannot pass vacuously. Extract the shared fixture deployment helper without changing production contracts. Configure 32 sequences of 50 calls with unexpected reverts failing the campaign. The prior terms-binding fix `f1a30b8` completed its three-lens native review with no findings and an acknowledged, burned authority.
- **Key files:** `packages/contracts/test/AC15_Invariants.t.sol`, `test/utils/TukiHandler.sol`, `test/utils/TukiFixture.sol`, `foundry.toml`, contract README and M1 §9.
- **Checks:** RED without deterministic coverage (`coverage: fund: 0 <= 0`), then seeded smoke GREEN. Independent default campaign: 32 runs / 1600 calls / 0 reverts; full suite: 124 PASS / 0 failures or skips, preserving 123 prior tests. Two temporary negative controls detected an accounting error and an inconsistent synthetic maximum. Scoped formatting/whitespace and parent formatting spot check passed. Rollback boundary: remove this monitor/handler, invariant settings and fixture extraction together, leaving the terms-binding fix unchanged. No real-network transaction or production-source edit occurred.
- **Next step:** AC15 committed as `60db02d`; native assessment returned medium / under_budget, no new review due. Obtain safe replacement credentials before preparing INT-02 tooling and safely resolve replacement funded testnet keys, second verifier key holder, Task pre-approval expiry and capture-receipt semantics before claiming M1 exit. No push or PR.

## 2026-11-14 · fix(contracts): bind task terms to payer authorization
- **What:** bind the existing ERC-3009 authorization to `taskId` and all quoted `TaskTerms` through the payment salt. The previous salt authenticated only the Task identifier, allowing a relayer to change dispute windows or economics while keeping the payer's signature. Update M1 §3 and M2a §7 together under Maximiliano's explicit authorization; do not change the ABI or 2-of-2 quorum. Legacy authorizations must be regenerated.
- **Key files:** `packages/contracts/src/TaskPolicy.sol`, `test/TaskPolicy_TermsBinding.t.sol`, `test/AC2_OpenTaskGuards.t.sol`, the quote fixture, contract README and paired specs.
- **Checks:** observed RED (4 failing cases, 1 passing control), then focused GREEN (16 tests; 256 fuzz runs). Full fork suite: 123 PASS, 0 failures/skips. Independent baseline: 116 PASS; baseline plus regression: 2 PASS / 5 FAIL; exact staged candidate: 123 PASS. Parent candidate spot check: 123 PASS. ABIs/quorum unchanged; native review pending. Final evidence is recorded in M1 §9. Rollback boundary: remove this salt-binding guard, its regression tests, quote-fixture salt change and matching spec/README update together; no deployment has occurred.
- **Next step:** finish verification, then resume AC15 and integration tooling. No push, PR or real-network transaction is authorized by this commit.

## 2026-11-14 · test(contracts): measure publishRoot and claim gas (M1-AC14)
- **Qué hice:** medí el gas de `publishRoot` a 16, 64, 128 y 256 hojas (con y sin hojas de contribución) y de `claim`, con las cuentas enfriadas para cobrar accesos fríos como en una transacción real. Una raíz de 256 hojas con hojas de contribución cuesta 1178770 gas, cerca del 1 % de un bloque de Base Sepolia; `claim` cuesta unos 137000. `maxLeavesPerRoot` queda en 256. Tabla en §9 de la spec.
- **Archivos clave:** `packages/contracts/test/AC14_Gas.t.sol`, `odd/specs/m1-contracts-gate.md`.
- **Próximo paso:** M1-AC15: test de invariantes con handler.

## 2026-11-14 · feat(contracts): publish epoch roots and claim rewards in vault
- **Qué hice:** `RewardVault.publishRoot`: 2-de-2 sobre `EpochRoot`, reconstruye la raíz Merkle desde los `leafHashes` publicados (pares ordenados, nodo impar promovido), una sola raíz por época, hasta `maxLeavesPerRoot` hojas, debita el lock de cada Task según las asignaciones firmadas y reconstruye la `contributionRoot` cuando viene. `claim`: prueba Merkle contra la raíz guardada, paga solo al `recipient`, una vez por hoja, y una época nunca paga más que su `totalAmount` firmado. Tests de M1-AC11, AC12 (claim armado solo con los logs de `RootPublished` y la preimagen de la hoja, enviado por un tercero) y AC13.
- **Archivos clave:** `packages/contracts/src/RewardVault.sol`, `packages/contracts/src/lib/MerkleRoot.sol`, `packages/contracts/src/interfaces/IRewardVault.sol`, `packages/contracts/test/AC11_PublishRoot.t.sol`, `packages/contracts/test/AC12_Claim.t.sol`, `packages/contracts/test/utils/VaultFixture.sol`.
- **Próximo paso:** M1-AC14: gas de `publishRoot` a 16, 64, 128 y 256 hojas y de `claim`.

## 2026-11-14 · feat(contracts): reject late deliveries and add platform void
- **Qué hice:** `registerDelivery` revierte `LateDelivery` después de `deadline + maxDeliveryDelay`. `voidTask` (solo la plataforma, en cualquier momento antes de la captura) devuelve toda la autorización al pagador y libera el lock. Tests de M1-AC10.
- **Archivos clave:** `packages/contracts/src/TaskPolicy.sol`, `packages/contracts/test/AC10_LateDeliveryAndVoid.t.sol`.
- **Próximo paso:** M1-AC11 a AC13: `publishRoot` y `claim` en `RewardVault`.

## 2026-11-14 · feat(contracts): gate capture on dispute window and amount bounds
- **Qué hice:** `capture` ahora exige `block.timestamp >= disputeDeadline`, ninguna disputa abierta sin resolver y un monto menor o igual al entregable (o al `captureAmount` resuelto) y a `maxAmount`; captura cero y captura total no rompen contra el escrow. Agregué `openDispute` (solo el pagador, solo dentro de la ventana), `resolveDispute` (2-de-2, hasta `resolutionDeadline`, ligada al motivo de la disputa) y `releaseAfterExpiry` (cualquiera, cuando la autorización venció y el escrow quedó vacío). Tests de M1-AC4, AC5 (con fuzz: lo capturado nunca supera `maxAmount`), AC8 y AC9, incluido el `reclaim` del pagador directo en el escrow sin ninguna clave de Tuki después de `openTask`.
- **Archivos clave:** `packages/contracts/src/TaskPolicy.sol`, `packages/contracts/test/AC4_DisputesAndCaptureBounds.t.sol`, `packages/contracts/test/utils/TukiFixture.sol`.
- **Próximo paso:** M1-AC10: entrega tardía y `voidTask`.

## 2026-11-14 · feat(contracts): require 2-of-2 verifier decisions in TaskPolicy
- **Qué hice:** agregué `VerifierQuorum`: decisiones EIP-712 bajo el dominio "Tuki Protocol" v1 firmadas por los dos verificadores inmutables, con nonce de un solo uso por contrato y `expiresAt`. `registerDelivery` y `capture` ahora exigen el 2-de-2, el `taskId` firmado, el estado correcto y el mismo `PaymentInfo` de la apertura. Tests de M1-AC3 (cero, una, tres firmas, firmante duplicado o ajeno, firma mal formada), AC6 (nonce repetido, decisión vencida, otra Task, otro chain id, otro contrato) y AC7 (la plataforma no puede capturar ni directo en el escrow ni por `TaskPolicy` sin firmas).
- **Archivos clave:** `packages/contracts/src/VerifierQuorum.sol`, `packages/contracts/src/interfaces/IVerifierQuorum.sol`, `packages/contracts/src/TaskPolicy.sol`, `packages/contracts/test/AC3_VerifierSignatures.t.sol`, `packages/contracts/test/TaskPolicy_Lifecycle.t.sol`.
- **Próximo paso:** M1-AC4, AC5, AC8 y AC9: ventana de disputa, disputas, topes de monto y `reclaim`.

## 2026-11-14 · feat(contracts): open tasks and capture through TaskPolicy
- **Qué hice:** primera versión de `TaskPolicy` y `RewardVault` contra el escrow real. `openTask` valida el `PaymentInfo` (operador, receptor, token, 3000 bps, fee receiver, salt, expiries), autoriza el presupuesto con la firma ERC-3009 del agente y bloquea la reserva; si la reserva libre no alcanza revierte todo y no queda autorización (M1-AC2). Camino feliz de entrega y captura (M1-AC1): el vault recibe el neto, el fee receiver el 30 %, el pagador el resto y el lock sin usar vuelve a la reserva libre. Las dos condiciones de bloqueo del gate quedan descartadas: el escrow acepta un operador contrato y el ERC-3009 se puede relayar por `TaskPolicy`. Ojo: `registerDelivery` y `capture` todavía no verifican firmas ni ventanas; eso entra en los commits siguientes.
- **Archivos clave:** `packages/contracts/src/TaskPolicy.sol`, `packages/contracts/src/RewardVault.sol`, `packages/contracts/src/interfaces/`, `packages/contracts/test/AC1_HappyPath.t.sol`, `packages/contracts/test/AC2_OpenTaskGuards.t.sol`, `packages/contracts/test/RewardVault_Reserve.t.sol`, `packages/contracts/test/utils/TukiFixture.sol`.
- **Próximo paso:** M1-AC3, AC6 y AC7: firmas 2-de-2, nonces, expiración y dominio EIP-712.

## 2026-11-14 · feat(contracts): scaffold Foundry project and pass M1-AC0
- **Qué hice:** armé el proyecto Foundry en `packages/contracts` (Solidity 0.8.28, EVM cancun) con forge-std v1.17.0, OpenZeppelin v5.7.0 y commerce-payments v1.1.0 como submódulos fijados. Escribí los 11 tests de M1-AC0 contra el escrow, el collector y USDC desplegados, en un fork de Base Sepolia fijado en el bloque 58767000: todos pasan, sin diferencias con §2 de la spec. Dejé el veredicto y la regla de orden de expiries en §9. Sumé `.gitmodules` y `packages/contracts/.gitignore` a las superficies de edición de §6.
- **Archivos clave:** `packages/contracts/foundry.toml`, `packages/contracts/remappings.txt`, `packages/contracts/test/AC0_DeployedEscrow.t.sol`, `packages/contracts/test/utils/BaseSepoliaFork.sol`, `packages/contracts/README.md`, `.gitmodules`, `odd/specs/m1-contracts-gate.md`.
- **Próximo paso:** M1-AC1, camino feliz con `TaskPolicy` como operador contrato y ERC-3009 relayado (las dos condiciones de bloqueo del gate).

## 2026-11-14 · chore(repo): add team workflow with member folders and hooks
- **Qué hice:** armé el flujo de dos integrantes tomado de La Vaquita: equipo, carpetas por miembro, tareas por área, hooks de secretos, bitácora y mensajes de commit, plantilla de PR y responsable por spec.
- **Archivos clave:** `AGENTS.md`, `.githooks/`, `.github/pull_request_template.md`, `docs/equipo.md`, `docs/miembros/`, `docs/tareas/`, `odd/specs/README.md`.
- **Próximo paso:** M1, gate de contratos.
