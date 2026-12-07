from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest

from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from repositories.processing_repository import ProcessingRepository
from services.excel_writer import ExcelWriter, ExcelWriterError
from services.pod_integration import PODIntegration, bloqueio_local


class MovimentadorDeTeste:
    def mover_para_status(self, documento, pasta):
        documento = Path(documento)
        pasta = Path(pasta)
        metadados = documento.with_suffix(".json")

        if not documento.is_file() or not metadados.is_file():
            raise FileNotFoundError(
                "Documento ou metadados ausentes"
            )

        pasta.mkdir(parents=True, exist_ok=True)

        destino = pasta / documento.name
        destino_json = destino.with_suffix(".json")

        if destino.exists() or destino_json.exists():
            raise FileExistsError(destino)

        shutil.move(str(documento), str(destino))

        try:
            shutil.move(str(metadados), str(destino_json))

        except Exception:
            shutil.move(str(destino), str(documento))
            raise

        return destino, destino_json


class FileManagerDeTeste:
    def __init__(self, raiz):
        self.repository = MovimentadorDeTeste()

        for atributo, nome in (
            ("processando_dir", "processando"),
            ("pendentes_dir", "pendentes"),
            ("processados_dir", "processados"),
            ("erros_dir", "erros"),
            ("destino_root", "publicados"),
        ):
            pasta = raiz / nome
            pasta.mkdir()
            setattr(self, atributo, pasta)

    def iniciar_processamento(self, documento):
        return self.repository.mover_para_status(
            documento,
            self.processando_dir,
        )

    def registrar_erro(self, documento):
        return self.repository.mover_para_status(
            documento,
            self.erros_dir,
        )


class ReaderDeTeste:
    def __init__(self):
        self.chamadas = 0
        self.falhar = False

    def read(self, documento):
        self.chamadas += 1

        if self.falhar:
            raise RuntimeError(
                "Falha controlada no OCR"
            )

        documento = Path(documento)

        return SimpleNamespace(
            filename=documento.name,
            sha256=hashlib.sha256(
                documento.read_bytes()
            ).hexdigest(),
            mean_confidence=90.0,
        )


class ProcessorDeTeste:
    def __init__(
        self,
        file_manager,
        reader,
        resultados_dir,
    ):
        self.file_manager = file_manager
        self.document_reader = reader
        self.resultados_dir = resultados_dir

    @staticmethod
    def _precisa_revisao(resultado):
        comprovantes = resultado.get("comprovantes", [])

        return (
            not comprovantes
            or any(
                c.get("revisar_manualmente", False)
                or not (c.get("validacao") or {}).get(
                    "apto_processamento_automatico",
                    False,
                )
                for c in comprovantes
            )
            or any(
                p.get("motivo") != "documento_de_transporte"
                for p in resultado.get("pendencias", [])
            )
        )


class TestPODIntegration(unittest.TestCase):
    def setUp(self):
        temporario = tempfile.TemporaryDirectory()
        self.addCleanup(temporario.cleanup)

        self.raiz = Path(temporario.name)

        self.entrada = self.raiz / "recebidos"
        self.entrada.mkdir()

        self.planilha = self.raiz / "controle.xlsx"

        wb = Workbook()
        aba = wb.active
        aba.title = "Controle"
        aba.append(ExcelWriter.COLUNAS)
        aba.add_table(
            Table(
                displayName="TabelaPOD",
                ref="A1:N1",
            )
        )
        wb.save(self.planilha)
        wb.close()

        self.writer = ExcelWriter(
            caminho_excel=self.planilha,
            nome_aba="Controle",
            nome_tabela="TabelaPOD",
            backup_dir=self.raiz / "backups",
        )

        self.repository = ProcessingRepository(
            self.raiz / "processing.db"
        )

        self.manager = FileManagerDeTeste(self.raiz)
        self.reader = ReaderDeTeste()

        self.processor = ProcessorDeTeste(
            self.manager,
            self.reader,
            self.raiz / "resultados",
        )

        self.comprovantes = [{
            "numero_nf": "000123456",
            "serie": "4",
            "numero_frete": "3123456789",
            "data_entrega": "2026-10-20",
            "data_entrega_status": "identificada",
            "recebedor": "Recebedor Teste",
            "revisar_manualmente": False,
            "campos_revisao": [],
            "validacao": {
                "identificacao_valida": True,
                "apto_processamento_automatico": True,
                "completo": True,
                "campos_ausentes": [],
                "campos_invalidos": [],
            },
        }]

        self.pendencias = []

        self.integracao = PODIntegration(
            self.repository,
            self.writer,
            metadata_loader=self.carregar_metadados,
            extractor=self.extrair,
        )

    @staticmethod
    def carregar_metadados(caminho, arquivo_esperado):
        dados = json.loads(
            Path(caminho).read_text(encoding="utf-8")
        )

        if dados["arquivo"] != arquivo_esperado:
            raise ValueError(
                "Metadados associados a outro documento"
            )

        dados["data_recebimento_dt"] = (
            datetime.fromisoformat(
                dados["data_recebimento"]
            )
        )

        return dados

    def extrair(self, leitura):
        return {
            "arquivo": leitura.filename,
            "quantidade_comprovantes": len(self.comprovantes),
            "quantidade_pendencias": len(self.pendencias),
            "comprovantes": deepcopy(self.comprovantes),
            "pendencias": deepcopy(self.pendencias),
        }

    def criar_documento(
        self,
        nome="amostra.pdf",
        conteudo=b"POD sintetico 1",
    ):
        documento = self.entrada / nome
        documento.write_bytes(conteudo)

        documento.with_suffix(".json").write_text(
            json.dumps({
                "arquivo": nome,
                "data_recebimento": "2026-11-01T10:00:00",
                "remetente": "teste@example.invalid",
                "assunto": "Teste isolado",
                "id_email": "email-teste",
            }),
            encoding="utf-8",
        )

        return documento

    def processar(self, documento):
        return self.integracao.processar(
            self.processor,
            documento,
        )

    def linhas_excel(self):
        wb = load_workbook(self.planilha)

        try:
            return list(
                wb["Controle"].iter_rows(
                    min_row=2,
                    values_only=True,
                )
            )

        finally:
            wb.close()

    def publicados(self):
        return list(
            self.manager.destino_root.rglob("*.pdf")
        )

    def unico_documento(self):
        documentos = self.repository.listar_documentos()
        self.assertEqual(len(documentos), 1)
        return documentos[0]

    def retomar(self, resposta):
        documento = Path(resposta["arquivo_final"])

        self.assertTrue(documento.is_file())
        self.assertTrue(
            documento.with_suffix(".json").is_file()
        )

        return self.processar(documento)

    def test_documento_completo_integra_arquivos_excel_e_sqlite(self):
        resultado = self.processar(self.criar_documento())

        self.assertTrue(resultado["sucesso"])
        self.assertEqual(resultado["status"], "processado")

        self.assertTrue(
            Path(resultado["arquivo_final"]).is_file()
        )
        self.assertTrue(
            Path(resultado["resultado_json"]).is_file()
        )
        self.assertTrue(
            Path(resultado["arquivo_publicado"]).is_file()
        )

        linhas = self.linhas_excel()

        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0][1], "000123456")
        self.assertEqual(
            linhas[0][4].date().isoformat(),
            "2026-10-20",
        )
        self.assertEqual(linhas[0][7], "Automática")

        documento = self.unico_documento()

        self.assertEqual(documento["status"], "processado")
        self.assertEqual(documento["excel_registrado"], 1)
        self.assertEqual(len(self.publicados()), 1)

    def test_data_ausente_preserva_nf_com_conferencia_pendente(self):
        self.comprovantes[0].update(
            data_entrega=None,
            data_entrega_status="ausente",
        )

        resultado = self.processar(self.criar_documento())

        self.assertTrue(resultado["sucesso"])
        self.assertEqual(resultado["status"], "pendente")

        linha = self.linhas_excel()[0]

        self.assertEqual(linha[1], "000123456")
        self.assertIsNone(linha[4])
        self.assertEqual(linha[7], "Pendente")
        self.assertIn("ausente", linha[8])

        documento = self.unico_documento()

        self.assertEqual(documento["status"], "pendente")
        self.assertEqual(documento["excel_registrado"], 1)

    def test_data_futura_fica_em_branco_preservando_leitura_no_json(self):
        self.comprovantes[0]["data_entrega"] = "3026-10-30"

        resultado = self.processar(self.criar_documento())

        self.assertEqual(resultado["status"], "pendente")

        linha = self.linhas_excel()[0]

        self.assertIsNone(linha[4])
        self.assertIn("posterior", linha[8])

        salvo = json.loads(
            Path(resultado["resultado_json"]).read_text("utf-8")
        )

        self.assertEqual(
            salvo["comprovantes"][0]["data_entrega"],
            "3026-10-30",
        )

    def test_mesmo_conteudo_com_outro_nome_nao_duplica_nem_repete_ocr(self):
        primeiro = self.processar(self.criar_documento())
        segundo = self.processar(
            self.criar_documento("reenvio.pdf")
        )

        self.assertEqual(primeiro["status"], "processado")
        self.assertTrue(segundo["sucesso"])
        self.assertEqual(segundo["status"], "duplicado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(len(self.publicados()), 1)

        self.unico_documento()

    def test_pendente_ja_lancado_nao_duplica_ao_reenviar(self):
        self.comprovantes[0].update(
            data_entrega=None,
            data_entrega_status="ausente",
        )

        primeiro = self.processar(self.criar_documento())
        segundo = self.processar(
            self.criar_documento("reenvio.pdf")
        )

        self.assertEqual(primeiro["status"], "pendente")
        self.assertEqual(segundo["status"], "duplicado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(
            self.unico_documento()["status"],
            "pendente",
        )
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(len(self.publicados()), 1)

    def test_mesmo_nome_com_outro_conteudo_preserva_os_dois(self):
        self.processar(
            self.criar_documento(conteudo=b"primeiro POD")
        )

        self.comprovantes[0]["numero_nf"] = "000654321"

        segundo = self.processar(
            self.criar_documento(conteudo=b"segundo POD")
        )

        self.assertTrue(segundo["sucesso"])
        self.assertEqual(
            len(self.repository.listar_documentos()),
            2,
        )
        self.assertEqual(len(self.linhas_excel()), 2)
        self.assertEqual(
            {p.read_bytes() for p in self.publicados()},
            {b"primeiro POD", b"segundo POD"},
        )

    def test_falha_ocr_preserva_entrada_e_permite_nova_tentativa(self):
        self.reader.falhar = True

        primeiro = self.processar(self.criar_documento())

        self.assertFalse(primeiro["sucesso"])
        self.assertEqual(primeiro["status"], "erro")
        self.assertEqual(len(self.publicados()), 0)
        self.assertEqual(len(self.linhas_excel()), 0)
        self.assertEqual(
            self.unico_documento()["excel_registrado"],
            0,
        )

        self.reader.falhar = False

        segundo = self.retomar(primeiro)

        self.assertEqual(segundo["status"], "processado")
        self.assertEqual(self.reader.chamadas, 2)
        self.assertEqual(len(self.linhas_excel()), 1)

    def test_falha_ao_salvar_excel_retoma_sem_republicar(self):
        with patch.object(
            self.writer,
            "_salvar_atomicamente",
            side_effect=ExcelWriterError(
                "Planilha bloqueada no teste"
            ),
        ):
            primeiro = self.processar(
                self.criar_documento()
            )

        self.assertEqual(primeiro["status"], "erro")
        self.assertEqual(len(self.publicados()), 1)
        self.assertEqual(len(self.linhas_excel()), 0)
        self.assertEqual(
            self.unico_documento()["excel_registrado"],
            0,
        )

        segundo = self.retomar(primeiro)

        self.assertEqual(segundo["status"], "processado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.publicados()), 1)
        self.assertEqual(len(self.linhas_excel()), 1)

    def test_excel_salvo_antes_de_falha_no_banco_nao_duplica(self):
        with patch.object(
            self.repository,
            "registrar_excel",
            side_effect=RuntimeError(
                "Falha apos salvar Excel"
            ),
        ):
            primeiro = self.processar(
                self.criar_documento()
            )

        self.assertEqual(primeiro["status"], "erro")
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(
            self.unico_documento()["excel_registrado"],
            0,
        )

        segundo = self.retomar(primeiro)

        self.assertEqual(segundo["status"], "processado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.publicados()), 1)
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(
            self.unico_documento()["excel_registrado"],
            1,
        )

    def test_publicacao_antes_de_falha_no_banco_nao_duplica(self):
        with patch.object(
            self.repository,
            "registrar_publicacao",
            side_effect=RuntimeError(
                "Falha apos copiar documento"
            ),
        ):
            primeiro = self.processar(
                self.criar_documento()
            )

        self.assertEqual(primeiro["status"], "erro")
        self.assertEqual(len(self.publicados()), 1)

        segundo = self.retomar(primeiro)

        self.assertEqual(segundo["status"], "processado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.publicados()), 1)
        self.assertEqual(len(self.linhas_excel()), 1)

    def test_sem_nf_fica_pendente_sem_fingir_lancamento(self):
        self.comprovantes = []
        self.pendencias = [
            {"motivo": "nota_fiscal_nao_identificada"}
        ]

        resultado = self.processar(self.criar_documento())

        self.assertTrue(resultado["sucesso"])
        self.assertEqual(resultado["status"], "pendente")
        self.assertEqual(len(self.linhas_excel()), 0)
        self.assertEqual(len(self.publicados()), 0)

        documento = self.unico_documento()

        self.assertEqual(documento["status"], "pendente")
        self.assertEqual(documento["excel_registrado"], 0)

    def test_nf_invalida_nao_e_marcada_como_lancada(self):
        invalido = deepcopy(self.comprovantes[0])
        invalido["numero_nf"] = "NF-INVALIDA"

        invalido["validacao"].update(
            identificacao_valida=False,
            apto_processamento_automatico=False,
        )

        self.comprovantes.append(invalido)

        resultado = self.processar(self.criar_documento())

        self.assertEqual(resultado["status"], "pendente")
        self.assertEqual(len(self.linhas_excel()), 1)

        documento = self.unico_documento()

        comprovantes = self.repository.listar_comprovantes(
            documento["sha256"]
        )

        self.assertEqual(len(comprovantes), 1)
        self.assertEqual(
            comprovantes[0]["excel_registrado"],
            1,
        )

        salvo = json.loads(
            Path(resultado["resultado_json"]).read_text("utf-8")
        )

        self.assertEqual(len(salvo["comprovantes"]), 2)

    def test_controle_ocupado_nao_move_entrada_nem_inicia_ocr(self):
        documento = self.criar_documento()

        trava = Path(
            str(self.repository.db_path.resolve())
            + ".pod.lock"
        )

        with bloqueio_local(trava):
            resultado = self.processar(documento)

        self.assertFalse(resultado["sucesso"])
        self.assertEqual(resultado["status"], "ocupado")
        self.assertTrue(documento.is_file())
        self.assertTrue(
            documento.with_suffix(".json").is_file()
        )
        self.assertEqual(self.reader.chamadas, 0)
        self.assertEqual(
            self.repository.listar_documentos(),
            [],
        )
        self.assertEqual(len(self.linhas_excel()), 0)

    def test_retomada_em_processando_nao_tenta_mover_o_par_para_si_mesmo(self):
        documento = self.criar_documento()
        sha256 = self.repository.calcular_sha256(documento)

        self.repository.registrar_documento(
            sha256,
            documento.name,
            "2026-11-01T10:00:00",
        )

        self.assertTrue(
            self.repository.iniciar_processamento(sha256)
        )

        atual, _ = self.manager.iniciar_processamento(
            documento
        )

        with patch.object(
            self.manager,
            "iniciar_processamento",
            side_effect=AssertionError(
                "Documento ja esta em Processando"
            ),
        ) as iniciar:
            resultado = self.processar(atual)

        iniciar.assert_not_called()

        self.assertEqual(resultado["status"], "processado")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(len(self.publicados()), 1)

    def test_publicacao_apagada_nao_e_aceita_como_duplicado_concluido(self):
        primeiro = self.processar(self.criar_documento())

        Path(primeiro["arquivo_publicado"]).unlink()

        reenvio = self.criar_documento("reenvio.pdf")
        resultado = self.processar(reenvio)

        self.assertFalse(resultado["sucesso"])
        self.assertEqual(resultado["status"], "erro")
        self.assertTrue(reenvio.is_file())
        self.assertTrue(
            reenvio.with_suffix(".json").is_file()
        )
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(len(self.publicados()), 0)

    def test_retomada_apos_excel_exige_publicacao_ainda_disponivel(self):
        with patch.object(
            self.repository,
            "finalizar_documento",
            side_effect=RuntimeError(
                "Falha depois da confirmacao do Excel"
            ),
        ):
            primeiro = self.processar(
                self.criar_documento()
            )

        self.assertEqual(primeiro["status"], "erro")

        documento = self.unico_documento()

        self.assertEqual(documento["excel_registrado"], 1)

        Path(documento["caminho_publicado"]).unlink()

        segundo = self.retomar(primeiro)

        self.assertFalse(segundo["sucesso"])
        self.assertEqual(segundo["status"], "erro")
        self.assertEqual(self.reader.chamadas, 1)
        self.assertEqual(len(self.linhas_excel()), 1)
        self.assertEqual(len(self.publicados()), 0)
        self.assertNotEqual(
            self.unico_documento()["status"],
            "processado",
        )

    def test_flag_de_validacao_nao_libera_nf_com_formato_invalido(self):
        self.comprovantes[0]["numero_nf"] = "123"

        resultado = self.processar(self.criar_documento())

        self.assertEqual(resultado["status"], "pendente")
        self.assertEqual(len(self.linhas_excel()), 0)
        self.assertEqual(len(self.publicados()), 0)

        documento = self.unico_documento()

        self.assertEqual(documento["excel_registrado"], 0)
        self.assertEqual(
            self.repository.listar_comprovantes(
                documento["sha256"]
            ),
            [],
        )

        salvo = json.loads(
            Path(resultado["resultado_json"]).read_text("utf-8")
        )

        self.assertEqual(
            salvo["comprovantes"][0]["numero_nf"],
            "123",
        )

    def test_retomada_apos_excel_exige_planilha_disponivel(self):
        with patch.object(
            self.repository,
            "finalizar_documento",
            side_effect=RuntimeError(
                "Falha na finalizacao"
            ),
        ):
            primeiro = self.processar(
                self.criar_documento()
            )

        self.assertEqual(
            self.unico_documento()["excel_registrado"],
            1,
        )

        self.planilha.unlink()

        segundo = self.retomar(primeiro)

        self.assertEqual(segundo["status"], "erro")
        self.assertNotEqual(
            self.unico_documento()["status"],
            "processado",
        )
        self.assertEqual(self.reader.chamadas, 1)

    def test_reenvio_apos_erro_ocr_preserva_metadados_do_primeiro_email(self):
        self.reader.falhar = True
        self.processar(self.criar_documento())

        self.reader.falhar = False
        reenvio = self.criar_documento("reenvio.pdf")
        caminho = reenvio.with_suffix(".json")

        dados = json.loads(
            caminho.read_text("utf-8")
        )

        dados.update(
            data_recebimento="2026-12-07T12:00:00",
            remetente="segundo@example.invalid",
            id_email="segundo-email",
        )

        caminho.write_text(
            json.dumps(dados),
            encoding="utf-8",
        )

        resposta = self.processar(reenvio)

        self.assertEqual(resposta["status"], "processado")

        salvo = json.loads(
            Path(resposta["resultado_json"]).read_text("utf-8")
        )

        self.assertEqual(
            salvo["metadados_email"]["data_recebimento"],
            "2026-11-01T10:00:00",
        )
        self.assertEqual(
            salvo["metadados_email"]["remetente"],
            "teste@example.invalid",
        )
        self.assertEqual(
            salvo["metadados_email"]["id_email"],
            "email-teste",
        )


class TestPODIntegrationDelegation(unittest.TestCase):
    def test_processador_delega_para_integracao_quando_configurada(self):
        from services.pod_processor import PODProcessor

        processador = PODProcessor(
            file_manager=Mock(),
            document_reader=Mock(),
            resultados_dir=Path("temporario_teste"),
            integracao=Mock(),
        )

        esperado = {
            "sucesso": True,
            "status": "processado",
        }

        processador.integracao.processar.return_value = esperado

        for documento in (
            "entrada/amostra.pdf",
            Path("entrada/amostra.pdf"),
        ):
            with self.subTest(tipo=type(documento).__name__):
                processador.integracao.reset_mock()

                resultado = processador.processar_documento(
                    documento
                )

                self.assertIs(resultado, esperado)

                processador.integracao.processar.assert_called_once_with(
                    processador,
                    documento,
                )


if __name__ == "__main__":
    unittest.main()