import json

from services.document_validator import validar_resultado_documento
from services.quality_report import gerar_relatorio_qualidade


def resultado_teste():
    resultado = {
        "arquivo": "amostra.pdf",
        "comprovantes": [
            {
                "numero_nf": "000123456",
                "serie": "4",
                "numero_frete": "3123685148",
                "data_entrega": "03/12/2026",
                "recebedor": "Maria",
                "revisar_manualmente": False,
                "campos_revisao": [],
            },
            {
                "numero_nf": "000654321",
                "serie": None,
                "numero_frete": "3123685148",
                "data_entrega": None,
                "recebedor": None,
                "revisar_manualmente": True,
                "campos_revisao": ["numero_nf"],
            },
        ],
        "pendencias": [{"motivo": "nota_fiscal_nao_identificada"}],
    }
    return validar_resultado_documento(resultado)


def test_gera_metricas_por_campo():
    relatorio = gerar_relatorio_qualidade([resultado_teste()])

    assert relatorio["total_documentos"] == 1
    assert relatorio["total_comprovantes"] == 2
    assert relatorio["total_pendencias"] == 1
    assert relatorio["total_aptos_automaticamente"] == 1
    assert relatorio["campos"]["numero_nf"]["validos"] == 2
    assert relatorio["campos"]["serie"]["ausentes"] == 1
    assert relatorio["campos"]["data_entrega"]["percentual_completude"] == 50.0


def test_salva_relatorio_json(tmp_path):
    caminho = tmp_path / "relatorios" / "qualidade.json"

    relatorio = gerar_relatorio_qualidade(
        [resultado_teste()],
        caminho_saida=caminho,
    )

    assert caminho.exists()
    salvo = json.loads(caminho.read_text(encoding="utf-8"))
    assert salvo["total_comprovantes"] == relatorio["total_comprovantes"]
    assert "não representam acurácia" in salvo["observacao"]


def test_lista_vazia_gera_relatorio_vazio():
    relatorio = gerar_relatorio_qualidade([])

    assert relatorio["total_documentos"] == 0
    assert relatorio["total_comprovantes"] == 0
    assert relatorio["campos"]["numero_nf"]["percentual_completude"] == 0.0



def test_relatorio_consegue_avaliar_resultado_sem_validacao_previa():
    resultado = {
        "arquivo": "legado.json",
        "comprovantes": [{
            "numero_nf": "000123456",
            "serie": "4",
            "numero_frete": "3123685148",
            "data_entrega": None,
            "recebedor": None,
        }],
        "pendencias": [],
    }

    relatorio = gerar_relatorio_qualidade([resultado])

    assert relatorio["campos"]["numero_nf"]["validos"] == 1
    assert relatorio["campos"]["data_entrega"]["ausentes"] == 1
