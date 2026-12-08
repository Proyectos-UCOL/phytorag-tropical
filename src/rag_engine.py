"""PhytoRAG-Tropical: Motor de Recuperación y Generación Aumentada (RAG Híbrido).

Responsable: Alumno 2 (RAG Architecture Lead) — Sofía (@SOFIARENASM)
Director: Dr. Carlos Flores | Facultad de Telemática — Universidad de Colima
"""

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Literal

import chromadb
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

load_dotenv()

# Rutas estándar del proyecto
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
VECTOR_STORE_DIR = PROJECT_ROOT / "data" / "vector_store"
CORPUS_OFICIAL_FILE = DATA_PROCESSED / "corpus_motor_rag.json"

# Regímenes de producción permitidos
RegimenProduccion = Literal["convencional", "organico_omri", "exportacion_usda"]
REGIMENES_VALIDOS: tuple[str, ...] = (
    "convencional",
    "organico_omri",
    "exportacion_usda",
)

# Normalización de nombres de cultivos compartida con Alumno 1 (Ricardo: Limonero, Mango, Papayo)
MAPA_CULTIVOS_CANONICOS: dict[str, str] = {
    "limon": "limonero",
    "limones": "limonero",
    "limonero": "limonero",
    "limoneros": "limonero",
    "citrico": "limonero",
    "citricos": "limonero",
    "mango": "mango",
    "mangos": "mango",
    "papaya": "papayo",
    "papayas": "papayo",
    "papayo": "papayo",
    "papayos": "papayo",
}
CULTIVOS_SOPORTADOS: frozenset[str] = frozenset(MAPA_CULTIVOS_CANONICOS.values())

# Términos de cultivo y palabras genéricas que no identifican una plaga o enfermedad específica
PALABRAS_CULTIVO_FILTRO: frozenset[str] = frozenset(
    MAPA_CULTIVOS_CANONICOS.keys()
) | frozenset(
    {"frutal", "frutales", "citrica", "citricas", "lima", "limas", "naranjo", "naranja"}
)
STOP_WORDS_PROBLEMA: frozenset[str] = frozenset(
    {
        # Artículos, preposiciones y conectores
        "en",
        "de",
        "del",
        "la",
        "el",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "al",
        "para",
        "por",
        "con",
        "sin",
        "sobre",
        "contra",
        "entre",
        "ante",
        "que",
        "como",
        "cual",
        "es",
        "son",
        "se",
        "su",
        "sus",
        # Términos genéricos de consulta agronómica
        "cultivo",
        "huerta",
        "arbol",
        "arboles",
        "planta",
        "plantas",
        "etapa",
        "problema",
        "plaga",
        "plagas",
        "enfermedad",
        "enfermedades",
        "sintoma",
        "sintomas",
        "tratamiento",
        "control",
        "manejo",
        "aplicar",
        "aplico",
        "aplicacion",
        "usar",
        "uso",
        "producto",
        "productos",
        "insumo",
        "insumos",
        "recomendar",
        "recomienda",
        "regimen",
        "organico",
        "convencional",
        # Partes anatómicas genéricas del cultivo
        "hoja",
        "hojas",
        "fruto",
        "frutos",
        "flor",
        "flores",
        "brote",
        "brotes",
        "raiz",
        "raices",
        "tallo",
        "tallos",
        "rama",
        "ramas",
        "follaje",
        "suelo",
    }
)


def _quitar_diacriticos(texto: str) -> str:
    """Elimina acentos y diacríticos de una cadena para comparaciones canónicas."""
    if not texto:
        return ""
    texto_nfd = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto_nfd if unicodedata.category(c) != "Mn")


def normalizar_cultivo(cultivo: str | None) -> str:
    """Normaliza el nombre del cultivo al término canónico estándar del corpus (sin diacríticos)."""
    if not cultivo:
        return ""
    c_limpio = _quitar_diacriticos(cultivo.strip().lower())
    return MAPA_CULTIVOS_CANONICOS.get(c_limpio, c_limpio)


class RecomendacionTratamiento(BaseModel):
    """Esquema estructurado de salida de la recomendación fitosanitaria."""

    producto_comercial: str
    ingrediente_activo: str
    registro_sanitario_cofepris: str
    dosis_autorizada: str | None = None
    intervalo_seguridad_dias: int | None = None
    aprobacion_organica_omri: bool | None = None
    compatible_exportacion_usda: bool | None = None
    recomendacion_agronomica: str
    fragmento_oficial_citado: str
    fuente_documental: str


class ResultadoRecuperacion(BaseModel):
    """Modelo estructurado que representa un fragmento documental recuperado."""

    id_documento: str = Field(
        ..., description="Identificador único de la ficha o fragmento"
    )
    texto: str = Field(..., description="Texto normativo indexado")
    score: float = Field(..., description="Puntaje de relevancia híbrida combinada")
    metadatos: dict[str, Any] = Field(
        default_factory=dict, description="Metadatos normativos asociados"
    )


class MotorPhytoRAG:
    """Motor RAG Híbrido especializado en cumplimiento fitosanitario y vademécum oficial."""

    def __init__(
        self,
        vector_db_path: Path | None = None,
        corpus_path: Path | None = None,
    ):
        self.db_path = vector_db_path or VECTOR_STORE_DIR
        self.corpus_path = corpus_path or CORPUS_OFICIAL_FILE
        self.db_path.mkdir(parents=True, exist_ok=True)
        DATA_PROCESSED.mkdir(parents=True, exist_ok=True)

        # 1. Inicializar cliente persistente de ChromaDB
        self.chroma_client = chromadb.PersistentClient(path=str(self.db_path))
        self.collection = self.chroma_client.get_or_create_collection(
            name="corpus_fitosanitario",
            metadata={"hnsw:space": "cosine"},
        )

        # 2. Cargar corpus oficial aprobado y sincronizar altas/cambios/bajas en ChromaDB
        self.documentos = self._cargar_corpus()
        self._indexar_en_chromadb()

        # 3. Inicializar índice léxico BM25
        self.tokenized_corpus = [
            self._tokenizar(doc["texto_completo"]) for doc in self.documentos
        ]
        self.bm25 = BM25Okapi(self.tokenized_corpus) if self.tokenized_corpus else None

    @staticmethod
    def _tokenizar(texto: str) -> list[str]:
        """Normaliza, elimina diacríticos/acentos y tokeniza texto para BM25 y filtros."""
        if not texto:
            return []
        texto_sin_acentos = _quitar_diacriticos(texto.lower())
        texto_limpio = re.sub(r"[^\w\s]", " ", texto_sin_acentos)
        return [t for t in texto_limpio.split() if len(t) > 1]

    def _extraer_tokens_problema(
        self, texto: str, cultivo: str | None = None
    ) -> set[str]:
        """Extrae palabras distintivas de la plaga/problema excluyendo cultivos y términos genéricos."""
        tokens_cultivo = set(self._tokenizar(cultivo or ""))
        excluidos = STOP_WORDS_PROBLEMA | PALABRAS_CULTIVO_FILTRO | tokens_cultivo
        return {t for t in self._tokenizar(texto) if t not in excluidos}

    def _resolver_cultivo(self, texto: str, cultivo: str | None = None) -> str:
        """Resuelve el cultivo desde el parámetro explícito o por palabras completas en la consulta."""
        if cultivo is not None and cultivo.strip():
            return normalizar_cultivo(cultivo)
        for token in self._tokenizar(texto):
            if token in MAPA_CULTIVOS_CANONICOS:
                return MAPA_CULTIVOS_CANONICOS[token]
        return ""

    @staticmethod
    def _coincide_cultivo(cultivo_solicitado: str, cultivo_documento: str) -> bool:
        """Compara cultivos normalizados por nombre completo exacto (sin coincidencias parciales)."""
        sol = normalizar_cultivo(cultivo_solicitado)
        doc = normalizar_cultivo(cultivo_documento)
        return bool(sol and sol in CULTIVOS_SOPORTADOS and sol == doc)

    def _cargar_corpus(self) -> list[dict[str, Any]]:
        """Carga exclusivamente el corpus aprobado desde corpus_motor_rag.json.

        Si el archivo no existe o está vacío, arranca en limpio sin crear archivos semilla
        ni indexar archivos de cuarentena.
        """
        if not self.corpus_path.exists():
            return []

        documentos_cargados = []
        try:
            with open(self.corpus_path, "r", encoding="utf-8") as f:
                datos = json.load(f)
                if isinstance(datos, list):
                    documentos_cargados = datos
        except (json.JSONDecodeError, OSError) as e:
            print(f"[AVISO] Error al leer archivo {self.corpus_path}: {e}")
            return []

        # Formatear documentos para indexación tolerando campos nulos y evitando 'None' como texto
        corpus_formateado = []
        for ficha in documentos_cargados:
            is_dias = ficha.get("intervalo_seguridad_dias")
            is_dias_str = (
                f"{is_dias} días"
                if is_dias is not None
                else "No especificado / Sin límite"
            )

            omri_val = ficha.get("aprobado_omri")
            omri_str = (
                "Sí"
                if omri_val is True
                else ("No" if omri_val is False else "Desconocido")
            )

            usda_val = ficha.get("compatible_exportacion_usda")
            usda_str = (
                "Sí"
                if usda_val is True
                else ("No" if usda_val is False else "Desconocido")
            )

            dosis_str = ficha.get("dosis_autorizada") or "No especificada"
            frag_citado = ficha.get("fragmento_oficial_citado") or ""
            rec_agronomica = ficha.get("recomendacion_agronomica") or ""

            texto_completo = (
                f"Cultivo: {ficha.get('cultivo') or ''}. "
                f"Problema o Plaga: {ficha.get('problema_fitosanitario') or ''}. "
                f"Producto Comercial: {ficha.get('producto_comercial') or ''}. "
                f"Ingrediente Activo: {ficha.get('ingrediente_activo') or ''}. "
                f"Registro COFEPRIS: {ficha.get('registro_sanitario_cofepris') or ''}. "
                f"Dosis Oficial: {dosis_str}. "
                f"Intervalo de Seguridad: {is_dias_str}. "
                f"Aprobación Orgánica OMRI: {omri_str}. "
                f"Apto Exportación USDA: {usda_str}. "
                f"Detalle Oficial: {frag_citado} "
                f"Recomendación: {rec_agronomica}"
            )
            corpus_formateado.append(
                {
                    "id": str(
                        ficha.get("id", ficha.get("registro_sanitario_cofepris", ""))
                    ),
                    "texto_completo": texto_completo,
                    "metadatos": ficha,
                }
            )
        return corpus_formateado

    @staticmethod
    def _construir_meta_plano(metadatos: dict[str, Any]) -> dict[str, str | int]:
        """Serializa metadatos de ficha a tipos primitivos compatibles con ChromaDB."""
        raw_is = metadatos.get("intervalo_seguridad_dias")
        is_dias_val = int(raw_is) if raw_is is not None else -1
        return {
            "producto_comercial": str(metadatos.get("producto_comercial") or ""),
            "ingrediente_activo": str(metadatos.get("ingrediente_activo") or ""),
            "registro_sanitario_cofepris": str(
                metadatos.get("registro_sanitario_cofepris") or ""
            ),
            "cultivo": str(metadatos.get("cultivo") or ""),
            "dosis_autorizada": str(metadatos.get("dosis_autorizada") or ""),
            "intervalo_seguridad_dias": is_dias_val,
            "aprobado_omri": str(metadatos.get("aprobado_omri")),
            "compatible_exportacion_usda": str(
                metadatos.get("compatible_exportacion_usda")
            ),
        }

    def _indexar_en_chromadb(self):
        """Sincroniza altas, modificaciones y eliminaciones del corpus en ChromaDB."""
        estado_actual = self.collection.get(include=["documents", "metadatas"])
        ids_existentes = estado_actual.get("ids") or []
        docs_existentes = estado_actual.get("documents") or []
        metas_existentes = estado_actual.get("metadatas") or []

        mapa_existentes: dict[str, tuple[str, dict[str, Any]]] = {
            doc_id: (doc_txt, doc_meta)
            for doc_id, doc_txt, doc_meta in zip(
                ids_existentes, docs_existentes, metas_existentes, strict=False
            )
        }

        ids_actuales = {doc["id"] for doc in self.documentos}
        ids_para_eliminar = [
            doc_id for doc_id in mapa_existentes if doc_id not in ids_actuales
        ]
        if ids_para_eliminar:
            self.collection.delete(ids=ids_para_eliminar)
            print(
                f"[ChromaDB] Eliminados {len(ids_para_eliminar)} fragmentos obsoletos del índice."
            )

        por_sincronizar: dict[str, tuple[str, dict[str, str | int]]] = {}
        for doc in self.documentos:
            doc_id = doc["id"]
            doc_texto = doc["texto_completo"]
            meta_plano = self._construir_meta_plano(doc["metadatos"])
            if mapa_existentes.get(doc_id) != (doc_texto, meta_plano):
                por_sincronizar[doc_id] = (doc_texto, meta_plano)

        if por_sincronizar:
            ids_upsert = list(por_sincronizar.keys())
            docs_upsert = [por_sincronizar[i][0] for i in ids_upsert]
            metas_upsert = [por_sincronizar[i][1] for i in ids_upsert]
            self.collection.upsert(
                ids=ids_upsert,
                documents=docs_upsert,
                metadatas=metas_upsert,
            )
            print(
                f"[ChromaDB] Sincronizados {len(ids_upsert)} fragmentos normativos en el índice."
            )

    def recuperar_documentos(
        self,
        query: str,
        top_k: int = 3,
        k_rrf: int = 60,
        cultivo: str | None = None,
        problema: str | None = None,
    ) -> list[ResultadoRecuperacion]:
        """Recuperación híbrida usando Reciprocal Rank Fusion (RRF) con filtro estricto por cultivo y plaga."""
        if not self.documentos:
            return []

        cultivo_solic_norm = self._resolver_cultivo(query, cultivo)
        # Regla de seguridad: Si el cultivo no está presente o no pertenece a los soportados (nombre completo),
        # abstenerse sin recuperar ninguna ficha.
        if not cultivo_solic_norm or cultivo_solic_norm not in CULTIVOS_SOPORTADOS:
            return []

        tokens_problema_query = self._extraer_tokens_problema(
            problema if problema is not None else query, cultivo_solic_norm
        )
        # Si no hay términos distintivos del problema fitosanitario, abstenerse
        if not tokens_problema_query:
            return []

        tokens_query = self._tokenizar(query)

        # 1. Recuperación léxica con BM25
        bm25_scores = (
            self.bm25.get_scores(tokens_query)
            if self.bm25
            else [0] * len(self.documentos)
        )
        ranking_bm25_indices = sorted(
            range(len(bm25_scores)), key=lambda i: bm25_scores[i], reverse=True
        )

        # 2. Recuperación semántica densa con ChromaDB
        res_vectorial = self.collection.query(
            query_texts=[query], n_results=min(top_k * 2, len(self.documentos))
        )
        ranking_vectorial_ids = (
            res_vectorial["ids"][0] if res_vectorial and res_vectorial["ids"] else []
        )

        # 3. Fusión por Reciprocal Rank Fusion (RRF)
        rrf_scores: dict[str, float] = {}
        docs_map: dict[str, dict[str, Any]] = {
            doc["id"]: doc for doc in self.documentos
        }

        for rank, idx in enumerate(ranking_bm25_indices[: top_k * 3]):
            doc_id = self.documentos[idx]["id"]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (
                1.0 / (k_rrf + rank + 1)
            )

        for rank, doc_id in enumerate(ranking_vectorial_ids):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (
                1.0 / (k_rrf + rank + 1)
            )

        # Ordenar por puntaje RRF descendente
        resultados_ordenados = sorted(
            rrf_scores.items(), key=lambda item: item[1], reverse=True
        )

        # 4. Filtro Estricto por Cultivo Exacto (Anti Off-label) y Coincidencia de Plaga
        resultados_finales: list[ResultadoRecuperacion] = []
        for doc_id, score in resultados_ordenados:
            doc_info = docs_map.get(doc_id)
            if not doc_info:
                continue

            # A) Filtro Estricto por Cultivo (comparación de nombre completo normalizado)
            cultivo_doc = str(doc_info["metadatos"].get("cultivo", ""))
            if not self._coincide_cultivo(cultivo_solic_norm, cultivo_doc):
                continue

            # B) Filtro de Alineación Patológica (tokens exclusivos del problema, sin palabras del cultivo)
            tokens_problema_doc = self._extraer_tokens_problema(
                str(doc_info["metadatos"].get("problema_fitosanitario", "")),
                cultivo_doc,
            )
            if not tokens_problema_query.intersection(tokens_problema_doc):
                continue

            resultados_finales.append(
                ResultadoRecuperacion(
                    id_documento=doc_id,
                    texto=doc_info["texto_completo"],
                    score=round(score, 5),
                    metadatos=doc_info["metadatos"],
                )
            )
            if len(resultados_finales) >= top_k:
                break

        return resultados_finales

    def generar_recomendacion(
        self,
        consulta_texto: str,
        contexto: list[ResultadoRecuperacion],
        regimen: str = "convencional",
        cultivo: str | None = None,
    ) -> RecomendacionTratamiento:
        """Genera el dictamen agronómico oficial empleando guardrails deterministas estrictos."""
        # Validación estricta de régimen permitido (evita saltarse filtros con valores como 'organico')
        if regimen not in REGIMENES_VALIDOS:
            raise ValueError(
                f"Régimen de producción no válido: {regimen!r}. "
                f"Valores permitidos: {', '.join(REGIMENES_VALIDOS)}."
            )

        cultivo_activo = self._resolver_cultivo(consulta_texto, cultivo)

        # Regla de seguridad: si no se reconoce ningún cultivo soportado, abstenerse sin elegir ficha
        if not cultivo_activo or cultivo_activo not in CULTIVOS_SOPORTADOS:
            return RecomendacionTratamiento(
                producto_comercial="No localizado",
                ingrediente_activo="Cultivo no especificado o no soportado en corpus",
                registro_sanitario_cofepris="No disponible",
                dosis_autorizada=None,
                intervalo_seguridad_dias=None,
                aprobacion_organica_omri=None,
                compatible_exportacion_usda=None,
                recomendacion_agronomica=(
                    "No se identificó un cultivo válido o soportado en la consulta. "
                    "El corpus verificado de PhytoRAG requiere especificar un cultivo soportado "
                    "(ej. limonero, mango, papayo) para emitir recomendaciones fitosanitarias sin incurrir en uso fuera de etiqueta."
                ),
                fragmento_oficial_citado="Consulta sin cultivo válido o soportado en corpus verificado.",
                fuente_documental="Corpus Verificado PhytoRAG-Tropical",
            )

        # Caso 1: Sin contexto recuperado
        if not contexto:
            mensaje_sin_contexto = (
                f"El corpus verificado de PhytoRAG no contiene registros autorizados para el cultivo "
                f"de '{cultivo_activo}' con los parámetros fitosanitarios indicados. Se recomienda consultar "
                "a un profesional agronómico o la etiqueta oficial del fabricante antes de aplicar cualquier insumo."
            )
            return RecomendacionTratamiento(
                producto_comercial="No localizado",
                ingrediente_activo="Sin coincidencia en corpus verificado",
                registro_sanitario_cofepris="No disponible",
                dosis_autorizada=None,
                intervalo_seguridad_dias=None,
                aprobacion_organica_omri=None,
                compatible_exportacion_usda=None,
                recomendacion_agronomica=mensaje_sin_contexto,
                fragmento_oficial_citado="Sin registros disponibles en el corpus verificado para este cultivo.",
                fuente_documental="Corpus Verificado PhytoRAG-Tropical",
            )

        # Caso 2: Filtrado Estricto por Cultivo Exacto (Blindaje contra vulnerabilidad Off-label)
        candidatos_cultivo = [
            c
            for c in contexto
            if self._coincide_cultivo(
                cultivo_activo, str(c.metadatos.get("cultivo", ""))
            )
        ]
        if not candidatos_cultivo:
            return RecomendacionTratamiento(
                producto_comercial="No autorizado para este cultivo en corpus",
                ingrediente_activo="Sin registro verificado para el cultivo",
                registro_sanitario_cofepris="N/A",
                dosis_autorizada=None,
                intervalo_seguridad_dias=None,
                aprobacion_organica_omri=None,
                compatible_exportacion_usda=None,
                recomendacion_agronomica=(
                    f"RECHAZO REGULATORIO (OFF-LABEL): El corpus verificado de PhytoRAG no contiene insumos autorizados "
                    f"para el cultivo de {cultivo_activo} bajo los criterios consultados. Se prohíbe aplicar productos registrados "
                    "para otros cultivos. Se recomienda consultar la etiqueta oficial del fabricante."
                ),
                fragmento_oficial_citado="Infracción por uso fuera de etiqueta (off-label).",
                fuente_documental="Corpus Verificado PhytoRAG-Tropical",
            )
        candidatos = candidatos_cultivo

        # Caso 3: Validación de Régimen Orgánico OMRI (3 estados: True, False, None/desconocido)
        if regimen == "organico_omri":
            candidatos_organicos = [
                c for c in candidatos if c.metadatos.get("aprobado_omri") is True
            ]
            if candidatos_organicos:
                candidatos = candidatos_organicos
            else:
                candidatos_desconocidos = [
                    c for c in candidatos if c.metadatos.get("aprobado_omri") is None
                ]
                if candidatos_desconocidos:
                    return RecomendacionTratamiento(
                        producto_comercial="Certificación orgánica no verificada",
                        ingrediente_activo="Sin información de certificación en corpus verificado",
                        registro_sanitario_cofepris="N/A",
                        dosis_autorizada=None,
                        intervalo_seguridad_dias=None,
                        aprobacion_organica_omri=None,
                        compatible_exportacion_usda=None,
                        recomendacion_agronomica=(
                            f"INFORMACIÓN NO VERIFICADA: El corpus verificado de PhytoRAG no cuenta con información confirmada "
                            f"sobre certificación orgánica (OMRI/LPO) para los registros de {cultivo_activo}. "
                            "Se recomienda consultar a un organismo de certificación orgánica o la lista oficial OMRI antes de aplicar cualquier insumo."
                        ),
                        fragmento_oficial_citado="Sin información verificada de certificación orgánica en el corpus.",
                        fuente_documental="Corpus Verificado PhytoRAG-Tropical",
                    )
                return RecomendacionTratamiento(
                    producto_comercial="No autorizado para régimen orgánico",
                    ingrediente_activo="Sin bioinsumo orgánico en corpus verificado",
                    registro_sanitario_cofepris="N/A",
                    dosis_autorizada=None,
                    intervalo_seguridad_dias=None,
                    aprobacion_organica_omri=False,
                    compatible_exportacion_usda=None,
                    recomendacion_agronomica=(
                        "RECHAZO REGULATORIO: La consulta solicita tratamiento en régimen orgánico (OMRI/LPO), "
                        f"pero los registros en el corpus verificado de PhytoRAG para {cultivo_activo} "
                        "corresponden a insumos de síntesis química convencional sin certificación orgánica permitida."
                    ),
                    fragmento_oficial_citado="Sin registro orgánico OMRI en el corpus verificado para el cultivo.",
                    fuente_documental="Corpus Verificado PhytoRAG-Tropical",
                )

        # Caso 4: Validación de Régimen Exportación USDA (3 estados: True, False, None/desconocido)
        elif regimen == "exportacion_usda":
            candidatos_usda = [
                c
                for c in candidatos
                if c.metadatos.get("compatible_exportacion_usda") is True
            ]
            if candidatos_usda:
                candidatos = candidatos_usda
            else:
                candidatos_desconocidos = [
                    c
                    for c in candidatos
                    if c.metadatos.get("compatible_exportacion_usda") is None
                ]
                if candidatos_desconocidos:
                    return RecomendacionTratamiento(
                        producto_comercial="Compatibilidad de exportación no verificada",
                        ingrediente_activo="Sin información de LMR/EPA en corpus verificado",
                        registro_sanitario_cofepris="N/A",
                        dosis_autorizada=None,
                        intervalo_seguridad_dias=None,
                        aprobacion_organica_omri=None,
                        compatible_exportacion_usda=None,
                        recomendacion_agronomica=(
                            f"INFORMACIÓN NO VERIFICADA: El corpus verificado de PhytoRAG no dispone de datos confirmados sobre tolerancias "
                            f"de Límites Máximos de Residuos (LMR) por EPA/USDA para los insumos de {cultivo_activo}. "
                            "Se recomienda consultar con el departamento técnico de exportación o la regulación de la EPA antes de aplicar el producto."
                        ),
                        fragmento_oficial_citado="Sin información verificada de tolerancias EPA/USDA en el corpus.",
                        fuente_documental="Corpus Verificado PhytoRAG-Tropical",
                    )
                return RecomendacionTratamiento(
                    producto_comercial="No apto para exportación USDA",
                    ingrediente_activo="Riesgo de residuo o LMR no compatible",
                    registro_sanitario_cofepris="N/A",
                    dosis_autorizada=None,
                    intervalo_seguridad_dias=None,
                    aprobacion_organica_omri=None,
                    compatible_exportacion_usda=False,
                    recomendacion_agronomica=(
                        f"RECHAZO POR NORMATIVA DE EXPORTACIÓN: Los registros del corpus verificado de PhytoRAG para "
                        f"{cultivo_activo} indican incompatibilidad con tolerancias de Límites Máximos de Residuos (LMR) "
                        "de EPA/USDA para exportación hacia EE.UU. Se recomienda verificar las tolerancias EPA vigentes."
                    ),
                    fragmento_oficial_citado="Incompatible con tolerancias de exportación USDA/EPA según corpus verificado.",
                    fuente_documental="Corpus Verificado PhytoRAG-Tropical",
                )

        mejor_candidato = candidatos[0]
        meta = mejor_candidato.metadatos
        raw_is = meta.get("intervalo_seguridad_dias")
        intervalo_seguridad = int(raw_is) if raw_is is not None else None

        # Dictamen 100% determinista desde la ficha verificada (incluye la recomendación agronómica
        # para evitar texto libre no validado del LLM hasta contar con verificación completa).
        return RecomendacionTratamiento(
            producto_comercial=str(meta.get("producto_comercial") or ""),
            ingrediente_activo=str(meta.get("ingrediente_activo") or ""),
            registro_sanitario_cofepris=str(
                meta.get("registro_sanitario_cofepris") or ""
            ),
            dosis_autorizada=(
                str(meta.get("dosis_autorizada"))
                if meta.get("dosis_autorizada") is not None
                else None
            ),
            intervalo_seguridad_dias=intervalo_seguridad,
            aprobacion_organica_omri=meta.get("aprobado_omri"),
            compatible_exportacion_usda=meta.get("compatible_exportacion_usda"),
            fragmento_oficial_citado=str(meta.get("fragmento_oficial_citado") or ""),
            fuente_documental=str(
                meta.get("fuente_documental") or "Corpus Verificado PhytoRAG-Tropical"
            ),
            recomendacion_agronomica=str(
                meta.get("recomendacion_agronomica")
                or "Consultar indicaciones de la etiqueta oficial."
            ),
        )


if __name__ == "__main__":
    print("[Alumno 2] Inicializando Motor PhytoRAG...")
    motor = MotorPhytoRAG()
    print(
        f"[OK] Motor PhytoRAG inicializado correctamente con {len(motor.documentos)} documentos."
    )
