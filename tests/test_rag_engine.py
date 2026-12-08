"""Pruebas unitarias para el Motor RAG Híbrido (PhytoRAG-Tropical).

Verifica los requerimientos de Milestone 1 y las revisiones técnicas del director:
- Normalización y alineación de cultivos con Alumno 1 (Limonero, Mango, Papayo).
- Carga exclusiva de corpus_motor_rag.json (omisión de archivos de cuarentena).
- Sincronización completa de ChromaDB (altas, modificaciones y bajas al cambiar el corpus).
- Comportamiento seguro ante corpus vacío o ausente.
- Validación estricta de régimen ('convencional', 'organico_omri', 'exportacion_usda').
- Filtro estricto por cultivo completo (sin coincidencias parciales como 'mang') y abstención sin cultivo válido.
- Comprobación estricta de plaga separando términos del cultivo (ej. 'antracnosis en cítricos' no recupera 'psílido de los cítricos').
- Comparación sin acentos ni diacríticos (psilido == psílido).
- Tolerancia a valores nulos (intervalo de seguridad, dosis, certificaciones).
- Manejo de 3 estados en regímenes orgánico y exportación (True, False, None/desconocido).
- Salida estructurada tipada con Pydantic (RecomendacionTratamiento).
- Recomendación determinista directa desde la ficha sin texto libre del modelo.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from pydantic import ValidationError

# Garantizar que la raíz del proyecto esté en sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.app import ConsultaFitosanitaria
from src.rag_engine import (
    MotorPhytoRAG,
    RecomendacionTratamiento,
    normalizar_cultivo,
)

FIXTURES_PATH = Path(__file__).resolve().parent / "fixtures" / "fichas_prueba.json"


class TestMotorPhytoRAG(unittest.TestCase):
    """Suite de pruebas unitarias para MotorPhytoRAG."""

    def setUp(self):
        # Desactivar llamadas externas reales de LLM por defecto en pruebas
        self._orig_api_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = "AIzaSyTuClaveAquiPrueba"

    def tearDown(self):
        if self._orig_api_key is not None:
            os.environ["GEMINI_API_KEY"] = self._orig_api_key
        else:
            os.environ.pop("GEMINI_API_KEY", None)

    def test_normalizar_cultivo(self):
        """Valida la homologación de nombres de cultivo entre Alumno 1 y Alumno 2."""
        self.assertEqual(normalizar_cultivo("limon"), "limonero")
        self.assertEqual(normalizar_cultivo("limón"), "limonero")
        self.assertEqual(normalizar_cultivo("Limonero"), "limonero")
        self.assertEqual(normalizar_cultivo("cítricos"), "limonero")
        self.assertEqual(normalizar_cultivo("Mango"), "mango")
        self.assertEqual(normalizar_cultivo("papaya"), "papayo")
        self.assertEqual(normalizar_cultivo("Papayo"), "papayo")
        self.assertEqual(normalizar_cultivo(None), "")

    def test_validar_regimen_rechaza_valores_invalidos(self):
        """Valida que solo se acepten los regímenes definidos y se rechace p. ej. 'organico'."""
        # 1. Validación en el esquema de entrada de la API (FastAPI/Pydantic)
        consulta_valida = ConsultaFitosanitaria(
            cultivo="Mango",
            problema_o_sintoma="Trips",
            regimen="organico_omri",
        )
        self.assertEqual(consulta_valida.regimen, "organico_omri")

        with self.assertRaises(ValidationError):
            ConsultaFitosanitaria(
                cultivo="Mango",
                problema_o_sintoma="Trips",
                regimen="organico",
            )

        # 2. Validación directa en el motor para evitar saltar el filtro orgánico
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            motor = MotorPhytoRAG(
                vector_db_path=Path(tmp_dir) / "chroma_regimen",
                corpus_path=FIXTURES_PATH,
            )
            docs = motor.recuperar_documentos("Trips en mango", cultivo="mango")
            with self.assertRaises(ValueError):
                motor.generar_recomendacion(
                    "Trips en mango", docs, regimen="organico", cultivo="mango"
                )

    def test_corpus_vacio(self):
        """Valida que el motor arranque en limpio y sin fallar ante un corpus ausente o vacío."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "chroma_empty"
            archivo_inexistente = tmp_path / "corpus_motor_rag.json"

            motor = MotorPhytoRAG(
                vector_db_path=db_dir, corpus_path=archivo_inexistente
            )
            self.assertEqual(len(motor.documentos), 0)

            docs = motor.recuperar_documentos("Trips en mango", cultivo="mango")
            self.assertEqual(docs, [])

            resultado = motor.generar_recomendacion(
                "Trips en mango", docs, cultivo="mango"
            )
            self.assertIsInstance(resultado, RecomendacionTratamiento)
            self.assertEqual(resultado.producto_comercial, "No localizado")
            self.assertIn(
                "El corpus verificado de PhytoRAG no contiene registros",
                resultado.recomendacion_agronomica,
            )
            self.assertEqual(
                resultado.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

    def test_sin_cultivo_reconocido_no_recomienda(self):
        """Valida que sin cultivo reconocido o soportado (ej. aguacate), el motor no recomiende ninguna ficha."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_no_crop",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos("antracnosis en aguacate")
            self.assertEqual(docs, [])

            resultado = motor.generar_recomendacion("antracnosis en aguacate", docs)
            self.assertEqual(resultado.producto_comercial, "No localizado")
            self.assertIn(
                "No se identificó un cultivo válido o soportado",
                resultado.recomendacion_agronomica,
            )
            self.assertNotIn("Mango", resultado.recomendacion_agronomica)
            self.assertEqual(
                resultado.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

    def test_evitar_coincidencias_parciales_cultivo(self):
        """Valida que un nombre parcial de cultivo (ej. 'mang') no coincida con 'mango'."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            motor = MotorPhytoRAG(
                vector_db_path=Path(tmp_dir) / "chroma_partial",
                corpus_path=FIXTURES_PATH,
            )

            # Con parámetro explícito parcial
            docs_parcial = motor.recuperar_documentos("Trips en mang", cultivo="mang")
            self.assertEqual(docs_parcial, [])

            # Sin parámetro explícito (auto-detección)
            docs_auto = motor.recuperar_documentos("Trips en mang")
            self.assertEqual(docs_auto, [])

            # Generación directa con cultivo parcial sobre fichas de mango reales
            docs_mango = motor.recuperar_documentos("Trips en mango", cultivo="mango")
            self.assertGreaterEqual(len(docs_mango), 1)
            res_parcial = motor.generar_recomendacion(
                "Trips en mang", docs_mango, cultivo="mang"
            )
            self.assertEqual(res_parcial.producto_comercial, "No localizado")
            self.assertIn(
                "No se identificó un cultivo válido o soportado",
                res_parcial.recomendacion_agronomica,
            )

    def test_comprobar_plaga_sin_coincidencia_por_cultivo(self):
        """Valida que 'antracnosis en cítricos' NO recupere la ficha de psílido aunque ambas digan 'cítricos'."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            motor = MotorPhytoRAG(
                vector_db_path=Path(tmp_dir) / "chroma_pest_check",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos("antracnosis en cítricos")
            self.assertEqual(docs, [])

            # Consulta solo con cultivo y sin plaga también debe abstenerse
            docs_sin_plaga = motor.recuperar_documentos("tratamiento en limón")
            self.assertEqual(docs_sin_plaga, [])

            resultado = motor.generar_recomendacion("antracnosis en cítricos", docs)
            self.assertEqual(resultado.producto_comercial, "No localizado")
            self.assertIn(
                "El corpus verificado de PhytoRAG no contiene registros",
                resultado.recomendacion_agronomica,
            )

    def test_comparacion_sin_acentos_diacriticos(self):
        """Valida que la recuperación funcione idéntica con o sin acentos (psílido == psilido)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_accents",
                corpus_path=FIXTURES_PATH,
            )

            docs_con_acento = motor.recuperar_documentos("psílido en limón")
            docs_sin_acento = motor.recuperar_documentos("psilido en limon")

            self.assertGreaterEqual(len(docs_con_acento), 1)
            self.assertGreaterEqual(len(docs_sin_acento), 1)
            self.assertEqual(
                docs_con_acento[0].id_documento,
                docs_sin_acento[0].id_documento,
            )
            self.assertEqual(docs_con_acento[0].id_documento, "PRUEBA-007")

    def test_archivos_cuarentena_no_se_indexan(self):
        """Verifica que el motor lea únicamente corpus_motor_rag.json e ignore archivos de cuarentena."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            corpus_file = tmp_path / "corpus_motor_rag.json"
            cuarentena_file_1 = tmp_path / "chunks_candidatos_revision.json"
            cuarentena_file_2 = tmp_path / "registros_pendientes_revision.json"

            corpus_file.write_text(
                """[
                {
                    "id": "APROBADO-01",
                    "producto_comercial": "Insumo Aprobado",
                    "ingrediente_activo": "Activo A",
                    "registro_sanitario_cofepris": "RSCO-PRUEBA-999",
                    "cultivo": "Limonero",
                    "problema_fitosanitario": "Cancro",
                    "dosis_autorizada": "1 kg/ha",
                    "intervalo_seguridad_dias": 0,
                    "aprobado_omri": true,
                    "compatible_exportacion_usda": true
                }
            ]""",
                encoding="utf-8",
            )

            cuarentena_file_1.write_text(
                '[{"id": "CUARENTENA-01", "producto_comercial": "Insumo No Revisado"}]',
                encoding="utf-8",
            )
            cuarentena_file_2.write_text(
                '[{"id": "PENDIENTE-01", "producto_comercial": "Insumo Pendiente"}]',
                encoding="utf-8",
            )

            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_quarantine",
                corpus_path=corpus_file,
            )

            self.assertEqual(len(motor.documentos), 1)
            self.assertEqual(motor.documentos[0]["id"], "APROBADO-01")

    def test_sincronizacion_chromadb_al_cambiar_corpus(self):
        """Verifica que al modificar o eliminar fichas y reiniciar el motor, ChromaDB se sincronice."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_dir = tmp_path / "chroma_sync"
            corpus_file = tmp_path / "corpus_motor_rag.json"

            # 1. Corpus inicial con 2 fichas (SYNC-01 y SYNC-02)
            corpus_v1 = [
                {
                    "id": "SYNC-01",
                    "producto_comercial": "Producto Inicial",
                    "ingrediente_activo": "Azufre",
                    "registro_sanitario_cofepris": "RSCO-SYNC-01",
                    "cultivo": "Mango",
                    "problema_fitosanitario": "Cenicilla",
                    "dosis_autorizada": "2.0 kg/ha",
                    "intervalo_seguridad_dias": 0,
                    "aprobado_omri": True,
                    "compatible_exportacion_usda": None,
                },
                {
                    "id": "SYNC-02",
                    "producto_comercial": "Producto Obsoleto",
                    "ingrediente_activo": "Cobre",
                    "registro_sanitario_cofepris": "RSCO-SYNC-02",
                    "cultivo": "Limonero",
                    "problema_fitosanitario": "Cancro bacteriano",
                    "dosis_autorizada": "1.5 kg/ha",
                    "intervalo_seguridad_dias": 0,
                    "aprobado_omri": True,
                    "compatible_exportacion_usda": None,
                },
            ]
            corpus_file.write_text(json.dumps(corpus_v1), encoding="utf-8")

            motor_v1 = MotorPhytoRAG(vector_db_path=db_dir, corpus_path=corpus_file)
            estado_v1 = motor_v1.collection.get(include=["metadatas"])
            self.assertEqual(set(estado_v1["ids"]), {"SYNC-01", "SYNC-02"})
            self.assertGreaterEqual(
                len(motor_v1.recuperar_documentos("Cancro en limonero")), 1
            )

            # 2. Modificar SYNC-01 (nueva dosis y nueva plaga), eliminar SYNC-02 y agregar SYNC-03
            corpus_v2 = [
                {
                    "id": "SYNC-01",
                    "producto_comercial": "Producto Actualizado",
                    "ingrediente_activo": "Azufre",
                    "registro_sanitario_cofepris": "RSCO-SYNC-01",
                    "cultivo": "Mango",
                    "problema_fitosanitario": "Antracnosis",
                    "dosis_autorizada": "4.5 kg/ha",
                    "intervalo_seguridad_dias": 7,
                    "aprobado_omri": True,
                    "compatible_exportacion_usda": None,
                },
                {
                    "id": "SYNC-03",
                    "producto_comercial": "Producto Nuevo Papayo",
                    "ingrediente_activo": "Spinetoram",
                    "registro_sanitario_cofepris": "RSCO-SYNC-03",
                    "cultivo": "Papayo",
                    "problema_fitosanitario": "Gusano soldado",
                    "dosis_autorizada": "200 mL/ha",
                    "intervalo_seguridad_dias": 1,
                    "aprobado_omri": False,
                    "compatible_exportacion_usda": None,
                },
            ]
            corpus_file.write_text(json.dumps(corpus_v2), encoding="utf-8")

            # Reiniciar el motor sobre el mismo directorio de ChromaDB
            motor_v2 = MotorPhytoRAG(vector_db_path=db_dir, corpus_path=corpus_file)
            estado_v2 = motor_v2.collection.get(include=["metadatas", "documents"])

            self.assertEqual(set(estado_v2["ids"]), {"SYNC-01", "SYNC-03"})
            idx_sync01 = estado_v2["ids"].index("SYNC-01")
            self.assertEqual(
                estado_v2["metadatas"][idx_sync01]["dosis_autorizada"], "4.5 kg/ha"
            )
            self.assertEqual(
                estado_v2["metadatas"][idx_sync01]["producto_comercial"],
                "Producto Actualizado",
            )

            # Verificar búsquedas tras la sincronización
            self.assertEqual(motor_v2.recuperar_documentos("Cancro en limonero"), [])
            self.assertEqual(motor_v2.recuperar_documentos("Cenicilla en mango"), [])
            docs_antrac = motor_v2.recuperar_documentos("Antracnosis en mango")
            self.assertEqual(len(docs_antrac), 1)
            self.assertEqual(docs_antrac[0].metadatos["dosis_autorizada"], "4.5 kg/ha")

            # 3. Vaciar el corpus y reiniciar: ChromaDB también debe quedar vacío
            corpus_file.write_text("[]", encoding="utf-8")
            motor_v3 = MotorPhytoRAG(vector_db_path=db_dir, corpus_path=corpus_file)
            self.assertEqual(motor_v3.collection.get()["ids"], [])

    def test_filtro_cultivo_anti_offlabel(self):
        """Verifica que el motor no mezcle productos de un cultivo en otro (anti off-label)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_test",
                corpus_path=FIXTURES_PATH,
            )

            docs_limon = motor.recuperar_documentos(
                "Cancro bacteriano en huerta", cultivo="Limonero"
            )
            self.assertGreaterEqual(len(docs_limon), 1)
            self.assertTrue(
                all(
                    normalizar_cultivo(d.metadatos.get("cultivo")) == "limonero"
                    for d in docs_limon
                )
            )

            docs_mango = motor.recuperar_documentos(
                "Cancro bacteriano en mango", cultivo="mango"
            )
            self.assertEqual(docs_mango, [])

            resultado = motor.generar_recomendacion(
                "Cancro en mango", docs_limon, cultivo="mango"
            )
            self.assertEqual(
                resultado.producto_comercial,
                "No autorizado para este cultivo en corpus",
            )
            self.assertIn(
                "RECHAZO REGULATORIO (OFF-LABEL)",
                resultado.recomendacion_agronomica,
            )
            self.assertIn(
                "El corpus verificado de PhytoRAG no contiene",
                resultado.recomendacion_agronomica,
            )
            self.assertEqual(
                resultado.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

    def test_alineacion_nombres_cultivo(self):
        """Valida la homologación entre 'papaya' (usuario) y 'Papayo' (catálogo de Ricardo)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_alias",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos(
                "Gusano barrenador en papaya", cultivo="papaya"
            )
            self.assertGreaterEqual(len(docs), 1)
            self.assertEqual(docs[0].metadatos.get("cultivo"), "Papayo")

    def test_tolerancia_campos_null(self):
        """Verifica que el motor maneje valores nulos en dosis, intervalo y certificaciones sin lanzar TypeError."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_nulls",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos(
                "Minador de la hoja en limonero", cultivo="limonero"
            )
            self.assertGreaterEqual(len(docs), 1)

            resultado = motor.generar_recomendacion(
                "Minador de la hoja en limonero", docs, cultivo="limonero"
            )
            self.assertIsInstance(resultado, RecomendacionTratamiento)
            self.assertIsNone(resultado.dosis_autorizada)
            self.assertIsNone(resultado.intervalo_seguridad_dias)
            self.assertIsNone(resultado.aprobacion_organica_omri)
            self.assertIsNone(resultado.compatible_exportacion_usda)

    def test_regimen_organico_y_exportacion_desconocido(self):
        """Verifica que 'desconocido' (None) NO se interprete como rechazo regulatorio ('No')."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_unknown",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos(
                "Minador de la hoja en limonero", cultivo="limonero"
            )

            res_org = motor.generar_recomendacion(
                "Minador de la hoja",
                docs,
                regimen="organico_omri",
                cultivo="limonero",
            )
            self.assertEqual(
                res_org.producto_comercial,
                "Certificación orgánica no verificada",
            )
            self.assertIsNone(res_org.aprobacion_organica_omri)
            self.assertIn("INFORMACIÓN NO VERIFICADA", res_org.recomendacion_agronomica)
            self.assertIn(
                "El corpus verificado de PhytoRAG", res_org.recomendacion_agronomica
            )
            self.assertEqual(
                res_org.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

            res_usda = motor.generar_recomendacion(
                "Minador de la hoja",
                docs,
                regimen="exportacion_usda",
                cultivo="limonero",
            )
            self.assertEqual(
                res_usda.producto_comercial,
                "Compatibilidad de exportación no verificada",
            )
            self.assertIsNone(res_usda.compatible_exportacion_usda)
            self.assertIn(
                "INFORMACIÓN NO VERIFICADA", res_usda.recomendacion_agronomica
            )
            self.assertIn(
                "El corpus verificado de PhytoRAG", res_usda.recomendacion_agronomica
            )
            self.assertEqual(
                res_usda.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

    def test_regimen_rechazo_explicito(self):
        """Verifica que cuando un producto tiene explícitamente False en OMRI o USDA, se emita el rechazo formal."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_rejection",
                corpus_path=FIXTURES_PATH,
            )

            docs = motor.recuperar_documentos("Trips en mango", cultivo="mango")
            self.assertGreaterEqual(len(docs), 1)

            res_org = motor.generar_recomendacion(
                "Trips en mango", docs, regimen="organico_omri", cultivo="mango"
            )
            self.assertEqual(
                res_org.producto_comercial,
                "No autorizado para régimen orgánico",
            )
            self.assertFalse(res_org.aprobacion_organica_omri)
            self.assertIn("RECHAZO REGULATORIO", res_org.recomendacion_agronomica)
            self.assertIn(
                "corpus verificado de PhytoRAG", res_org.recomendacion_agronomica
            )
            self.assertEqual(
                res_org.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

            res_usda = motor.generar_recomendacion(
                "Trips en mango", docs, regimen="exportacion_usda", cultivo="mango"
            )
            self.assertEqual(
                res_usda.producto_comercial, "No apto para exportación USDA"
            )
            self.assertFalse(res_usda.compatible_exportacion_usda)
            self.assertIn(
                "RECHAZO POR NORMATIVA DE EXPORTACIÓN",
                res_usda.recomendacion_agronomica,
            )
            self.assertIn(
                "corpus verificado de PhytoRAG", res_usda.recomendacion_agronomica
            )
            self.assertEqual(
                res_usda.fuente_documental, "Corpus Verificado PhytoRAG-Tropical"
            )

    def test_narrativa_usa_recomendacion_ficha_sin_texto_libre_llm(self):
        """Verifica que la narrativa provenga directamente de la ficha y nunca use texto libre del modelo."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            tmp_path = Path(tmp_dir)
            motor = MotorPhytoRAG(
                vector_db_path=tmp_path / "chroma_llm",
                corpus_path=FIXTURES_PATH,
            )
            docs = motor.recuperar_documentos("Cenicilla en mango", cultivo="mango")

            mock_response = MagicMock()
            mock_response.text = (
                "Recomiendo aplicar dieciséis litros por hectárea inmediatamente."
            )
            mock_client = MagicMock()
            mock_client.models.generate_content.return_value = mock_response
            mock_genai_mod = MagicMock()
            mock_genai_mod.Client.return_value = mock_client

            with (
                unittest.mock.patch.dict(
                    "os.environ", {"GEMINI_API_KEY": "AIzaSyPruebaValida123456789"}
                ),
                unittest.mock.patch.dict(
                    "sys.modules", {"google.genai": mock_genai_mod}
                ),
            ):
                resultado = motor.generar_recomendacion(
                    "Cenicilla en mango", docs, cultivo="mango"
                )

            self.assertNotIn("dieciséis", resultado.recomendacion_agronomica)
            self.assertEqual(
                resultado.recomendacion_agronomica,
                docs[0].metadatos["recomendacion_agronomica"],
            )
            mock_client.models.generate_content.assert_not_called()


if __name__ == "__main__":
    unittest.main()
