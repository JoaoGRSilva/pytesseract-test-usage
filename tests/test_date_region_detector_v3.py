
from laboratorio.date_region_detector_v3 import (
    DateRegionDetectorV3,
)


def palavra(texto, x, y, w=40, h=20):

    return {
        "text": texto,
        "normalized": texto,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "confidence": 90.0,
        "block": 1,
        "paragraph": 1,
        "line": y,
    }


def detector():

    return DateRegionDetectorV3.__new__(
        DateRegionDetectorV3
    )


def test_ignora_data_do_cabecalho():

    palavras = [
        palavra("DATA", 600, 30),
        palavra("LOCAL", 50, 300),
        palavra("ENTREGA", 120, 300),
        palavra("DATA", 600, 300),
    ]

    regioes = detector()._encontrar_data_recebimento(
        palavras
    )

    assert len(regioes) == 1

    assert regioes[0]["word"]["y"] == 300


def test_ignora_data_sem_contexto():

    palavras = [
        palavra("DATA", 600, 30),
    ]

    regioes = detector()._encontrar_data_recebimento(
        palavras
    )

    assert regioes == []


def test_localiza_canhoto():

    palavras = [
        palavra("DATA", 50, 100),
        palavra("RECEBIMENTO", 110, 100, w=150),
        palavra("IDENTIFICACAO", 500, 100),
    ]

    regioes = detector()._encontrar_data_recebimento(
        palavras
    )

    assert len(regioes) == 1

    assert regioes[0]["model"] == "data_de_recebimento"


def test_canhoto_respeita_limite_da_celula():

    palavras = [
        palavra("DATA", 50, 100),
        palavra("RECEBIMENTO", 110, 100, w=150),
        palavra("IDENTIFICACAO", 400, 100),
    ]

    instancia = detector()

    regiao = instancia._encontrar_data_recebimento(
        palavras
    )[0]

    bbox = instancia._criar_bbox(
        regiao,
        (1000, 800),
    )

    assert bbox[2] < 400


def test_recorte_nao_inclui_rotulo_inteiro():

    instancia = detector()

    regiao = {
        "model": "local_de_entrega",
        "word": palavra("DATA", 300, 200),
    }

    bbox = instancia._criar_bbox(
        regiao,
        (1000, 800),
    )

    assert bbox[0] > 300
    assert bbox[1] < 200


def test_recorte_respeita_dimensoes_da_imagem():

    instancia = detector()

    regiao = {
        "model": "local_de_entrega",
        "word": palavra("DATA", 850, 780),
    }

    bbox = instancia._criar_bbox(
        regiao,
        (1000, 800),
    )

    assert bbox[2] <= 1000
    assert bbox[3] <= 800


def test_preserva_multiplos_canhotos():

    palavras = [
        palavra("DATA", 50, 100),
        palavra("RECEBIMENTO", 110, 100),

        palavra("DATA", 50, 500),
        palavra("RECEBIMENTO", 110, 500),
    ]

    regioes = detector()._encontrar_data_recebimento(
        palavras
    )

    assert len(regioes) == 2
