import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services.pod_integration import PODIntegration
from services.receipt_recovery import ReceiptRecovery, RecoveryResult, RecoveryRegion


class TestBloco02(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"POD_RECUPERAR_NF": "1"})
        env.start()
        self.addCleanup(env.stop)
        mock = patch.object(ReceiptRecovery, "recuperar")
        self.recuperar = mock.start()
        self.addCleanup(mock.stop)
        self.leitura = SimpleNamespace(filename="foto.JPG", file_path="foto.JPG",
                                       page_results=[{"page": 1, "text": "ilegível"}])
        self.fluxo = PODIntegration(None, None)
        self.a = RecoveryRegion("superior", {"000123456": [0,-2]}, "000123456",
                                True, "leituras_concordantes")
        self.b = RecoveryRegion("inferior", {"000123457": [0,-2]}, "000123457",
                                True, "leituras_concordantes")
        self.recuperar.return_value = RecoveryResult("foto.JPG", 90, [self.a, self.b])

    def extrair(self):
        return self.fluxo._extrair(self.leitura)

    def test_duas_sugestoes_sem_excel(self):
        d = json.loads(json.dumps(self.extrair()))
        self.assertEqual(d["recuperacao_nf"]["nfs_candidatas"], ["000123456","000123457"])
        self.assertEqual(d["quantidade_pendencias"], 1)
        self.assertEqual(d["quantidade_comprovantes"], 0)
        self.assertEqual(self.fluxo._elegiveis(d), [])
        self.assertTrue(d["recuperacao_nf"]["revisar_manualmente"])

    def test_nf_duplicada(self):
        self.recuperar.return_value.regioes = [self.a, self.a]
        r = self.extrair()["recuperacao_nf"]
        self.assertEqual(r["nfs_candidatas"], ["000123456"])
        self.assertEqual(len(r["regioes"]), 2)

    def test_divergencia(self):
        self.a.motivo = "leituras_divergentes"
        self.b.motivo = "evidencia_insuficiente"
        self.assertEqual(self.extrair()["recuperacao_nf"]["status"], "sem_sugestao")

    def test_nf_invalida(self):
        self.a.sugestao_nf = "000000000"
        self.b.sugestao_nf = "1234567890"
        self.assertEqual(self.extrair()["recuperacao_nf"]["nfs_candidatas"], [])

    def test_falha_secundaria(self):
        self.recuperar.side_effect = RuntimeError("falha simulada")
        d = self.extrair()
        self.assertEqual(d["recuperacao_nf"]["status"], "erro")
        self.assertEqual(d["pendencias"][0]["motivo"], "sinais_de_comprovante_insuficientes")

    def test_pdf(self):
        self.leitura.file_path = "arquivo.pdf"
        self.assertNotIn("recuperacao_nf", self.extrair())
        self.recuperar.assert_not_called()

    def test_cte(self):
        self.leitura.page_results[0]["text"] = "CT-e CONHECIMENTO DE TRANSPORTE"
        self.assertNotIn("recuperacao_nf", self.extrair())
        self.recuperar.assert_not_called()

    def test_nf_existente(self):
        self.leitura.page_results[0]["text"] = "COMPROVANTE DE ENTREGA\nNota Fiscal: 000123456"
        self.assertEqual(self.extrair()["quantidade_comprovantes"], 1)
        self.recuperar.assert_not_called()

    def test_desligado(self):
        with patch.dict(os.environ, {"POD_RECUPERAR_NF": "0"}):
            self.assertNotIn("recuperacao_nf", self.extrair())
        self.recuperar.assert_not_called()
