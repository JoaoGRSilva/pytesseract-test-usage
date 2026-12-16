import unittest
from copy import deepcopy

from services.quality_report import gerar_relatorio_qualidade


class TestConferencia(unittest.TestCase):
    def avaliar(self, **campos):
        item = {"numero_nf": "000123456", "data_entrega": "2026-10-20"}
        item.update(campos)
        doc = {"comprovantes": [item], "metadados_email": {
            "data_recebimento": "2026-11-01T12:00:00"
        }}
        antes = deepcopy(doc)
        r = gerar_relatorio_qualidade([doc])
        self.assertEqual(doc, antes)
        self.assertEqual(r["total_aptos_automaticamente"] + r["total_comprovantes_revisao"], 1)
        self.assertEqual(r["total_elegiveis_excel"] + r["total_nao_elegiveis_excel"], 1)
        self.assertEqual(r["total_aptos_automaticamente"] + r["total_conferencia_pendente_excel"],
                         r["total_elegiveis_excel"])
        return r

    def test_sem_data_preserva_nf(self):
        r = self.avaliar(data_entrega=None)
        self.assertEqual(r["total_conferencia_pendente_excel"], 1)

    def test_apos_email(self):
        self.assertEqual(self.avaliar(data_entrega="02/11/2026")["total_conferencia_pendente_excel"], 1)

    def test_sem_nf(self):
        self.assertEqual(self.avaliar(numero_nf=None)["total_nao_elegiveis_excel"], 1)

    def test_status_ocr(self):
        self.assertEqual(self.avaliar(data_entrega_status="incompleta")["total_conferencia_pendente_excel"], 1)

    def test_sem_frete_preserva_regra_do_excel(self):
        self.assertEqual(self.avaliar(numero_frete=None)["total_aptos_automaticamente"], 1)

    def test_revisao_explicita(self):
        self.assertEqual(self.avaliar(revisar_manualmente=True)["total_conferencia_pendente_excel"], 1)
