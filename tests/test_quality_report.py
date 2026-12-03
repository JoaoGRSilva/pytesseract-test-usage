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



def test_relatorio_classifica_situacao_das_datas():
    resultado = {
        "arquivo": "datas.pdf",
        "comprovantes": [
            {
                "numero_nf": "000123456",
                "data_entrega": "03/12/2026",
                "data_entrega_status": "identificada",
            },
            {
                "numero_nf": "000123457",
                "data_entrega": None,
                "data_entrega_status": "incompleta",
            },
            {
                "numero_nf": "000123458",
                "data_entrega": None,
                "data_entrega_status": "invalida",
            },
            {
                "numero_nf": "000123459",
                "data_entrega": None,
                "data_entrega_status": "nao_reconhecida",
            },
            {
                "numero_nf": "000123460",
                "data_entrega": None,
                "data_entrega_status": "ausente",
            },
        ],
        "pendencias": [],
    }

    relatorio = gerar_relatorio_qualidade([resultado])
    datas = relatorio["datas_entrega"]

    assert datas["identificadas"] == 1
    assert datas["incompletas"] == 1
    assert datas["invalidas"] == 1
    assert datas["nao_reconhecidas"] == 1
    assert datas["ausentes"] == 1
    assert datas["total_avaliado"] == 5
    assert datas["campos_com_informacao"] == 4

    assert (
        datas["percentual_identificacao_sobre_campos_com_informacao"]
        == 25.0
    )

    assert datas["percentual_identificacao_sobre_total"] == 20.0


def test_relatorio_classifica_datas_por_documento():
    resultados = [
        {
            "arquivo": "documento_1.pdf",
            "comprovantes": [
                {
                    "numero_nf": "000123456",
                    "data_entrega": "03/12/2026",
                    "data_entrega_status": "identificada",
                },
            ],
            "pendencias": [],
        },
        {
            "arquivo": "documento_2.pdf",
            "comprovantes": [
                {
                    "numero_nf": "000123457",
                    "data_entrega": None,
                    "data_entrega_status": "incompleta",
                },
                {
                    "numero_nf": "000123458",
                    "data_entrega": None,
                    "data_entrega_status": "ausente",
                },
            ],
            "pendencias": [],
        },
    ]

    relatorio = gerar_relatorio_qualidade(resultados)

    documento_1 = relatorio["documentos"][0]
    documento_2 = relatorio["documentos"][1]

    assert documento_1["datas_entrega"]["identificadas"] == 1
    assert documento_2["datas_entrega"]["incompletas"] == 1
    assert documento_2["datas_entrega"]["ausentes"] == 1


def test_relatorio_usa_fallback_para_resultados_antigos():
    resultado = {
        "arquivo": "legado.pdf",
        "comprovantes": [
            {
                "numero_nf": "000123456",
                "data_entrega": "03/12/2026",
            },
            {
                "numero_nf": "000123457",
                "data_entrega": None,
            },
        ],
        "pendencias": [],
    }

    relatorio = gerar_relatorio_qualidade([resultado])

    datas = relatorio["datas_entrega"]

    assert datas["identificadas"] == 1
    assert datas["ausentes"] == 1
    assert datas["total_avaliado"] == 2
