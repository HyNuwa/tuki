# Estado · Maximiliano

**Última actualización:** 2026-12-01

<!-- publication-status:start -->
## Foco actual
Primer corpus sintético cerrado: T3-T5 completados para la receta compatible. Las 100 imágenes pasaron por OCR real sin fallos; se aceptaron 84 comprobantes con 192 ítems y se excluyeron 16 casos (12 descripciones multirregión y cuatro comprobantes de pago). Export privado congelado en 66 train / 8 dev / 10 test; siete familias aceptadas de ocho generadas. Validación de hashes, esquema, procedencia y particiones aprobada; reexportación de ocho archivos idéntica. Código `012c3f0`/`afd1132` sin cambios, revisión anterior vigente; no nueva revisión ni entrenamiento.

**Piloto de fotografías reales (histórico, separado del corpus sintético):** PP-OCRv6 procesó las 17 imágenes autorizadas. Hay 7 imágenes con confirmaciones humanas, correspondientes a 6 grupos de compra, y 9 filas de productos en el piloto técnico privado. La revisión visual/OCR de las otras 10 encontró 2 comprobantes de pago, 3 tickets extranjeros y 5 argentinos parciales/inconsistentes, incluyendo dos versiones de una misma foto. Esa revisión del asistente no amplió el gold humano ni modificó los exports. Ver [resumen histórico agregado](../../../spikes/qwen-text/PRIVATE-PILOT-STATUS.md).

**No realizado:** entrenamiento/fine-tuning de Qwen, integración de embeddings ni reemplazo del extractor productivo. El diseño productivo sigue con PP-OCRv6 + GLM-OCR. La PC disponible tiene 16 GB RAM, Ryzen 5 4600G y no tiene GPU; no hay una medición de entrenamiento en ese equipo.

**Ejecución completa (2026-12-01):** OCR en unos 18 minutos, 92 imágenes nuevas y ocho reutilizadas; máximo RSS muestreado del job de unos 691 MiB y mínimo de RAM disponible de unos 3,01 GiB, con el piso de 1 GiB conservado. Todos los archivos anteriores permanecen intactos. Los intentos fallidos previos se conservan como historia, no son el estado actual. No se repitieron suites deterministas porque no hubo cambios de código; se validaron los artefactos reales y su reproducción.

**Próximo paso:** preparar la comparación semántica exacta/alias y medir el preflight de entrenamiento de Qwen en CPU antes de una corrida sustantiva. Este cierre no ejecutó entrenamiento ni embeddings ni adquirió fuentes externas. El corpus sintético no prueba precisión sobre tickets reales. Datos y pesos siguen fuera de Git; no hace falta repetir la revisión del código aprobado. La main local del otro worktree no se modificó.

**Publicación:** aplicar el [flujo incremental acordado](../../tareas/README.md#publicación-incremental), con avances frecuentes a staging y promoción a main dentro del alcance autorizado. Corpus, etiquetas y pesos permanecen fuera de Git. Engram continúa pendiente de identidad registrada por el host.
<!-- publication-status:end -->

<!-- qwen-experiment-status:start -->
## Estado del experimento
Arnes, extracción literal y comparación 2B revisados; correcciones integradas y 29/29 controles aprobados. Los 42 registros sintéticos y sus informes se conservan completos, sin recalificar resultados históricos. La publicación en staging/main ya se completó; no es una validación de calidad del modelo.

Los benchmarks siguen siendo experimentales: el piloto privado es preparación de datos, no un modelo entrenado. Ver [índice de evidencia](../../../spikes/qwen-text/EVIDENCE-INDEX.md).
<!-- qwen-experiment-status:end -->

## Historial de estado
**Pipeline automático de tickets (2026-11-17):** spec `odd/specs/ticket-pipeline.md` adoptada. Dominio (T7) y API (T8) implementados: cola en Postgres, worker E1–E4, GLM-OCR Q4_K_M vía Ollama en E5 (decisión L19, tras el spike T6), persistencia y purga a 30 días. T8 verificado y corregido (timeouts del modelo como intento fallido). Docs alineados (T10, ADR 0005) y web de solo lectura (T9) funcionando contra la API; `pnpm -r typecheck` limpio. Próximo paso: brechas de la API para la web (consentimiento en castellano, login/historial por usuario, países) y mapa de colores en DESIGN.md. Bloqueos: RAM de GLM Q4 en la VM sin medir (3,4–4,3 GB en esta PC vs 3 GB); deploy T4 sin autorizar; disco casi lleno.

**PWA de contribuyentes (2026-11-15):** diseño "Tira térmica" registrado (`DESIGN.md`, `design/contributor-pwa/`) y aplicado a la demo `spikes/s3-extraction/demo/` (procedencia por valor, recorte del fragmento OCR, fuentes propias). Stack: React + Vite (`mvp-p0` Q10). Alexxe ya no forma parte del equipo; Maximiliano tiene todas las áreas. Próximo paso: Panel e Historial en la app. Bloqueos: ninguno.

M2b S3 extraction/redaction experiment, branch `feat/m2b-s3-extraction`, locally based on completed/unpublished M1 `9a9d6d6`. Maximiliano coordinates the explicitly authorized work; Alexxe's departure is not assumed and Alexxe's personal folder is unchanged. The M1 2-of-2/key-holder requirements remain unchanged.

**M2b preparation checkpoint (`efb6f13`):** target 100 distinct consented team receipts: 20 calibration + 80 held-out. Protocol, aggregate-only report skeleton and dated official-source research for three unapproved API candidates were prepared without receipt processing, model calls, paid requests, credential lookup or `.env` access at that checkpoint. Qualifying metrics remain not measured; M2b is not a viability PASS. Tracking: `odd/tasks/m2b-s3-extraction.md`; images/ground truth must remain outside the repo.

**Separate exploration:** user-authorized qualitative inspection of three web images is complete, with no standalone extraction API calls, image modifications or raw receipt data committed. All formats decoded; cropped/non-Argentine examples and unavailable visible QR do not meet the real-corpus exit. Las observaciones aritméticas motivaron la revisión monetaria 2, ahora resuelta en el contrato pareado; no prueban resultados del corpus real. Findings: `spikes/s3-extraction/EXPLORATORY-NOTES.md`; eligible M2b receipts remain zero.

**Shared contract work:** the user-authorized paired M2b/M3 revision 2 is committed and independently verified: 110 assertions, 10 synthetic cases, 21 extra controls, three shape mirrors, 16 metric rows and 38 links pass. The parent repeated the probe. Unknown accounting cannot auto-accept; printed line values and exact receipt-currency context are preserved. No runtime adapter or real benchmark is implemented. Risk item 3 applies because M3 consumes this shared contract. La estrategia `feature-branch-chain` está aprobada: preparación, contrato M2b/M3 y checker sintético en unidades separadas. Contrato en `6272cc8`, con 110 aserciones independientes y repetición del probe aprobadas. Revisión nativa high por riesgo 3 autorizada y cerrada sin hallazgos; acknowledgement confirmado, autoridad consumida. No publishing is authorized.

**Completed:** payer-authenticated Task terms in `f1a30b8`, with paired M1/M2a specs, 123 passing fork tests, independent baseline comparison and native risk/readability/reliability review without findings. Exact acknowledgement closed that review. AC15's separate work unit now has independent 32-run / 1600-call coverage with no reverts and a full suite of 124 passing tests; negative controls confirm monitor sensitivity. Production contracts are unchanged by AC15. AC15 is committed as `60db02d`; native assessment is medium / under_budget (`review_due: false`), so no second native review was started.
**Live result:** AC16 passes its three §4 live paths on Base Sepolia: 13 successful transactions from reviewed source `39352af`. Capture, recipient claim and direct payer reclaim/release are confirmed; claim/reclaim needed only the payer key. At block 58950831, the vault has 20.20 USDC free, zero locks and zero committed liabilities; payer 19.50 USDC, fee receiver 0.30 USDC. Full source suite: 132 PASS; four native lenses: no findings and exact acknowledgement. Public addresses, all hashes and gas measurements are in M1 §9. No private values or full operational reports are in the repo.
**Additional exit proof complete:** source `94756a9` has 134 passing tests, independent verification and acknowledged four-lens native review without findings. Five additional live transactions confirm a disputed Task's authorization, payer delivery/dispute and direct payer reclaim/release after real expiry; no Tuki signing occurred after opening. At block 58964144 a keyless read-only probe returned exact `DisputeUnresolved`. Final block 58967043: 20.20 USDC free reserve, zero locks/committed liabilities, payer 19.50 USDC, fee receiver 0.30 USDC; the full 40 USDC are accounted for. All 18 live receipts are successful. M1 AC0–AC16 and the additional §5 live path pass; W1/W2 compatibility is viable. Public evidence is in M1 §9; private state remains outside the repo at `%TEMP%/tuki-int02-dispute-live-6081yk5o`.
**Checker local:** implementado `checkAccounting` aislado con pruebas RED/GREEN observadas, 231 casos sintéticos aprobados y typecheck aprobado; sin dependencias de runtime.

**Verificación independiente:** aprobada por riesgo 5: instalación offline sin descargas, 231 pruebas, typecheck y 79 aserciones adicionales; repetición del probe y smoke en Node aprobados.

**Revisión nativa:** checker `d6947c3` revisado con consentimiento propio; riesgo, resiliencia, legibilidad y confiabilidad sin hallazgos. Acknowledgement confirmado y autoridad consumida. Alcance local de revisión 2 + checker sintético completo.

**Próximo paso:** corpus real consentido y verdad de referencia; definir proveedor/cuenta/presupuesto y coordenadas PII antes del experimento real. Estas decisiones siguen pendientes y no autorizan llamadas externas. Temporales de verificación conservados fuera del repo porque la limpieza automática fue rechazada. No implementa M3 ni demuestra viabilidad M2b; corpus/proveedor/mediciones reales siguen pendientes. No push/PR, receipt API calls or repeat of confirmed M1 live phases is authorized.
**Pending follow-ups:** product `preApprovalExpiry`, precise capture-delta/unsolicited-transfer semantics and physical verifier independence; none was silently selected or claimed proven. Existing credentials were authorized and used without changing `.env`; no fresh-key blocker. `maxLeavesPerRoot = 256`. No mainnet operation. Engram writes are unavailable; evidence is recorded locally.

**Trabajo autorizado nuevo:** worker Python PaddleOCR local, modelos pequeños de detección y reconocimiento PP-OCRv6, CPU primero, con pruebas e instalación reproducible fuera del repo. Demo pensada como base evolutiva, no código descartable. Sin despliegue ni envío de tickets a Fluence. T7-T9 implementados y con pruebas propias aprobadas: 31 Python (también con optimización), sintaxis, 231 del checker y typecheck sin regresión. Smoke CPU exacto repetido en 11.25 s con cachés existentes; no mide capacidad real. Verificación independiente aprobada tras corregir la única falla de rutas UNC mixtas; probe repetido por el padre. Worker guardado en `6a3150a`; revisión nativa autorizada pero no iniciada: `lens_context_budget_exceeded` antes de crear autoridad. Pruebas propias e independientes aprobadas. Se requiere decidir una reorganización local en candidatos más pequeños, sin truncar evidencia ni desactivar revisión. Código e historial intactos. La limpieza de 365 temporales viejos fue rechazada aun con autorización; no se reintentó por otra vía. Las pruebas nuevas limpian sus propios temporales. Ninguna medición de corpus real nueva.

**Reorganización local en curso:** autorización recibida; original `6a3150a` protegido por `backup/m2b-ocr-before-split-6a3150a`. HEAD `f69bc9b` contiene solo el perfil CPU reproducible (72 paquetes verificados); los 13 archivos completos del worker siguen idénticos en el worktree y respaldados, pero adquisición/CLI todavía no están en la cadena reconstruida. Consentimiento nativo propio pendiente para la primera unidad; después siguen las otras dos. Cambios ajenos verificados intactos. Sin nuevas descargas, tickets, push ni PR.

**Bloqueo de revisión de la primera unidad:** el usuario otorgó consentimiento, pero START rechazó `f69bc9b` por `lens_context_budget_exceeded` antes de crear autoridad. El lock íntegro de 2.442 líneas ya domina la unidad mínima y no se fragmentará ni truncará. Sin reviewer, acknowledgement ni reintento. Se necesita decidir si completar las dos unidades restantes bajo política ordinaria, dejando esta revisión como no disponible. Sin push, PR ni despliegue.

**Decisión posterior:** autorizado completar adquisición y CLI bajo política ordinaria, dejando la primera revisión como no disponible. RDD no fue desactivado y cualquier consentimiento nuevo sigue siendo propio del candidato. Sin push ni PR.

**Revisión unidad 2 — intervención requerida:** cuatro lentes iniciadas; cierre indicó corrección necesaria, pero la transición exacta de selección de untracked perdió el binding y devolvió consentimiento duplicado para el mismo target/lineage. Se preserva autoridad y candidato; no hubo corrección ni cambios de código. Pendiente elegir reportar/continuar, continuar sin reportar o detenerse.

**Reorganización OCR — unidad final:** CLI y pruebas reconstruidos con bytes originales. 31 pruebas normales/optimizadas, AST, smoke CPU `TUKI 12345`, checker 231 y typecheck aprobados. Primer slice sin revisión por límite nativo; segundo declinado tras defecto de lifecycle y sin reporte/actualización por decisión del usuario. Falta commit final, identidad de árbol y cierre pasivo. Sin push, PR, Fluence ni tickets reales.

**Cierre de reorganización OCR:** completo en `f69bc9b` → `8047c24` → `862faf6`; original `6a3150a` preservado en backup. Árbol worker exacto `c841c89821278b7db9ec5c52b6e50413b0f79a12`; 31 pruebas normales/optimizadas, AST, smoke CPU `TUKI 12345`, checker 231, typecheck y 33 enlaces aprobados. Primera revisión no disponible por límite del lock; segunda declinada exactamente tras defecto de lifecycle, sin reporte ni actualización por decisión del usuario; unidad final continuada bajo política ordinaria. No push, PR, Fluence, credenciales, tickets reales ni M2b viability claim. Próximo paso real: corpus consentido/ground truth y decisión separada de proveedor/retención/presupuesto.

**Calibración privada parcial:** el usuario confirmó consentimiento y procedencia del equipo para diez candidatos actuales; los hashes web conocidos siguen excluidos. Los ítems/importes se anotaron antes del OCR y todo quedó fuera de Git. El worker local completó 10/10 sin modificar entradas ni emitir stderr (150,185 s; p50 15,345; p95 18,132). La verificación independiente detectó cajas PII fuera de lugar; fueron corregidas en privado, pero se retiró la métrica de solape por ser posterior a la inferencia. Solo tres tienen verdad argentina visible de ítems/importes completa; no hay held-out, redacción, Extractor revision 2 ni proveedor. Las coincidencias OCR agregadas son diagnósticas, no un PASS de M2b. Próximo paso: diez tickets argentinos completos adicionales, verdad QR y privacidad congelada antes de una nueva corrida.

**Cierre de evidencia parcial:** commit `ef40329`; recheck independiente y repetición del padre aprobados. Revisión nativa autorizada para este candidato: riesgo, legibilidad y confiabilidad sin hallazgos; acknowledgement confirmado y autoridad consumida. Corrección del próximo paso anterior: con tres registros completos de ítems/importes, faltan diecisiete entradas calificables y completamente anotadas para el piloto de 20, entre nuevas y parciales que puedan completarse; también falta cerrar/congelar verdad fiscal y privacidad. Sin push, PR ni despliegue.

**Reanudación 2026-11-15:** rama, HEAD `7811741`, miembro y hooks conciliados con el handoff. Los doce archivos autorizados coinciden por hash con diez candidatos y dos exclusiones web; no hay entradas nuevas. Dos parciales carecen de contenido fuera del encuadre. El decodificador OpenCV local existente no detectó ni decodificó el QR del tercer parcial; no se infiere ausencia de datos fiscales ni autenticidad. Sin nuevas anotaciones, OCR, instalaciones o servicios externos. T3 sigue parcial: se necesitan originales completos adicionales y completar/revisar la verdad fiscal y de privacidad; retención y retiro siguen pendientes. Estado introductorio del protocolo corregido; Engram continúa pendiente del registro del host.

**Demo local 2026-11-15:** implementada en `spikes/s3-extraction/demo/` la PWA mobile-first para esta PC: selector de imágenes de prueba, OCR real, parser conservador con desconocidos explícitos, revisión editable y borrador de sesión. Los tres ejemplos sintéticos se ensayaron con el motor real; las pruebas propias y el verificador independiente pasan. Estado fiscal siempre pendiente, sin aceptación ni datos comercializables. Caché solo del shell; imágenes/resultados no se guardan. Instalación nativa de la PWA no verificada; sin teléfono físico, LAN, cámara, marketplace, pagos, servicios externos ni despliegue. Pendiente evaluación/revisión nativa y cierre de commits; T3 experimental no cambia. Engram queda fuera de la demo.

**Commit de demo local:** `410765a`; pruebas propias, ensayo sintético real y verificación independiente aprobados. T10/T11 completos; T12 funcional completo y evaluación/consentimiento de revisión nativa pendiente. T3 de viabilidad continúa parcial.

**M3 app (2026-11-15):** T1 implementado con 10 pruebas y typecheck; siguiente API PostgreSQL y puente OCR. Docker no disponible (pipe dockerDesktopLinuxEngine inexistente), integración pendiente; sin despliegue. Engram bloqueado por host no registrado.

**M3 T2 (2026-11-15):** API y persistencia implementadas. Docker ahora operativo; 6 integraciones reales PostgreSQL 16 + 2 pruebas puente, 10 dominio y 18 Python aprobadas; typecheck aprobado. Próximo paso: PWA T3. Puerto MediaStorage local, R2 fuera de alcance, .env intacto. Revisión independiente/native pendiente del coordinador.

**M3 T3 (2026-11-15):** PWA implementada con Tira térmica, API relativa, revisión persistente y módulos honestos. Pruebas: 23 Vitest totales (6 integraciones PostgreSQL16 reales), typecheck/build y 18 Python aprobados. Smoke real sintético terminó en fiscal_pending; segundo ejemplo emitió advertencia aritmética sin ajustar importes. Corregido bloqueo por orden de claves JSON con RED/GREEN. Próximo: verificación independiente del coordinador y T4 solo con autorización remota. Sin R2, .env, push ni PR; instalación nativa no verificada. Engram bloqueado por host no registrado.

**Corrección M3 B1/B2 (2026-11-15):** propiedad del temporal movida al padre superviviente y STORAGE_DIR validado por ruta canónica/ancestros/junctions. Ambos bloqueos reproducidos RED y resueltos GREEN; 25 Vitest totales, typecheck y 19 Python aprobados. Próximo: recheck independiente limitado a estos dos hallazgos. Riesgos 2/4; sin push ni cambios fuera del alcance. Scratch del verificador intacto; temporales propios de regresión eliminados al terminar.


**Publicación Qwen 2026-11-30:** primer bloque aprobado y acknowledgement confirmado en 2616a69. Se prepara la unidad literal con bytes originales; 8/8 controles focales y 20/20 pruebas de la suite aprobados. Próximo paso: consentimiento/revisión de la unidad nueva. Sin push ni cambios a main.


**Corrección literal 2026-11-30:** R3-001 reproducido y corregido excluyendo la descripción esperada de la evidencia de cantidad. 9/9 pruebas focales y 21/21 totales aprobadas. Pendientes: verificador funcional independiente y validación nativa dirigida. Datos originales/freeze/resultados conservados; sin push ni cambios a main.


**Publicación 2B 2026-11-30:** Q2 aprobado y acknowledgement consumido en b5035d6; cinco advertencias no bloqueantes preservadas como seguimiento separado. Q3 conserva los tres archivos originales y su guía; 5/5 controles y 26/26 pruebas aprobados, sin descargas/inferencia. Pendientes: verificador funcional y consentimiento nativo. Sin push ni cambios a main.


**Corrección 2B 2026-11-30:** opciones de experimento rechazadas en modo --acquire con salida 2 antes de efectos; RED observado y 8/8 controles, 29/29 suite GREEN. Ayuda/guía actualizadas. Pendientes: verificador funcional y validación nativa dirigida; sin descargas, inferencias, push ni cambios a main.


**Evidencia literal 2026-11-30:** informe y 14 registros completos conservados por hash; 3/7 y 2/7 respuestas completas, cero pases estrictos. Lectura estructural y conteos verificados; no se repiten inferencias ni se recalifica evidencia. Siguiente: evidencia 2B e investigación.


**Evidencia Qwen completa 2026-11-30:** los 42 registros sintéticos y sus informes permanecen completos, con investigación y resumen agregado del piloto; datos reales fuera de Git. Índice nuevo distingue historia de instrucciones actuales. Próximo paso: integrar hacia adelante, empaquetar diseño/herramientas y verificación final de privacidad. Sin entrenamiento, push ni cambios a main.


**Diseño preservado 2026-11-30:** fuentes y recursos originales sin cambios, tres licencias de fuentes completas y nota explícita sobre verificación HyperFrames no ejecutada. Estado/frames generados incluidos por el alcance autorizado, no presentados como checks nuevos. Pendientes: herramientas locales y auditoría final de publicación.


**Empaquetado local completo 2026-11-30:** fuentes Qwen, resultados, diseño y herramientas conservados en commits locales. La evaluación del diseño es medium/under_budget sin revisión nueva. Pendiente auditoría independiente final y push autorizado de experimento/staging; main intacta, corpus fuera de Git.


**Seguridad pre-push 2026-11-30:** verificador independiente PASS en a19bb31; scanner de20commits sin secretos, alcance77paths,42registros sintéticos intactos y29/29 pruebas aisladas, repetidas por el coordinador. Cinco espacios originales se conservan como advertencia; HyperFrames no revalidado. Remoto main verificado b3e8ff2; staging/experimento aún no existen. Siguiente: push atómico autorizado y lectura remota.


**Publicación confirmada 2026-11-30:** experimento y staging creadas en GitHub, inicialmente en a569d57, con0/0divergencia y main remota b3e8ff2 intacta. Esta nota de cierre se sincroniza por avance rápido en ambas ramas; prueba remota final conservada fuera de Git.
