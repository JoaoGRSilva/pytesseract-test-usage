
from services.document_validator import (
    validar_comprovante,
    validar_resultado_documento,
)


def comprovante_completo():
    return {
        "numero_nf": "000123456",
        "serie": "4",
        "numero_frete": "3123685148",
        "data_documento": "02/12/2026",
        "data_entrega": "03/12/2026",
        "recebedor": "Maria da Silva",
        "revisar_manualmente": False,
        "campos_revisao": [],
    }


def test_comprovante_completo_apto_para_processamento_automatico():
    resultado = validar_comprovante(comprovante_completo())

    assert resultado["identificacao_valida"] is True
    assert resultado["completo"] is True
    assert resultado["apto_processamento_automatico"] is True
    assert resultado["campos_ausentes"] == []
    assert resultado["campos_invalidos"] == []


def test_campos_opcionais_ausentes_nao_impedem_processamento():
    dados = comprovante_completo()
    dados["serie"] = None
    dados["numero_frete"] = None
    dados["data_entrega"] = None
    dados["recebedor"] = None

    resultado = validar_comprovante(dados)

    assert resultado["identificacao_valida"] is True
    assert resultado["completo"] is False
    assert resultado["apto_processamento_automatico"] is True
    assert set(resultado["campos_ausentes"]) == {
        "serie",
        "numero_frete",
        "data_entrega",
        "recebedor",
    }


def test_nf_ausente_impede_processamento_automatico():
    dados = comprovante_completo()
    dados["numero_nf"] = None

    resultado = validar_comprovante(dados)

    assert resultado["identificacao_valida"] is False
    assert resultado["apto_processamento_automatico"] is False
    assert "numero_nf" in resultado["campos_ausentes"]


def test_nf_com_quantidade_de_digitos_incorreta_e_invalida():
    dados = comprovante_completo()
    dados["numero_nf"] = "12345"

    resultado = validar_comprovante(dados)

    assert resultado["campos"]["numero_nf"] == "invalido"
    assert "numero_nf" in resultado["campos_invalidos"]
    assert resultado["identificacao_valida"] is False
    assert resultado["apto_processamento_automatico"] is False


def test_frete_invalido_nao_bloqueia_processamento():
    dados = comprovante_completo()
    dados["numero_frete"] = "31236851"

    resultado = validar_comprovante(dados)

    assert resultado["campos"]["numero_frete"] == "invalido"
    assert resultado["apto_processamento_automatico"] is True


def test_data_invalida_nao_bloqueia_processamento():
    dados = comprovante_completo()
    dados["data_entrega"] = "31/02/2026"

    resultado = validar_comprovante(dados)

    assert resultado["campos"]["data_entrega"] == "invalido"
    assert resultado["apto_processamento_automatico"] is True


def test_validar_resultado_mantem_campos_opcionais_em_branco():
    resultado = {
        "arquivo": "pod.pdf",
        "comprovantes": [{
            **comprovante_completo(),
            "data_entrega": None,
            "recebedor": None,
            "serie": None,
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert resultado["quantidade_comprovantes"] == 1
    assert resultado["quantidade_apto_automatico"] == 1
    assert comprovante["revisar_manualmente"] is False
    assert "data_entrega" not in comprovante["campos_revisao"]
    assert "recebedor" not in comprovante["campos_revisao"]


def test_validar_resultado_preserva_revisao_manual_sem_motivo_informado():
    resultado = {
        "arquivo": "pod.pdf",
        "comprovantes": [{
            **comprovante_completo(),
            "revisar_manualmente": True,
            "campos_revisao": [],
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert comprovante["revisar_manualmente"] is True
    assert resultado["quantidade_apto_automatico"] == 0


def test_validar_resultado_marca_nf_ausente_para_revisao():
    resultado = {
        "arquivo": "pod.pdf",
        "comprovantes": [{
            **comprovante_completo(),
            "numero_nf": None,
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert resultado["quantidade_apto_automatico"] == 0
    assert comprovante["revisar_manualmente"] is True
    assert "numero_nf" in comprovante["campos_revisao"]


def test_remove_revisao_de_campos_opcionais_ausentes():
    resultado = {
        "arquivo": "podsign (6).jpeg",
        "comprovantes": [{
            "numero_nf": "000084209",
            "serie": "3",
            "numero_frete": "3123677791",
            "data_entrega": None,
            "recebedor": None,
            "revisar_manualmente": True,
            "campos_revisao": [
                "data_entrega",
                "recebedor",
            ],
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert comprovante["revisar_manualmente"] is False
    assert comprovante["campos_revisao"] == []
    assert resultado["quantidade_apto_automatico"] == 1


def test_preserva_revisao_quando_nf_esta_ausente():
    resultado = {
        "arquivo": "pod.pdf",
        "comprovantes": [{
            "numero_nf": None,
            "serie": "3",
            "numero_frete": "3123677791",
            "data_entrega": None,
            "recebedor": None,
            "revisar_manualmente": True,
            "campos_revisao": ["data_entrega"],
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert comprovante["revisar_manualmente"] is True
    assert "numero_nf" in comprovante["campos_revisao"]
    assert resultado["quantidade_apto_automatico"] == 0


def test_preserva_revisao_por_motivo_independente():
    resultado = {
        "arquivo": "pod.pdf",
        "comprovantes": [{
            "numero_nf": "000123456",
            "serie": "3",
            "numero_frete": "3123677791",
            "data_entrega": None,
            "recebedor": None,
            "revisar_manualmente": True,
            "campos_revisao": ["numero_nf_duvidosa"],
        }],
        "pendencias": [],
    }

    validar_resultado_documento(resultado)

    comprovante = resultado["comprovantes"][0]

    assert comprovante["revisar_manualmente"] is True
    assert "numero_nf_duvidosa" in comprovante["campos_revisao"]
    assert resultado["quantidade_apto_automatico"] == 0