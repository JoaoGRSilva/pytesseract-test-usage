import logging
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pymupdf as fitz
import config
from services.document_reader import DocumentReader, DocumentReadError
from services.excel_writer import ExcelWriter
from services.pod_processor import PODProcessor


class TestBloco01(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.base = Path(pasta.name)
        self.temp = self.base / "temp"
        self.original = self.base / "original.pdf"
        with fitz.open() as arquivo:
            arquivo.new_page(width=100, height=100)
            arquivo.save(self.original)
        self.conteudo = self.original.read_bytes()
        self.config = patch.multiple(
            config, POD_PRODUCAO=True, POD_TEMP_DIR=self.temp,
            POD_LOG_DIR=self.base / "logs", POD_LOG_BYTES=120,
            POD_LOG_COPIAS=2, POD_BACKUP_DIAS=30,
            POD_BACKUP_MINIMO=2, POD_LIMPAR_BACKUPS=False,
        )
        self.config.start()
        self.addCleanup(self.config.stop)
        self.logger = logging.Logger("pod.teste")
        get = patch.object(config.logging, "getLogger",
                           side_effect=lambda name=None: self.logger)
        get.start()
        self.addCleanup(get.stop)
        self.addCleanup(self.fechar)
        self.reader = DocumentReader(render_dir=self.base/"dev", render_dpi=72)
        self.planilha = self.base / "Controle.xlsx"
        self.planilha.write_bytes(b"original")
        self.writer = ExcelWriter(caminho_excel=self.planilha, backup_dir=self.base/"backup")

    def fechar(self):
        for handler in self.logger.handlers[:]:
            self.logger.removeHandler(handler)
            handler.close()

    def tearDown(self):
        self.assertEqual(self.original.read_bytes(), self.conteudo)
        self.assertEqual(self.planilha.read_bytes(), b"original")

    def test_pdf(self):
        r = self.reader.read(self.original)
        self.assertEqual(r.rendered_pages, [])
        self.assertIsNone(r.ocr_text_path)
        self.assertEqual(list(self.temp.iterdir()), [])
        self.assertTrue(r.is_scanned)

    def test_falha_apos_renderizar(self):
        self.reader.ocr_enabled = True
        self.reader.ocr = Mock()
        self.reader.ocr.extract_text_with_confidence.side_effect = RuntimeError("teste")
        with self.assertRaises(DocumentReadError):
            self.reader.read(self.original)
        self.reader.ocr.extract_text_with_confidence.assert_called_once()
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_texto_em_memoria(self):
        self.reader.ocr_enabled = True
        self.reader.ocr = Mock()
        self.reader.ocr.extract_text_with_confidence.return_value = Mock(
            text="NF de teste", mean_confidence=80, recognized_words=3, total_words=3)
        r = self.reader.read(self.original)
        self.assertEqual(r.page_results[0]["text"], "NF de teste")
        self.assertIsNone(r.ocr_text_path)
        self.assertFalse(list(self.temp.iterdir()))

    def test_dev(self):
        with patch.object(config, "POD_PRODUCAO", False):
            self.assertTrue(self.reader.read(self.original).rendered_pages[0].exists())

    def test_retencao(self):
        pasta = self.writer.backup_dir
        pasta.mkdir()
        for dia in range(1, 5):
            (pasta / f"Controle_2000010{dia}_120000_000000.xlsx").touch()
        for nome in ("Outro_20000101_120000_000000.xlsx", "Controle_erro.xlsx",
                     "Controle_20000231_120000_000000.xlsx"):
            (pasta / nome).touch()
        atual = self.writer._criar_backup()
        self.writer._aplicar_retencao(atual)
        self.assertEqual(len(list(pasta.iterdir())), 8)
        with patch.object(config, "POD_LIMPAR_BACKUPS", True):
            self.writer._aplicar_retencao(atual)
        self.assertTrue(atual.exists())
        self.assertTrue((pasta/"Controle_20000104_120000_000000.xlsx").exists())
        self.assertEqual(len(list(pasta.iterdir())), 5)

    def test_preserva_recentes(self):
        pasta = self.writer.backup_dir
        pasta.mkdir()
        for dia in range(1, 5):
            (pasta / f"Controle_2026120{dia}_120000_000000.xlsx").touch()
        self.assertFalse(self.writer._backups_vencidos(datetime(2026,12,20)))

    def test_rotacao(self):
        for _ in range(20):
            config.pod_logger().info("registro de teste")
        self.assertEqual(len(self.logger.handlers), 1)
        self.assertEqual(len(list(config.POD_LOG_DIR.glob("operacao.log*"))), 3)

    def test_integracao(self):
        integracao = Mock()
        integracao.processar.return_value = {"sucesso": True, "status": "pendente"}
        p = PODProcessor(file_manager=Mock(), document_reader=self.reader, integracao=integracao)
        self.assertEqual(p.processar_documento(self.original)["status"], "pendente")
        integracao.processar.assert_called_once_with(p, self.original)
