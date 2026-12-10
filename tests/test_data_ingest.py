"""Pruebas de evidencia documental asistida y chunks separados para Issue #1."""

import base64
import json
import tempfile
import unicodedata
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from src.data_ingest import (
    COFEPRIS_EXALT_EVIDENCE,
    DATA_EVIDENCE,
    EXALT_COMBINACIONES,
    EXALT_CORTEVA_TECHNICAL_SHEET_SHA256,
    EXALT_LABEL,
    EXALT_REVIEW_REPORT,
    REVIEWER_PUBLIC_KEYS_ENV,
    CitaEvidencia,
    DosisEspecificacion,
    EvidenciaCampo,
    FichaFitosanitaria,
    RegistroAprobacionHumana,
    TrazabilidadFuente,
    asegurar_fuente_publica,
    cargar_fichas_candidatas,
    clasificar_y_exportar,
    construir_evidencia_campos_exalt,
    construir_informe_busqueda_documental_exalt,
    construir_texto_exalt,
    hash_sha256,
    hash_sha256_ficha_aprobada,
    puede_aprobar_exalt,
    puede_aprobar_ficha,
    serializar_ficha_motor_rag,
    serializar_metadatos_ficha,
    serializar_payload_aprobacion_humana,
    validar_aprobacion_humana,
    validar_evidencia_documental_exalt,
)


def escribir_pdf_temporal(
    ruta: Path, paginas: list[str], incluir_texto: bool = True
) -> None:
    """Escribe páginas PDF con texto extraíble usando pypdf."""
    escritor = PdfWriter()
    for texto in paginas:
        pagina = escritor.add_blank_page(width=612, height=792)
        if not incluir_texto:
            continue
        fuente = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        referencia_fuente = escritor._add_object(fuente)
        pagina[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): referencia_fuente}
                )
            }
        )
        texto_ascii = unicodedata.normalize("NFKD", texto)
        texto_ascii = texto_ascii.encode("ascii", "ignore").decode("ascii")
        lineas = texto_ascii.splitlines() or [texto_ascii]
        operaciones = [b"BT /F1 8 Tf 36 750 Td"]
        for linea in lineas:
            literal = (
                (linea + " ")
                .encode("ascii")
                .replace(b"\\", b"\\\\")
                .replace(b"(", b"\\(")
                .replace(b")", b"\\)")
            )
            operaciones.extend((b"(" + literal + b") Tj", b"T*"))
        operaciones.append(b"ET")
        contenido = DecodedStreamObject()
        contenido.set_data(b"\n".join(operaciones))
        pagina[NameObject("/Contents")] = escritor._add_object(contenido)

    with ruta.open("wb") as archivo:
        escritor.write(archivo)


def documento_exalt_minimo() -> dict:
    """Crea páginas sintéticas para comprobar citas y límites de cada chunk."""
    pagina_1 = (
        'Ilustración para Consulta. " ESTE DOCUMENTO TIENE FINES ILUSTRATIVOS '
        'ÚNICAMENTE. NO ES UNA ETIQUETA REAL." REV. 12/12/2025\n'
        "Spinetoram: (mezcla de Spinosyn J y Spinosyn L) 5.87\n"
        "REGISTRO SANITARIO No.: RSCO-INAC-0103X-301-064-006\n"
        "TITULAR DEL REGISTRO, IMPORTADOR Y DISTRIBUIDOR POR: "
        "CORTEVA MX, S. A. DE C.V.\n"
        "Lago Alberto No. 319, Piso 17, Col. Granada, "
        "Miguel Hidalgo, Ciudad de México, México"
    )
    pagina_2 = (
        "Durante el manejo, preparación de la mezcla, aplicación, "
        "siempre utilice guantes, careta y ropa limpia. "
        "Después de haber usado su ropa protectora contaminada.\n"
        "ESTE PRODUCTO ES ALTAMENTE TÓXICO PARA ABEJAS. NO LO APLIQUE "
        "CUANDO EL CULTIVO O LAS MALEZAS ESTÁN EN FLOR O CUANDO LAS "
        "ABEJAS SE ENCUENTRAN LIBANDO."
    )
    pagina_3 = (
        "CULTIVO PLAGA DOSIS  mL/ha RECOMENDACIONES\n"
        "Maíz  (1 día grano) Gusano cogollero 100\n"
        "(3 días forraje) Spodoptera frugiperda.\n"
        "Periodo de reentrada a las áreas tratadas: 4 horas. "
        "(IS) Intervalo de Seguridad: Días que deben transcurrir entre "
        "la última aplicación y la cosecha. (SL) Sin Límite.\n"
        "MÉTODOS PARA PREPARAR Y APLICAR EL PRODUCTO.\n"
        "Durante la preparación y aplicación del producto, utilice protección.\n"
        "En aplicaciones terrestres en solanáceas se recomienda otra dosis.\n"
        "CONTRAINDICACIONES. No aplique con viento.\n"
        "INCOMPATIBILIDAD. No se recomienda mezclar Exalt® en mezclas de "
        "tanque. Si desea mezclar, la mezcla se hará con productos registrados "
        "en los cultivos recomendados en esta etiqueta, sin embargo es necesario "
        "realizar una prueba de compatibilidad y fitotoxicidad previa a la aplicación.\n"
        "FITOTOXICIDAD. No es fitotóxico según la etiqueta.\n"
        "Exalt® no debe alternarse o ser mezclado con cualquier insecticida "
        "al que ya se haya desarrollado resistencia."
    )
    pagina_4 = (
        "CULTIVO PLAGA DOSIS  mL/ha RECOMENDACIONES\n"
        "Limonero, Lima, Naranjo, Psílido Asiático 400 - 600 "
        "Realizar una aplicación al follaje.\n"
        "Tangerino, Toronjo, de los cítricos ninfas.\n"
        "Cidro, Mandarino (1) Diaphorina citri de los árboles tratados para "
        "asegurar una buena cobertura del follaje.\n"
        "Minador de la hoja 200 - 400 otra recomendación."
    )
    pagina_5 = (
        "CULTIVO PLAGA DOSIS  mL/ha RECOMENDACIONES\n"
        "Mango \n(1)\nTrips de las flores\nFrankliniella occidentalis\n"
        "400-600 Realizar 2 aplicaciones foliares a las inflorescencias; "
        "volumen 600 L de agua/ha.\n"
        "Papayo \n(1)\nGusano soldado\nSpodoptera exigua\n"
        "200 - 300 Realizar una aplicación foliar; "
        "volumen de aplicación sugerido 450-550 L de agua/ha.\n"
        "Sorgo (21) Gusano cogollero Spodoptera frugiperda 75-100.\n"
    )
    return {
        "paginas": [
            {"pagina": 1, "texto": pagina_1},
            {"pagina": 2, "texto": pagina_2},
            {"pagina": 3, "texto": pagina_3},
            {"pagina": 4, "texto": pagina_4},
            {"pagina": 5, "texto": pagina_5},
        ]
    }


class EvidenciaDocumentalExaltTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clave_privada_revisor = Ed25519PrivateKey.generate()
        clave_publica = self.clave_privada_revisor.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw
        )
        patch_claves = patch.dict(
            "os.environ",
            {
                REVIEWER_PUBLIC_KEYS_ENV: json.dumps(
                    {
                        "Dr. Carlos Flores": base64.b64encode(clave_publica).decode(
                            "ascii"
                        )
                    }
                )
            },
        )
        patch_claves.start()
        self.addCleanup(patch_claves.stop)

        self.documento = documento_exalt_minimo()
        self.paginas = {
            pagina["pagina"]: pagina["texto"] for pagina in self.documento["paginas"]
        }
        self.directorio_temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.directorio_temporal.cleanup)
        self.directorio_raw = Path(self.directorio_temporal.name)
        self.pdf_etiqueta = self.directorio_raw / EXALT_LABEL
        escribir_pdf_temporal(
            self.pdf_etiqueta,
            [pagina["texto"] for pagina in self.documento["paginas"]],
        )
        patcher = patch("src.data_ingest.DATA_RAW", self.directorio_raw)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.hashes = {
            EXALT_LABEL: hash_sha256(self.pdf_etiqueta),
            COFEPRIS_EXALT_EVIDENCE: hash_sha256(
                DATA_EVIDENCE / COFEPRIS_EXALT_EVIDENCE
            ),
        }
        patch_hashes = patch.dict(
            "src.data_ingest.EXALT_REVIEWED_SOURCE_HASHES", self.hashes
        )
        patch_hashes.start()
        self.addCleanup(patch_hashes.stop)

    def crear_aprobacion(
        self,
        id_registro: str,
        sha256_documento: str,
        aprobado_por: str = "Dr. Carlos Flores",
        ficha: FichaFitosanitaria | None = None,
        sha256_ficha: str | None = None,
    ) -> RegistroAprobacionHumana:
        if ficha is not None:
            sha256_ficha = hash_sha256_ficha_aprobada(ficha)
        aprobacion = RegistroAprobacionHumana(
            id_registro=id_registro,
            aprobado_por=aprobado_por,
            fecha_aprobacion="2026-11-23",
            sha256_documento_revisado=sha256_documento,
            sha256_ficha_aprobada=sha256_ficha or "0" * 64,
            firma_ed25519=base64.b64encode(bytes(64)).decode("ascii"),
        )
        firma = self.clave_privada_revisor.sign(
            serializar_payload_aprobacion_humana(aprobacion)
        )
        return aprobacion.model_copy(
            update={"firma_ed25519": base64.b64encode(firma).decode("ascii")}
        )

    def crear_ficha_para_aprobacion(
        self,
        id_registro: str,
        documento: Path,
        *,
        cultivo: str = "Limonero",
        dosis_minima: float = 400,
    ) -> FichaFitosanitaria:
        return FichaFitosanitaria(
            id_registro=id_registro,
            cultivo=cultivo,
            problema_fitosanitario="Diaphorina citri",
            producto_comercial="Exalt",
            ingrediente_activo="spinetoram",
            registro_cofepris="RSCO-TEST",
            dosis=DosisEspecificacion(
                minima=dosis_minima,
                maxima=600,
                unidad="mL/ha",
                texto_etiqueta="400 - 600",
            ),
            is_dias=1,
            texto_fragmento="Ficha sintética de prueba",
            trazabilidad=TrazabilidadFuente(
                documento_o_url=str(documento),
                ubicacion_fuente="Página 1",
                sha256=hash_sha256(documento),
            ),
        )

    def evidencia_aprobable(self) -> dict[str, EvidenciaCampo]:
        evidencia_exalt = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        return {
            "etiqueta_fabricante_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[
                    CitaEvidencia(
                        archivo=EXALT_LABEL,
                        sha256=self.hashes[EXALT_LABEL],
                        ubicacion="Página 1",
                        fragmento="REGISTRO SANITARIO No.: RSCO-INAC-0103X-301-064-006",
                        metodo_verificacion="extraccion_textual_pdf",
                        alcance="Identificación del fabricante en la etiqueta.",
                    )
                ],
            ),
            "consulta_cofepris_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[evidencia_exalt["producto_comercial"].citas[0]],
            ),
            "producto_comercial": evidencia_exalt["producto_comercial"],
            "is_dias": evidencia_exalt["is_dias"],
        }

    def test_metadatos_exportados_incluyen_dosis_y_campos_canonicos(self) -> None:
        ficha = FichaFitosanitaria(
            id_registro="FICH-TEST-001",
            cultivo="Limonero",
            problema_fitosanitario="Diaphorina citri",
            ingrediente_activo="spinetoram",
            registro_cofepris="RSCO-TEST",
            dosis=DosisEspecificacion(
                minima=400,
                maxima=600,
                unidad="mL/ha",
                texto_etiqueta="400 - 600",
            ),
            aprobado_omri=None,
            trazabilidad=TrazabilidadFuente(
                documento_o_url="etiqueta.pdf",
                ubicacion_fuente="Página 4",
                sha256="a" * 64,
            ),
            evidencia_documental={
                "marcador_grupo_cultivos": EvidenciaCampo(
                    valor="(1)",
                    estado="respaldado_solo_en_documento_ilustrativo",
                )
            },
        )

        metadatos = serializar_metadatos_ficha(ficha)

        self.assertEqual(metadatos["dosis"]["texto_etiqueta"], "400 - 600")
        self.assertEqual(metadatos["dosis"]["unidad"], "mL/ha")
        self.assertEqual(metadatos["cultivo"], "Limonero")
        self.assertEqual(metadatos["problema_fitosanitario"], "Diaphorina citri")
        self.assertEqual(metadatos["ingrediente_activo"], "spinetoram")
        self.assertEqual(metadatos["registro_cofepris"], "RSCO-TEST")
        self.assertIsNone(metadatos["is_dias"])
        self.assertIsNone(metadatos["aprobado_omri"])

    def test_contrato_motor_rag_preserva_texto_y_desconocidos(self) -> None:
        ficha = FichaFitosanitaria(
            id_registro="FICH-TEST-002",
            cultivo="Limonero",
            problema_fitosanitario="Diaphorina citri",
            producto_comercial="Exalt",
            ingrediente_activo="spinetoram",
            registro_cofepris="RSCO-TEST",
            dosis=DosisEspecificacion(
                minima=400,
                maxima=600,
                unidad="mL/ha",
                texto_etiqueta="400 - 600",
            ),
            is_dias=1,
            aprobado_omri=None,
            texto_fragmento="Texto documental completo.",
            trazabilidad=TrazabilidadFuente(
                documento_o_url="etiqueta.pdf",
                ubicacion_fuente="Página 4",
                sha256="b" * 64,
            ),
        )

        contrato = serializar_ficha_motor_rag(ficha)

        self.assertEqual(contrato["id"], "FICH-TEST-002")
        self.assertEqual(contrato["texto_completo"], "Texto documental completo.")
        self.assertEqual(contrato["dosis_autorizada"], "400 - 600 mL/ha")
        self.assertEqual(contrato["intervalo_seguridad_dias"], 1)
        self.assertIsNone(contrato["aprobado_omri"])
        self.assertIsNone(contrato["compatible_exportacion_usda"])
        self.assertEqual(contrato["trazabilidad_fuente"]["sha256"], "b" * 64)

    def test_chunks_separan_combinaciones_y_conservan_restricciones(self) -> None:
        chunks = {
            combinacion["cultivo"]: construir_texto_exalt(self.documento, combinacion)
            for combinacion in EXALT_COMBINACIONES
        }

        limonero = chunks["Limonero"]
        self.assertIn("--- Tabla de usos; página 4;", limonero)
        self.assertIn("Diaphorina citri", limonero)
        self.assertIn("400 - 600", limonero)
        self.assertIn("Marcador de grupo de cultivos: (1)", limonero)
        self.assertNotIn("Minador de la hoja", limonero)

        mango = chunks["Mango"]
        self.assertIn("Frankliniella occidentalis", mango)
        self.assertNotIn("Diaphorina citri", mango)
        self.assertNotIn("Spodoptera exigua", mango)

        papayo = chunks["Papayo"]
        self.assertIn("Spodoptera exigua", papayo)
        self.assertNotIn("Frankliniella occidentalis", papayo)
        self.assertNotIn("Spodoptera frugiperda", papayo)
        for texto in chunks.values():
            self.assertIn("mL/ha", texto)
            self.assertIn("4 horas", texto)
            self.assertIn("Intervalo de Seguridad", texto)
            self.assertIn("protección", texto.lower())
            self.assertIn("ABEJAS", texto)
            self.assertIn("INCOMPATIBILIDAD", texto)
            self.assertIn("ilustrativo", texto)

    def test_evidencia_por_campo_cita_fuente_pagina_fragmento_y_hash(self) -> None:
        for combinacion in EXALT_COMBINACIONES:
            with self.subTest(cultivo=combinacion["cultivo"]):
                evidencia = construir_evidencia_campos_exalt(
                    self.documento, combinacion, self.hashes
                )
                completa, motivos = validar_evidencia_documental_exalt(
                    evidencia, self.hashes
                )
                self.assertTrue(completa, motivos)
                self.assertEqual(evidencia["dosis"].valor, combinacion["dosis_texto"])
                self.assertEqual(evidencia["dosis"].citas[0].archivo, EXALT_LABEL)
                self.assertIn(
                    f"Página {combinacion['pagina']}",
                    evidencia["dosis"].citas[0].ubicacion,
                )
                self.assertEqual(
                    evidencia["dosis"].citas[0].sha256,
                    self.hashes[EXALT_LABEL],
                )
                self.assertTrue(
                    all(
                        cite.archivo != COFEPRIS_EXALT_EVIDENCE
                        for cite in evidencia["dosis"].citas
                    )
                )
                fragmento_fila = evidencia["cultivo"].citas[0].fragmento
                cultivos_ajenos = {
                    "Limonero": ("Minador de la hoja",),
                    "Mango": ("Papayo", "Spodoptera exigua"),
                    "Papayo": ("Sorgo", "Spodoptera frugiperda"),
                }[combinacion["cultivo"]]
                for dato_ajeno in cultivos_ajenos:
                    self.assertNotIn(dato_ajeno, fragmento_fila)

    def test_valores_desconocidos_se_conservan_sin_inferencia(self) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        for nombre in (
            "fecha_consulta_cofepris",
            "aprobado_omri",
            "compatibilidad_exportacion",
            "nombre_cientifico_cultivo",
        ):
            self.assertIsNone(evidencia[nombre].valor)
            self.assertEqual(evidencia[nombre].estado, "desconocido")
            self.assertTrue(evidencia[nombre].motivo)

    def test_revision_asistida_no_requiere_firma_humana_ni_aprueba_etiqueta(
        self,
    ) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        completa, motivos = validar_evidencia_documental_exalt(evidencia, self.hashes)
        self.assertTrue(completa, motivos)
        self.assertFalse(puede_aprobar_exalt(evidencia, completa))

    def test_is_dias_nulo_conserva_estado_desconocido(self) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        evidencia["is_dias"] = EvidenciaCampo(
            valor=None,
            estado="desconocido",
            motivo="La fuente no permite determinar el intervalo de seguridad.",
        )

        completa, motivos = validar_evidencia_documental_exalt(evidencia, self.hashes)

        self.assertTrue(completa, motivos)
        self.assertIsNone(evidencia["is_dias"].valor)
        ficha = FichaFitosanitaria(
            id_registro="FICH-TEST-IS-NULL",
            cultivo="Limonero",
            problema_fitosanitario="Diaphorina citri",
            is_dias=None,
            trazabilidad=TrazabilidadFuente(
                documento_o_url="etiqueta.pdf",
                ubicacion_fuente="Página 1",
                sha256=None,
            ),
        )
        self.assertIsNone(serializar_metadatos_ficha(ficha)["is_dias"])

    def test_valores_producto_e_is_requieren_coincidencia_textual_completa(
        self,
    ) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        producto_falso = {
            **evidencia,
            "producto_comercial": evidencia["producto_comercial"].model_copy(
                update={"valor": "Exaltante"}
            ),
        }
        completa, motivos = validar_evidencia_documental_exalt(
            producto_falso, self.hashes
        )
        self.assertFalse(completa)
        self.assertTrue(any("producto_comercial" in motivo for motivo in motivos))

        is_falso = {
            **evidencia,
            "is_dias": evidencia["is_dias"].model_copy(update={"valor": 21}),
        }
        completa, motivos = validar_evidencia_documental_exalt(is_falso, self.hashes)
        self.assertFalse(completa)
        self.assertTrue(any("is_dias" in motivo for motivo in motivos))

    def test_pdf_con_hash_correcto_rechaza_cita_inventada_y_pagina_incorrecta(
        self,
    ) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        dosis = evidencia["dosis"]
        cita = dosis.citas[0]
        self.assertEqual(cita.sha256, self.hashes[EXALT_LABEL])

        cita_inventada = cita.model_copy(update={"fragmento": "Dosis 999 L/ha"})
        evidencia_inventada = {
            **evidencia,
            "dosis": dosis.model_copy(update={"citas": [cita_inventada]}),
        }
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_inventada, self.hashes
        )
        self.assertFalse(completa)
        self.assertTrue(any("no aparece en la página" in motivo for motivo in motivos))

        cita_pagina_incorrecta = cita.model_copy(update={"ubicacion": "Página 5"})
        evidencia_pagina_incorrecta = {
            **evidencia,
            "dosis": dosis.model_copy(update={"citas": [cita_pagina_incorrecta]}),
        }
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_pagina_incorrecta, self.hashes
        )
        self.assertFalse(completa)
        self.assertTrue(any("página 5" in motivo for motivo in motivos))

    def test_pdf_sin_texto_requiere_aprobacion_humana_del_hash_exacto(self) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        escribir_pdf_temporal(
            self.pdf_etiqueta,
            ["" for _ in self.documento["paginas"]],
            incluir_texto=False,
        )
        hash_pdf_sin_texto = hash_sha256(self.pdf_etiqueta)
        hashes_sin_texto = {**self.hashes, EXALT_LABEL: hash_pdf_sin_texto}
        evidencia_sin_texto = {
            nombre: campo.model_copy(
                update={
                    "citas": [
                        cita.model_copy(update={"sha256": hash_pdf_sin_texto})
                        if cita.archivo == EXALT_LABEL
                        else cita
                        for cita in campo.citas
                    ]
                }
            )
            for nombre, campo in evidencia.items()
        }

        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_sin_texto, hashes_sin_texto
        )
        self.assertFalse(completa)
        self.assertTrue(
            any("no contiene texto extraíble" in motivo for motivo in motivos)
        )

        aprobacion = self.crear_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            hash_pdf_sin_texto,
            ficha=self.crear_ficha_para_aprobacion(
                "FICH-EXALT-LIMONERO-DIAPHORINA-001",
                self.pdf_etiqueta,
            ),
        )
        ficha_aprobada = self.crear_ficha_para_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.pdf_etiqueta,
        )
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_sin_texto,
            hashes_sin_texto,
            aprobacion=aprobacion,
            ficha=ficha_aprobada,
        )
        self.assertTrue(completa, motivos)

        aprobacion_otro_hash = aprobacion.model_copy(
            update={"sha256_documento_revisado": "0" * 64}
        )
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_sin_texto,
            hashes_sin_texto,
            aprobacion=aprobacion_otro_hash,
            ficha=ficha_aprobada,
        )
        self.assertFalse(completa)
        self.assertTrue(
            any("no contiene texto extraíble" in motivo for motivo in motivos)
        )

    def test_evidencia_completa_sin_aprobacion_humana_no_aprueba(self) -> None:
        evidencia = {
            "etiqueta_oficial_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[
                    CitaEvidencia(
                        archivo=EXALT_LABEL,
                        sha256=self.hashes[EXALT_LABEL],
                        ubicacion="Página 1",
                        fragmento="Documento ficticio de prueba",
                        metodo_verificacion="extraccion_textual_pdf",
                        alcance="Cita válida únicamente para probar la exigencia de aprobación.",
                    )
                ],
            )
        }
        self.assertFalse(
            puede_aprobar_exalt(
                evidencia,
                True,
                aprobacion=None,
                sha256_documento_actual="ficticio",
            )
        )

    def test_aprobacion_humana_valida_con_cita_y_hash_correctos(self) -> None:
        evidencia = self.evidencia_aprobable()
        ficha = self.crear_ficha_para_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.pdf_etiqueta,
        )
        aprobacion = self.crear_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.hashes[EXALT_LABEL],
            ficha=ficha,
        )
        self.assertFalse(
            puede_aprobar_exalt(
                evidencia,
                True,
                aprobacion=aprobacion,
                sha256_documento_actual=self.hashes[EXALT_LABEL],
                ficha=ficha,
            )
        )

    def test_firma_ed25519_alterada_invalida_aprobacion(self) -> None:
        evidencia = self.evidencia_aprobable()
        ficha = self.crear_ficha_para_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.pdf_etiqueta,
        )
        aprobacion = self.crear_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.hashes[EXALT_LABEL],
            ficha=ficha,
        ).model_copy(
            update={"firma_ed25519": base64.b64encode(bytes([1]) * 64).decode()}
        )

        self.assertFalse(
            puede_aprobar_ficha(
                evidencia,
                True,
                aprobacion=aprobacion,
                sha256_documento_actual=self.hashes[EXALT_LABEL],
                ficha=ficha,
            )
        )

    def test_falta_de_clave_publica_impide_aprobar(self) -> None:
        evidencia = self.evidencia_aprobable()
        ficha = self.crear_ficha_para_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.pdf_etiqueta,
        )
        aprobacion = self.crear_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.hashes[EXALT_LABEL],
            ficha=ficha,
        )

        with patch.dict("os.environ", {REVIEWER_PUBLIC_KEYS_ENV: ""}):
            self.assertFalse(
                puede_aprobar_ficha(
                    evidencia,
                    True,
                    aprobacion=aprobacion,
                    sha256_documento_actual=self.hashes[EXALT_LABEL],
                    ficha=ficha,
                )
            )

    def test_registro_no_puede_reutilizar_firma_de_otra_ficha(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            documento = Path(directorio) / "documento-ficticio.pdf"
            documento.write_bytes(b"documento de prueba")
            ficha = FichaFitosanitaria(
                id_registro="FICH-TEST-ID-001",
                cultivo="Limonero",
                problema_fitosanitario="Diaphorina citri",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-TEST",
                dosis=DosisEspecificacion(
                    minima=400,
                    maxima=600,
                    unidad="mL/ha",
                    texto_etiqueta="400 - 600",
                ),
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(documento),
                    ubicacion_fuente="Documento ficticio de prueba",
                    sha256=hash_sha256(documento),
                ),
            )
            aprobacion = self.crear_aprobacion(
                "FICH-TEST-ID-OTRA",
                hash_sha256(documento),
            )
            (Path(directorio) / f"{ficha.id_registro}.json").write_text(
                aprobacion.model_dump_json(),
                encoding="utf-8",
            )

            valida, motivo = validar_aprobacion_humana(ficha, Path(directorio))

        self.assertFalse(valida)
        self.assertIn("identificador de ficha firmado", motivo)

    def test_puede_aprobar_ficha_revalida_citas_aunque_bandera_sea_verdadera(
        self,
    ) -> None:
        evidencia = self.evidencia_aprobable()
        ficha = self.crear_ficha_para_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.pdf_etiqueta,
        )
        etiqueta = evidencia["etiqueta_fabricante_verificada"]
        cita_falsa = etiqueta.citas[0].model_copy(
            update={"fragmento": "Dosis 999 L/ha"}
        )
        evidencia["etiqueta_fabricante_verificada"] = etiqueta.model_copy(
            update={"citas": [cita_falsa]}
        )
        aprobacion = self.crear_aprobacion(
            "FICH-EXALT-LIMONERO-DIAPHORINA-001",
            self.hashes[EXALT_LABEL],
            ficha=ficha,
        )

        self.assertFalse(
            puede_aprobar_ficha(
                evidencia,
                True,
                aprobacion=aprobacion,
                sha256_documento_actual=self.hashes[EXALT_LABEL],
                ficha=ficha,
            )
        )

    def test_cambiar_contenido_de_ficha_invalida_aprobacion_firmada(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            documento = Path(directorio) / "documento-ficticio.pdf"
            documento.write_bytes(b"documento de prueba")
            ficha = self.crear_ficha_para_aprobacion(
                "FICH-TEST-CONTENIDO-001",
                documento,
            )
            aprobacion = self.crear_aprobacion(
                ficha.id_registro,
                hash_sha256(documento),
                ficha=ficha,
            )
            (Path(directorio) / f"{ficha.id_registro}.json").write_text(
                aprobacion.model_dump_json(),
                encoding="utf-8",
            )
            cambios = {
                "dosis": ficha.dosis.model_copy(update={"minima": 999}),
                "cultivo": "Mango",
                "producto_comercial": "Producto alterado",
                "ingrediente_activo": "ingrediente alterado",
                "is_dias": 99,
            }

            for campo, valor in cambios.items():
                with self.subTest(campo=campo):
                    ficha_modificada = ficha.model_copy(update={campo: valor})
                    valida, motivo = validar_aprobacion_humana(
                        ficha_modificada,
                        Path(directorio),
                    )
                    self.assertFalse(valida)
                    self.assertIn("hash de la ficha aprobada", motivo)

    def test_alterar_revisor_o_fecha_invalida_firma(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            documento = Path(directorio) / "documento-ficticio.pdf"
            documento.write_bytes(b"documento de prueba")
            ficha = self.crear_ficha_para_aprobacion(
                "FICH-TEST-FIRMA-CAMPOS-001",
                documento,
            )
            aprobacion = self.crear_aprobacion(
                ficha.id_registro,
                hash_sha256(documento),
                ficha=ficha,
            )
            ruta = Path(directorio) / f"{ficha.id_registro}.json"
            clave_publica = self.clave_privada_revisor.public_key().public_bytes(
                Encoding.Raw, PublicFormat.Raw
            )
            configuracion_claves = json.dumps(
                {
                    "Dr. Carlos Flores": base64.b64encode(clave_publica).decode(
                        "ascii"
                    ),
                    "Dr. Otra Persona": base64.b64encode(clave_publica).decode("ascii"),
                }
            )

            with (
                patch(
                    "src.data_ingest.cargar_revisores_autorizados",
                    return_value={"Dr. Carlos Flores", "Dr. Otra Persona"},
                ),
                patch.dict(
                    "os.environ",
                    {REVIEWER_PUBLIC_KEYS_ENV: configuracion_claves},
                ),
            ):
                for campo, valor in (
                    ("aprobado_por", "Dr. Otra Persona"),
                    (
                        "fecha_aprobacion",
                        aprobacion.fecha_aprobacion + timedelta(days=1),
                    ),
                ):
                    with self.subTest(campo=campo):
                        alterada = aprobacion.model_copy(update={campo: valor})
                        ruta.write_text(alterada.model_dump_json(), encoding="utf-8")
                        valida, motivo = validar_aprobacion_humana(
                            ficha,
                            Path(directorio),
                        )
                        self.assertFalse(valida)
                        self.assertIn("firma Ed25519", motivo)

    def test_aprobacion_humana_con_hash_incorrecto_se_invalida(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            documento = Path(directorio) / "documento-ficticio.pdf"
            documento.write_bytes(b"documento de prueba")
            ficha = FichaFitosanitaria(
                id_registro="FICH-TEST-HASH-001",
                cultivo="Limonero",
                problema_fitosanitario="Diaphorina citri",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-TEST",
                dosis=DosisEspecificacion(
                    minima=400,
                    maxima=600,
                    unidad="mL/ha",
                    texto_etiqueta="400 - 600",
                ),
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(documento),
                    ubicacion_fuente="Documento ficticio de prueba",
                    sha256=hash_sha256(documento),
                ),
            )
            ruta = Path(directorio) / f"{ficha.id_registro}.json"
            ruta.write_text(
                self.crear_aprobacion(
                    ficha.id_registro,
                    "hash-ficticio",
                ).model_dump_json(),
                encoding="utf-8",
            )
            valida, motivo = validar_aprobacion_humana(ficha, Path(directorio))

        self.assertFalse(valida)
        self.assertIn("no coincide", motivo)

    def test_revisor_no_autorizado_se_rechaza(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            documento = Path(directorio) / "documento-ficticio.pdf"
            documento.write_bytes(b"documento de prueba")
            ficha = FichaFitosanitaria(
                id_registro="FICH-TEST-REVISOR-001",
                cultivo="Limonero",
                problema_fitosanitario="Diaphorina citri",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-TEST",
                dosis=DosisEspecificacion(
                    minima=400,
                    maxima=600,
                    unidad="mL/ha",
                    texto_etiqueta="400 - 600",
                ),
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(documento),
                    ubicacion_fuente="Documento ficticio de prueba",
                    sha256=hash_sha256(documento),
                ),
            )
            ruta = Path(directorio) / f"{ficha.id_registro}.json"
            ruta.write_text(
                self.crear_aprobacion(
                    ficha.id_registro,
                    hash_sha256(documento),
                    aprobado_por="Revisor no autorizado",
                    ficha=ficha,
                ).model_dump_json(),
                encoding="utf-8",
            )
            valida, motivo = validar_aprobacion_humana(ficha, Path(directorio))

        self.assertFalse(valida)
        self.assertIn("no está en la lista", motivo)

    def test_fuente_publica_existente_con_hash_distinto_se_detiene(self) -> None:
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "fuente.pdf"
            ruta.write_bytes(b"contenido-ficticio")
            with (
                patch("src.data_ingest.DATA_RAW", Path(directorio)),
                self.assertRaisesRegex(RuntimeError, "documento cambió"),
            ):
                asegurar_fuente_publica(
                    "fuente.pdf",
                    "https://example.invalid/fuente.pdf",
                    "0" * 64,
                )

    def test_ficha_tecnica_corrobora_datos_sin_aprobar_etiqueta_ni_formulacion(
        self,
    ) -> None:
        paginas = {
            2: (
                "Registro Sanitario: RSCO-INAC-0103X-301-064-006 "
                "Insecticida de origen natural novedoso para el control de plagas. "
                "Ingredientes Activos: Jemvelva® active: Equivalente a 60 g de i.a./L. "
                "Ingredientes Inertes:"
            ),
            4: (
                "Limonero, Lima, Naranjo Tangerino, Toronjo, Cidro, Mandarino (1) "
                "Psílido Asíatico de los cítricos (Diaphorina citri) 400-600 "
                "Realizar una aplicación al follaje cuando se observen la presencia "
                "de ninfas. Utilizar un volumen de agua adecuado en función del "
                "tamaño de los árboles tratados para asegurar una buena cobertura "
                "del follaje. "
                "Mango (1) Trips de las flores (Frankliniella occidentalis) 400-600 "
                "Realizar 2 aplicaciones foliares dirigidas a las inflorescencias "
                "y brotes jóvenes a intervalo de 7 días; volumen sugerido "
                "600 L de agua/ha. "
                "Papayo (1) Gusano soldado Spodoptera exigua 200 - 300 "
                "Realizar una aplicación foliar cuando se detecten las primeras "
                "larvas vivas; volumen de aplicación sugerido 450-550 L de agua/ha."
            ),
            5: (
                "Periodo de reentrada a las áreas tratadas: 4 horas. "
                "Intervalo de seguridad: días que deben transcurrir entre la última "
                "aplicación y la cosecha. (SL) Sin límite."
            ),
        }
        informe = construir_informe_busqueda_documental_exalt(
            paginas,
            EXALT_CORTEVA_TECHNICAL_SHEET_SHA256,
        )

        self.assertEqual(len(informe["fichas"]), 3)
        self.assertFalse(informe["aprobacion_corpus_elegible"])
        self.assertFalse(informe["fuente_fabricante"]["limitaciones"] == [])
        self.assertTrue(
            all(
                not ficha["elegible_para_aprobacion_corpus"]
                for ficha in informe["fichas"]
            )
        )
        for ficha in informe["fichas"]:
            with self.subTest(cultivo=ficha["cultivo"]):
                self.assertTrue(ficha["cultivo_y_plaga"]["citas"])
                self.assertTrue(ficha["dosis"]["citas"])
                self.assertTrue(ficha["intervalo_seguridad"]["citas"])
                self.assertEqual(
                    ficha["formulacion"]["resultado"],
                    "no confirmada en la ficha técnica consultada",
                )
                citas = ficha["dosis"]["citas"]
                self.assertTrue(
                    all(
                        cita["sha256"] == EXALT_CORTEVA_TECHNICAL_SHEET_SHA256
                        and cita["archivo"]
                        == "Exalt_ficha_tecnica_Corteva_Mex_2026.pdf"
                        for cita in citas
                    )
                )

    def test_hash_ficha_tecnica_distinto_invalida_sus_citas(self) -> None:
        informe = construir_informe_busqueda_documental_exalt(
            {4: "datos que no deben usarse"},
            "0" * 64,
        )

        self.assertEqual(
            informe["fuente_fabricante"]["estado_hash"],
            "fuente_ausente_o_modificada_no_verificada",
        )
        self.assertFalse(informe["aprobacion_corpus_elegible"])
        self.assertTrue(all(not ficha["dosis"]["citas"] for ficha in informe["fichas"]))

    def test_hash_ausente_modificado_o_cita_fabricada_invalida_revision(self) -> None:
        evidencia = construir_evidencia_campos_exalt(
            self.documento, EXALT_COMBINACIONES[0], self.hashes
        )
        evidencia_incompleta = {
            nombre: campo for nombre, campo in evidencia.items() if nombre != "dosis"
        }
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_incompleta, self.hashes
        )
        self.assertFalse(completa)
        self.assertTrue(any("Faltan campos" in motivo for motivo in motivos))

        hashes_modificados = {**self.hashes, EXALT_LABEL: "0" * 64}
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia, hashes_modificados
        )
        self.assertFalse(completa)
        self.assertTrue(any("cambió" in motivo for motivo in motivos))

        hashes_ausentes = {**self.hashes, COFEPRIS_EXALT_EVIDENCE: None}
        completa, _ = validar_evidencia_documental_exalt(evidencia, hashes_ausentes)
        self.assertFalse(completa)

        evidencia_falsa = {
            **evidencia,
            "dosis": evidencia["dosis"].model_copy(
                update={
                    "citas": [
                        evidencia["dosis"]
                        .citas[0]
                        .model_copy(update={"fragmento": "Dosis 999 L/ha"})
                    ]
                }
            ),
        }
        completa, motivos = validar_evidencia_documental_exalt(
            evidencia_falsa, self.hashes
        )
        self.assertFalse(completa)
        self.assertTrue(any("no aparece" in motivo for motivo in motivos))

    def test_etiqueta_ilustrativa_firmada_permanece_en_cuarentena(self) -> None:
        """Una firma no convierte una etiqueta ilustrativa en evidencia suficiente."""
        with tempfile.TemporaryDirectory() as directorio:
            directorio_path = Path(directorio)
            ruta_aprobaciones = directorio_path / "aprobaciones"
            ruta_aprobaciones.mkdir(parents=True, exist_ok=True)

            documento_pdf = self.pdf_etiqueta
            hash_doc = self.hashes[EXALT_LABEL]

            ficha = FichaFitosanitaria(
                id_registro="FICH-EXALT-LIMONERO-DIAPHORINA-001",
                cultivo="Limonero",
                problema_fitosanitario="Diaphorina citri",
                producto_comercial="Exalt",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-INAC-0103X-301-064-006",
                dosis=DosisEspecificacion(
                    minima=400.0,
                    maxima=600.0,
                    unidad="mL/ha",
                    texto_etiqueta="400 - 600",
                ),
                is_dias=1,
                texto_fragmento="Texto de prueba",
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(documento_pdf),
                    ubicacion_fuente="Página 4",
                    sha256=hash_doc,
                ),
                evidencia_documental=construir_evidencia_campos_exalt(
                    self.documento, EXALT_COMBINACIONES[0], self.hashes
                ),
            )

            aprobacion = self.crear_aprobacion(
                ficha.id_registro,
                hash_doc,
                ficha=ficha,
            )
            (ruta_aprobaciones / f"{ficha.id_registro}.json").write_text(
                aprobacion.model_dump_json(),
                encoding="utf-8",
            )

            with patch("src.data_ingest.DATA_APPROVALS", ruta_aprobaciones):
                resultado = clasificar_y_exportar([ficha], directorio_path)

            corpus = json.loads(
                Path(resultado["ruta_motor_rag"]).read_text(encoding="utf-8")
            )
            vademecum = json.loads(
                Path(resultado["ruta_vademecum"]).read_text(encoding="utf-8")
            )
            self.assertEqual(corpus, [])
            self.assertEqual(vademecum, [])

    def test_criterio_nuevo_sin_aprobacion_humana_queda_en_cuarentena(self) -> None:
        """Sin aprobación humana en data/aprobaciones/, no entra a corpus_motor_rag.json."""
        with tempfile.TemporaryDirectory() as directorio:
            directorio_path = Path(directorio)
            ruta_aprobaciones_vacia = directorio_path / "aprobaciones"
            ruta_aprobaciones_vacia.mkdir(parents=True, exist_ok=True)

            documento_pdf = self.pdf_etiqueta
            hash_doc = self.hashes[EXALT_LABEL]

            ficha = FichaFitosanitaria(
                id_registro="FICH-EXALT-LIMONERO-DIAPHORINA-001",
                cultivo="Limonero",
                problema_fitosanitario="Diaphorina citri",
                producto_comercial="Exalt",
                ingrediente_activo="spinetoram",
                registro_cofepris="RSCO-INAC-0103X-301-064-006",
                dosis=DosisEspecificacion(
                    minima=400.0,
                    maxima=600.0,
                    unidad="mL/ha",
                    texto_etiqueta="400 - 600",
                ),
                is_dias=1,
                texto_fragmento="Texto de prueba",
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(documento_pdf),
                    ubicacion_fuente="Página 4",
                    sha256=hash_doc,
                ),
                evidencia_documental=construir_evidencia_campos_exalt(
                    self.documento, EXALT_COMBINACIONES[0], self.hashes
                ),
            )

            with patch("src.data_ingest.DATA_APPROVALS", ruta_aprobaciones_vacia):
                resultado = clasificar_y_exportar([ficha], directorio_path)

            corpus = json.loads(
                Path(resultado["ruta_motor_rag"]).read_text(encoding="utf-8")
            )
            pendientes = json.loads(
                Path(resultado["ruta_pendientes"]).read_text(encoding="utf-8")
            )
            self.assertEqual(len(corpus), 0)
            self.assertEqual(len(pendientes), 1)
            self.assertEqual(
                pendientes[0]["estado"],
                "PENDIENTE_REVISION",
            )
            self.assertFalse(pendientes[0]["ficha"]["revision_documental_aprobada"])

    def test_criterio_nuevo_rechaza_por_etiqueta_o_cofepris_ausente(self) -> None:
        """Rechaza aprobación si falta la etiqueta de fabricante o la consulta COFEPRIS."""
        evidencia_sin_etiqueta = {
            "consulta_cofepris_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[
                    CitaEvidencia(
                        archivo="Consulta_COFEPRIS.png",
                        sha256="c" * 64,
                        ubicacion="Detalle",
                        fragmento="Registro válido",
                        metodo_verificacion="inspeccion_visual_asistida_por_agente",
                        alcance="Cofepris",
                    )
                ],
            )
        }
        aprobacion = self.crear_aprobacion(
            "FICH-TEST-CRITERIO",
            "a" * 64,
        )
        self.assertFalse(
            puede_aprobar_ficha(
                evidencia_sin_etiqueta,
                True,
                aprobacion=aprobacion,
                sha256_documento_actual="a" * 64,
            )
        )

        evidencia_sin_citas_cofepris = {
            "etiqueta_fabricante_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[
                    CitaEvidencia(
                        archivo="etiqueta.pdf",
                        sha256="a" * 64,
                        ubicacion="Página 1",
                        fragmento="Dosis",
                        metodo_verificacion="extraccion_textual_pdf",
                        alcance="Etiqueta",
                    )
                ],
            ),
            "consulta_cofepris_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[],
            ),
        }
        self.assertFalse(
            puede_aprobar_ficha(
                evidencia_sin_citas_cofepris,
                True,
                aprobacion=aprobacion,
                sha256_documento_actual="a" * 64,
            )
        )

    def test_criterio_nuevo_rechaza_por_hash_alterado_o_revisor_no_autorizado(
        self,
    ) -> None:
        """Rechaza si el hash del documento no coincide o el revisor no está autorizado."""
        evidencia = {
            "etiqueta_fabricante_verificada": EvidenciaCampo(
                valor=True,
                estado="respaldado_en_fuente",
                citas=[
                    CitaEvidencia(
                        archivo="etiqueta.pdf",
                        sha256="a" * 64,
                        ubicacion="Página 1",
                        fragmento="Dosis",
                        metodo_verificacion="extraccion_textual_pdf",
                        alcance="Etiqueta",
                    )
                ],
            )
        }
        aprobacion_hash_erroneo = self.crear_aprobacion(
            "FICH-TEST-HASH-ERRONEO",
            "hash-antiguo",
        )
        self.assertFalse(
            puede_aprobar_ficha(
                evidencia,
                True,
                aprobacion=aprobacion_hash_erroneo,
                sha256_documento_actual="hash-actual",
            )
        )

        aprobacion_revisor_invalido = self.crear_aprobacion(
            "FICH-TEST-REVISOR-INVALIDO",
            "a" * 64,
            aprobado_por="Revisor Desconocido",
        )
        self.assertFalse(
            puede_aprobar_ficha(
                evidencia,
                True,
                aprobacion=aprobacion_revisor_invalido,
                sha256_documento_actual="a" * 64,
            )
        )

    def test_ficha_distinta_de_exalt_sin_evidencia_permanece_en_cuarentena(
        self,
    ) -> None:
        """Una firma no sustituye la etiqueta y la consulta de COFEPRIS."""
        with tempfile.TemporaryDirectory() as directorio:
            directorio_path = Path(directorio)
            ruta_aprobaciones = directorio_path / "aprobaciones"
            ruta_aprobaciones.mkdir(parents=True, exist_ok=True)

            doc_pdf = directorio_path / "Entrust_SC_etiqueta.pdf"
            doc_pdf.write_bytes(b"etiqueta fabricante entrust")
            hash_doc = hash_sha256(doc_pdf)

            ficha_otra = FichaFitosanitaria(
                id_registro="FICH-ENTRUST-MANGO-TRIPS-001",
                cultivo="Mango",
                problema_fitosanitario="Frankliniella occidentalis",
                producto_comercial="Entrust SC",
                ingrediente_activo="spinosad",
                registro_cofepris="RSCO-INAC-0101-341-064-023",
                dosis=DosisEspecificacion(
                    minima=7.5,
                    maxima=12.5,
                    unidad="mL/100L",
                    texto_etiqueta="7.5 - 12.5 mL/100 L agua",
                ),
                is_dias=1,
                texto_fragmento="Entrust SC para trips en mango",
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(doc_pdf),
                    ubicacion_fuente="Página 2",
                    sha256=hash_doc,
                ),
                revision_documental_aprobada=True,
            )

            aprobacion = self.crear_aprobacion(
                ficha_otra.id_registro,
                hash_doc,
                ficha=ficha_otra,
            )
            (ruta_aprobaciones / f"{ficha_otra.id_registro}.json").write_text(
                aprobacion.model_dump_json(),
                encoding="utf-8",
            )

            with patch("src.data_ingest.DATA_APPROVALS", ruta_aprobaciones):
                resultado = clasificar_y_exportar([ficha_otra], directorio_path)

            corpus = json.loads(
                Path(resultado["ruta_motor_rag"]).read_text(encoding="utf-8")
            )
            self.assertEqual(corpus, [])

    def test_exportacion_exige_evidencia_coincidente_y_firma(self) -> None:
        """Coteja campos, fuentes y firma en la ruta real de exportación."""
        with tempfile.TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            aprobaciones = raiz / "aprobaciones"
            aprobaciones.mkdir()
            etiqueta = raiz / "etiqueta.pdf"
            captura = raiz / "consulta.png"
            texto = (
                "Producto Prueba Ingrediente Prueba RSCO-PRUEBA-001 "
                "Cultivo Prueba Plaga Prueba 100 - 200 mL/ha 1 día "
                "Vigencia 31/12/2099"
            )
            escribir_pdf_temporal(etiqueta, [texto])
            captura.write_bytes(b"captura sintetica")
            hash_etiqueta = hash_sha256(etiqueta)
            hash_captura = hash_sha256(captura)
            cita_pdf = CitaEvidencia(
                archivo=etiqueta.name,
                sha256=hash_etiqueta,
                ubicacion="Página 1",
                fragmento=texto,
                metodo_verificacion="extraccion_textual_pdf",
                alcance="Etiqueta sintética",
            )
            cita_cofepris = CitaEvidencia(
                archivo=captura.name,
                sha256=hash_captura,
                ubicacion="Detalle",
                fragmento=texto,
                metodo_verificacion="inspeccion_visual_asistida_por_agente",
                alcance="Consulta sintética",
                no_verificado_por_ocr=True,
            )

            def campo(
                valor: str | int | bool, citas: list[CitaEvidencia]
            ) -> EvidenciaCampo:
                return EvidenciaCampo(
                    valor=valor, estado="respaldado_en_fuente", citas=citas
                )

            evidencia = {
                "etiqueta_fabricante_verificada": campo(True, [cita_pdf]),
                "consulta_cofepris_verificada": campo(True, [cita_cofepris]),
                "producto_comercial": campo("Producto Prueba", [cita_pdf]),
                "ingrediente_activo": campo(
                    "Ingrediente Prueba", [cita_pdf, cita_cofepris]
                ),
                "registro_cofepris": campo(
                    "RSCO-PRUEBA-001", [cita_pdf, cita_cofepris]
                ),
                "cultivo": campo("Cultivo Prueba", [cita_pdf, cita_cofepris]),
                "problema_fitosanitario": campo("Plaga Prueba", [cita_pdf]),
                "dosis": campo("100 - 200", [cita_pdf]),
                "unidad_dosis": campo("mL/ha", [cita_pdf]),
                "is_dias": campo(1, [cita_pdf]),
                "vigencia_registro": campo("31/12/2099", [cita_cofepris]),
            }
            ficha = FichaFitosanitaria(
                id_registro="FICH-PRUEBA-001",
                cultivo="Cultivo Prueba",
                problema_fitosanitario="Plaga Prueba",
                producto_comercial="Producto Prueba",
                ingrediente_activo="Ingrediente Prueba",
                registro_cofepris="RSCO-PRUEBA-001",
                dosis=DosisEspecificacion(
                    minima=100, maxima=200, unidad="mL/ha", texto_etiqueta="100 - 200"
                ),
                is_dias=1,
                texto_fragmento=texto,
                trazabilidad=TrazabilidadFuente(
                    documento_o_url=str(etiqueta),
                    ubicacion_fuente="Página 1",
                    sha256=hash_etiqueta,
                ),
                evidencia_documental=evidencia,
            )

            def exportar(candidata: FichaFitosanitaria) -> list:
                aprobacion = self.crear_aprobacion(
                    candidata.id_registro, hash_etiqueta, ficha=candidata
                )
                (aprobaciones / f"{candidata.id_registro}.json").write_text(
                    aprobacion.model_dump_json(), encoding="utf-8"
                )
                with (
                    patch("src.data_ingest.DATA_APPROVALS", aprobaciones),
                    patch("src.data_ingest.DATA_RAW", raiz),
                    patch("src.data_ingest.DATA_EVIDENCE", raiz),
                ):
                    resultado = clasificar_y_exportar([candidata], raiz / "salida")
                return json.loads(Path(resultado["ruta_motor_rag"]).read_text())

            self.assertEqual(len(exportar(ficha)), 1)
            archivo_candidatas = raiz / "candidatas.json"
            archivo_candidatas.write_text(
                json.dumps([ficha.model_dump(mode="json")]), encoding="utf-8"
            )
            fichas_cargadas = cargar_fichas_candidatas(archivo_candidatas)
            self.assertEqual(len(exportar(fichas_cargadas[0])), 1)
            for datos in (
                [ficha.model_dump(mode="json")] * 2,
                [ficha.model_copy(update={"id_registro": "../otra"}).model_dump()],
                {},
            ):
                archivo_candidatas.write_text(json.dumps(datos), encoding="utf-8")
                with (
                    self.subTest(datos=datos),
                    self.assertRaises((TypeError, ValueError)),
                ):
                    cargar_fichas_candidatas(archivo_candidatas)
            ficha_exalt = ficha.model_copy(
                update={"id_registro": "FICH-EXALT-PRUEBA-001"}
            )
            self.assertEqual(len(exportar(ficha_exalt)), 1)
            informe = json.loads(
                (raiz / "salida" / EXALT_REVIEW_REPORT).read_text(encoding="utf-8")
            )
            self.assertEqual(informe["resultado"], "APROBADO")
            self.assertTrue(informe["aprobacion_humana"])
            self.assertIsNone(informe["motivo_bloqueo"])
            consulta_html = raiz / "consulta.html"
            consulta_html.write_text(texto, encoding="utf-8")
            cita_html = cita_cofepris.model_copy(
                update={
                    "archivo": consulta_html.name,
                    "sha256": hash_sha256(consulta_html),
                    "metodo_verificacion": "extraccion_textual_html",
                    "no_verificado_por_ocr": False,
                }
            )
            ficha_html = ficha.model_copy(
                update={
                    "evidencia_documental": {
                        nombre: valor.model_copy(
                            update={
                                "citas": [
                                    cita_html if cita == cita_cofepris else cita
                                    for cita in valor.citas
                                ]
                            }
                        )
                        for nombre, valor in evidencia.items()
                    }
                }
            )
            self.assertEqual(len(exportar(ficha_html)), 1)
            for cambios in (
                {"texto_fragmento": texto + " dosis adicional 999"},
                {"aprobado_omri": True},
                {"periodo_reingreso_horas": 12},
            ):
                with self.subTest(cambios=cambios):
                    self.assertEqual(exportar(ficha.model_copy(update=cambios)), [])
            sin_captura = ficha.model_copy(
                update={
                    "evidencia_documental": {
                        nombre: valor.model_copy(
                            update={
                                "citas": [
                                    cita
                                    for cita in valor.citas
                                    if cita.metodo_verificacion
                                    != "inspeccion_visual_asistida_por_agente"
                                ]
                            }
                        )
                        for nombre, valor in evidencia.items()
                        if nombre != "consulta_cofepris_verificada"
                    }
                }
            )
            self.assertEqual(exportar(sin_captura), [])
            dosis_distinta = ficha.model_copy(
                update={
                    "dosis": DosisEspecificacion(
                        minima=900, maxima=900, unidad="mL/ha", texto_etiqueta="900"
                    )
                }
            )
            self.assertEqual(exportar(dosis_distinta), [])
            self.assertEqual(exportar(ficha.model_copy(update={"is_dias": None})), [])
            etiqueta_no_verificada = ficha.model_copy(
                update={
                    "evidencia_documental": {
                        **evidencia,
                        "etiqueta_fabricante_verificada": campo(False, [cita_pdf]),
                    }
                }
            )
            self.assertEqual(exportar(etiqueta_no_verificada), [])
            cultivo_discrepante = ficha.model_copy(update={"cultivo": "Otro cultivo"})
            self.assertEqual(exportar(cultivo_discrepante), [])
            sin_vigencia = ficha.model_copy(
                update={
                    "evidencia_documental": {
                        nombre: valor
                        for nombre, valor in evidencia.items()
                        if nombre != "vigencia_registro"
                    }
                }
            )
            self.assertEqual(exportar(sin_vigencia), [])
            cita_vencida = cita_cofepris.model_copy(
                update={"fragmento": texto + " Vigencia 01/01/2000"}
            )
            registro_vencido = ficha.model_copy(
                update={
                    "evidencia_documental": {
                        **evidencia,
                        "vigencia_registro": campo("01/01/2000", [cita_vencida]),
                    }
                }
            )
            self.assertEqual(exportar(registro_vencido), [])
            captura.write_bytes(b"captura modificada")
            self.assertEqual(exportar(ficha), [])


if __name__ == "__main__":
    unittest.main()
