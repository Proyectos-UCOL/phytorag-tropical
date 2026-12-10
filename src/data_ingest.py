"""
PhytoRAG-Tropical: Módulo de Ingesta, Limpieza y Chunking de Documentos
Responsable: Ricardo Mercado López (Data & Corpus Lead - Issue #1)
Director: Dr. Carlos Flores | Facultad de Telemática — Universidad de Colima
"""

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import unicodedata
import zipfile
from base64 import b64decode
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import pypdf
import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, Field, field_validator, model_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_EVIDENCE = PROJECT_ROOT / "data" / "evidencia"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
DATA_APPROVALS = PROJECT_ROOT / "data" / "aprobaciones"
AUTHORIZED_REVIEWERS_FILE = DATA_APPROVALS / "revisores_autorizados.json"
REVIEWER_PUBLIC_KEYS_ENV = "PHYTORAG_REVIEWER_PUBLIC_KEYS"
EXALT_LABEL = "Exalt_etiqueta_web_rev_2025.pdf"
COFEPRIS_EXALT_EVIDENCE = "Consulta_COFEPRIS_Exalt.png"
EXALT_CORTEVA_TECHNICAL_SHEET = "Exalt_ficha_tecnica_Corteva_Mex_2026.pdf"
EXALT_CORTEVA_TECHNICAL_SHEET_URL = (
    "https://www.corteva.com/content/dam/dpagco/corteva/la/mesoandean/mx/es/"
    "files/2026/ficha-tecnica/F.T.%20Exalt%20Méx.%202026.pdf"
)
EXALT_CORTEVA_TECHNICAL_SHEET_SHA256 = (
    "e651250baf6f1e6f56eb1a21069e809c9529e3487cf13d444f8ceb9b9c524b01"
)
PUBLIC_SOURCE_DEFINITIONS = {
    "DF-label-Exalt.pdf": {
        "url": (
            "https://www.corteva.com/content/dam/dpagco/"
            "corteva/la/mx/es/products/files/DF-label-Exalt.pdf"
        ),
        "sha256": "07a02254e53fdd29d21de753080d9ae50cda7703cd3f3f04daa5d60a827b11ef",
    },
    "fichatecnica-engeo_247_sc.pdf": {
        "url": (
            "https://www.syngenta.com.mx/sites/g/files/"
            "kgtney1381/files/media/document/2022/07/28/"
            "fichatecnica-engeo_247_sc.pdf"
        ),
        "sha256": "9071c81071262cfc8d95eb9c69f1c887771b78790690990f117a1d313a0f0cbe",
    },
    "Exalt_etiqueta_web_rev_2025.pdf": {
        "url": (
            "https://www.corteva.mx/content/dam/dpagco/corteva/la/"
            "mesoandean/mx/es/files/2026/etiqueta-web/"
            "EXALT%20-%20MEX%20-%20ETIQUETA%20WEB%20-%202025.pdf"
        ),
        "sha256": "917258e03aaae9a0164aee6b77bf9606cf2f36a28eaa33ff2be3ccaad4b6c11d",
    },
    EXALT_CORTEVA_TECHNICAL_SHEET: {
        "url": EXALT_CORTEVA_TECHNICAL_SHEET_URL,
        "sha256": EXALT_CORTEVA_TECHNICAL_SHEET_SHA256,
    },
}
EXALT_DOCUMENTARY_SEARCH_REPORT = "busqueda_documental_exalt.json"
EXALT_DOCUMENTARY_SEARCH_DATE = "2026-10-09"
EXALT_COFEPRIS_CAPTURE_DATE = "2026-10-01"
COFEPRIS_EXALT_SEARCH_URL = (
    "https://siipris03.cofepris.gob.mx/Resoluciones/Consultas/ConWebRegPlaguicida.asp"
)
EXALT_AGENT_REVIEWER = "GitHub Copilot coding agent"
EXALT_AGENT_REVIEWED_AT = "2026-10-08T23:44:14-06:00"
EXALT_REVIEW_REPORT = "revision_documental_exalt.json"
EXALT_REVIEWED_SOURCE_HASHES = {
    EXALT_LABEL: "917258e03aaae9a0164aee6b77bf9606cf2f36a28eaa33ff2be3ccaad4b6c11d",
    COFEPRIS_EXALT_EVIDENCE: "8cd075a2dbe5028c92928269a224a85153cbf08b006a1facaa0c54df427dd847",
}
PACKAGE_RAW_FILES = (
    "Consulta_COFEPRIS_Engeo.pdf",
    "Consulta_COFEPRIS_Engeo_RSCO-MEZC-1101D-301-064-022_2026-10-09.html",
    "Consulta_COFEPRIS_Exalt_RSCO-INAC-0103X-301-064-006_2026-10-09.html",
    "DF-label-Exalt.pdf",
    "DOF_2013-10-29_Lineamientos_Operacion_Organica_SIDOF.doc",
    "DOF_2013-10-29_Lineamientos_Operacion_Organica_SIDOF.html",
    "DOF_2013-10-29_Lineamientos_Operacion_Organica_SIDOF_texto.html",
    "DOF_2020-06-08_Lineamientos_Operacion_Organica_SIDOF.doc",
    "DOF_2020-06-08_Lineamientos_Operacion_Organica_SIDOF.html",
    "DOF_2020-06-08_Lineamientos_Operacion_Organica_SIDOF_texto.html",
    "DOF_2023-05-02_Anexo1_Lista_Nacional_SIDOF.doc",
    "DOF_2023-05-02_Anexo1_Lista_Nacional_SIDOF.html",
    "Exalt_etiqueta_web_rev_2025.pdf",
    "Exalt_ficha_tecnica_Corteva_Mex_2026.pdf",
    "Ficha_Tecnica_Diaphorina_citri_SENASICA.pdf",
    "fichatecnica-engeo_247_sc.pdf",
    "LPO_Ley_de_Productos_Organicos_texto_vigente.pdf",
    "LPO_Reglamento_de_la_Ley_de_Productos_Organicos_texto_vigente.pdf",
    "OMRI_Canada_Products_List_COR_2026-10-08.pdf",
    "OMRI_Products_List_NOP_EN_2026-10-08.pdf",
    "README.md",
)
PACKAGE_PROCESSED_FILES = (
    "busqueda_documental_exalt.json",
    "chunks_candidatos_revision.json",
    "chunks_corpus.json",
    "corpus_motor_rag.json",
    "documentos_productos_pendientes.json",
    "registros_pendientes_revision.json",
    "revision_documental_exalt.json",
    "vademecum_fitosanitario.json",
)

EXALT_COMBINACIONES = (
    {
        "id": "FICH-EXALT-LIMONERO-DIAPHORINA-001",
        "cultivo": "Limonero",
        "problema_fitosanitario": "Diaphorina citri",
        "pagina": 4,
        "inicio": "Limonero, Lima, Naranjo",
        "fin": "Minador de la hoja",
        "fin_evidencia": "buena cobertura del follaje.",
        "dosis_minima": 400.0,
        "dosis_maxima": 600.0,
        "dosis_texto": "400 - 600",
        "marcador_grupo_cultivos": "(1)",
    },
    {
        "id": "FICH-EXALT-MANGO-TRIPS-001",
        "cultivo": "Mango",
        "problema_fitosanitario": "Trips de las flores (Frankliniella occidentalis)",
        "pagina": 5,
        "inicio": "Mango \n(1)",
        "fin": "Papayo \n(1)",
        "fin_evidencia": "600 L de agua/ha.",
        "dosis_minima": 400.0,
        "dosis_maxima": 600.0,
        "dosis_texto": "400-600",
        "marcador_grupo_cultivos": "(1)",
    },
    {
        "id": "FICH-EXALT-PAPAYO-SPODOPTERA-001",
        "cultivo": "Papayo",
        "problema_fitosanitario": "Gusano soldado (Spodoptera exigua)",
        "pagina": 5,
        "inicio": "Papayo \n(1)",
        "fin": "450-550 L de agua/ha.",
        "fin_evidencia": "450-550 L de agua/ha.",
        "dosis_minima": 200.0,
        "dosis_maxima": 300.0,
        "dosis_texto": "200 - 300",
        "marcador_grupo_cultivos": "(1)",
    },
)

EXALT_EVIDENCE_FIELDS = {
    "producto_comercial",
    "ingrediente_activo",
    "registro_cofepris",
    "titular",
    "cultivo",
    "problema_fitosanitario",
    "dosis",
    "unidad_dosis",
    "marcador_grupo_cultivos",
    "is_dias",
    "periodo_reingreso_horas",
    "vigencia_registro",
    "fecha_consulta_cofepris",
    "restricciones_proteccion_personal",
    "restricciones_abejas_floracion",
    "restricciones_mezclas",
    "aprobado_omri",
    "compatibilidad_exportacion",
    "nombre_cientifico_cultivo",
    "limitacion_documental",
    "etiqueta_oficial_verificada",
}

URL_OFICIAL_SENASICA_DIAPHORINA = (
    "https://www.gob.mx/cms/uploads/attachment/file/147556/"
    "Ficha_T_cnica_Diaphorina_citri.pdf"
)


# ==============================================================================
# 1. Esquemas Pydantic y Contratos de Datos (Issue #1)
# ==============================================================================


class TipoInsumo(str, Enum):
    """Categoría agronómica del insumo fitosanitario."""

    QUIMICO_CONVENCIONAL = "Químico Convencional"
    BIOLOGICO_ORGANICO = "Biológico / Orgánico"
    BIORRACIONAL = "Biorracional"
    FERTILIZANTE_FOLIAR = "Fertilizante Foliar"


class FuenteNormativa(str, Enum):
    """Entidad o marco regulatorio de validez oficial."""

    COFEPRIS = "COFEPRIS"
    SENASICA = "SENASICA"
    OMRI = "OMRI"
    LPO = "LPO"
    EPA_USDA = "EPA / USDA"


class TrazabilidadFuente(BaseModel):
    """Metadatos de trazabilidad y auditoría de la fuente primaria."""

    documento_o_url: str = Field(
        ...,
        description="Nombre del archivo local o URL pública oficial consultada",
    )
    ubicacion_fuente: str = Field(
        ...,
        description="Página, sección, tabla o fila exacta de donde proviene la información",
    )
    fecha_consulta: str | None = Field(
        default=None,
        description="Fecha documentada de consulta, si se conoce (YYYY-MM-DD)",
    )
    sha256: str | None = Field(
        default=None, description="Hash SHA-256 del archivo de evidencia revisado"
    )


class DosisEspecificacion(BaseModel):
    """Especificación numérica de dosis con validación de positividad y rango."""

    minima: float | None = Field(
        default=None,
        gt=0,
        description="Dosis mínima transcrita. Debe ser > 0 cuando existe.",
    )
    maxima: float = Field(
        ...,
        gt=0,
        description="Dosis máxima transcrita. Obligatoria y mayor a 0.",
    )
    unidad: str = Field(
        ...,
        description="Unidad de medida estandarizada (ej: L/ha, kg/ha, mL/100L)",
    )
    texto_etiqueta: str = Field(
        ...,
        description="Texto exacto de la dosis tal como figura en el documento o etiqueta",
    )

    @field_validator("unidad")
    @classmethod
    def validar_unidad(cls, v: str) -> str:
        unidades_validas = {
            "L/ha",
            "kg/ha",
            "mL/100L",
            "g/100L",
            "mL/L",
            "g/L",
            "L/100L",
            "mL/ha",
        }
        if v not in unidades_validas:
            raise ValueError(
                f"Unidad '{v}' no estandarizada. Permitidas: {unidades_validas}"
            )
        return v

    @model_validator(mode="after")
    def validar_rango_dosis(self) -> "DosisEspecificacion":
        if self.minima is not None and self.minima > self.maxima:
            raise ValueError(
                f"La dosis mínima ({self.minima}) no puede ser mayor que la máxima ({self.maxima})"
            )
        return self


class CitaEvidencia(BaseModel):
    """Referencia verificable a un fragmento PDF o a una inspección visual."""

    archivo: str
    sha256: str | None
    ubicacion: str
    fragmento: str
    metodo_verificacion: Literal[
        "extraccion_textual_pdf",
        "extraccion_textual_html",
        "inspeccion_visual_asistida_por_agente",
    ]
    alcance: str
    no_verificado_por_ocr: bool = False


class EvidenciaCampo(BaseModel):
    """Valor de un campo, su estado epistemológico y las citas que lo respaldan."""

    valor: str | int | float | bool | None
    estado: Literal[
        "respaldado_en_fuente",
        "respaldado_solo_en_documento_ilustrativo",
        "interpretado_desde_marcador_ilustrativo",
        "desconocido",
        "limitacion_critica",
    ]
    citas: list[CitaEvidencia] = Field(default_factory=list)
    motivo: str | None = None


class RegistroAprobacionHumana(BaseModel):
    """Registro firmado de una aprobación humana explícita."""

    id_registro: str
    aprobado_por: str
    fecha_aprobacion: date
    sha256_documento_revisado: str
    sha256_ficha_aprobada: str
    firma_ed25519: str

    @field_validator("firma_ed25519")
    @classmethod
    def validar_formato_firma(cls, firma: str) -> str:
        try:
            firma_decodificada = b64decode(firma, validate=True)
        except ValueError as error:
            raise ValueError(
                "La firma Ed25519 debe estar codificada en Base64."
            ) from error
        if len(firma_decodificada) != 64:
            raise ValueError("La firma Ed25519 debe contener 64 bytes.")
        return firma


class FichaFitosanitaria(BaseModel):
    """Ficha fitosanitaria con trazabilidad estricta y campos canónicos del Issue #1."""

    id_registro: str = Field(
        ..., description="Identificador único del registro fitosanitario"
    )
    cultivo: str = Field(
        ..., description="Cultivo agrícola (nombre común y/o científico)"
    )
    problema_fitosanitario: str = Field(
        ..., description="Plaga, enfermedad o maleza objetivo"
    )
    ingrediente_activo: str | None = Field(
        default=None,
        description="Ingrediente activo. None si no está especificado en la fuente.",
    )
    producto_comercial: str | None = Field(
        default=None,
        description="Nombre comercial del insumo. None si es un reporte genérico.",
    )
    registro_cofepris: str | None = Field(
        default=None,
        description="Número de registro oficial COFEPRIS (ej: RSCO-...). None si no está registrado o es desconocido.",
    )
    fuentes_adicionales: list[TrazabilidadFuente] = Field(
        default_factory=list,
        description="Evidencias complementarias de la revisión documental.",
    )
    dosis: DosisEspecificacion | None = Field(
        default=None,
        description="Especificación cuantitativa de la dosis. None si la fuente no proporciona valores numéricos.",
    )
    is_dias: int | None = Field(
        default=None,
        ge=0,
        description="Intervalo de seguridad en días antes de cosecha. None si es desconocido.",
    )
    aprobado_omri: bool | None = Field(
        default=None,
        description="True si está certificado OMRI, False si explícitamente no lo está, None si no se ha evaluado o es desconocido.",
    )
    periodo_reingreso_horas: int | None = Field(
        default=None,
        ge=0,
        description="Horas de espera antes de reingresar al lote tratado. None si la fuente no lo especifica.",
    )
    trazabilidad: TrazabilidadFuente = Field(
        ..., description="Datos de trazabilidad y auditoría de la fuente"
    )
    texto_fragmento: str | None = Field(
        default=None,
        description="Fragmento de texto estructurado para embedding y recuperación",
    )
    observaciones: str | None = Field(
        default=None,
        description="Notas de manejo, restricciones o justificación de campos faltantes",
    )
    evidencia_documental: dict[str, EvidenciaCampo] = Field(
        default_factory=dict,
        description=(
            "Evidencia por campo con fuente, ubicación, fragmento literal y hash."
        ),
    )
    estado_revision_documental: str = Field(
        default="PENDIENTE_REVISION",
        description="Estado y limitaciones de la revisión documental.",
    )

    revision_documental_aprobada: bool = Field(
        default=False,
        strict=True,
        description=(
            "Indica si la revisión documental fue aprobada y respaldada "
            "con evidencia. No se deduce de tener los campos completos"
        ),
    )

    def esta_completa_para_recomendacion(self) -> bool:
        """Exige campos completos y aprobación documental explícita."""
        return (
            self.revision_documental_aprobada
            and bool(self.cultivo.strip())
            and bool(self.problema_fitosanitario.strip())
            and bool((self.producto_comercial or "").strip())
            and bool((self.ingrediente_activo or "").strip())
            and bool((self.registro_cofepris or "").strip())
            and self.dosis is not None
            and self.is_dias is not None
            and bool((self.texto_fragmento or "").strip())
        )

    def campos_faltantes(self) -> list[str]:
        """Lista de los datos ausentes; la aprobación se registra por separado."""
        faltantes: list[str] = []

        campos_texto = (
            "cultivo",
            "problema_fitosanitario",
            "producto_comercial",
            "ingrediente_activo",
            "registro_cofepris",
            "texto_fragmento",
        )
        for nombre in campos_texto:
            valor = getattr(self, nombre, None)
            if not valor or not valor.strip():
                faltantes.append(nombre)

        if self.dosis is None:
            faltantes.append("dosis")
        if self.is_dias is None:
            faltantes.append("is_dias")

        return faltantes


class ChunkCorpus(BaseModel):
    """Estructura de documento lista para indexación en ChromaDB y BM25."""

    id_documento: str
    texto: str
    metadatos: dict[str, Any]


def hash_sha256(ruta: Path) -> str | None:
    """Calcula el hash SHA-256 de un archivo existente."""
    if not ruta.is_file():
        return None

    digest = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
            digest.update(bloque)
    return digest.hexdigest()


def cargar_revisores_autorizados() -> set[str]:
    """Carga los nombres autorizados desde el registro versionado del proyecto."""
    try:
        contenido = json.loads(AUTHORIZED_REVIEWERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError(
            f"No se pudo leer la lista de revisores autorizados: "
            f"{AUTHORIZED_REVIEWERS_FILE}"
        ) from error

    revisores = contenido.get("revisores")
    if not isinstance(revisores, list) or not all(
        isinstance(revisor, str) and revisor.strip() for revisor in revisores
    ):
        raise RuntimeError(
            "La lista de revisores autorizados debe contener "
            "el arreglo no vacío 'revisores' con nombres."
        )
    return {revisor.strip() for revisor in revisores}


def serializar_payload_aprobacion_humana(
    aprobacion: RegistroAprobacionHumana,
) -> bytes:
    """Devuelve el mensaje canónico firmado por el revisor autorizado."""
    datos = {
        "protocolo": "phytorag-human-review-ed25519-v2",
        "id_registro": aprobacion.id_registro,
        "aprobado_por": aprobacion.aprobado_por,
        "fecha_aprobacion": aprobacion.fecha_aprobacion.isoformat(),
        "sha256_documento_revisado": aprobacion.sha256_documento_revisado,
        "sha256_ficha_aprobada": aprobacion.sha256_ficha_aprobada,
    }
    return json.dumps(
        datos,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _cargar_claves_publicas_revisores() -> dict[str, Ed25519PublicKey]:
    """Carga claves Ed25519 públicas desde configuración externa al repositorio."""
    valor = os.environ.get(REVIEWER_PUBLIC_KEYS_ENV)
    if not valor:
        return {}
    try:
        claves_configuradas = json.loads(valor)
    except ValueError as error:
        raise RuntimeError(
            f"{REVIEWER_PUBLIC_KEYS_ENV} debe contener un objeto JSON."
        ) from error
    if not isinstance(claves_configuradas, dict) or not all(
        isinstance(nombre, str) and isinstance(clave, str)
        for nombre, clave in claves_configuradas.items()
    ):
        raise RuntimeError(
            f"{REVIEWER_PUBLIC_KEYS_ENV} debe mapear nombres a claves Base64."
        )

    claves: dict[str, Ed25519PublicKey] = {}
    for nombre, clave_base64 in claves_configuradas.items():
        try:
            clave_bytes = b64decode(clave_base64, validate=True)
            if len(clave_bytes) != 32:
                raise ValueError("la clave debe contener 32 bytes")
            claves[nombre] = Ed25519PublicKey.from_public_bytes(clave_bytes)
        except ValueError as error:
            raise RuntimeError(
                f"La clave pública Ed25519 configurada para {nombre!r} no es válida."
            ) from error
    return claves


def _validar_firma_aprobacion_humana(
    aprobacion: RegistroAprobacionHumana,
) -> tuple[bool, str]:
    """Valida la identidad autorizada y la firma sobre el payload canónico."""
    if aprobacion.aprobado_por not in cargar_revisores_autorizados():
        return False, "El revisor no está en la lista de revisores autorizados."
    clave_publica = _cargar_claves_publicas_revisores().get(aprobacion.aprobado_por)
    if clave_publica is None:
        return (
            False,
            "No hay una clave pública Ed25519 configurada para el revisor autorizado.",
        )
    try:
        firma = b64decode(aprobacion.firma_ed25519, validate=True)
        clave_publica.verify(firma, serializar_payload_aprobacion_humana(aprobacion))
    except (InvalidSignature, ValueError):
        return False, "La firma Ed25519 de la aprobación humana no es válida."
    return True, "Firma Ed25519 válida."


def _validar_aprobacion_humana(
    ficha: "FichaFitosanitaria",
    directorio: Path | None = None,
) -> tuple[RegistroAprobacionHumana | None, str]:
    ruta_aprobacion = (directorio or DATA_APPROVALS) / f"{ficha.id_registro}.json"
    if not ruta_aprobacion.is_file():
        return None, f"No existe el registro de aprobación humana: {ruta_aprobacion}"

    try:
        aprobacion = RegistroAprobacionHumana.model_validate(
            json.loads(ruta_aprobacion.read_text(encoding="utf-8"))
        )
    except (OSError, ValueError) as error:
        return None, f"Registro de aprobación humana inválido: {error}"

    if aprobacion.id_registro != ficha.id_registro:
        return None, "El identificador de ficha firmado no coincide con el registro."

    documento = Path(ficha.trazabilidad.documento_o_url)
    if not documento.is_absolute():
        documento = PROJECT_ROOT / documento
    hash_actual = hash_sha256(documento)
    if hash_actual is None:
        return None, f"No existe el documento revisado: {documento}"
    if aprobacion.sha256_documento_revisado != hash_actual:
        return None, (
            "El hash del documento aprobado no coincide con la fuente actual: "
            f"{documento}"
        )
    if aprobacion.sha256_ficha_aprobada != hash_sha256_ficha_aprobada(ficha):
        return None, (
            "El hash de la ficha aprobada no coincide con el contenido actual "
            "que se exportaría al corpus."
        )
    firma_valida, motivo_firma = _validar_firma_aprobacion_humana(aprobacion)
    if not firma_valida:
        return None, motivo_firma
    return aprobacion, "Aprobación humana válida."


def validar_aprobacion_humana(
    ficha: "FichaFitosanitaria",
    directorio: Path | None = None,
) -> tuple[bool, str]:
    """Valida la aprobación versionada y su correspondencia con el documento actual."""
    aprobacion, motivo = _validar_aprobacion_humana(ficha, directorio)
    return aprobacion is not None, motivo


def normalizar_fragmento_evidencia(texto: str) -> str:
    """Normaliza acentos, espacios y puntuación para cotejar fragmentos de texto."""
    sin_diacriticos = "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(caracter)
    )
    return re.sub(r"[\W_]+", " ", sin_diacriticos).strip()


def _contiene_fragmento_evidencia(texto: str, fragmento: str) -> bool:
    texto_normalizado = normalizar_fragmento_evidencia(texto)
    fragmento_normalizado = normalizar_fragmento_evidencia(fragmento)
    return bool(fragmento_normalizado) and (
        f" {fragmento_normalizado} " in f" {texto_normalizado} "
    )


def _aprobacion_humana_vinculada(
    aprobacion: RegistroAprobacionHumana | None,
    hash_documento: str,
    ficha: "FichaFitosanitaria | None" = None,
) -> bool:
    if (
        aprobacion is None
        or ficha is None
        or aprobacion.sha256_documento_revisado != hash_documento
        or aprobacion.sha256_ficha_aprobada != hash_sha256_ficha_aprobada(ficha)
    ):
        return False
    firma_valida, _ = _validar_firma_aprobacion_humana(aprobacion)
    return firma_valida


def _cargar_fuente_cita(
    cita: CitaEvidencia,
    cache: dict[
        tuple[str, str],
        tuple[str | None, dict[int, str] | None, str | None],
    ],
) -> tuple[str | None, dict[int, str] | None, str | None]:
    """Carga una fuente local y extrae sus páginas una sola vez por validación."""
    nombre = cita.archivo
    if not nombre or Path(nombre).name != nombre or nombre in {".", ".."}:
        return None, None, "La ruta de la cita debe ser un nombre de archivo local."

    if cita.metodo_verificacion == "extraccion_textual_pdf":
        ruta = DATA_RAW / nombre
    elif cita.metodo_verificacion == "inspeccion_visual_asistida_por_agente":
        ruta = DATA_EVIDENCE / nombre
    else:
        ruta = DATA_RAW / nombre

    clave = (cita.metodo_verificacion, nombre)
    if clave in cache:
        return cache[clave]

    hash_actual = hash_sha256(ruta)
    paginas: dict[int, str] | None = None
    error_lectura: str | None = None
    if hash_actual is not None and cita.metodo_verificacion == "extraccion_textual_pdf":
        try:
            lector = pypdf.PdfReader(str(ruta))
            if lector.is_encrypted:
                error_lectura = "El PDF está cifrado y no se puede extraer su texto."
            else:
                paginas = {
                    numero: pagina.extract_text() or ""
                    for numero, pagina in enumerate(lector.pages, start=1)
                }
        except (
            OSError,
            ValueError,
            pypdf.errors.PdfReadError,
            pypdf.errors.FileNotDecryptedError,
        ) as error:
            error_lectura = f"No se pudo leer el PDF: {error}"
    elif (
        hash_actual is not None
        and cita.metodo_verificacion == "extraccion_textual_html"
    ):
        try:
            texto = ruta.read_text(encoding="utf-8")
            paginas = {1: texto}
        except (OSError, UnicodeError) as error:
            error_lectura = f"No se pudo leer la fuente HTML: {error}"

    resultado = (hash_actual, paginas, error_lectura)
    cache[clave] = resultado
    return resultado


def _validar_cita_fuente(
    cita: CitaEvidencia,
    aprobacion: RegistroAprobacionHumana | None,
    cache: dict[
        tuple[str, str],
        tuple[str | None, dict[int, str] | None, str | None],
    ],
    ficha: "FichaFitosanitaria | None" = None,
) -> tuple[bool, str, str | None]:
    hash_actual, paginas, error_lectura = _cargar_fuente_cita(cita, cache)
    if hash_actual is None:
        return False, f"No existe el archivo citado: {cita.archivo}.", None
    if not cita.sha256 or cita.sha256 != hash_actual:
        return (
            False,
            f"El SHA-256 de {cita.archivo} no coincide con el archivo actual.",
            hash_actual,
        )
    if error_lectura is not None:
        return False, error_lectura, hash_actual

    if cita.metodo_verificacion == "extraccion_textual_pdf":
        coincidencia = re.fullmatch(
            r"\s*Página\s+(\d+)\s*", cita.ubicacion, re.IGNORECASE
        )
        if coincidencia is None:
            return False, "La cita PDF debe indicar una página exacta.", hash_actual
        pagina = int(coincidencia.group(1))
        texto_pagina = (paginas or {}).get(pagina, "")
        if not texto_pagina.strip():
            if _aprobacion_humana_vinculada(aprobacion, hash_actual, ficha):
                return (
                    True,
                    "PDF sin texto; revisión humana vinculada al hash exacto.",
                    hash_actual,
                )
            return (
                False,
                f"El PDF citado no contiene texto extraíble en la página {pagina}.",
                hash_actual,
            )
        if not _contiene_fragmento_evidencia(texto_pagina, cita.fragmento):
            return (
                False,
                f"El fragmento no aparece en la página {pagina} del PDF.",
                hash_actual,
            )
    elif cita.metodo_verificacion == "extraccion_textual_html":
        texto = (paginas or {}).get(1, "")
        if not _contiene_fragmento_evidencia(texto, cita.fragmento):
            return False, "El fragmento no aparece en el HTML citado.", hash_actual
    elif not cita.no_verificado_por_ocr:
        return (
            False,
            "La cita visual debe indicar que no se verificó mediante OCR.",
            hash_actual,
        )

    return True, "Cita verificada contra su archivo local.", hash_actual


def _valor_campo_respaldado_por_citas(nombre: str, campo: EvidenciaCampo) -> bool:
    if campo.valor is None:
        return True
    if nombre == "producto_comercial":
        return isinstance(campo.valor, str) and any(
            _contiene_fragmento_evidencia(cita.fragmento, campo.valor)
            for cita in campo.citas
        )
    if nombre == "is_dias":
        if not isinstance(campo.valor, (int, float)) or isinstance(campo.valor, bool):
            return False
        return any(
            _contiene_fragmento_evidencia(cita.fragmento, f"{campo.valor} día")
            or _contiene_fragmento_evidencia(cita.fragmento, f"{campo.valor} días")
            for cita in campo.citas
        )
    return True


def cita_pdf(
    paginas: dict[int, str],
    numero_pagina: int,
    inicio: str,
    fin: str,
    sha256: str | None,
    alcance: str,
    archivo: str = EXALT_LABEL,
) -> CitaEvidencia:
    """Extrae y valida una cita literal de una página concreta del PDF."""
    texto = paginas.get(numero_pagina, "")
    indice_inicio = texto.find(inicio)
    if indice_inicio < 0:
        raise ValueError(
            f"No se encontró evidencia PDF en página {numero_pagina}: {inicio!r}"
        )
    indice_fin = texto.find(fin, indice_inicio + len(inicio))
    if indice_fin < 0:
        raise ValueError(
            f"No se encontró el final de evidencia PDF en página {numero_pagina}: "
            f"{fin!r}"
        )
    fragmento = texto[indice_inicio : indice_fin + len(fin)].strip()
    return CitaEvidencia(
        archivo=archivo,
        sha256=sha256,
        ubicacion=f"Página {numero_pagina}",
        fragmento=fragmento,
        metodo_verificacion="extraccion_textual_pdf",
        alcance=alcance,
    )


def construir_informe_busqueda_documental_exalt(
    paginas: dict[int, str] | None = None,
    sha256_actual: str | None = None,
) -> dict[str, Any]:
    """Registra corroboración del fabricante sin tratarla como etiqueta autorizada."""
    ruta_fuente = DATA_RAW / EXALT_CORTEVA_TECHNICAL_SHEET
    if paginas is None and ruta_fuente.is_file():
        lector = pypdf.PdfReader(str(ruta_fuente))
        paginas = {
            numero: pagina.extract_text() or ""
            for numero, pagina in enumerate(lector.pages, start=1)
        }
    if sha256_actual is None:
        sha256_actual = hash_sha256(ruta_fuente)

    fuente_verificada = (
        paginas is not None and sha256_actual == EXALT_CORTEVA_TECHNICAL_SHEET_SHA256
    )

    def cita(
        numero_pagina: int,
        inicio: str,
        fin: str,
        alcance: str,
    ) -> dict[str, Any]:
        if not fuente_verificada or paginas is None:
            return {}
        return cita_pdf(
            paginas,
            numero_pagina,
            inicio,
            fin,
            sha256_actual,
            alcance,
            archivo=EXALT_CORTEVA_TECHNICAL_SHEET,
        ).model_dump()

    cita_registro = cita(
        2,
        "Registro Sanitario:",
        "de plagas.",
        "La ficha técnica del fabricante imprime el mismo número de registro; "
        "esto no convierte la ficha en etiqueta autorizada.",
    )
    cita_concentracion = cita(
        2,
        "Ingredientes Activos:",
        "Ingredientes Inertes:",
        "Composición declarada en la ficha técnica; no especifica el tipo de formulación.",
    )
    cita_is = cita(
        5,
        "Intervalo de seguridad:",
        "(SL) Sin límite.",
        "Define el IS en días y explica el marcador; los valores por combinación "
        "proceden de la tabla de la ficha técnica.",
    )
    cita_reentrada = cita(
        5,
        "Periodo de reentrada a las áreas tratadas:",
        "4 horas.",
        "Periodo de reentrada declarado por el fabricante en la ficha técnica.",
    )
    inicios_filas = {
        "Limonero": (
            "Limonero, Lima, Naranjo",
            "cobertura del follaje.",
        ),
        "Mango": (
            "Mango",
            "600 L de agua/ha.",
        ),
        "Papayo": (
            "Papayo",
            "450-550 L de agua/ha.",
        ),
    }
    fichas = []
    for combinacion in EXALT_COMBINACIONES:
        inicio, fin = inicios_filas[combinacion["cultivo"]]
        cita_uso = cita(
            4,
            inicio,
            fin,
            "Fila de recomendaciones de uso de la ficha técnica de Corteva; "
            "respaldo del fabricante, no etiqueta autorizada.",
        )
        fichas.append(
            {
                "id_registro": combinacion["id"],
                "cultivo": combinacion["cultivo"],
                "plaga": combinacion["problema_fitosanitario"],
                "coincidencia_registro": {
                    "valor": "RSCO-INAC-0103X-301-064-006",
                    "resultado": (
                        "coincide en la ficha técnica"
                        if fuente_verificada
                        else "no verificado: fuente ausente o hash distinto"
                    ),
                    "citas": [cita_registro] if cita_registro else [],
                },
                "cultivo_y_plaga": {
                    "resultado": (
                        "figuran en la fila del fabricante"
                        if cita_uso
                        else "no verificado: fuente ausente o hash distinto"
                    ),
                    "citas": [cita_uso] if cita_uso else [],
                },
                "dosis": {
                    "valor": f"{combinacion['dosis_texto']} mL/ha",
                    "resultado": (
                        "figura en la ficha técnica del fabricante; no se valida "
                        "como uso autorizado"
                        if cita_uso
                        else "no verificado: fuente ausente o hash distinto"
                    ),
                    "citas": [cita_uso] if cita_uso else [],
                },
                "intervalo_seguridad": {
                    "valor": "1 día (marcador de grupo (1))",
                    "resultado": (
                        "marcador y leyenda de IS en días presentes en la ficha técnica; "
                        "no se valida como condición autorizada"
                        if cita_uso and cita_is
                        else "no verificado: fuente ausente o hash distinto"
                    ),
                    "citas": [c for c in (cita_uso, cita_is) if c],
                },
                "periodo_reentrada": {
                    "valor": "4 horas",
                    "resultado": (
                        "figura en la ficha técnica del fabricante"
                        if cita_reentrada
                        else "no verificado: fuente ausente o hash distinto"
                    ),
                    "citas": [cita_reentrada] if cita_reentrada else [],
                },
                "formulacion": {
                    "valor": None,
                    "resultado": "no confirmada en la ficha técnica consultada",
                    "limitacion": (
                        "El documento declara Jemvelva® active y 60 g de i.a./L, "
                        "pero no dice explícitamente suspensión concentrada. Esa "
                        "formulación solo aparece en documentos que se identifican "
                        "como ilustrativos."
                    ),
                    "citas": [cita_concentracion] if cita_concentracion else [],
                },
                "elegible_para_aprobacion_corpus": False,
            }
        )

    return {
        "tipo": "busqueda_documental_asistida_por_agente",
        "fecha_consulta": EXALT_DOCUMENTARY_SEARCH_DATE,
        "revisor": EXALT_AGENT_REVIEWER,
        "es_revisor_humano": False,
        "resultado": "RESPALDO_DE_FABRICANTE_PARCIAL; ETIQUETA_AUTORIZADA_NO_LOCALIZADA",
        "criterio_aprobacion_modificado": False,
        "aprobacion_corpus_elegible": False,
        "fuente_fabricante": {
            "titulo": "Ficha Técnica Exalt México",
            "url": EXALT_CORTEVA_TECHNICAL_SHEET_URL,
            "archivo_local": EXALT_CORTEVA_TECHNICAL_SHEET,
            "sha256_esperado": EXALT_CORTEVA_TECHNICAL_SHEET_SHA256,
            "sha256_actual": sha256_actual,
            "estado_hash": (
                "coincide_con_archivo_consultado"
                if fuente_verificada
                else "fuente_ausente_o_modificada_no_verificada"
            ),
            "paginas": len(paginas) if paginas is not None else None,
            "fecha_impresa_actualizacion": "Marzo 2025",
            "copyright_impreso": "2026 Corteva",
            "identidad_y_concentracion": {
                "resultado": (
                    "La ficha declara el registro RSCO-INAC-0103X-301-064-006 "
                    "y Jemvelva® active equivalente a 60 g i.a./L."
                    if fuente_verificada
                    else "No verificado: fuente ausente o hash distinto."
                ),
                "citas": [c for c in (cita_registro, cita_concentracion) if c],
            },
            "limitaciones": [
                "Es una ficha técnica del fabricante, no una etiqueta autorizada.",
                "La ficha no identifica explícitamente la formulación como suspensión concentrada.",
                (
                    "Su pie de página indica actualización Marzo 2025 aunque el PDF "
                    "está publicado en la ruta de ficha técnica 2026 y muestra "
                    "copyright 2026."
                ),
            ],
        },
        "otras_fuentes_oficiales_consultadas": [
            {
                "titulo": "Consulta de Registros Sanitarios de Plaguicidas (COFEPRIS)",
                "url": COFEPRIS_EXALT_SEARCH_URL,
                "alcance": (
                    "La consulta del registro confirma titular, ingrediente activo, "
                    "nombres comerciales, cultivos listados y vigencia 19/06/2028; "
                    "no expone la tabla de dosis, plagas por cultivo ni el IS."
                ),
                "copia_local": COFEPRIS_EXALT_EVIDENCE,
                "sha256": EXALT_REVIEWED_SOURCE_HASHES[COFEPRIS_EXALT_EVIDENCE],
            },
            {
                "titulo": "Página Exalt México de Corteva",
                "url": "https://www.corteva.com/mx/productos-y-soluciones/"
                "proteccion-de-cultivos/exalt.html",
                "alcance": (
                    "Publica la etiqueta web y la ficha técnica del producto; "
                    "la etiqueta web publicada se declara no real."
                ),
            },
        ],
        "otras_versiones_documentales": [
            {
                "archivo": "DF-label-Exalt.pdf",
                "sha256": "07a02254e53fdd29d21de753080d9ae50cda7703cd3f3f04daa5d60a827b11ef",
                "revision_impresa": "18/05/2018",
                "resultado": (
                    "También se declara ilustrativa y no etiqueta real; el titular "
                    "impreso es Dow AgroSciences, por lo que no resuelve la identidad "
                    "documental actual del registro."
                ),
            },
            {
                "archivo": EXALT_LABEL,
                "sha256": EXALT_REVIEWED_SOURCE_HASHES[EXALT_LABEL],
                "revision_impresa": "12/12/2025",
                "resultado": (
                    "Documento ilustrativo; no es una etiqueta real. No sirve como "
                    "confirmación de autorización."
                ),
            },
        ],
        "fichas": fichas,
        "faltantes_para_cerrar_bloqueo": [
            (
                "Copia íntegra de la etiqueta autorizada y vigente vinculada al "
                "registro RSCO-INAC-0103X-301-064-006."
            ),
            "Confirmación documental de la formulación exacta del producto del registro.",
            (
                "Página o folio de autorización que respalde cada cultivo/plaga, "
                "dosis, unidad, IS y leyendas de aplicación."
            ),
        ],
        "solicitud_documental_recomendada": {
            "a": [
                "CORTEVA MX, S. A. DE C.V., como titular mostrado en las fuentes consultadas.",
                (
                    "COFEPRIS, mediante solicitud formal de acceso a la información "
                    "si la etiqueta vigente no está disponible en la consulta pública."
                ),
            ],
            "pedir": (
                "Copia íntegra de la etiqueta autorizada y vigente asociada "
                "específicamente al registro RSCO-INAC-0103X-301-064-006 para Exalt, "
                "incluyendo formulación, composición/concentración, número de versión "
                "o fecha de autorización, y páginas que respalden Limonero–Diaphorina "
                "citri, Mango–Frankliniella occidentalis y Papayo–Spodoptera exigua, "
                "con sus dosis, unidades, intervalos entre aplicaciones, intervalos "
                "de seguridad y leyendas que definen sus marcadores."
            ),
            "estado": "recomendacion_documental; solicitud no enviada",
            "url_transparencia": "https://www.plataformadetransparencia.org.mx/",
        },
        "nota": (
            "La ficha del fabricante corrobora las combinaciones y valores transcritos, "
            "pero no es la etiqueta autorizada ni confirma explícitamente la formulación. "
            "Se conserva el bloqueo y no se indexa ninguna ficha."
        ),
    }


def cita_cofepris(
    fragmento: str,
    sha256: str | None,
    alcance: str,
) -> CitaEvidencia:
    """Registra una transcripción visual de la captura, no una lectura OCR."""
    return CitaEvidencia(
        archivo=COFEPRIS_EXALT_EVIDENCE,
        sha256=sha256,
        ubicacion="Captura: detalle del registro",
        fragmento=fragmento,
        metodo_verificacion="inspeccion_visual_asistida_por_agente",
        alcance=alcance,
        no_verificado_por_ocr=True,
    )


def campo_evidencia(
    valor: Any,
    citas: list[CitaEvidencia] | None = None,
    *,
    estado: str = "respaldado_en_fuente",
    motivo: str | None = None,
) -> EvidenciaCampo:
    """Representa respaldo o desconocimiento explícito de un campo."""
    return EvidenciaCampo(
        valor=valor,
        estado=estado,
        citas=citas or [],
        motivo=motivo,
    )


def serializar_evidencia_campos(
    evidencia: dict[str, EvidenciaCampo],
) -> dict[str, dict[str, Any]]:
    """Convierte evidencia Pydantic a tipos JSON serializables."""
    return {nombre: campo.model_dump() for nombre, campo in evidencia.items()}


def serializar_metadatos_ficha(ficha: FichaFitosanitaria) -> dict[str, Any]:
    """Serializa los campos canónicos de una ficha para sus chunks JSON."""
    dosis = ficha.dosis.model_dump() if ficha.dosis else None
    marcador_grupo = ficha.evidencia_documental.get("marcador_grupo_cultivos")
    return {
        "id_registro": ficha.id_registro,
        "cultivo": ficha.cultivo,
        "problema_fitosanitario": ficha.problema_fitosanitario,
        "ingrediente_activo": ficha.ingrediente_activo,
        "registro_cofepris": ficha.registro_cofepris,
        "dosis": dosis,
        "dosis_texto": ficha.dosis.texto_etiqueta if ficha.dosis else None,
        "dosis_minima": ficha.dosis.minima if ficha.dosis else None,
        "dosis_maxima": ficha.dosis.maxima if ficha.dosis else None,
        "dosis_unidad": ficha.dosis.unidad if ficha.dosis else None,
        "marcador_grupo_cultivos": marcador_grupo.valor if marcador_grupo else None,
        "is_dias": ficha.is_dias,
        "periodo_reingreso_horas": ficha.periodo_reingreso_horas,
        "aprobado_omri": ficha.aprobado_omri,
        "revision_documental_aprobada": ficha.revision_documental_aprobada,
        "estado_revision_documental": ficha.estado_revision_documental,
        "evidencia_documental": serializar_evidencia_campos(ficha.evidencia_documental),
        "documento_fuente": ficha.trazabilidad.documento_o_url,
        "sha256_fuente": ficha.trazabilidad.sha256,
        "ubicacion_fuente": ficha.trazabilidad.ubicacion_fuente,
        "fecha_consulta": ficha.trazabilidad.fecha_consulta,
        "fuentes_adicionales": [
            fuente.model_dump() for fuente in ficha.fuentes_adicionales
        ],
    }


def serializar_ficha_motor_rag(ficha: FichaFitosanitaria) -> dict[str, Any]:
    """Adapta una ficha aprobada al contrato plano que consume MotorPhytoRAG."""
    dosis = ficha.dosis
    dosis_autorizada = None
    if dosis is not None:
        dosis_autorizada = dosis.texto_etiqueta.strip()
        unidad_normalizada = dosis.unidad.replace(" ", "")
        texto_normalizado = dosis_autorizada.replace(" ", "")
        if unidad_normalizada not in texto_normalizado:
            dosis_autorizada = f"{dosis_autorizada} {dosis.unidad}".strip()

    return {
        "id": ficha.id_registro,
        "producto_comercial": ficha.producto_comercial,
        "ingrediente_activo": ficha.ingrediente_activo,
        "registro_sanitario_cofepris": ficha.registro_cofepris,
        "cultivo": ficha.cultivo,
        "problema_fitosanitario": ficha.problema_fitosanitario,
        "dosis_autorizada": dosis_autorizada,
        "intervalo_seguridad_dias": ficha.is_dias,
        "aprobado_omri": ficha.aprobado_omri,
        "compatible_exportacion_usda": None,
        "recomendacion_agronomica": None,
        "fragmento_oficial_citado": ficha.texto_fragmento,
        "fuente_documental": ficha.trazabilidad.documento_o_url,
        "estado_verificacion": ficha.estado_revision_documental,
        "trazabilidad_fuente": {
            "ubicacion": ficha.trazabilidad.ubicacion_fuente,
            "fecha_consulta": ficha.trazabilidad.fecha_consulta,
            "sha256": ficha.trazabilidad.sha256,
        },
        "texto_completo": ficha.texto_fragmento or "",
    }


def hash_sha256_ficha_aprobada(ficha: FichaFitosanitaria) -> str:
    """Calcula el hash canónico de los datos de ficha exportados al corpus."""
    ficha_serializada = ficha.model_dump(
        mode="json",
        exclude={
            "revision_documental_aprobada",
            "estado_revision_documental",
            "observaciones",
        },
    )
    contenido_motor = serializar_ficha_motor_rag(ficha)
    contenido_motor.pop("estado_verificacion", None)
    serializado = json.dumps(
        {
            "ficha": ficha_serializada,
            "corpus_motor_rag": contenido_motor,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(serializado).hexdigest()


def construir_evidencia_campos_exalt(
    documento: dict[str, Any],
    combinacion: dict[str, Any],
    hashes_fuentes: dict[str, str | None],
) -> dict[str, EvidenciaCampo]:
    """Crea trazabilidad de campo a fuente, página, fragmento y hash."""
    paginas = {pagina["pagina"]: pagina["texto"] for pagina in documento["paginas"]}
    fila = cita_pdf(
        paginas,
        combinacion["pagina"],
        combinacion["inicio"],
        combinacion["fin_evidencia"],
        hashes_fuentes[EXALT_LABEL],
        "Respaldó la combinación cultivo/plaga y su dosis en una etiqueta "
        "que se declara ilustrativa, no una etiqueta real.",
    )
    identidad = cita_pdf(
        paginas,
        1,
        "REGISTRO SANITARIO No.:",
        "México, México",
        hashes_fuentes[EXALT_LABEL],
        "Identidad declarada en el documento ilustrativo.",
    )
    cultivo_captura = {
        "Limonero": "LIMONERO, LIMA, NARANJO, TANGERINO, TORONJO, CIDRO, MANDARINO",
        "Mango": "MANGO, PAPAYO",
        "Papayo": "MANGO, PAPAYO",
    }[combinacion["cultivo"]]
    ingrediente_pdf = cita_pdf(
        paginas,
        1,
        "Spinetoram: (mezcla de Spinosyn J y Spinosyn L)",
        "5.87",
        hashes_fuentes[EXALT_LABEL],
        "Composición de la etiqueta ilustrativa.",
    )
    caveat = cita_pdf(
        paginas,
        1,
        "ESTE DOCUMENTO TIENE FINES ILUSTRATIVOS ÚNICAMENTE.",
        "REV. 12/12/2025",
        hashes_fuentes[EXALT_LABEL],
        "El propio PDF declara que no es una etiqueta real y muestra su revisión impresa.",
    )
    reentrada_is = cita_pdf(
        paginas,
        3,
        "Periodo de reentrada a las áreas tratadas:",
        "(SL) Sin Límite.",
        hashes_fuentes[EXALT_LABEL],
        "Valor de reentrada y leyenda de que IS se expresa en días.",
    )
    ppe = cita_pdf(
        paginas,
        2,
        "Durante el manejo, preparación de la mezcla",
        "Después de haber usado su ropa protectora contaminada",
        hashes_fuentes[EXALT_LABEL],
        "Instrucciones generales de protección personal.",
    )
    polinizadores = cita_pdf(
        paginas,
        2,
        "ESTE PRODUCTO ES ALTAMENTE TÓXICO PARA ABEJAS.",
        "ABEJAS SE ENCUENTRAN LIBANDO.",
        hashes_fuentes[EXALT_LABEL],
        "Restricción expresa durante floración y actividad de abejas.",
    )
    mezclas = cita_pdf(
        paginas,
        3,
        "INCOMPATIBILIDAD.",
        "prueba de compatibilidad y fitotoxicidad previa a la aplicación.",
        hashes_fuentes[EXALT_LABEL],
        "Advertencia general sobre mezclas y prueba previa.",
    )

    evidencia: dict[str, EvidenciaCampo] = {
        "producto_comercial": campo_evidencia(
            "Exalt",
            [
                cita_cofepris(
                    "Nombre comercial: EXALT / PALGUS / GF-1629 / TADEK",
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "Confirma que el detalle capturado incluye Exalt entre varios nombres comerciales.",
                )
            ],
        ),
        "ingrediente_activo": campo_evidencia(
            "spinetoram (mezcla de Spinosyn J y Spinosyn L)",
            [
                ingrediente_pdf,
                cita_cofepris(
                    "Ingrediente activo: SPINETORAM: (Mezcla de Spinosyn J y Spinosyn L)",
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "Confirma visualmente el ingrediente, no la dosis ni el uso por plaga.",
                ),
            ],
        ),
        "registro_cofepris": campo_evidencia(
            "RSCO-INAC-0103X-301-064-006",
            [
                identidad,
                cita_cofepris(
                    "Registro: RSCO-INAC-0103X-301-064-006",
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "Coincide visualmente el número de registro de la etiqueta ilustrativa.",
                ),
            ],
        ),
        "titular": campo_evidencia(
            "CORTEVA MX, S. A. DE C.V.",
            [
                identidad,
                cita_cofepris(
                    "Empresa: CORTEVA MX, S.A. DE C.V.",
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "El espaciado de puntuación difiere, pero la razón social coincide.",
                ),
            ],
        ),
        "cultivo": campo_evidencia(
            combinacion["cultivo"],
            [
                fila,
                cita_cofepris(
                    cultivo_captura,
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "La captura incluye el cultivo en el listado general de usos; no identifica la plaga.",
                ),
            ],
        ),
        "problema_fitosanitario": campo_evidencia(
            combinacion["problema_fitosanitario"],
            [fila],
        ),
        "dosis": campo_evidencia(
            combinacion["dosis_texto"],
            [fila],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo=(
                "La captura COFEPRIS no muestra ni valida dosis; el único respaldo "
                "es la etiqueta ilustrativa de Corteva."
            ),
        ),
        "unidad_dosis": campo_evidencia(
            "mL/ha",
            [
                cita_pdf(
                    paginas,
                    combinacion["pagina"],
                    "CULTIVO PLAGA DOSIS",
                    "RECOMENDACIONES",
                    hashes_fuentes[EXALT_LABEL],
                    "Encabezado de dosis de la tabla ilustrativa.",
                ),
                fila,
            ],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="La unidad no aparece en la captura COFEPRIS.",
        ),
        "marcador_grupo_cultivos": campo_evidencia(
            combinacion["marcador_grupo_cultivos"],
            [fila],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="El marcador procede de la fila/grupo del documento ilustrativo.",
        ),
        "is_dias": campo_evidencia(
            1,
            [
                fila,
                cita_pdf(
                    paginas,
                    3,
                    "Maíz  (1 día grano)",
                    "(3 días forraje)",
                    hashes_fuentes[EXALT_LABEL],
                    "Ejemplo de la misma tabla que muestra códigos de grupo expresados en días.",
                ),
                cita_pdf(
                    paginas,
                    3,
                    "(IS) Intervalo de Seguridad:",
                    "(SL) Sin Límite.",
                    hashes_fuentes[EXALT_LABEL],
                    "Define IS en días; la interpretación de (1) como un día se apoya "
                    "en la notación de la tabla, no en la captura COFEPRIS.",
                ),
            ],
            estado="interpretado_desde_marcador_ilustrativo",
            motivo="Requiere cotejo con una etiqueta oficial, no ilustrativa.",
        ),
        "periodo_reingreso_horas": campo_evidencia(
            4,
            [reentrada_is],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="La captura COFEPRIS no muestra periodo de reentrada.",
        ),
        "vigencia_registro": campo_evidencia(
            "19/06/2028",
            [
                cita_cofepris(
                    "Vigencia: 19/06/2028",
                    hashes_fuentes[COFEPRIS_EXALT_EVIDENCE],
                    "Fecha de vigencia visible en la captura; no es la fecha de consulta.",
                )
            ],
        ),
        "fecha_consulta_cofepris": campo_evidencia(
            None,
            estado="desconocido",
            motivo="La captura no muestra la fecha en que se realizó la consulta.",
        ),
        "restricciones_proteccion_personal": campo_evidencia(
            "Aplicar el equipo de protección indicado en la etiqueta.",
            [ppe],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="El detalle COFEPRIS no muestra instrucciones de protección personal.",
        ),
        "restricciones_abejas_floracion": campo_evidencia(
            "No aplicar cuando el cultivo o malezas estén en flor ni cuando las abejas liben.",
            [polinizadores],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="El detalle COFEPRIS no muestra esta restricción.",
        ),
        "restricciones_mezclas": campo_evidencia(
            "No se recomienda mezclar Exalt en mezclas de tanque; si se mezcla, realizar prueba previa.",
            [mezclas],
            estado="respaldado_solo_en_documento_ilustrativo",
            motivo="El detalle COFEPRIS no muestra restricciones de mezclas.",
        ),
        "aprobado_omri": campo_evidencia(
            None,
            estado="desconocido",
            motivo="Ni la etiqueta ilustrativa ni la captura presentan evidencia OMRI.",
        ),
        "compatibilidad_exportacion": campo_evidencia(
            None,
            estado="desconocido",
            motivo="Las fuentes revisadas no documentan compatibilidad de exportación.",
        ),
        "nombre_cientifico_cultivo": campo_evidencia(
            None,
            estado="desconocido",
            motivo=(
                "Las dos fuentes cotejadas solo sustentan el nombre común del cultivo; "
                "no se atribuye un nombre científico."
            ),
        ),
        "limitacion_documental": campo_evidencia(
            "Etiqueta web ilustrativa; no es una etiqueta real.",
            [caveat],
            estado="limitacion_critica",
            motivo=(
                "La fuente no acredita que los usos y dosis sean los autorizados "
                "en una etiqueta real vigente."
            ),
        ),
        "etiqueta_oficial_verificada": campo_evidencia(
            False,
            [caveat],
            estado="limitacion_critica",
            motivo=(
                "El PDF revisado se identifica como ilustrativo; no es una etiqueta "
                "oficial verificable."
            ),
        ),
    }
    return evidencia


def validar_evidencia_documental_exalt(
    evidencia: dict[str, EvidenciaCampo],
    hashes_actuales: dict[str, str | None],
    aprobacion: RegistroAprobacionHumana | None = None,
    ficha: FichaFitosanitaria | None = None,
) -> tuple[bool, list[str]]:
    """Comprueba las citas contra los archivos locales, sus hashes y su alcance."""
    motivos: list[str] = []
    for archivo, hash_revisado in EXALT_REVIEWED_SOURCE_HASHES.items():
        ruta = (
            DATA_EVIDENCE / archivo
            if archivo == COFEPRIS_EXALT_EVIDENCE
            else DATA_RAW / archivo
        )
        hash_local = hash_sha256(ruta)
        hash_revisado_valido = hash_local == hash_revisado or (
            archivo == EXALT_LABEL
            and hash_local is not None
            and _aprobacion_humana_vinculada(aprobacion, hash_local, ficha)
        )
        if hashes_actuales.get(archivo) != hash_local or not hash_revisado_valido:
            motivos.append(
                f"La fuente {archivo} falta o cambió desde la revisión asistida."
            )
    faltantes = EXALT_EVIDENCE_FIELDS - evidencia.keys()
    if faltantes:
        motivos.append(
            "Faltan campos con evidencia o motivo explícito: "
            + ", ".join(sorted(faltantes))
        )
    cache: dict[
        tuple[str, str],
        tuple[str | None, dict[int, str] | None, str | None],
    ] = {}
    for nombre, campo in evidencia.items():
        estado = campo.estado
        citas = campo.citas
        if estado == "desconocido":
            if not campo.motivo:
                motivos.append(f"El campo desconocido {nombre} carece de motivo.")
            continue
        if not citas:
            motivos.append(f"El campo {nombre} no tiene citas.")
            continue
        if not _valor_campo_respaldado_por_citas(nombre, campo):
            motivos.append(
                f"El valor de {nombre} no aparece como texto completo en sus citas."
            )
        for cita in citas:
            archivo = cita.archivo
            if not archivo or cita.sha256 is None:
                motivos.append(f"La cita del campo {nombre} carece de archivo o hash.")
                continue
            valida, motivo, hash_local = _validar_cita_fuente(
                cita, aprobacion, cache, ficha
            )
            if not valida:
                motivos.append(f"La cita de {nombre} no es válida: {motivo}")
            if hash_local is None or hashes_actuales.get(archivo) != hash_local:
                motivos.append(
                    f"El hash de la fuente de {nombre} no coincide con el archivo actual."
                )
    if "limitacion_documental" not in evidencia:
        motivos.append("No se declaró la limitación de autoridad de la etiqueta.")
    return not motivos, motivos


def puede_aprobar_ficha(
    evidencia: dict[str, EvidenciaCampo],
    validacion_evidencia_documental: bool,
    aprobacion: RegistroAprobacionHumana | None = None,
    sha256_documento_actual: str | None = None,
    ficha: FichaFitosanitaria | None = None,
) -> bool:
    """Aplica el control final después de validar evidencia y vigencia externa.

    La bandera debe provenir de la validación documental previa; esta función no
    consulta COFEPRIS ni infiere vigencia. Aun así, vuelve a cotejar los archivos
    locales, las citas, el hash de la etiqueta y la aprobación humana.
    """
    etiqueta = next(
        (
            evidencia[nombre]
            for nombre in (
                "etiqueta_fabricante_verificada",
                "etiqueta_oficial_verificada",
            )
            if nombre in evidencia
        ),
        None,
    )
    cofepris = next(
        (
            evidencia[nombre]
            for nombre in (
                "consulta_cofepris_verificada",
                "registro_cofepris",
                "consulta_cofepris",
            )
            if nombre in evidencia
        ),
        None,
    )
    tiene_etiqueta_valida = (
        etiqueta is not None
        and etiqueta.valor is True
        and etiqueta.estado == "respaldado_en_fuente"
        and bool(etiqueta.citas)
    )
    tiene_cofepris_valido = (
        cofepris is not None
        and cofepris.valor is not None
        and cofepris.valor is not False
        and cofepris.estado == "respaldado_en_fuente"
        and bool(cofepris.citas)
    )
    if not (
        validacion_evidencia_documental is True
        and tiene_etiqueta_valida
        and tiene_cofepris_valido
        and aprobacion is not None
        and sha256_documento_actual is not None
        and ficha is not None
    ):
        return False
    if (
        aprobacion.sha256_ficha_aprobada != hash_sha256_ficha_aprobada(ficha)
        or aprobacion.id_registro != ficha.id_registro
    ):
        return False

    cache: dict[
        tuple[str, str],
        tuple[str | None, dict[int, str] | None, str | None],
    ] = {}
    hashes_etiqueta: set[str] = set()
    hashes_cofepris: set[str] = set()
    for campo in evidencia.values():
        for cita in campo.citas:
            valida, _, hash_local = _validar_cita_fuente(cita, aprobacion, cache, ficha)
            if not valida:
                return False
    for cita in etiqueta.citas:
        _, _, hash_local = _validar_cita_fuente(cita, aprobacion, cache, ficha)
        if hash_local is None:
            return False
        if cita.metodo_verificacion == "extraccion_textual_pdf":
            hashes_etiqueta.add(hash_local)
        else:
            return False
    for cita in cofepris.citas:
        if cita.metodo_verificacion in {
            "inspeccion_visual_asistida_por_agente",
            "extraccion_textual_html",
        }:
            valida, _, hash_local = _validar_cita_fuente(cita, aprobacion, cache, ficha)
            if valida and hash_local is not None:
                hashes_cofepris.add(hash_local)
        else:
            valida, _, _ = _validar_cita_fuente(cita, aprobacion, cache, ficha)
            if not valida:
                return False

    if (
        len(hashes_etiqueta) != 1
        or next(iter(hashes_etiqueta)) != sha256_documento_actual
        or not hashes_cofepris
        or not _aprobacion_humana_vinculada(aprobacion, sha256_documento_actual, ficha)
    ):
        return False

    if any(
        evidencia[nombre].valor is False
        or evidencia[nombre].estado != "respaldado_en_fuente"
        for nombre in ("etiqueta_fabricante_verificada", "etiqueta_oficial_verificada")
        if nombre in evidencia
    ):
        return False
    limitacion = evidencia.get("limitacion_documental")
    if limitacion is not None and limitacion.estado == "limitacion_critica":
        return False

    for cita in etiqueta.citas:
        _, paginas, _ = _cargar_fuente_cita(cita, cache)
        if paginas and any(
            _contiene_fragmento_evidencia(pagina, "no es una etiqueta real")
            for pagina in paginas.values()
        ):
            return False

    if not ficha.texto_fragmento or not any(
        paginas
        and any(
            _contiene_fragmento_evidencia(pagina, ficha.texto_fragmento)
            for pagina in paginas.values()
        )
        for cita in etiqueta.citas
        for _, paginas, _ in [_cargar_fuente_cita(cita, cache)]
    ):
        return False
    # La certificación OMRI requiere un mecanismo de verificación independiente.
    if ficha.aprobado_omri is not None:
        return False

    campos_texto = {
        "producto_comercial": ficha.producto_comercial,
        "ingrediente_activo": ficha.ingrediente_activo,
        "registro_cofepris": ficha.registro_cofepris,
        "cultivo": ficha.cultivo,
        "problema_fitosanitario": ficha.problema_fitosanitario,
        "unidad_dosis": ficha.dosis.unidad if ficha.dosis else None,
    }
    if ficha.dosis is None or ficha.is_dias is None:
        return False
    vigencia = evidencia.get("vigencia_registro")
    if (
        vigencia is None
        or vigencia.estado != "respaldado_en_fuente"
        or not isinstance(vigencia.valor, str)
        or not any(
            cita.metodo_verificacion
            in {"inspeccion_visual_asistida_por_agente", "extraccion_textual_html"}
            and cita.sha256 in hashes_cofepris
            and _contiene_fragmento_evidencia(cita.fragmento, vigencia.valor)
            for cita in vigencia.citas
        )
    ):
        return False
    try:
        vence = datetime.strptime(vigencia.valor, "%d/%m/%Y").date()
    except ValueError:
        return False
    if vence < date.today():
        return False
    for nombre, valor in campos_texto.items():
        campo = evidencia.get(nombre)
        if (
            not isinstance(valor, str)
            or not valor.strip()
            or campo is None
            or campo.estado != "respaldado_en_fuente"
            or not isinstance(campo.valor, str)
            or normalizar_fragmento_evidencia(campo.valor)
            != normalizar_fragmento_evidencia(valor)
            or not any(
                cita.sha256 == sha256_documento_actual
                and cita.metodo_verificacion == "extraccion_textual_pdf"
                and _contiene_fragmento_evidencia(cita.fragmento, valor)
                for cita in campo.citas
            )
        ):
            return False
        if nombre in {"registro_cofepris", "ingrediente_activo", "cultivo"} and not any(
            cita.metodo_verificacion
            in {"inspeccion_visual_asistida_por_agente", "extraccion_textual_html"}
            and cita.sha256 in hashes_cofepris
            and _contiene_fragmento_evidencia(cita.fragmento, valor)
            for cita in campo.citas
        ):
            return False

    dosis = evidencia.get("dosis")
    intervalo = evidencia.get("is_dias")
    if (
        dosis is None
        or dosis.estado != "respaldado_en_fuente"
        or not isinstance(dosis.valor, str)
        or normalizar_fragmento_evidencia(dosis.valor)
        != normalizar_fragmento_evidencia(ficha.dosis.texto_etiqueta)
        or intervalo is None
        or intervalo.estado != "respaldado_en_fuente"
        or type(intervalo.valor) is not int
        or intervalo.valor != ficha.is_dias
    ):
        return False
    cifras = re.findall(r"\d+(?:[.,]\d+)?", dosis.valor)
    if {float(cifra.replace(",", ".")) for cifra in cifras} != {
        numero
        for numero in (ficha.dosis.minima, ficha.dosis.maxima)
        if numero is not None
    }:
        return False
    for campo, valor in ((dosis, dosis.valor), (intervalo, f"{ficha.is_dias}")):
        if not any(
            cita.sha256 == sha256_documento_actual
            and cita.metodo_verificacion == "extraccion_textual_pdf"
            and _contiene_fragmento_evidencia(cita.fragmento, valor)
            for cita in campo.citas
        ):
            return False
    if ficha.periodo_reingreso_horas is not None:
        reingreso = evidencia.get("periodo_reingreso_horas")
        if (
            reingreso is None
            or reingreso.estado != "respaldado_en_fuente"
            or type(reingreso.valor) is not int
            or reingreso.valor != ficha.periodo_reingreso_horas
            or not any(
                cita.sha256 == sha256_documento_actual
                and cita.metodo_verificacion == "extraccion_textual_pdf"
                and _contiene_fragmento_evidencia(
                    cita.fragmento, f"{ficha.periodo_reingreso_horas} hora"
                )
                for cita in reingreso.citas
            )
        ):
            return False
    return _valor_campo_respaldado_por_citas("is_dias", intervalo)


def puede_aprobar_exalt(
    evidencia: dict[str, EvidenciaCampo],
    validacion_evidencia_documental: bool,
    aprobacion: RegistroAprobacionHumana | None = None,
    sha256_documento_actual: str | None = None,
    ficha: FichaFitosanitaria | None = None,
) -> bool:
    """Conserva compatibilidad hacia atrás delegando al nuevo criterio de evidencia."""
    return puede_aprobar_ficha(
        evidencia,
        validacion_evidencia_documental,
        aprobacion=aprobacion,
        sha256_documento_actual=sha256_documento_actual,
        ficha=ficha,
    )


# ==============================================================================
# 2. Descarga y Extracción de Documento Primario Real (SENASICA)
# ==============================================================================


def descargar_ficha_senasica_diaphorina(
    ruta_destino: Path | None = None,
) -> Path:
    """Descarga el documento primario real de SENASICA a data/raw si no existe localmente."""
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    destino = ruta_destino or DATA_RAW / "Ficha_Tecnica_Diaphorina_citri_SENASICA.pdf"

    if destino.exists() and destino.stat().st_size > 0:
        return destino

    headers = {"User-Agent": "PhytoRAG-DataIngest/1.0 (Universidad de Colima)"}
    respuesta = requests.get(
        URL_OFICIAL_SENASICA_DIAPHORINA,
        headers=headers,
        timeout=25,
    )
    if respuesta.status_code != 200:
        raise RuntimeError(
            f"Error al descargar documento oficial SENASICA. Código HTTP: {respuesta.status_code} "
            f"desde {URL_OFICIAL_SENASICA_DIAPHORINA}"
        )

    with open(destino, "wb") as f:
        f.write(respuesta.content)

    return destino


def extraer_ficha_desde_pdf_senasica(ruta_pdf: Path) -> FichaFitosanitaria:
    """Lee el PDF oficial del SENASICA y extrae únicamente la evidencia explícita."""
    if not ruta_pdf.exists():
        raise FileNotFoundError(f"No se encontró el PDF en {ruta_pdf}")

    reader = pypdf.PdfReader(str(ruta_pdf))
    texto_completo = []
    for num_pag, pag in enumerate(reader.pages):
        contenido = pag.extract_text() or ""
        texto_completo.append(f"--- PÁGINA {num_pag + 1} ---\n{contenido}")

    # Evidencia textual extraída explícitamente del PDF de SENASICA
    texto_fragmento = "\n\n".join(texto_completo)

    ficha = FichaFitosanitaria(
        id_registro="RAW-SENASICA-DIAACI-001",
        cultivo="Citrus aurantiifolia (lima)",
        problema_fitosanitario="Diaphorina citri Kuwayama",
        ingrediente_activo=None,  # La ficha no detalla una molécula química comercial específica
        producto_comercial=None,  # La ficha no aprueba nombres comerciales particulares
        registro_cofepris=None,  # Desconocido en este documento epidemiológico
        dosis=None,  # Desconocido en este documento (sin valores numéricos)
        is_dias=None,  # Desconocido
        aprobado_omri=None,  # Desconocido (documento SENASICA no evalúa estándar OMRI)
        periodo_reingreso_horas=None,  # Desconocido
        trazabilidad=TrazabilidadFuente(
            documento_o_url=URL_OFICIAL_SENASICA_DIAPHORINA,
            ubicacion_fuente=(
                "Página 1: Identidad y Hospedantes; "
                "página 3: Epidemiología; página 4: Control"
            ),
            fecha_consulta=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            sha256=hash_sha256(ruta_pdf),
        ),
        texto_fragmento=texto_fragmento,
        observaciones=(
            "Ficha técnica oficial de vigilancia epidemiológica SENASICA. Identifica al cultivo "
            "y plaga vectora, pero no proporciona dosis ni registros comerciales COFEPRIS. "
            "Clasificada como incompleta para recomendación y enviada a revisión."
        ),
    )

    return ficha


# ==============================================================================
# 3. Clasificación, Cuarentena y Exportación
# ==============================================================================


def asegurar_fuente_publica(
    archivo: str,
    url: str,
    sha256_esperado: str,
) -> Path:
    """Descarga una fuente pública ausente y rechaza cualquier hash inesperado."""
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    destino = DATA_RAW / archivo
    if destino.is_file():
        hash_actual = hash_sha256(destino)
        if hash_actual != sha256_esperado:
            raise RuntimeError(
                f"El documento cambió o está alterado: {destino}. "
                f"SHA-256 esperado: {sha256_esperado}; actual: {hash_actual}."
            )
        return destino

    respuesta = requests.get(
        url,
        headers={"User-Agent": "PhytoRAG-DataIngest/1.0 (Universidad de Colima)"},
        timeout=60,
    )
    if respuesta.status_code != 200:
        raise RuntimeError(
            f"No se pudo descargar {archivo}: HTTP {respuesta.status_code} desde {url}"
        )
    temporal = destino.with_name(f"{destino.name}.download")
    temporal.write_bytes(respuesta.content)
    hash_descargado = hash_sha256(temporal)
    if hash_descargado != sha256_esperado:
        temporal.unlink(missing_ok=True)
        raise RuntimeError(
            f"El documento descargado cambió en el sitio público: {archivo}. "
            f"SHA-256 esperado: {sha256_esperado}; descargado: {hash_descargado}."
        )
    temporal.replace(destino)
    return destino


def verificar_evidencia_manual_cofepris() -> Path:
    """Exige la captura manual de COFEPRIS y explica cómo obtenerla."""
    ruta = DATA_EVIDENCE / COFEPRIS_EXALT_EVIDENCE
    if not ruta.is_file():
        raise FileNotFoundError(
            f"Falta {ruta}. Consulte data/raw/README.md y guarde la captura "
            "con ese nombre antes de ejecutar la ingesta."
        )
    hash_actual = hash_sha256(ruta)
    hash_esperado = EXALT_REVIEWED_SOURCE_HASHES[COFEPRIS_EXALT_EVIDENCE]
    if hash_actual != hash_esperado:
        raise RuntimeError(
            f"La captura manual de COFEPRIS no coincide: {ruta}. "
            f"SHA-256 esperado: {hash_esperado}; actual: {hash_actual}."
        )
    return ruta


def extraer_documentos_productos() -> Path:
    """Extrae los PDF de productos por página para revisión documental."""
    fuentes = [
        {
            "archivo": "DF-label-Exalt.pdf",
            "url": PUBLIC_SOURCE_DEFINITIONS["DF-label-Exalt.pdf"]["url"],
            "sha256": PUBLIC_SOURCE_DEFINITIONS["DF-label-Exalt.pdf"]["sha256"],
            "observaciones": (
                "Documento ilustrativo. Pendiente de contrastar "
                "con la etiqueta autorizada y el registro oficial."
            ),
        },
        {
            "archivo": "fichatecnica-engeo_247_sc.pdf",
            "url": PUBLIC_SOURCE_DEFINITIONS["fichatecnica-engeo_247_sc.pdf"]["url"],
            "sha256": PUBLIC_SOURCE_DEFINITIONS["fichatecnica-engeo_247_sc.pdf"][
                "sha256"
            ],
            "observaciones": (
                "Ficha técnica informativa. Pendiente de aclarar "
                "las unidades de dosis. La evidencia complementaria "
                "de COFEPRIS se referencia en la ficha estructurada de Engeo."
            ),
        },
        {
            "archivo": "Exalt_etiqueta_web_rev_2025.pdf",
            "url": PUBLIC_SOURCE_DEFINITIONS["Exalt_etiqueta_web_rev_2025.pdf"]["url"],
            "sha256": PUBLIC_SOURCE_DEFINITIONS["Exalt_etiqueta_web_rev_2025.pdf"][
                "sha256"
            ],
            "observaciones": (
                "Etiqueta web ilustrativa de Corteva. "
                "Revisión impresa: 12/12/2025. "
                "Pendiente de aprobación documental para recomendaciones."
            ),
        },
    ]

    documentos: list[dict[str, Any]] = []
    verificar_evidencia_manual_cofepris()
    asegurar_fuente_publica(
        EXALT_CORTEVA_TECHNICAL_SHEET,
        EXALT_CORTEVA_TECHNICAL_SHEET_URL,
        EXALT_CORTEVA_TECHNICAL_SHEET_SHA256,
    )

    for fuente in fuentes:
        ruta = asegurar_fuente_publica(
            fuente["archivo"], fuente["url"], fuente["sha256"]
        )

        reader = pypdf.PdfReader(str(ruta))
        paginas: list[dict[str, Any]] = []

        for numero, pagina in enumerate(reader.pages, start=1):
            texto = pagina.extract_text() or ""
            paginas.append(
                {
                    "pagina": numero,
                    "texto": texto,
                    "requiere_ocr": not bool(texto.strip()),
                }
            )
        documentos.append(
            {
                "archivo": fuente["archivo"],
                "documento_o_url": fuente["url"],
                "fecha_extraccion_utc": datetime.now(timezone.utc).isoformat(),
                "estado": "PENDIENTE_REVISION",
                "revision_documental_aprobada": False,
                "sha256": hash_sha256(ruta),
                "observaciones": fuente["observaciones"],
                "total_paginas": len(paginas),
                "paginas": paginas,
            }
        )

        print(f"[EXTRACCIÓN] {ruta.name}: {len(paginas)} páginas")

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    salida = DATA_PROCESSED / "documentos_productos_pendientes.json"

    with salida.open("w", encoding="utf-8") as archivo:
        json.dump(documentos, archivo, ensure_ascii=False, indent=2)

    return salida


def crear_ficha_engeo_pendiente(ruta_json: Path) -> FichaFitosanitaria:
    """Estructura datos revisados del PDF de Engeo, sin aprobar su uso."""
    with ruta_json.open(encoding="utf-8") as archivo:
        documentos = json.load(archivo)

    documento = next(
        (
            doc
            for doc in documentos
            if doc["archivo"] == "fichatecnica-engeo_247_sc.pdf"
        ),
        None,
    )
    if documento is None:
        raise ValueError("No se encontró el documento de Engeo en el JSON.")

    texto = "\n\n".join(
        f"--- PÁGINA {pagina['pagina']} ---\n{pagina['texto']}"
        for pagina in documento["paginas"]
        if pagina["pagina"] in (1, 2, 3)
    )

    ruta_evidencia = DATA_RAW / "Consulta_COFEPRIS_Engeo.pdf"
    evidencia_cofepris = (
        [
            TrazabilidadFuente(
                documento_o_url="data/raw/Consulta_COFEPRIS_Engeo.pdf",
                ubicacion_fuente=(
                    "Captura del detalle del registro; la dosis no se valida "
                    "mediante esta evidencia."
                ),
                sha256=hash_sha256(ruta_evidencia),
            )
        ]
        if ruta_evidencia.is_file()
        else []
    )

    return FichaFitosanitaria(
        id_registro="PENDIENTE-ENGEO-LIMONERO-DIAPHORINA-001",
        cultivo="Limonero",
        problema_fitosanitario="Diaphorina citri",
        producto_comercial="Engeo 247 SC",
        ingrediente_activo="thiametoxam + lambda cyalotrina",
        registro_cofepris="RSCO-MEZC-1101D-301-064-022",
        dosis=None,
        is_dias=14,
        aprobado_omri=None,
        revision_documental_aprobada=False,
        trazabilidad=TrazabilidadFuente(
            documento_o_url=documento["documento_o_url"],
            ubicacion_fuente=(
                "Página 1: producto, ingredientes y registro impreso; "
                "página 2: encabezado de unidades; "
                "página 3: limonero, plaga e intervalo de seguridad."
            ),
            sha256=documento.get("sha256"),
        ),
        fuentes_adicionales=evidencia_cofepris,
        texto_fragmento=texto,
        observaciones=(
            "Transcripción de la ficha técnica informativa de 2019. "
            "La captura COFEPRIS se conserva como evidencia complementaria, "
            "pero su existencia no se considera una validación de contenido. "
            "Dosis sin estructurar por inconsistencia de unidades "
            "en la ficha técnica. La captura de COFEPRIS no aporta "
            "dosis, plaga ni intervalo de seguridad. "
            "El intervalo de seguridad procede del (14) del grupo "
            "de cítricos y su leyenda en la página 3 de la ficha técnica. "
            "No aprobada para recomendaciones."
        ),
    )


def extraer_segmento(texto: str, inicio: str, fin: str) -> str:
    """Extrae un pasaje delimitado sin incorporar la recomendación siguiente."""
    desde = texto.find(inicio)
    if desde < 0:
        raise ValueError(f"No se encontró el inicio de evidencia: {inicio!r}")
    hasta = texto.find(fin, desde + len(inicio))
    if hasta < 0:
        raise ValueError(f"No se encontró el límite de evidencia: {fin!r}")
    if fin == "450-550 L de agua/ha.":
        hasta += len(fin)
    pasaje = texto[desde:hasta].strip()
    if not pasaje:
        raise ValueError("El pasaje de evidencia extraído está vacío.")
    return pasaje


def construir_texto_exalt(
    documento: dict[str, Any], combinacion: dict[str, Any]
) -> str:
    """Construye un chunk con una sola combinación y restricciones comunes textuales."""
    paginas = {pagina["pagina"]: pagina["texto"] for pagina in documento["paginas"]}
    pagina_combinacion = paginas.get(combinacion["pagina"])
    pagina_restricciones = paginas.get(3)
    pagina_seguridad = paginas.get(2)
    pagina_identificacion = paginas.get(1)
    if not all(
        (
            pagina_combinacion,
            pagina_restricciones,
            pagina_seguridad,
            pagina_identificacion,
        )
    ):
        raise ValueError("La etiqueta Exalt no contiene todas las páginas requeridas.")

    tabla = re.search(
        r"CULTIVO\s+PLAGA\s+DOSIS\s+mL/ha\s+RECOMENDACIONES",
        pagina_combinacion,
        flags=re.IGNORECASE,
    )
    if tabla is None:
        raise ValueError(
            f"No se encontró el encabezado de dosis en la página {combinacion['pagina']}."
        )

    evidencia_combinacion = extraer_segmento(
        pagina_combinacion,
        combinacion["inicio"],
        combinacion["fin"],
    )
    dosis_normalizada = re.sub(r"\s+", " ", evidencia_combinacion)
    dosis_normalizada = dosis_normalizada.replace("–", "-")
    dosis_esperada = combinacion["dosis_texto"].replace("–", "-")
    if dosis_esperada not in dosis_normalizada:
        raise ValueError(
            f"La evidencia de {combinacion['cultivo']} no respalda la dosis esperada."
        )

    definicion_intervalos = extraer_segmento(
        pagina_restricciones,
        "Periodo de reentrada a las áreas tratadas:",
        "Sin Límite.",
    )
    inicio_preparacion = pagina_restricciones.find(
        "MÉTODOS PARA PREPARAR Y APLICAR EL PRODUCTO."
    )
    fin_preparacion = pagina_restricciones.find(
        "En aplicaciones terrestres en solanáceas", inicio_preparacion
    )
    if inicio_preparacion < 0 or fin_preparacion < 0:
        raise ValueError(
            "No se pudo aislar el método general sin mezclar otros cultivos."
        )
    preparacion_general = pagina_restricciones[
        inicio_preparacion:fin_preparacion
    ].strip()

    inicio_restricciones = pagina_restricciones.find("CONTRAINDICACIONES.")
    fin_restricciones = pagina_restricciones.find(
        "Exalt® no debe alternarse o ser mezclado con cualquier insecticida "
        "al que ya se haya desarrollado resistencia.",
        inicio_restricciones,
    )
    frase_final_resistencia = (
        "Exalt® no debe alternarse o ser mezclado con cualquier insecticida "
        "al que ya se haya desarrollado resistencia."
    )
    if inicio_restricciones < 0 or fin_restricciones < 0:
        raise ValueError(
            "No se pudieron aislar las restricciones generales de la etiqueta."
        )
    restricciones_generales = pagina_restricciones[
        inicio_restricciones : fin_restricciones + len(frase_final_resistencia)
    ].strip()

    return "\n\n".join(
        (
            (
                "Ficha estructurada por PhytoRAG-Tropical a partir de un documento "
                "ilustrativo de Corteva y evidencia de consulta COFEPRIS. Esta ficha "
                "no fue emitida ni aprobada por COFEPRIS."
            ),
            "Producto: Exalt. Titular indicado en la etiqueta: CORTEVA MX, S. A. DE C.V.",
            f"Cultivo: {combinacion['cultivo']}.",
            f"Problema fitosanitario: {combinacion['problema_fitosanitario']}.",
            f"Dosis transcrita: {combinacion['dosis_texto']} mL/ha.",
            f"Marcador de grupo de cultivos: {combinacion['marcador_grupo_cultivos']}.",
            (
                "Intervalo de seguridad interpretado como 1 día a partir del marcador "
                "(1) y de la leyenda de IS en días; requiere cotejo con etiqueta oficial."
            ),
            "Periodo de reentrada: 4 horas.",
            "--- Evidencia de identificación del producto (etiqueta ilustrativa, página 1) ---\n"
            + pagina_identificacion.strip(),
            "--- Precauciones comunes: protección personal, ambiente y abejas (página 2) ---\n"
            + pagina_seguridad.strip(),
            f"--- Tabla de usos; página {combinacion['pagina']}; dosis expresada en mL/ha ---\n"
            + tabla.group(0)
            + "\n"
            + evidencia_combinacion,
            "--- Definición de intervalo de seguridad y reentrada (página 3) ---\n"
            + definicion_intervalos,
            "--- Preparación general, sin instrucciones de otros cultivos (página 3) ---\n"
            + preparacion_general,
            "--- Contraindicaciones, mezclas, fitotoxicidad y manejo de resistencia (página 3) ---\n"
            + restricciones_generales,
        )
    )


def crear_fichas_exalt_validadas(
    ruta_json: Path,
) -> list[FichaFitosanitaria]:
    """Crea candidatos con trazas asistidas; no confunde revisión con autorización."""
    with ruta_json.open(encoding="utf-8") as archivo:
        documentos = json.load(archivo)

    documento = next(
        (doc for doc in documentos if doc["archivo"] == EXALT_LABEL),
        None,
    )
    if documento is None:
        return []

    rutas_fuentes = {
        EXALT_LABEL: DATA_RAW / EXALT_LABEL,
        COFEPRIS_EXALT_EVIDENCE: DATA_EVIDENCE / COFEPRIS_EXALT_EVIDENCE,
    }
    hashes = {archivo: hash_sha256(ruta) for archivo, ruta in rutas_fuentes.items()}
    paginas = {pagina["pagina"]: pagina["texto"] for pagina in documento["paginas"]}
    disclaimer = "ESTE DOCUMENTO TIENE FINES ILUSTRATIVOS ÚNICAMENTE."
    if disclaimer not in paginas.get(1, ""):
        raise ValueError(
            "El PDF de Exalt ya no contiene la limitación ilustrativa revisada."
        )

    fuente_etiqueta = documento["documento_o_url"]
    hash_etiqueta = hashes[EXALT_LABEL]
    fichas: list[FichaFitosanitaria] = []

    for combinacion in EXALT_COMBINACIONES:
        texto = construir_texto_exalt(documento, combinacion)
        evidencia = construir_evidencia_campos_exalt(documento, combinacion, hashes)
        evidencia_completa, motivos_evidencia = validar_evidencia_documental_exalt(
            evidencia,
            hashes,
            ficha=None,
        )
        # La revisión asistida no reemplaza una etiqueta autorizada verificable.
        aprobada = puede_aprobar_exalt(evidencia, evidencia_completa)
        estado = (
            "REVISADO_POR_AGENTE_PENDIENTE_ETIQUETA_OFICIAL"
            if evidencia_completa
            else "EVIDENCIA_INCOMPLETA_O_FUENTE_CAMBIADA"
        )
        nota_revision = (
            "Revisión documental asistida por agente; no representa firma ni "
            "aprobación humana. Una ficha técnica de Corteva corrobora cultivos, "
            "plagas, dosis e IS, pero no es una etiqueta autorizada ni confirma "
            "explícitamente la formulación. La etiqueta web se declara ilustrativa; "
            "pendiente de documentación autorizada."
            if evidencia_completa
            else "La revisión asistida no pasó los controles: "
            + " ".join(motivos_evidencia)
        )
        fuentes_adicionales = [
            TrazabilidadFuente(
                documento_o_url=f"data/evidencia/{COFEPRIS_EXALT_EVIDENCE}",
                ubicacion_fuente=(
                    "Inspección visual del detalle: registro, empresa, ingrediente, "
                    "nombres comerciales, cultivos listados y vigencia 19/06/2028. "
                    "La captura no acredita dosis, plaga ni fecha de consulta."
                ),
                fecha_consulta=EXALT_COFEPRIS_CAPTURE_DATE,
                sha256=hashes[COFEPRIS_EXALT_EVIDENCE],
            )
        ]
        fichas.append(
            FichaFitosanitaria(
                id_registro=combinacion["id"],
                cultivo=combinacion["cultivo"],
                problema_fitosanitario=combinacion["problema_fitosanitario"],
                producto_comercial="Exalt",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-INAC-0103X-301-064-006",
                dosis=DosisEspecificacion(
                    minima=combinacion["dosis_minima"],
                    maxima=combinacion["dosis_maxima"],
                    unidad="mL/ha",
                    texto_etiqueta=combinacion["dosis_texto"],
                ),
                is_dias=1,
                aprobado_omri=None,
                periodo_reingreso_horas=4,
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=fuente_etiqueta,
                    ubicacion_fuente=(
                        "Página 1: identidad del producto, registro y titular; "
                        f"página {combinacion['pagina']}: fila de cultivo/plaga/dosis; "
                        "página 3: definición del indicador (1) y reentrada."
                    ),
                    fecha_consulta=None,
                    sha256=hash_etiqueta,
                ),
                fuentes_adicionales=fuentes_adicionales,
                texto_fragmento=texto,
                observaciones=(
                    "Ficha elaborada por PhytoRAG-Tropical a partir de una etiqueta "
                    "web que se identifica a sí misma como ilustrativa y de una "
                    "consulta documental de COFEPRIS. No es una ficha emitida o "
                    "aprobada por COFEPRIS. " + nota_revision
                ),
                revision_documental_aprobada=aprobada,
                evidencia_documental=evidencia,
                estado_revision_documental=estado,
            )
        )

    return fichas


def crear_ficha_exalt_validada(ruta_json: Path) -> FichaFitosanitaria:
    """Devuelve el candidato Exalt de Limonero por compatibilidad de interfaz."""
    return crear_fichas_exalt_validadas(ruta_json)[0]


def cargar_fichas_candidatas(ruta: Path) -> list[FichaFitosanitaria]:
    """Carga una lista JSON de fichas candidatas y rechaza identificadores duplicados."""
    with ruta.open(encoding="utf-8") as archivo:
        datos = json.load(archivo)
    if not isinstance(datos, list):
        raise TypeError(f"{ruta}: se esperaba una lista JSON de fichas")
    fichas = [FichaFitosanitaria.model_validate(dato) for dato in datos]
    identificadores: set[str] = set()
    for ficha in fichas:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", ficha.id_registro):
            raise ValueError(f"Identificador de ficha inválido: {ficha.id_registro!r}")
        if ficha.id_registro in identificadores:
            raise ValueError(f"Identificador de ficha duplicado: {ficha.id_registro}")
        identificadores.add(ficha.id_registro)
    return fichas


def clasificar_y_exportar(
    fichas: list[FichaFitosanitaria],
    directorio_salida: Path | None = None,
) -> dict[str, Any]:
    """Separa registros aptos para RAG de candidatos y fichas en cuarentena."""
    directorio = directorio_salida or DATA_PROCESSED
    directorio.mkdir(parents=True, exist_ok=True)

    ruta_vademecum = directorio / "vademecum_fitosanitario.json"
    ruta_chunks = directorio / "chunks_corpus.json"
    ruta_motor_rag = directorio / "corpus_motor_rag.json"
    ruta_pendientes = directorio / "registros_pendientes_revision.json"
    ruta_candidatos = directorio / "chunks_candidatos_revision.json"
    ruta_revision = directorio / EXALT_REVIEW_REPORT
    ruta_busqueda = directorio / EXALT_DOCUMENTARY_SEARCH_REPORT
    ruta_plantilla_obsoleta = directorio / "revision_manual_exalt.template.json"
    if ruta_plantilla_obsoleta.is_file():
        ruta_plantilla_obsoleta.unlink()
    hashes_actuales = {
        EXALT_LABEL: hash_sha256(DATA_RAW / EXALT_LABEL),
        COFEPRIS_EXALT_EVIDENCE: hash_sha256(DATA_EVIDENCE / COFEPRIS_EXALT_EVIDENCE),
    }
    fichas_clasificadas: list[FichaFitosanitaria] = []
    for ficha in fichas:
        aprobacion_humana, motivo_aprobacion = _validar_aprobacion_humana(ficha)
        if aprobacion_humana is not None and puede_aprobar_ficha(
            ficha.evidencia_documental,
            True,
            aprobacion_humana,
            aprobacion_humana.sha256_documento_revisado,
            ficha,
        ):
            ficha = ficha.model_copy(
                update={
                    "revision_documental_aprobada": True,
                    "estado_revision_documental": "APROBADO_CON_CRITERIO_NUEVO_2026_11_23",
                }
            )
        else:
            ficha = ficha.model_copy(
                update={
                    "revision_documental_aprobada": False,
                    "estado_revision_documental": (
                        "PENDIENTE_APROBACION_HUMANA"
                        if aprobacion_humana is None
                        else "EVIDENCIA_INCOMPLETA_O_FUENTE_CAMBIADA"
                    ),
                    "observaciones": (
                        (ficha.observaciones or "")
                        + " "
                        + (
                            motivo_aprobacion
                            if aprobacion_humana is None
                            else "La evidencia documental no cumple el criterio de aprobación."
                        )
                    ).strip(),
                }
            )
        fichas_clasificadas.append(ficha)

    validadas = [f for f in fichas_clasificadas if f.esta_completa_para_recomendacion()]
    pendientes = [
        f for f in fichas_clasificadas if not f.esta_completa_para_recomendacion()
    ]
    candidatos_exalt = [
        f for f in fichas_clasificadas if f.id_registro.startswith("FICH-EXALT-")
    ]
    exalt_aprobado = bool(candidatos_exalt) and all(
        ficha.revision_documental_aprobada for ficha in candidatos_exalt
    )

    # 1. Corpus oficial para recomendación (SOLO fichas completas y verificadas)
    datos_validados = [f.model_dump() for f in validadas]
    with open(ruta_vademecum, "w", encoding="utf-8") as f:
        json.dump(datos_validados, f, ensure_ascii=False, indent=2)

    # 2. Chunks para Sofía (ChromaDB / BM25) - CERO registros incompletos o sin verificar
    chunks = [
        ChunkCorpus(
            id_documento=f.id_registro,
            texto=f.texto_fragmento or "",
            metadatos=serializar_metadatos_ficha(f),
        ).model_dump()
        for f in validadas
    ]
    with open(ruta_chunks, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    # 3. Contrato plano explícito para MotorPhytoRAG; nunca incluye cuarentena.
    corpus_motor_rag = [serializar_ficha_motor_rag(ficha) for ficha in validadas]
    with open(ruta_motor_rag, "w", encoding="utf-8") as f:
        json.dump(corpus_motor_rag, f, ensure_ascii=False, indent=2)

    # 4. Chunks de inspección separados del índice que consume el motor RAG.
    chunks_candidatos = [
        ChunkCorpus(
            id_documento=f.id_registro,
            texto=f.texto_fragmento or "",
            metadatos=serializar_metadatos_ficha(f),
        ).model_dump()
        for f in candidatos_exalt
    ]
    with open(ruta_candidatos, "w", encoding="utf-8") as f:
        json.dump(chunks_candidatos, f, ensure_ascii=False, indent=2)

    # 5. Registros pendientes de revisión (cuarentena trazable).
    datos_pendientes = [
        {
            "ficha": f.model_dump(),
            "estado": "PENDIENTE_REVISION",
            "campos_faltantes": f.campos_faltantes(),
            "motivo_cuarentena": f.observaciones
            or "Faltan datos requeridos o la revisión documental no está aprobada.",
            "chunk_candidato": (
                next(
                    (
                        chunk
                        for chunk in chunks_candidatos
                        if chunk["id_documento"] == f.id_registro
                    ),
                    None,
                )
                if f.id_registro.startswith("FICH-EXALT-")
                else None
            ),
        }
        for f in pendientes
    ]
    with open(ruta_pendientes, "w", encoding="utf-8") as f:
        json.dump(datos_pendientes, f, ensure_ascii=False, indent=2)

    informe_revision = {
        "tipo_revision": "documental_asistida_por_agente",
        "revisor": EXALT_AGENT_REVIEWER,
        "es_revisor_humano": False,
        "aprobacion_humana": exalt_aprobado,
        "fecha_revision": EXALT_AGENT_REVIEWED_AT,
        "metodo": (
            "Extracción textual de páginas PDF con pypdf y cotejo directo de la "
            "captura PNG mediante inspección visual. La captura no se trató como "
            "verificación OCR."
        ),
        "hashes_revisados": EXALT_REVIEWED_SOURCE_HASHES,
        "hashes_actuales": hashes_actuales,
        "alcance_cofepris": (
            "La captura muestra registro, empresa, ingrediente, nombres comerciales, "
            "usos listados y vigencia 19/06/2028; no muestra dosis, plagas por cultivo "
            "ni fecha de consulta."
        ),
        "resultado": "APROBADO" if exalt_aprobado else "PENDIENTE",
        "revision_asistida_completa": bool(candidatos_exalt)
        and all(
            ficha.estado_revision_documental
            in {
                "REVISADO_POR_AGENTE_PENDIENTE_ETIQUETA_OFICIAL",
                "REVISADO_POR_AGENTE_PENDIENTE_APROBACION_HUMANA",
                "APROBADO_CON_CRITERIO_NUEVO_2026_11_23",
            }
            for ficha in candidatos_exalt
        ),
        "etiqueta_oficial_verificada": bool(candidatos_exalt)
        and all(
            ficha.evidencia_documental.get("etiqueta_oficial_verificada") is not None
            and ficha.evidencia_documental["etiqueta_oficial_verificada"].valor is True
            for ficha in candidatos_exalt
        ),
        "aprobacion_corpus_elegible": exalt_aprobado,
        "motivo_bloqueo": (
            None
            if exalt_aprobado
            else (
                "Criterio de evidencia (2026-11-23): requiere etiqueta de fabricante, consulta COFEPRIS "
                "y registro de aprobación humana formal en data/aprobaciones/<id_registro>.json."
            )
        ),
        "fichas": [
            {
                "id_registro": f.id_registro,
                "estado": f.estado_revision_documental,
                "revision_documental_aprobada": f.revision_documental_aprobada,
                "evidencia_completa_y_vigente": (
                    f.estado_revision_documental
                    in {
                        "REVISADO_POR_AGENTE_PENDIENTE_ETIQUETA_OFICIAL",
                        "REVISADO_POR_AGENTE_PENDIENTE_APROBACION_HUMANA",
                        "APROBADO_CON_CRITERIO_NUEVO_2026_11_23",
                    }
                ),
                "evidencia_por_campo": serializar_evidencia_campos(
                    f.evidencia_documental
                ),
            }
            for f in candidatos_exalt
        ],
    }
    informe_busqueda = construir_informe_busqueda_documental_exalt()
    with ruta_busqueda.open("w", encoding="utf-8") as archivo:
        json.dump(informe_busqueda, archivo, ensure_ascii=False, indent=2)
    informe_revision["corroboracion_documental_fabricante"] = {
        "archivo": EXALT_DOCUMENTARY_SEARCH_REPORT,
        "resultado": informe_busqueda["resultado"],
        "sha256_fuente": informe_busqueda["fuente_fabricante"]["sha256_actual"],
        "estado_hash_fuente": informe_busqueda["fuente_fabricante"]["estado_hash"],
        "elegible_para_aprobacion_corpus": False,
    }
    with ruta_revision.open("w", encoding="utf-8") as f:
        json.dump(informe_revision, f, ensure_ascii=False, indent=2)

    return {
        "total_procesadas": len(fichas),
        "total_validadas_rag": len(validadas),
        "total_pendientes_revision": len(pendientes),
        "total_candidatos_exalt": len(candidatos_exalt),
        "ruta_vademecum": ruta_vademecum,
        "ruta_chunks": ruta_chunks,
        "ruta_motor_rag": ruta_motor_rag,
        "ruta_pendientes": ruta_pendientes,
        "ruta_candidatos": ruta_candidatos,
        "ruta_revision_documental": ruta_revision,
        "ruta_busqueda_documental": ruta_busqueda,
    }


def versiones_dependencias() -> dict[str, str]:
    """Registra las versiones instaladas de las dependencias declaradas."""
    versiones: dict[str, str] = {}
    for linea in (
        (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    ):
        requisito = linea.strip()
        if not requisito or requisito.startswith("#"):
            continue
        nombre = re.split(r"[<=>~!;\[]", requisito, maxsplit=1)[0].strip()
        try:
            versiones[nombre] = importlib.metadata.version(nombre)
        except importlib.metadata.PackageNotFoundError:
            versiones[nombre] = "no instalado"
    return versiones


def crear_instrucciones_paquete() -> str:
    """Devuelve pasos reproducibles y límites de uso del corpus."""
    return """# Instrucciones del paquete de corpus M1

1. Descomprima este paquete en la raiz de una copia de PhytoRAG-Tropical.
2. Use Python 3.10 o superior. La version usada para generar este paquete se
   registra en `MANIFEST.md`; no cambie `requirements.txt` para acomodar otro
   interprete.
3. Instale las dependencias con `python -m pip install -r requirements.txt`.
4. Ejecute `python src/data_ingest.py` para regenerar las extracciones y los
   JSON.
5. `data/processed/corpus_motor_rag.json` es el contrato plano de entrada para
   MotorPhytoRAG. En la ejecucion reproducible del PR contiene una lista vacia
   porque no hay aprobaciones humanas autenticas. Sus claves incluyen `id`,
   `texto_completo`, `cultivo`, `problema_fitosanitario`, `ingrediente_activo`,
   `registro_sanitario_cofepris`, `dosis_autorizada`,
   `intervalo_seguridad_dias`, `aprobado_omri` y trazabilidad.
6. `data/processed/chunks_corpus.json` es el contrato estructurado equivalente
   (`id_documento`, `texto`, `metadatos`) y tambien queda vacio.
   El motor debe leer exclusivamente `corpus_motor_rag.json`; no debe cargar
   auditorias, candidatos ni cuarentenas.
7. `data/processed/chunks_candidatos_revision.json` contiene las tres fichas
   Exalt separadas por combinacion y no debe indexarse. Engeo y SENASICA siguen
   fuera del corpus aprobado. `data/processed/registros_pendientes_revision.json`
   contiene los registros en cuarentena.
   Los nombres canonicos de cultivo para coordinar con Sofía son `Limonero`,
   `Mango` y `Papayo`.
8. Exalt permanece pendiente de etiqueta oficial verificable, confirmacion de
    formulacion y aprobacion humana. Toda ficha requiere
    `data/aprobaciones/<id_registro>.json` con `id_registro`, `aprobado_por`,
    `fecha_aprobacion`, `sha256_documento_revisado`, `sha256_ficha_aprobada` y
    `firma_ed25519`. La firma autentica esos campos en JSON canonico. La huella
    cubre el modelo completo
    y el contrato RAG, excepto el estado de verificacion, la bandera de aprobacion
    y observaciones, que el pipeline deriva o actualiza durante la clasificacion.
    La variable externa
    `PHYTORAG_REVIEWER_PUBLIC_KEYS` debe contener un objeto JSON que mapee los
    nombres autorizados a claves publicas Ed25519 Base64 de 32 bytes. No se
    incluyen claves privadas ni claves publicas reales en el paquete. El hash
    debe coincidir con el documento actual.

Las cuatro fuentes publicas se descargan y validan automaticamente. La captura
manual de COFEPRIS Exalt debe obtenerse siguiendo `data/raw/README.md`; si falta,
la ejecucion se detiene indicando ese paso. Las solicitudes y datos de contacto
se conservan fuera del paquete.
"""


def crear_manifiesto_y_paquete() -> Path:
    """Genera manifiesto reproducible y ZIP con fuentes, salidas e instrucciones."""
    ruta_manifiesto = PROJECT_ROOT / "MANIFEST.md"
    ruta_instrucciones = PROJECT_ROOT / "INSTRUCCIONES.md"
    ruta_paquete = PROJECT_ROOT / "data-m1-corpus-revisado.zip"
    ruta_instrucciones.write_text(crear_instrucciones_paquete(), encoding="utf-8")

    archivos = [
        *(DATA_RAW / nombre for nombre in PACKAGE_RAW_FILES),
        *(
            DATA_EVIDENCE / path.name
            for path in DATA_EVIDENCE.glob("*")
            if path.is_file()
        ),
        *(
            DATA_APPROVALS / path.name
            for path in DATA_APPROVALS.glob("*.json")
            if path.is_file()
        ),
        *(DATA_PROCESSED / nombre for nombre in PACKAGE_PROCESSED_FILES),
        PROJECT_ROOT / "src" / "data_ingest.py",
        PROJECT_ROOT / "tests" / "test_data_ingest.py",
        PROJECT_ROOT / "requirements.txt",
        ruta_instrucciones,
    ]
    archivos = [path for path in archivos if path.is_file()]
    filas = []
    for ruta in archivos:
        relativo = ruta.relative_to(PROJECT_ROOT).as_posix()
        filas.append(
            f"| `{relativo}` | {ruta.stat().st_size} | `{hash_sha256(ruta)}` |"
        )

    hashes = {
        EXALT_LABEL: hash_sha256(DATA_RAW / EXALT_LABEL),
        COFEPRIS_EXALT_EVIDENCE: hash_sha256(DATA_EVIDENCE / COFEPRIS_EXALT_EVIDENCE),
    }
    informe_path = DATA_PROCESSED / EXALT_REVIEW_REPORT
    if informe_path.is_file():
        informe = json.loads(informe_path.read_text(encoding="utf-8"))
    else:
        informe = {
            "resultado": "PENDIENTE",
            "motivo_bloqueo": "No se generó el informe de revisión documental.",
        }
    estado_revision = (
        "revisión asistida por agente; fichas pendientes de etiqueta oficial"
    )
    motivo_texto = informe.get("motivo_bloqueo", "Sin detalle de bloqueo.")
    commit_base = "454225a2958da55ed2961f19f173589c1272a7ed"
    consulta_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        check=False,
        cwd=PROJECT_ROOT,
        text=True,
    )
    commit_paquete = (
        consulta_commit.stdout.strip()
        if consulta_commit.returncode == 0
        else "no disponible (metadatos Git ausentes)"
    )
    manifiesto_lineas = [
        "# Manifiesto de datos PhytoRAG-Tropical — M1\n\n"
        + f"- Commit base de datos/código verificado: `{commit_base}`.\n"
        + f"- Commit de código incluido al generar este paquete: `{commit_paquete}`.\n"
        + f"- SHA-256 del código de ingesta ejecutado: `{hash_sha256(PROJECT_ROOT / 'src' / 'data_ingest.py')}`.\n"
        + f"- Python: `{platform.python_version()}`.\n"
        + f"- Estado de revisión asistida Exalt: **{estado_revision}**.\n"
        + f"- Observaciones de revisión: {motivo_texto}\n"
        + f"- Revisor documental: `{EXALT_AGENT_REVIEWER}` (agente; no humano).\n"
        + f"- Fecha de cotejo: `{EXALT_AGENT_REVIEWED_AT}`.\n"
        + "- La captura se inspeccionó visualmente; no se trató como validación OCR.\n"
        + "- Los hashes listados identifican las versiones exactas incluidas en este paquete.\n\n"
        + "## Hashes SHA-256 y tamaños\n\n"
        + "| Archivo | Bytes | SHA-256 |\n|---|---:|---|\n"
        + "\n".join(filas)
        + "\n\n## Versiones instaladas\n\n"
        + "| Dependencia | Versión |\n|---|---|\n"
        + "\n".join(
            f"| `{nombre}` | `{version}` |"
            for nombre, version in versiones_dependencias().items()
        )
        + "\n\n## Estado del cotejo documental\n\n"
        + f"- Captura COFEPRIS Exalt: `{hashes[COFEPRIS_EXALT_EVIDENCE]}`.\n"
        + f"- Etiqueta ilustrativa Exalt: `{hashes[EXALT_LABEL]}`.\n"
        + "- Ficha técnica de Corteva (respaldo del fabricante, no etiqueta autorizada): "
        + f"`{EXALT_CORTEVA_TECHNICAL_SHEET_URL}`.\n"
        + "- SHA-256 de esa ficha: "
        + f"`{hash_sha256(DATA_RAW / EXALT_CORTEVA_TECHNICAL_SHEET)}`.\n"
        + "- La ficha respalda las tres combinaciones, dosis e IS, pero no confirma "
        + "la formulación como suspensión concentrada.\n"
        + "- No se localizó una etiqueta autorizada vigente; las fichas Exalt siguen "
        + "pendientes y no indexables.\n"
        + "- Fecha de consulta COFEPRIS de la captura: `2026-10-01`, "
        + "confirmada por Ricardo como fecha de realización; no aparece como "
        + "texto visible en la imagen.\n"
        + "- SENASICA se conserva como información epidemiológica general; Engeo "
        + "sigue pendiente por inconsistencia de unidades.\n"
        + "- Se incluyen listas OMRI NOP/COR del 2026-10-08, la Ley de Productos "
        + "Orgánicos, su Reglamento, los Lineamientos DOF de 2013, su versión "
        + "modificada de 2020 que reproduce el Anexo 1 y el cambio de ese Anexo "
        + "de 2023; no acreditan certificación de producto ni equivalencia "
        + "OMRI-LPO.\n"
        + "- La consulta de texto de la lista LPO no sustituye el cotejo con su "
        + "versión digitalizada; Exalt y Engeo permanecen sin aprobación orgánica.\n"
        + "- `investigacion_documental_bloqueos.json` conserva URLs, hashes, "
        + "hallazgos y límites de las fuentes consultadas; se excluye del ZIP "
        + "porque contiene datos de contacto y borradores.\n"
        + "- Los borradores y estados de las solicitudes se conservan fuera del ZIP "
        + "en `solicitudes_documentales_local.json`; los datos de contacto no se "
        + "incluyen en este paquete.\n"
        + "- Aprobación humana: no registrada ni atribuida.\n"
        + "- Toda ficha requiere aprobación humana versionada en "
        + "`data/aprobaciones/<id_registro>.json`, firmada con Ed25519 sobre "
        + "el identificador, revisor, fecha, SHA-256 del documento y huella "
        + "canónica del contenido sustantivo exportado al corpus. "
        + "`PHYTORAG_REVIEWER_PUBLIC_KEYS` debe configurarse fuera del repositorio "
        + "como objeto JSON de nombres autorizados a claves públicas Base64 de "
        + "32 bytes; sin una clave válida la aprobación falla cerrada. El hash "
        + "del documento y la huella de ficha deben coincidir con los datos "
        + "actuales.\n"
        + "- Fuentes públicas faltantes se descargan y validan contra hashes "
        + "esperados; la captura COFEPRIS Exalt requiere el procedimiento de "
        + "`data/raw/README.md`. La captura exacta se conserva en "
        + "`data/evidencia/Consulta_COFEPRIS_Exalt.png`.\n"
        + "- Nombres canónicos coordinados: `Limonero`, `Mango` y `Papayo`.\n"
    ]
    manifiesto_lineas.append(
        "- No se aprueba Exalt para indexación hasta confirmar la etiqueta autorizada "
        "vigente y la formulación del registro.\n"
    )
    manifiesto = "".join(manifiesto_lineas)
    ruta_manifiesto.write_text(manifiesto, encoding="utf-8")

    archivos_paquete = [*archivos, ruta_manifiesto]
    with zipfile.ZipFile(
        ruta_paquete, "w", compression=zipfile.ZIP_DEFLATED
    ) as paquete:
        for ruta in archivos_paquete:
            paquete.write(
                ruta,
                arcname=ruta.relative_to(PROJECT_ROOT).as_posix(),
            )
    return ruta_paquete


# ==============================================================================
# 4. Punto de Entrada
# ==============================================================================

if __name__ == "__main__":
    import argparse
    import contextlib
    import sys

    parser = argparse.ArgumentParser(description="Procesa fichas fitosanitarias.")
    parser.add_argument(
        "--candidatas",
        type=Path,
        help="Archivo JSON con la lista completa de fichas candidatas a procesar",
    )
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        with contextlib.suppress(AttributeError, ValueError):
            sys.stdout.reconfigure(encoding="utf-8")

    # Evita que una ejecución fallida deje fichas previamente aprobadas indexables.
    clasificar_y_exportar([])
    if args.candidatas is not None:
        resultado = clasificar_y_exportar(cargar_fichas_candidatas(args.candidatas))
        print(
            f"[RESULTADO] {resultado['total_procesadas']} fichas procesadas; "
            f"{resultado['total_validadas_rag']} aprobadas; "
            f"{resultado['total_pendientes_revision']} en cuarentena."
        )
        sys.exit(0)
    print("[DATA LEAD] Procesando documento primario oficial de SENASICA...")

    # 1. Localizar y asegurar documento en data/raw/
    ruta_pdf = descargar_ficha_senasica_diaphorina()
    print(f"[RAW] Documento primario asegurado: {ruta_pdf}")

    # 2. Extraer evidencia trazable mediante pypdf
    ficha_extraida = extraer_ficha_desde_pdf_senasica(ruta_pdf)

    # 3. Clasificar y exportar (cuarentena de incompletos vs aprobados)
    ruta_documentos = extraer_documentos_productos()
    ficha_engeo = crear_ficha_engeo_pendiente(ruta_documentos)
    fichas_exalt = crear_fichas_exalt_validadas(ruta_documentos)

    fichas_a_procesar = [
        ficha_extraida,
        ficha_engeo,
        *fichas_exalt,
    ]
    resultado = clasificar_y_exportar(fichas_a_procesar)

    print("\n[RESULTADO DE AUDITORÍA Y TRAZABILIDAD]")
    print(
        f"  * Documento analizado (SENASICA): {ficha_extraida.trazabilidad.documento_o_url}"
    )
    print(f"  * Ubicación consultada: {ficha_extraida.trazabilidad.ubicacion_fuente}")
    print(f"  * Cultivo identificado: {ficha_extraida.cultivo}")
    print(f"  * Problema fitosanitario: {ficha_extraida.problema_fitosanitario}")
    print(f"  * Ingrediente activo: {ficha_extraida.ingrediente_activo} (FALTANTE)")
    print(f"  * Registro COFEPRIS: {ficha_extraida.registro_cofepris} (FALTANTE)")
    print(f"  * Dosis numérica: {ficha_extraida.dosis} (FALTANTE)")
    print(f"  * Intervalo seguridad (is_dias): {ficha_extraida.is_dias} (FALTANTE)")
    print(f"  * Aprobación OMRI: {ficha_extraida.aprobado_omri} (DESCONOCIDO)")
    print(f"  * Campos faltantes detectados: {ficha_extraida.campos_faltantes()}")

    print(f"\n[FICHAS CANDIDATAS EXALT ({len(fichas_exalt)})]")
    for f_val in fichas_exalt:
        print("  --------------------------------------------------")
        print(f"  * ID: {f_val.id_registro}")
        print(f"  * Cultivo: {f_val.cultivo}")
        print(f"  * Plaga: {f_val.problema_fitosanitario}")
        print(f"  * Producto: {f_val.producto_comercial} ({f_val.ingrediente_activo})")
        print(f"  * Registro COFEPRIS: {f_val.registro_cofepris}")
        print(
            f"  * Dosis transcrita: {f_val.dosis.texto_etiqueta} "
            f"{f_val.dosis.unidad if f_val.dosis else ''}"
        )
        print(
            f"  * Intervalo seguridad (IS): {f_val.is_dias} día | "
            f"Reingreso: {f_val.periodo_reingreso_horas} horas"
        )
        print(
            f"  * Estado de revisión: {f_val.estado_revision_documental} "
            f"(aprobada para RAG: {f_val.revision_documental_aprobada})"
        )
        print(f"  * Fuentes con hash registrado: {len(f_val.fuentes_adicionales) + 1}")

    print(
        f"\n[ESTATUS DEL CORPUS]\n"
        f"  * Fichas aprobadas para RAG (Sofía): {resultado['total_validadas_rag']}\n"
        f"  * Fichas en cuarentena (revisión): {resultado['total_pendientes_revision']}\n"
        f"  * Chunks candidatos separados: {resultado['total_candidatos_exalt']}\n"
        f"  * Vademécum aprobado: {resultado['ruta_vademecum']}\n"
        f"  * Chunks aprobados: {resultado['ruta_chunks']}\n"
        f"  * Chunks candidatos (no indexar): {resultado['ruta_candidatos']}\n"
        f"  * Archivo de pendientes: {resultado['ruta_pendientes']}\n"
        f"  * Informe campo por campo: {resultado['ruta_revision_documental']}"
    )

    print(f"[REVISION] Documentos de productos guardados en: {ruta_documentos}")
    ruta_paquete = crear_manifiesto_y_paquete()
    print(f"[PAQUETE] Datos, manifiesto e instrucciones: {ruta_paquete}")
