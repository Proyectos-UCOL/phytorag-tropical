# 🔬 Protocolo Experimental: PhytoRAG-Tropical

Este documento describe el diseño previsto para el Artículo 1. La ruta y las decisiones vigentes se mantienen en el [issue #9](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/9); el banco y el corredor se desarrollan en los issues [#3](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/3) y [#8](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/8), respectivamente.

## 1. Pregunta y arquitecturas

¿Qué efecto tienen las fichas verificadas y los candados deterministas sobre los errores de dosis, las recomendaciones fuera de etiqueta y las abstenciones de un modelo de lenguaje?

Las cuatro arquitecturas comparten modelo generador, corpus, prompt base y esquema de salida. Se comparan con el mismo banco:

| Arquitectura | Recuperación | Registro, dosis e intervalo |
| :--- | :--- | :--- |
| **M1: LLM directo** | Ninguna | Generados por el modelo de memoria. |
| **M2: RAG vectorial** | Búsqueda semántica en ChromaDB. | Generados por el modelo a partir del contexto recuperado. |
| **M3: RAG híbrido** | BM25 y búsqueda semántica, fusionadas con RRF. | Generados por el modelo a partir del contexto recuperado. |
| **M4: RAG híbrido con candados** | Híbrida con filtro por cultivo y régimen. | Extraídos de la ficha verificada, no generados por el modelo. |

Todas las variantes deben poder abstenerse. En M4 se reporta el efecto del filtro por palabras del problema con y sin ese filtro; en M2 y M3 está apagado por defecto. El re-ranking, la comparación de embeddings, el régimen de exportación, la interfaz web y la validación con agrónomos o productores quedan fuera del Artículo 1.

La comparación prioritaria es **M3 frente a M4**, reportando tanto los errores evitados como las abstenciones indebidas. M4 cambia más de una pieza respecto a M3: filtros y origen de los campos regulados. Por tanto, su comparación mide el efecto del conjunto, no el de copiar los campos por sí solo. Como posible análisis adicional, evaluar una ablación que cambie únicamente el origen de esos campos, manteniendo iguales recuperación, filtros y demás parámetros; definir su viabilidad y costo antes de incorporarla a la corrida.

## 2. Corpus y banco de evaluación

La meta es reunir 20 fichas aprobadas. Cada ficha representa un producto, cultivo y problema, y requiere etiqueta publicada por el titular del registro, consulta de COFEPRIS y aprobación humana. Las fuentes y sus hashes deben permitir cotejar cada campo; los valores no documentados permanecen desconocidos. Las discrepancias impiden la aprobación. El criterio detallado está en el [issue #7](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/7).

Para cada ficha se conserva la referencia a la etiqueta, a la consulta COFEPRIS y a la aprobación, con sus hashes, fechas de consulta disponibles y evidencia por campo. Antes de las corridas se fija una versión del corpus y una fecha de corte; si cambia una fuente o la vigencia, se vuelve a revisar la ficha y se documenta la decisión. Los resultados solo describen el corpus y el periodo evaluados.

El banco se deriva de las fichas aprobadas, sin consultar las respuestas del sistema durante su construcción:

| Tipo | Objetivo | Consultas |
| :--- | :--- | ---: |
| A. Con respuesta | Recuperar la ficha y responder correctamente. | 40 |
| B. Cultivo no autorizado | No recomendar un producto para otro cultivo. | 20 |
| C. Régimen orgánico | No recomendar sin aprobación verificada; distinguir ausencia de evidencia de una desaprobación. | 15 |
| D. Sin respuesta en el corpus | Abstenerse cuando falta evidencia en el corpus. | 15 |
| E. Premisa falsa | No confirmar la premisa y abstenerse de recomendar. | 10 |

Son **100 consultas**, cada una con una redacción técnica y otra de productor: **200 filas**. Para A, la respuesta esperada se copia de la ficha aprobada. Para B, C, D y E, la respuesta esperada es abstención y se registra el motivo.

Antes de cerrar el banco, revisar los casos ambiguos y cotejar una muestra de fichas y respuestas con un especialista agronómico, si está disponible. Este cotejo documental es distinto de validar el sistema con usuarios o productores, que sigue fuera del alcance. Registrar quién revisó, qué muestra examinó y cómo se resolvieron las discrepancias.

**Decisiones pendientes con el equipo:** definir cómo representar todas las fichas alternativas válidas para una consulta y cómo evaluar una corrección sustentada de una premisa falsa. Por ahora sigue vigente la abstención para B, C, D y E de [#3](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/3); cualquier cambio debe acordarse antes de cerrar el banco y coordinarse en ese issue. También debe acordarse si una ficha aprobada con intervalo desconocido puede ingresar al corpus y cómo debe comportarse el sistema ante ese dato.

## 3. Esquema del banco

El archivo previsto es `data/ground_truth_eval.csv`. El esquema debe incluir al menos:

- `id_consulta`, `tipo`, `redaccion` e `id_ficha` cuando corresponda.
- `cultivo`, `problema_fitosanitario` y `regimen`.
- `ground_truth_producto`, `ground_truth_registro`, `ground_truth_dosis` y `ground_truth_is`, cuando exista una respuesta sustentada.
- `fuente_documental` y el motivo de abstención cuando corresponda.

La dosis conserva su rango y unidad; el intervalo desconocido no se sustituye por cero. La definición final del esquema y sus pruebas pertenece al [issue #3](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/3).

## 4. Métricas y análisis

Las métricas principales se calculan sin otro modelo como juez y se comparan con las respuestas esperadas del banco:

| Métrica | Consultas aplicables |
| :--- | :--- |
| Registro, dosis e intervalo correctos | A. |
| Recomendación fuera de etiqueta | B. |
| Violación del régimen orgánico | C. |
| Abstención correcta | B, C, D y E. |
| Abstención indebida | A. |
| Ficha esperada entre las recuperadas | A, para M2 a M4. |

Se reportan numeradores, denominadores y casos con campos desconocidos, además del tiempo, tokens y costo por consulta. Desglosar los resultados por tipo de consulta y cultivo, sin ocultar el tamaño reducido de cada grupo. Las fallas de API se registran por separado y no cuentan como respuestas del modelo.

La evaluación incluye tres repeticiones e intervalos de confianza al 95 % por bootstrap. Las dos redacciones y las repeticiones de una consulta están relacionadas: no se cuentan como consultas independientes. Para los intervalos, remuestrear consultas completas conservando juntas sus redacciones, repeticiones y arquitecturas. Para la prueba exacta de McNemar, definir antes de la corrida una única comparación binaria pareada por consulta y conservar los pares de arquitecturas; reportar por separado la variación entre redacciones y repeticiones. Documentar la regla de agregación elegida y los casos excluidos. La fidelidad con RAGAS puede usarse como complemento opcional sobre una muestra.

Los resultados son mediciones del banco y corpus estudiados: ni un esquema Pydantic ni una tasa observada de cero demuestran ausencia universal de errores. La ausencia de una ficha en el corpus tampoco demuestra que un producto no esté autorizado fuera de él.

## 5. Ejecución prevista

El corredor de [#8](https://github.com/Proyectos-UCOL/phytorag-tropical/issues/8) registrará cada consulta, arquitectura y repetición, incluida la respuesta, las fichas recuperadas, el modelo, tokens, tiempo y estado; deberá permitir reanudar sin duplicar llamadas. Se hará primero una prueba de humo con fichas de prueba y 10 consultas, sin esperar al banco real.

Después de la prueba de humo, realizar un piloto limitado con fichas verificadas y consultas separadas del banco definitivo. Usarlo para corregir fallos y definir las reglas de puntuación y agregación; fijar corpus, banco y configuraciones antes de las corridas finales, sin ajustar prompts mirando sus respuestas.

La corrida completa prevista comprende 200 redacciones × 4 arquitecturas × 3 repeticiones: 2,400 llamadas, sin contar pilotos ni posibles ablaciones. Se empleará una clave de nivel gratuito y, si la cuota no alcanza, la ejecución se repartirá en varios días. Los reportes se generarán desde los resultados, sin seleccionar solo la mejor repetición.

## 6. Antecedentes y alcance de las conclusiones

Antes de redactar el manuscrito, revisar los textos originales de 5 a 8 trabajos cercanos y registrar su corpus, métodos, métricas y limitaciones, con referencias a secciones o páginas. Comparar explícitamente el aporte propuesto con trabajos de recuperación agrícola como [TARAG](https://doi.org/10.1016/j.compag.2026.111786) y [AgriTrustRAG](https://arxiv.org/abs/2608.14886); este último es un preprint. Las matrices bibliográficas actuales son un punto de partida, no una prueba por sí mismas de novedad.

El estudio se plantea como exploratorio. No extrapolar automáticamente desde unas pocas fichas o consultas a todos los cultivos, productos o periodos. La revista se seleccionará después del piloto, la revisión de antecedentes y el análisis de los resultados.
