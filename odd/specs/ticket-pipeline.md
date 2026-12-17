# Spec: pipeline de tickets con RapidOCR ONNX (PP-OCRv6) + parser espacial determinista Tier 0

Rev. 2 · 2026-12-16 · @Maximus · [ADR 0007](../../docs/adr/0007-rapidocr-spatial-tier0-worker.md)

> **Historial de revisión:** la revisión 1 (2026-11-16, [ADR 0005](../../docs/adr/0005-automatic-ticket-pipeline.md)) especificaba `PaddleOCR 3.7.0` (E4) + `GLM-OCR 0,9B Q4_K_M` en Ollama (E5). La evidencia medida en la VM Fluence de 3,6 GiB (Ollama `2.528 MiB` RSS pico, `660 MiB` disponibles mínimos, `17,7–31,7 s`, `0/5–2/5` pares reales) y la validación en contenedor Linux 2 vCPU / 4 GB sin red ni swap (`RapidOCR 3.10.1` + `onnxruntime 1.32.0` + Tier 0 espacial: `1,92 s` p50 OCR, `5,73 ms` p50 parser, `160,9 MiB` cgroup residente, `903,3 MiB` pico, `12/12` tickets reales completos aceptados, `35/35` ítems exactos, `0/21` falsos aceptados, `40/40` en ticket de 40 ítems) motivaron esta revisión 2. Se conservan sin cambios los tres estados finales, la ausencia de revisión humana, las reglas de privacidad del dataset, la retención a 30 días, la cola en PostgreSQL y el aislamiento por país.

## 1. Objetivo y alcance

El pipeline convierte la foto de un ticket de compra en un registro estructurado (comercio, comprobante, ítems, totales) para un dataset que consumen agentes. Es automático de punta a punta y corre 100 % en CPU sin GPU ni LLM residente: cada ticket se evalúa con compuertas monetarias exactas (cero épsilon) y un puntaje de calidad de extracción que deciden si entra al dataset. No hay revisión humana.

**Dentro del alcance**

- Filtrar fotos inservibles antes de gastar cómputo.
- Leer el texto y su geometría 2D offline con `RapidOCR >= 3.10` (`ONNX Runtime CPU`, `PP-OCRv6_small`) y recuperación acotada de orientación (`90°/180°/270°`).
- Extraer cabecera, ítems, descuentos tipificados y totales con un parser espacial determinista (Tier 0) sobre el esquema JSON fijo `ticket.v1`, igual para todos los países.
- Verificar cada dato extraído contra las líneas y cajas originales de E4 (anclaje de defensa en profundidad).
- Aplicar compuertas monetarias exactas (cero épsilon, sin fabricación de importes ni descuentos) y calcular el puntaje de calidad de 0 a 1 para decidir «Aceptado» o «Rechazado».
- Emitir un registro normalizado por cada ticket aceptado, sin datos personales.
- Leer el QR fiscal cuando existe, como dato adicional informativo. No condiciona la aceptación.
- Aislar todo lo que depende del país en un módulo por país (sección 12). Esta versión implementa Argentina como país activo.

**Fuera del alcance**

- Revisión o corrección manual de tickets.
- Verificar la autenticidad fiscal del comprobante: ni el CUIT ni el QR deciden la aceptación, y no hay constatación online contra ARCA.
- Ejecutar Ollama, modelos generativos (GLM-OCR / VLM / LLM) o pesos con licencias no comerciales (`CC-BY-NC`: LayoutLMv3, LayoutXLM, Nougat) en la VM productiva.
- Registro on-chain y lógica de la dApp.

## 2. Principios: quién hace qué

Una sola lectura OCR 2D (`RapidOCR ONNX`, `PP-OCRv6_small`) produce la evidencia literal con polígonos y confianza; un parser espacial determinista (Tier 0) construye `ticket.v1` directamente desde esa geometría sin alucinar campos; y el dominio puro (`packages/domain`) normaliza, re-ancla como defensa en profundidad, valida con aritmética decimal exacta, puntúa y aplica privacidad.

| Componente | Hace | No hace |
| --- | --- | --- |
| RapidOCR ONNX (`PP-OCRv6_small`, CPU offline) | Verifica SHA-256 de modelos locales, bloquea red, aplica orientación acotada (`90°/180°/270°`) y devuelve líneas con polígono de 4 puntos y confianza. Es la evidencia. | No descarga modelos en runtime ni interpreta semántica contable. |
| Parser espacial determinista Tier 0 (E5) | Corrige inclinación/curvatura por polígonos, encadena renglones por pendiente local, infiere columnas de importes por borde derecho, segmenta zonas con Viterbi monotónico acíclico (`K=5`), proyecta `ticket.v1`, clasifica descuentos en 4 estados y verifica contabilidad entera atómica exacta. | No inventa ítems, cantidades, descuentos ni totales; no redondea ni corrige diferencias aritméticas para forzar balance. |
| Dominio determinista (`packages/domain`, E6–E9) | Normaliza por país, verifica anclaje contra E4, aplica validaciones `V1–V8` (con `V4` exacto como compuerta dura), calcula puntaje, aplica compuertas de abstención y construye el registro sin PII. | No depende de I/O, Python ni red; nunca acepta un ticket con error monetario o descuento `unknown`. |
| QR fiscal del país (opcional) | Cuando existe, aporta datos oficiales del comprobante como metadato. | No trae ítems y no influye en el puntaje. |

**Reglas que no se negocian**

1. **Cero fabricación y anclaje obligatorio:** ningún valor entra a `ticket.v1` sin provenir de texto observado en E4 y quedar anclado a `line_ids` y caja en coordenadas del original.
2. **Cero falsos aceptados monetarios sobre cobertura:** ante ambigüedad (descuento sin signo/evidencia `unknown`, importe huérfano en zona de ítems, monto sin separador decimal, total duplicado conflictivo, baja confianza OCR en números o diferencia de 1 centavo en `V4`), el ticket se rechaza de forma segura; jamás se inventa un descuento o redondeo para cerrar el total.
3. **Tres estados finales únicos:** el estado final de un ticket es exclusivamente «Aceptado», «Rechazado» o «Error de procesamiento».
4. **Identificador fiscal y QR opcionales:** se registran si están, pero su ausencia o invalidez no baja el puntaje ni rechaza el ticket.
5. **Lo no interpretado queda trazado:** toda línea de E4 no asociada a un campo se registra en `texto_no_interpretado` y afecta cobertura/compuertas; ninguna línea se descarta en silencio.
6. **Determinismo bit-a-bit:** mismo archivo + mismas versiones de modelos ONNX, parser y configuración = misma salida, mismas cajas y mismo puntaje.

## 3. Flujo general

Un ticket pasa por diez etapas en serie, de a un ticket por vez (concurrencia 1). E4 y E5 corren en el mismo worker Python residente sin red (`--network=none`), con consumo medido de `~161 MiB` residente y `~903 MiB` pico en 4 MP, sin ningún servicio HTTP de LLM adicional.

1. **E0 Ingesta**: guardar el archivo original y encolar el trabajo en PostgreSQL.
2. **E1 Filtros de imagen**: descartar fotos ilegibles y calcular hash perceptual.
3. **E2 Preproceso**: aplicar EXIF, limpiar metadatos EXIF/GPS en raster nuevo, limitar a `<= 4 MP` y recortar/enderezar contorno cuando corresponde.
4. **E3 QR**: decodificar el QR fiscal del país, si existe (opcional).
5. **E4 RapidOCR ONNX (`PP-OCRv6_small`)**: detección y reconocimiento offline con recuperación acotada de rotación `90°/180°/270°`; emite texto + polígonos + confianza + transformación efectiva al original.
6. **E5 Parser espacial Tier 0**: deskew 2D, encadenamiento de filas, columnas, Viterbi monotónico acíclico, proyección determinista a `ticket.v1`, descuentos tipificados (4 estados) y diagnóstico de compuertas.
7. **E6 Normalización**: importes decimales exactos, fechas e identificador fiscal a formato canónico según el módulo de país.
8. **E7 Anclaje**: verificación independiente de cada campo de `ticket.v1` contra las líneas de E4 y proyección de cajas al original.
9. **E8 Validaciones**: reglas deterministas `V1–V8` (con `V4` exacto sin tolerancia como compuerta dura y `V3` estrictamente diagnóstico).
10. **E9 Puntaje y ensamblado**: aplicar compuertas duras + umbral de puntaje, fijar «Aceptado» o «Rechazado», persistir artefactos y emitir el registro del dataset si fue aceptado.

Si E4 no logra leer el ticket o falla la confianza media mínima, E5 no se ejecuta.

## 4. Etapas en detalle

Cada etapa tiene una entrada, una salida y un comportamiento definido ante fallos. Todos los umbrales viven en configuración y se registran con el resultado.

**E0 Ingesta**

- Entrada: archivo subido por el usuario (JPEG, PNG, WebP; HEIC/AVIF si el decodificador del entorno lo soporta) y el país del ticket en código ISO de dos letras declarado por la app. El pipeline no adivina el país.
- Hace: verifica tamaño máximo (`<= 20 MiB`), calcula SHA-256, guarda el original sin modificar, crea el ticket y encola un trabajo en `jobs`.
- Salida: `ticket_id`, país, ruta del original, hash.
- Fallo: archivo no decodificable o formato no soportado → «Error de procesamiento» (`archivo_invalido`). País sin módulo implementado → «Error de procesamiento» (`pais_no_soportado`).
- Idempotencia: si el SHA-256 ya existe, no se crea un trabajo nuevo; se devuelve el ticket existente.

**E1 Filtros de imagen** (OpenCV / Pillow, sin modelos)

- Resolución mínima: lado corto `>= 600 px` (configurable).
- Nitidez: varianza del Laplaciano en escala de grises por encima del umbral.
- Duplicado visual: hash perceptual contra los tickets existentes; coincidencia → se agrega la marca `posible_duplicado` y se sigue.
- Fallo: resolución o nitidez insuficiente → «Error de procesamiento» (`imagen_ilegible`), con motivo visible para que el usuario suba otra foto.

**E2 Preproceso**

- Hace: aplica orientación EXIF, re-codifica a un raster limpio sin metadatos EXIF/GPS, aplica tope estricto de `<= 4.000.000 px` (4 MP, escalado Lanczos proporcional para prevenir picos de RAM en detección) y, si detecta contorno del ticket, corrige perspectiva y recorta.
- Salida: imagen preprocesada + homografía/transformación `toOriginal` para llevar cualquier caja de vuelta a coordenadas del original.
- Fallo: si no se detecta contorno, se usa el raster orientado sin EXIF y limitado a 4 MP. No es un error.

**E3 QR fiscal**

- Hace: busca y decodifica códigos QR en la imagen original y pasa el contenido al módulo de país (en Argentina, el QR de ARCA).
- Salida: `qr = null` o un objeto con los datos codificados por el país (fecha, identificador fiscal, número, importe, código de autorización).
- Fallo: QR ausente, ilegible o no reconocido → `qr = null` y se sigue. Nunca es un error.

**E4 RapidOCR ONNX (`PP-OCRv6_small`): la evidencia**

- Runtime: `RapidOCR >= 3.10` sobre `ONNX Runtime CPU` (`intra_op_num_threads=2`, `inter_op_num_threads=1`, `enable_cpu_mem_arena=False`, clasificador por línea desactivado `Global.use_cls=False`, `Global.max_side_len=4000`).
- Integridad y aislamiento: antes de crear la sesión verifica tamaño exacto y SHA-256 de ambos archivos `.onnx` locales (`PP-OCRv6_det_small.onnx` y `PP-OCRv6_rec_small.onnx`); corre con bloqueo de sockets Python y contenedor `--network=none` para impedir descargas silenciosas.
- Auto-orientación acotada (`auto_rotate=True`):
  - Si las cajas detectadas ya están horizontales (`mediana(w/h) >= 0,70`) y con buena confianza (`media >= 0,78`), **cero reintentos** (sin latencia extra).
  - Si `mediana(w/h) < 0,70` (foto de costado sin EXIF, `>= 4` regiones), prueba `90°` y `270°` horario (máximo 2 reintentos offline) y elige la orientación derecha con mayor `(confianza_media, mediana_wh)`.
  - Si las cajas son horizontales pero `confianza_media < 0,78`, prueba una única rotación `180°` y la adopta solo si mejora la confianza en `>= +0,10`.
  - Cuando aplica rotación (`90°`, `180°` o `270°`), compone la rotación en `geometry.toOriginal` para que toda caja devuelta mapee exactamente a la imagen original.
- Salida: lista de regiones/líneas (`line_id`, `text`, `box` de 4 puntos finitos dentro de límites, `score` en `[0,1]`), `rotation_applied_deg`, versiones exactas del motor y de los pesos ONNX, duración y RAM.
- Fallo: cero líneas, o confianza media por debajo del umbral (inicial `0,60`) → «Error de procesamiento» (`texto_ilegible`). No se ejecuta E5.

**E5 Parser espacial determinista Tier 0: la interpretación**

- Entrada: regiones de E4 + contexto confiable de país/moneda/escala (`ARS`, escala `2` para Argentina). Sin acceso a la imagen cruda ni a red.
- Hace (en tres subetapas puras y deterministas):
  1. **Etapa A (geometría 2D):** estima ángulo global de línea base por mediana ponderada de polígonos, rota a coordenadas `(u, v)`, encadena renglones por pendiente local resistente a curvatura de papel térmico y detecta la columna derecha de importes por agrupamiento 1D sobre bordes `u_max`.
  2. **Etapa B (Viterbi monotónico acíclico + proyección `ticket.v1`):** tokeniza montos decimales estrictos, multiplicadores (incluidos 4 decimales y separador `/` de impresoras fiscales Hasar/Epson sobre códigos PLU), filas tabulares de 4/5 columnas (limpiando columna de alícuota IVA) y descuentos; busca los top `K=5` caminos válidos en un DAG monotónico de estados de zona (`HEADER` → `COL_HEADER` → zona de ítems → zona pre-total → `TOTAL` → zona post-total estrictamente acíclica `TENDER`/`POST_TAX_INFO`/`POST_INFO_DISC`/`FOOTER`); y proyecta determinísticamente las zonas `HEADER`/`SUBTOTAL`/`TAX_INFO`/`TENDER`/`FOOTER` al esquema `ticket.v1` (dejando cadena vacía `""` en cualquier campo ausente, sin inventar).
  3. **Etapa C (contabilidad atómica exacta y compuertas):** clasifica cada descuento en exactamente uno de los 4 estados respaldados por evidencia (`deduct_from_items`, `already_in_items`, `informational`, `unknown`), excluye etiquetas promocionales de importe cero conservando mercadería genuina en `0,00`, verifica `sum(items) - sum(deduct_from_items) == total` con aritmética entera exacta (cero épsilon) y emite el diagnóstico completo de compuertas (`motivos_abstencion`, `es_solo_pago`, `descuentos_detalle`).
- Salida: sobre JSON inmutable con `ticket_v1` (cumpliendo estrictamente el esquema de la sección 5), `descuentos_detalle`, `motivos_abstencion`, `es_solo_pago`, `version_parser` y trazas de línea/región. Se persiste siempre como artefacto de E5 para auditoría y calibración.
- Reintentos: **cero reintentos** a nivel E5 (es determinista: repetir con la misma entrada produce la misma salida).
- Fallo: excepción interna inesperada o sobre malformado → «Error de procesamiento» (`error_interno` / `extraccion_invalida`). Comprobantes solo de pago (`es_solo_pago=true`) o abstenciones de Tier 0 NO son errores de procesamiento: siguen a E6–E9 y terminan en «Rechazado» con motivo explícito.

**E6 a E8** se especifican en las secciones 6 y 7.

**E9 Puntaje y ensamblado**

- Hace: aplica las compuertas duras de la sección 8, calcula el puntaje, fija «Aceptado» o «Rechazado», persiste todos los artefactos de la sección 9 y, si el ticket fue aceptado, emite su registro del dataset.
- Salida: ticket en «Aceptado» o «Rechazado», con su puntaje, subpuntajes y motivo.

## 5. Esquema JSON `ticket.v1` y sobre de E5

E5 produce siempre el mismo objeto `ticket.v1` (compatible con `packages/domain` y con todos los consumidores ya existentes), con todos los valores como texto literal tal como aparecen impresos en E4, acompañado por el bloque determinista `tier0` con el detalle contable de descuentos y compuertas. El prompt chino de GLM-OCR de la revisión 1 queda retirado.

```json
{
  "ticket": {
    "comercio": {
      "razon_social": "",
      "id_fiscal": "",
      "domicilio": ""
    },
    "comprobante": {
      "tipo": "",
      "letra": "",
      "punto_venta": "",
      "numero": "",
      "fecha": "",
      "hora": "",
      "codigo_autorizacion": ""
    },
    "items": [
      {
        "descripcion": "",
        "cantidad": "",
        "precio_unitario": "",
        "importe": ""
      }
    ],
    "totales": {
      "subtotal": "",
      "descuentos": "",
      "impuestos": [
        { "nombre": "", "importe": "" }
      ],
      "total": ""
    },
    "pago": {
      "forma": ""
    }
  },
  "tier0": {
    "version": "spatial-tier0.v1",
    "estado": "accepted",
    "es_solo_pago": false,
    "motivos_abstencion": [],
    "descuentos_detalle": [
      {
        "alcance": "item",
        "item_index": 0,
        "etiqueta": "",
        "importe_raw": "",
        "importe_atomico": "0",
        "contabilidad": "deduct_from_items",
        "line_ids": ["L18"]
      }
    ],
    "min_confianza_numerica": 0.96
  }
}
```

**Reglas del esquema**

- Identificador de versión del registro: `ticket.v1`. Se guarda junto a cada resultado.
- El esquema `ticket` es idéntico para todos los países: `id_fiscal` es CUIT en Argentina y `codigo_autorizacion` es CAE; `letra` y `punto_venta` quedan vacíos donde el país no los usa.
- Un dato ausente en el ticket va como cadena vacía `""`, y una lista vacía como `[]`. Nunca se omite una clave ni se inventa un valor.
- `totales.descuentos` en `ticket.v1` refleja la suma literal únicamente de los descuentos con `contabilidad == "deduct_from_items"` (los `already_in_items` e `informational` quedan registrados en `tier0.descuentos_detalle` y nunca se descuentan dos veces; cualquier `unknown` bloquea la aceptación).
- `items` conserva el orden impreso y los importes impresos tal cual (incluidos casos de redondeo por paquete y mercadería legítima de importe `0,00`; nunca incluye etiquetas promocionales de valor cero ni líneas de pago/subtotal/impuestos).
- Claves extra o tipos distintos de texto en `ticket` hacen inválida la salida de E5 (`extraccion_invalida`).

## 6. E7 Anclaje

Aunque E5 ya parte de las líneas de E4, E7 se mantiene en `packages/domain` como verificación independiente de defensa en profundidad: busca cada valor literal de `ticket.v1` dentro de las líneas de E4, confirma que no hubo transformación silenciosa y proyecta las cajas a coordenadas de la imagen original mediante `geometry.toOriginal`.

**Entrada**: el `ticket.v1` validado de E5 y la lista de líneas de E4.

**Comparación**

Antes de comparar, ambos textos se pasan a mayúsculas, sin tildes y con espacios colapsados. La regla depende del tipo de campo:

| Tipo de campo | Campos | Criterio |
| --- | --- | --- |
| Numérico o identificador | `id_fiscal`, `punto_venta`, `numero`, `fecha`, `hora`, `codigo_autorizacion`, `cantidad`, `precio_unitario`, `importe`, y los importes de `totales` y de cada impuesto | Se comparan solo los caracteres alfanuméricos, sin separadores. Coincidencia exacta → `verificado`. Cualquier diferencia → `no_verificado`. No hay punto intermedio. |
| Texto | `razon_social`, `domicilio`, `descripcion`, `tipo`, `letra`, `forma`, y el nombre de cada impuesto | Similitud por distancia de edición normalizada: `>= 0,85` → `verificado`; entre `0,60` y `0,85` → `dudoso`; menor → `no_verificado`. |

Un campo vacío queda como `faltante` y no se ancla.

**Desempate cuando un valor aparece en varias líneas**

1. Campos de `totales`: se prefiere la línea que contiene la palabra clave del campo definida por el módulo de país (en Argentina: TOTAL, SUBTOTAL, IVA, DESCUENTO).
2. Campos de `comercio` y `comprobante`: se prefiere la primera aparición desde arriba.
3. Ítems: se anclan en orden, de arriba hacia abajo. La línea de un ítem no puede estar por encima de la del ítem anterior. La `descripcion` y el `importe` de un mismo ítem deben caer en la misma línea o a no más de 2 líneas de distancia (o siguiendo la trazabilidad `line_ids` de E5).
4. Una línea ya usada por un campo numérico no se reutiliza para otro campo numérico con el mismo valor, salvo que no haya otra candidata.

**Salida por campo**

- `estado`: `verificado`, `dudoso`, `no_verificado` o `faltante`.
- `line_ids`: líneas de E4 que lo respaldan.
- `box`: caja en coordenadas de la imagen original (unión de las líneas proyectadas por `geometry.toOriginal`).
- `texto_ocr`: lo que leyó E4 en ese lugar.
- `similitud`: valor entre 0 y 1.

**Texto no interpretado**

Las líneas de E4 que no quedaron asociadas a ningún campo se devuelven en `texto_no_interpretado`, con su caja. Las que contienen un importe en zona de ítems alimentan tanto cobertura como la compuerta `monto_huerfano`.

**Lo que el anclaje no hace:** no corrige valores ni rellena faltantes.

## 7. E6 Normalización y E8 Validaciones

Estas dos etapas son código puro en `packages/domain`, sin dependencia de ningún modelo ni de I/O, y se prueban con tests unitarios.

**E6 Normalización**

Cada campo conserva su valor literal (`raw`) y suma un valor canónico (`valor`). Si la normalización falla, `valor` queda en `null` y el campo se marca `dudoso`.

| Dato | Regla |
| --- | --- |
| Importes | Según el formato numérico del país (Argentina: punto de miles y coma decimal, aceptando también coma de miles y punto decimal cuando es inequívoco a 2 decimales; `1.234,56` → `1234.56`). Se operan siempre con aritmética decimal/entera exacta, nunca con float. Se quitan símbolos de moneda y espacios. Un número sin separador decimal en columna de importes nunca se divide por 100 por suposición. |
| Fecha | Según el orden de fecha del país (Argentina: `DD/MM/AA` o `DD/MM/AAAA`) → ISO `AAAA-MM-DD`. |
| Hora | `HH:MM` o `HH:MM:SS` → `HH:MM:SS`. |
| Identificador fiscal | Lo normaliza el módulo del país, que devuelve su tipo y su valor (Argentina: tipo `CUIT`, solo dígitos, 11). |
| Punto de venta y número | Solo dígitos, conservando ceros a la izquierda. |
| Cantidad | Decimal positivo canónico sin ceros fraccionales sobrantes (`1,500` → `1.5`); cero es inválido. |
| Descripción de ítem | El módulo del país elimina etiquetas de alícuota IVA al final (en Argentina: `(21,00)`, `(10,50)`) solo en `valor`, conservando `raw` para anclaje. |
| Impuestos | Cada elemento conserva su nombre literal y normaliza su importe. |
| Moneda | No se deduce de la imagen: la fija el módulo del país en código ISO 4217 (Argentina: `ARS`, escala `2`). |

**E8 Validaciones**

Cada una devuelve `ok`, `falla` o `no_aplica`, con detalle legible.

| Id | Regla | Efecto |
| --- | --- | --- |
| V1 | Identificador fiscal válido según el módulo del país (Argentina: CUIT con dígito verificador módulo 11). | Informativa: se registra como `id_fiscal_valido`. |
| V2 | Fecha válida y no futura. | Si falla, la fecha queda `dudoso` y cuenta como no normalizada en completitud. |
| V3 | **Diagnóstica por ítem:** `cantidad × precio_unitario` frente a `importe` (con margen de redondeo por paquete). Aplica solo si están los tres. | Solo diagnóstica/informativa (no bloquea aceptación ni sobrescribe importes impresos; un redondeo por paquete como `0,666 × 1001 = 666,67` frente a `666,00` impreso es legítimo). |
| V4 | **Conciliación exacta (cero épsilon):** `sum(items.importe) - sum(descuentos deduct_from_items)` (+ impuestos exclusivos si `impuestos_incluidos == false`) **igual exactamente** a `totales.total` (tolerancia `0,00`), sin importes netos negativos por ítem ni en el total. | **Condición obligatoria para aceptar** y alimentación principal de consistencia. |
| V5 | Campos mínimos presentes: `total` y al menos un ítem con descripción e importe normalizados. | **Condición obligatoria para aceptar.** |
| V6 | El `total` está en estado `verificado` contra E4. | **Condición obligatoria para aceptar** (si falla, el puntaje además tiene tope `0,50`). |
| V7 | Cruce con el QR fiscal, si existe: los datos del QR contra los extraídos. | Informativa: se registra como `qr_coincide`. |
| V8 | Duplicado lógico: ya existe otro ticket del mismo país con la misma fecha, hora, total y cantidad de ítems (y mismo número de comprobante, si se extrajo). | Informativa: marca `posible_duplicado`. |

## 8. Puntaje, estados y salida

Cada ticket que llega a E9 recibe un puntaje de 0 a 1 **y** se evalúa contra las compuertas duras de no-fabricación. Un ticket queda «Aceptado» únicamente cuando pasa **todas** las compuertas obligatorias y alcanza el umbral de puntaje (valor inicial `0,85`, calibrable con fotos reales).

**Compuertas duras para «Aceptado» (cualquier fallo → «Rechazado»)**

1. `V4 == ok` (conciliación entera/decimal exacta con tolerancia `0,00` y sin invariante negativo).
2. `V5 == ok` (`total` y al menos un ítem completo) y `V6 == ok` (`total` verificado contra E4).
3. Ningún motivo bloqueante de Tier 0:
   - `no_es_compra` (comprobante solo de pago/posnet/transferencia),
   - `descuento_ambiguo` (algún descuento con `contabilidad == "unknown"`),
   - `monto_huerfano` (línea monetaria sin explicar en zona de ítems),
   - `formato_moneda_ambiguo` (entero sin separador decimal en columna de importes),
   - `total_duplicado` (dos totales distintos en conflicto),
   - `baja_confianza_numerica` (confianza OCR `< 0,60` en algún importe o total usado en la ecuación),
   - `secuencia_invalida` / `item_incompleto` / `reconciliacion_ambigua` / `geometria_extrema`.

**Subpuntajes**

Cada uno va de 0 a 1. El puntaje final es la suma ponderada, redondeada a dos decimales. Los pesos son valores iniciales y viven en configuración.

| Subpuntaje | Peso | Qué mide | Cómo se calcula |
| --- | --- | --- | --- |
| Evidencia | 0,35 | Que los números extraídos existen en E4. | Campos numéricos no vacíos en estado `verificado`, sobre el total de campos numéricos no vacíos. |
| Cobertura | 0,25 | Que no se saltearon ítems. | De las líneas de E4 que contienen un importe de ítem/resumen, proporción que quedó asociada a algún campo o descuento trazado. |
| Consistencia | 0,25 | Que la contabilidad cierra exactamente. | `1` si `V4 == ok`, `0` si `V4` falla (`V3` se registra como diagnóstico sin penalizar redondeos legítimos por paquete). |
| Completitud | 0,10 | Que el registro sirve como dato. | Proporción presente y normalizada de: fecha, total, razón social y, por cada ítem, descripción e importe. |
| Legibilidad | 0,05 | Calidad de la lectura de base. | Confianza media de las líneas de E4. |

El identificador fiscal y el QR no entran en ningún subpuntaje. Si `V6` falla, el puntaje final tiene tope `0,50`.

**Estado del ticket**

| Estado | Cuándo |
| --- | --- |
| Aceptado | Pasa todas las compuertas duras (`V4`, `V5`, `V6`, cero bloqueos de Tier 0) y `puntaje >= umbral`. Su registro entra al dataset. |
| Rechazado | El pipeline terminó, pero falló alguna compuerta dura o el puntaje quedó bajo el umbral. Lleva puntaje, subpuntajes y `motivo` (`no_es_compra`, `incompleto`, `total_no_concilia`, `descuento_ambiguo`, `monto_huerfano`, `formato_moneda_ambiguo`, `total_duplicado`, `baja_confianza_numerica`, `reconciliacion_ambigua` o el subpuntaje más bajo). El usuario puede subir otra foto. |
| Error de procesamiento | Fallo en E0, E1, E4 o fallo interno/esquema en E5. Lleva `motivo`: `archivo_invalido`, `pais_no_soportado`, `imagen_ilegible`, `texto_ilegible`, `extraccion_invalida` o `error_interno`. No tiene puntaje. |

Los estados de la cola (`pending`, `running`) son internos del trabajo y no son estados del ticket.

**Estado de cada campo**

| Estado | Significado |
| --- | --- |
| `verificado` | El valor aparece en el texto de E4 y tiene caja proyectada al original. |
| `dudoso` | Coincidencia parcial o normalización fallida. |
| `no_verificado` | Valor sin respaldo exacto en E4. |
| `faltante` | Campo vacío en `ticket.v1`. |

**Resultado completo** (se guarda para todo ticket que llegó a E9; forma resumida)

```json
{
  "ticket_id": "...",
  "pais": "AR",
  "moneda": "ARS",
  "estado": "Aceptado",
  "puntaje": 0.96,
  "subpuntajes": {
    "evidencia": 1.0,
    "cobertura": 1.0,
    "consistencia": 1.0,
    "completitud": 0.8,
    "legibilidad": 0.97
  },
  "umbral": 0.85,
  "versiones": {
    "pipeline": "2.0.0",
    "esquema": "ticket.v1",
    "modulo_pais": "AR 2.0.0",
    "ocr_runtime": "rapidocr==3.10.1;onnxruntime==1.32.0",
    "ocr_modelos": "PP-OCRv6_det_small@090f04abcd9d;PP-OCRv6_rec_small@6f327246b503",
    "parser": "spatial-tier0.v1",
    "pesos": "sha256:..."
  },
  "campos": {
    "totales.total": {
      "raw": "12.345,00",
      "valor": "12345.00",
      "estado": "verificado",
      "line_ids": ["L41"],
      "box": [[120, 1880], [610, 1880], [610, 1930], [120, 1930]],
      "texto_ocr": "TOTAL $ 12.345,00",
      "similitud": 1.0
    }
  },
  "items": [],
  "descuentos_detalle": [],
  "validaciones": [
    { "id": "V4", "resultado": "ok", "detalle": "" }
  ],
  "metadatos": {
    "id_fiscal": { "tipo": "CUIT", "valor": "30123456789" },
    "id_fiscal_valido": true,
    "qr": null,
    "qr_coincide": null,
    "rotacion_aplicada_deg": 0
  },
  "marcas": [],
  "texto_no_interpretado": []
}
```

**Registro del dataset** (solo tickets aceptados; una línea JSON por ticket)

Es la versión limpia para agentes: valores normalizados, sin cajas ni texto de OCR. Los importes y cantidades van como texto decimal con punto, las fechas en ISO y lo que falta va como `null`. El formato del `DatasetRecord` de la revisión 1 se mantiene **100 % retrocompatible**:

```json
{
  "ticket_id": "...",
  "esquema": "ticket.v1",
  "pais": "AR",
  "moneda": "ARS",
  "puntaje": 0.96,
  "comercio": {
    "comercio_id": "9f2c...",
    "tipo_emisor": "sociedad",
    "razon_social": "...",
    "domicilio": "...",
    "localidad": "...",
    "region": "..."
  },
  "comprobante": { "tipo": "...", "letra": "B", "punto_venta": "0004", "numero": "00012345", "fecha": "2026-11-10", "hora": "18:42:00" },
  "items": [
    { "descripcion": "...", "cantidad": "2", "precio_unitario": "1500.00", "importe": "3000.00", "verificado": true }
  ],
  "totales": {
    "subtotal": null,
    "descuentos": null,
    "impuestos": [ { "nombre": "IVA", "importe": "520.66" } ],
    "total": "3000.00"
  },
  "pago": { "forma": "..." },
  "marcas": []
}
```

En cada ítem, `verificado` es verdadero solo si su descripción y su importe quedaron anclados.

**Datos del comercio en el registro y privacidad (sin cambios respecto a rev. 1)**

- El identificador fiscal del comercio nunca sale en el registro; en su lugar va `comercio_id = HMAC-SHA256(clave_secreta, pais + ":" + tipo + ":" + valor)` en hexadecimal solo si pasa V1 (si no, `null`).
- `tipo_emisor` (`sociedad`, `persona_humana`, `desconocido`): únicamente `sociedad` incluye `razon_social` y `domicilio`; `persona_humana` y `desconocido` emiten `null` en ambos y solo conservan `localidad` y `region`.
- **Lo que nunca entra al registro:** identificadores fiscales o documentos de identidad, código de autorización (`CAE`), datos del comprador (nombre, DNI, domicilio, dígitos de tarjeta/billetera), texto de OCR, cajas, `texto_no_interpretado` ni campos fuera de esquema.
- Control final sobre textos libres (`descripcion`, `forma` de pago): si aparece un patrón de documento/identificador fiscal del país o dígitos de tarjeta, el campo va en `null` y se agrega la marca `dato_personal_filtrado`.

## 9. Persistencia, cola y recursos

Todo corre en una VM Linux CPU de 4 GB de RAM (por ejemplo la VM Fluence de 3 vCPU / 3,6 GiB RAM sin GPU), con PostgreSQL como única infraestructura de estado y **sin Ollama ni Redis**.

**Qué se guarda por ticket**

- Imagen original (inmutable) y su SHA-256; imagen preprocesada (sin EXIF, `<= 4 MP`) y la transformación `toOriginal` (incluyendo rotación aplicada en E4).
- Líneas completas de E4 (`RapidOCR ONNX`).
- Salida cruda determinista de E5 (`ticket_v1` + bloque `tier0`), sin tocar.
- Resultado completo: campos con su anclaje, `descuentos_detalle`, validaciones, puntaje, subpuntajes, umbral vigente y marcas.
- Registro del dataset, si el ticket fue aceptado.
- Versiones de pipeline, esquema, módulo de país, runtime OCR, SHA-256 de modelos ONNX, parser y pesos del puntaje.
- Duración de cada etapa y RAM pico del trabajo.

Los tickets rechazados se guardan igual que los aceptados, pero no entran al dataset: sirven para auditoría y calibración.

**Cola**

- Una tabla `jobs` en PostgreSQL. El worker toma trabajos con `SELECT ... FOR UPDATE SKIP LOCKED`.
- Un solo worker, concurrencia 1: un ticket por vez. Las subidas simultáneas se encolan y esperan.
- `LISTEN/NOTIFY` opcional para despertar al worker sin sondeo constante.
- Timeout por trabajo (por ejemplo `60 s`, holgado frente a `~2–11 s` medidos). Un fallo de infraestructura (proceso caído, timeout) se reintenta hasta 2 veces; después, «Error de procesamiento» con `error_interno`.
- Los fallos de contenido (`imagen_ilegible`, `texto_ilegible`) y los rechazos contables no se reintentan a nivel de cola.

**Memoria y contenedor del worker**

- Un único proceso residente Python (`python:3.12-slim`, usuario no root, `--read-only`, `--tmpfs /tmp:rw,size=128m`, `--network=none`, modelos ONNX montados en solo lectura y verificados por SHA-256).
- **Presupuesto de memoria del worker:** `<= 1,5 GB` de RAM pico (medido en Linux 2 vCPU / 4 GB sin swap: `160,9 MiB` cgroup residente, `903,3 MiB` pico en fotos de 4 MP, `0` OOM tras 50 iteraciones de soak). Deja **`> 2,1 GiB`** libres en la VM de 3,6 GiB para PostgreSQL, API y Caddy sin apagar ni reiniciar servicios.

**Privacidad y retención (sin cambios respecto a rev. 1)**

- **Separación:** los registros del dataset viven en `dataset_records`; el endpoint x402 lee solo esa tabla con un usuario de base de datos `SELECT`-only sin permisos sobre tablas internas.
- **Purga a los 30 días de procesado:** imagen original, imagen preprocesada, líneas de E4, artefacto crudo de E5 (`model_attempts`), `texto_no_interpretado` e identificador fiscal crudo.
- **Se conserva:** SHA-256, hash perceptual, resultado con puntaje/subpuntajes, `comercio_id` HMAC y registro del dataset.
- **Clave HMAC:** solo en variables de entorno o gestor de secretos, nunca en Git ni en la base; no se rota.
- **Consentimiento explícito** y **baja a pedido** sin cambios respecto a rev. 1.

## 10. Criterios de aceptación

La implementación se da por buena cuando cumple los invariantes, pasa las suites unitarias e integración (incluido PostgreSQL 16) y reporta las métricas sobre el set de regresión real.

**Invariantes** (un test por cada uno)

- Ningún camino del código produce un estado de ticket distinto de «Aceptado», «Rechazado» o «Error de procesamiento».
- Ningún ticket queda «Aceptado» con `V4 != ok` (tolerancia `0,00`), `V5 != ok`, `V6 != ok`, puntaje bajo el umbral o cualquier motivo bloqueante de Tier 0 (`no_es_compra`, `descuento_ambiguo`, `monto_huerfano`, `formato_moneda_ambiguo`, `total_duplicado`, `baja_confianza_numerica`).
- Un ticket con `V3 = falla` por redondeo legítimo de paquete (`0,666 × 1001 = 666,67` frente a `666,00` impreso) pero con `V4 = ok` y todas las compuertas en verde puede aceptarse sin alterar el importe impreso.
- El identificador fiscal y el QR no cambian el puntaje: el mismo ticket con y sin esos datos puntúa igual.
- Ningún registro del dataset contiene identificadores fiscales, documentos, CAE ni claves fuera de su esquema; cualquier `tipo_emisor != sociedad` emite `razon_social = null` y `domicilio = null`.
- El usuario de base de datos del endpoint x402 no puede leer tablas internas.
- Pasado el plazo de retención (30 días), no queda ninguno de los artefactos listados para purga.
- Todo campo `verificado` tiene al menos un `line_id` y una caja dentro de los límites de la imagen original (incluso cuando E4 aplicó rotación `90°/180°/270°`).
- Toda línea de E4 aparece asociada a un campo o en `texto_no_interpretado`. Ninguna se pierde.
- El worker falla cerrado si falta un archivo `.onnx`, si su SHA-256 no coincide o si intenta abrir un socket de red.
- Reprocesar el mismo archivo con las mismas versiones produce salida, cajas y puntaje bit-a-bit idénticos.
- Fuera de los módulos de país no existen reglas propias de un país; un país sin módulo termina en «Error de procesamiento» (`pais_no_soportado`) sin ejecutar E4 ni E5.

**Métricas a reportar en cada corrida de regresión**

| Métrica | Cómo se mide |
| --- | --- |
| Falsos aceptados monetarios | Tickets «Aceptado» con al menos un importe o descuento incorrecto frente al resultado cargado a mano. Métrica principal: objetivo `0`. |
| Cobertura de tickets completos | Tickets completos legibles que terminan «Aceptado» sobre el total de completos legibles. |
| Exactitud por campo de cabecera | Valor normalizado igual al correcto en `comercio` y `comprobante`. |
| Ítems | Porcentaje de ítems reales recuperados y exactitud de `importe`, `cantidad`, `precio_unitario` y `descripcion`. |
| Latencia | Mediana, p95 y máximo por etapa (E1–E9) y total en el contenedor Linux 2 vCPU / 4 GB. |
| Memoria | `cgroup memory.current`, `cgroup memory.peak` (`<= 1,5 GiB`) y `0` OOM en soak continuo. |

## 11. Estado de supuestos (confirmados y pendientes)

**Confirmados con evidencia reproducible**

- [x] **GLM-OCR Q4_K_M en CPU/VM (retirado):** medido en la VM Fluence de 3,6 GiB (`2.528 MiB` RSS pico, `660 MiB` disponibles mínimos, `17,7–31,7 s`, `0/5–2/5` pares reales). Descartado por [ADR 0007](../../docs/adr/0007-rapidocr-spatial-tier0-worker.md).
- [x] **PP-OCRv6 cubre español y tickets multi-país en RapidOCR ONNX CPU:** verificado en `32` tickets sintéticos sin etiquetas (`28/28`, `0` falsos aceptados) y `21` fotos reales diversas (`12/12` completos aceptados en AR, ES y FR, `35/35` ítems exactos, `0/21` falsos aceptados).
- [x] **Tickets largos (40 ítems):** verificado sin truncamiento ni partición en `94–97` regiones (`40/40` exactos en `3,87 s` OCR + `12,86 ms` parser, `331 MiB` pico cgroup Linux).
- [x] **Presupuesto RAM/CPU en Linux 2 vCPU / 4 GB sin swap ni red:** verificado en contenedor `python:3.12-slim` (`764 MB` desempaquetados): `1,09 s` arranque frío, `1,92 s` p50 OCR derechas, `5,73 ms` p50 parser, `160,9 MiB` cgroup residente, `903,3 MiB` pico cgroup, `0` OOM tras 50 iteraciones de soak.
- [x] **Cajas de PP-OCRv6:** son a nivel de línea/palabra (polígono de 4 puntos), no por carácter; el recorte y anclaje usan cajas de línea/región.
- [x] **Formato del QR de ARCA:** verificado e implementado en `packages/domain/src/countries/ar.ts`.

**Pendientes antes de abrir producción al público**

- [ ] **Proyector determinista de cabecera/metadatos en Tier 0:** completar y medir precisión de `comercio` (`razon_social`, `id_fiscal`, `domicilio`), `comprobante` (`tipo`, `letra`, `punto_venta`, `numero`, `fecha`, `hora`, `codigo_autorizacion`), `totales.impuestos` y `pago.forma` para cerrar la migración productiva.
- [ ] **Set de regresión argentino ampliado (30–50 fotos reales etiquetadas a mano fuera de Git):** medir cobertura real de Tier 0, calibrar umbral/pesos y decidir con datos si hace falta un Tier 1 opcional en CPU (`CRF + LightGBM`).
- [ ] **Localidad y región:** validar contra listado oficial argentino cuántas direcciones extraídas resuelven `localidad` y `region`.
- [ ] **Marco legal (Ley 25.326):** validar con abogado el plazo de 30 días, texto de consentimiento en castellano, `comercio_id` HMAC y venta del dataset antes de abrir el endpoint x402.
- [ ] **Otros países:** solo Argentina está implementada en `packages/domain`. Cada país nuevo requiere módulo propio, set de regresión y validación legal.

## 12. Módulo por país

Todo lo que depende del país vive en un módulo con interfaz fija en `packages/domain/src/countries/`, y el resto del pipeline no contiene reglas propias de un país. Sumar un país es escribir su módulo sin tocar el esquema, el anclaje, el puntaje ni el registro del dataset. Esta versión implementa Argentina (`AR`).

| Elemento | Qué define | Lo usa | Argentina (`AR 2.0.0`) |
| --- | --- | --- | --- |
| `codigo` | País en ISO 3166-1 de dos letras. | E0, registro | `AR` |
| `moneda` | Moneda ISO 4217, unidad mínima y escala decimal. | E5, E6, V3, V4, registro | `ARS`, `0.01`, escala `2` |
| `formato_numerico` | Separador de miles, separador decimal y símbolos. | E5, E6 | Punto/coma (y miles con coma inequívocos) |
| `formato_fecha` | Orden de día, mes y año. | E6 | Día, mes, año |
| `normalizar_id_fiscal` | Del texto extraído al tipo y valor canónico, o `null`. | E6 | Tipo `CUIT`, 11 dígitos |
| `validar_id_fiscal` | Validez del identificador. | V1 | Dígito verificador módulo 11 |
| `tipo_emisor` | `sociedad`, `persona_humana` o `desconocido`. | Registro | Prefijo 30, 33, 34 contra 20, 23, 24, 27 |
| `palabras_clave` | Términos de total, subtotal, descuentos, impuestos y medios de pago. | E5, E7 | TOTAL, SUBTOTAL, DESCUENTO, IVA, EFECTIVO, etc. |
| `impuestos_incluidos` | Si los precios impresos ya incluyen impuestos. | V4 | Sí |
| `tolerancia_total` | Tolerancia de `V4` en la moneda del país. | V4 | `0.00` (conciliación exacta, cero épsilon) |
| `leer_qr` | Del contenido de un QR a los datos del comprobante. | E3, V7 | QR de ARCA |
| `patrones_dato_personal` | Patrones a filtrar de textos libres. | Filtro final | CUIT, CUIL, DNI |
| `derivar_localidad` | Del domicilio a localidad y región. | Registro | Localidad y provincia |
| `retencion_dias` | Plazo de purga de artefactos internos. | Sección 9 | `30` (inicial) |

## 13. Superficies de edición y plan de migración

La migración del código productivo desde rev. 1 (`PaddleOCR + GLM-OCR`) a rev. 2 (`RapidOCR ONNX + Tier 0`) se divide en unidades pequeñas y revisables, preservando intactos los módulos congelados de `spikes/receipt-corpus` y el split reservado `test` de 101 tickets:

1. **Unidad 1 — `packages/domain`:** endurecer `V4` a tolerancia `0.00` por defecto y convertir `V4`, `V5`, `V6` y los motivos bloqueantes de `tier0` en compuertas obligatorias de `scoreTicket`; mantener `V3` como diagnóstico sin penalizar redondeos por paquete; actualizar `versions` (`ocr_runtime`, `ocr_modelos`, `parser`) manteniendo compatibilidad con filas históricas. Superficies: `packages/domain/src/{config,types,validate,score,pipeline,countries/ar}.ts` y `packages/domain/test/`.
2. **Unidad 2 — Worker Python offline productivo (`RapidOCR ONNX + Tier 0 + proyector ticket.v1`):** empaquetar el worker residente stdin/stdout JSON-line (modos `prepare` y `extract_and_parse`, verificación SHA-256, bloqueo de red, auto-rotación con composición exacta de homografía `toOriginal`, proyector determinista de `comercio`/`comprobante`/`totales`/`pago` hacia `ticket.v1`, `tier0.descuentos_detalle` y `motivos_abstencion`) sin modificar los archivos congelados de `spikes/receipt-corpus`. Superficies: nuevo paquete `apps/ocr-worker/` (o módulo aditivo dedicado) + pruebas unitarias e integración sintética.
3. **Unidad 3 — `apps/api`:** adaptar `apps/api/src/ingestion/{bridge,pipeline,queue}.ts` y `apps/api/src/db/schema.ts` (aditivo, sin romper tablas/filas existentes) para consumir el nuevo worker E4+E5 en un solo proceso residente sin Ollama, persistiéndolo en `ticket_artifacts` / `model_attempts` (con purga a 30 días intacta) y retirando la dependencia activa de `ollama.ts`. Superficies: `apps/api/src/ingestion/`, `apps/api/test/`.
4. **Unidad 4 — Despliegue staging (requiere autorización remota aparte):** actualizar Docker Compose de la VM Fluence para retirar Ollama y correr el contenedor `python:3.12-slim` offline (`--network=none --cpus=2 --memory=2g --read-only`), midiendo RAM/latencia reales junto a PostgreSQL, API y Caddy.
