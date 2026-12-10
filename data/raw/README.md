# Evidencia manual de COFEPRIS para Exalt

`Consulta_COFEPRIS_Exalt.png` no se descarga automáticamente porque la consulta
oficial requiere interacción manual y la captura forma parte de la evidencia
visual revisada.

La reproducción con el SHA-256 esperado requiere el archivo exacto
`Consulta_COFEPRIS_Exalt.png` entregado dentro de
`data-m1-corpus-revisado.zip`. Volver a consultar COFEPRIS y tomar otra captura
desde el navegador no garantiza el mismo archivo ni el mismo SHA-256, aunque se
use el mismo registro y la misma consulta. Si no se dispone del ZIP, el archivo
debe entregarse por un canal separado antes de ejecutar la reproducción exacta.

1. Abra:
   `https://siipris03.cofepris.gob.mx/Resoluciones/Consultas/ConWebRegPlaguicida.asp`
2. Consulte el registro:
   `RSCO-INAC-0103X-301-064-006`.
3. Capture el detalle completo donde sean legibles el registro, empresa,
   ingrediente activo, nombres comerciales, cultivos listados y vigencia.
4. Guarde la captura exactamente como:
   `data/evidencia/Consulta_COFEPRIS_Exalt.png`.
5. Verifique el SHA-256:
   `8cd075a2dbe5028c92928269a224a85153cbf08b006a1facaa0c54df427dd847`.

La fecha de consulta no aparece como texto visible en la imagen ni debe
inferirse de la fecha de modificación del archivo. Ricardo confirmó que esta
captura se realizó el `2026-10-01`; la fecha se registra como metadato de
procedencia, no como texto visible dentro de la imagen. Si la captura
falta o su hash cambia, `python src/data_ingest.py` se detiene y explica el
paso pendiente. Esta captura no aporta por sí sola dosis, plaga por cultivo,
intervalo de seguridad ni reentrada.

---

# Criterio nuevo de evidencia para aprobación de fichas (2026-11-23)

Conforme a la decisión de Carlos Flores (`@cfcortesmx`) para el Artículo 1 (Issue #7 y #9), una ficha fitosanitaria es **aprobable para el corpus oficial** cuando reúne tres elementos verificables de forma independiente:

1. **La etiqueta publicada por el fabricante (titular del registro):**
   Descargada y versionada con su SHA-256 en `data/raw/`. Es la fuente primaria oficial de la dosis, la unidad, el intervalo de seguridad (IS en días), el cultivo y el problema fitosanitario.
2. **La consulta oficial de COFEPRIS:**
   Captura en `data/evidencia/` o consulta HTML en `data/raw/`, con su SHA-256, que confirma el número de registro sanitario, el ingrediente activo, los cultivos autorizados y la vigencia.
3. **El registro de aprobación humana:**
   Archivo formal `data/aprobaciones/<id_registro>.json` firmado por un revisor autorizado (Dr. Carlos Flores o agrónomo designado en `data/aprobaciones/revisores_autorizados.json`) y vinculado al hash exacto del documento revisado.

Si la etiqueta del fabricante y la consulta de COFEPRIS discrepan en registro, ingrediente o cultivo, o si falta el registro de aprobación humana, la ficha permanece en cuarentena (`registros_pendientes_revision.json`) y **no** se indexa en `corpus_motor_rag.json`.

La firma debe vincular la ficha y la etiqueta exactas. El cotejo exige evidencia
por campo en la etiqueta y, para registro, ingrediente, cultivo y vigencia,
también en la captura o consulta HTML COFEPRIS. El código comprueba que la
vigencia documentada en formato `DD/MM/AAAA` no esté vencida, pero una captura
antigua no garantiza que el registro siga vigente. Una etiqueta que declare que
no es real, o una ficha con intervalo de seguridad desconocido, permanece en
cuarentena incluso con firma.
La revisión visual de la captura corresponde al revisor humano: la verificación
del archivo y su hash no equivale a leer o confirmar su contenido.
El fragmento exportado debe ser literal y estar en una página de la etiqueta.
El reingreso, si se declara, también requiere cita textual de la etiqueta.
Mientras no exista verificación independiente de OMRI, las fichas deben
mantener ese campo como desconocido (`null`).

El revisor configura sus claves públicas de confianza fuera del repositorio,
mediante `PHYTORAG_REVIEWER_PUBLIC_KEYS` como un objeto JSON que relaciona su
nombre autorizado con la clave pública Ed25519 en Base64. Las claves privadas
nunca deben guardarse en el repositorio ni compartirse con el agente.

Para procesar otras fichas, prepare un archivo JSON con una lista completa de
objetos que cumplan el esquema `FichaFitosanitaria` y ejecute
`python src/data_ingest.py --candidatas ruta/al/archivo.json`. Esta opción
reemplaza las salidas procesadas con ese lote; no agrega las fichas del flujo
predeterminado. Las candidatas sin firma o evidencia suficiente quedan en
cuarentena. Se rechazan identificadores duplicados o con caracteres distintos
de letras ASCII, números, guion y guion bajo.
