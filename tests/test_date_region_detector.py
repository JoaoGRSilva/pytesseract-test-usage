
from PIL import Image

from laboratorio.date_region_detector import DateRegionDetector


def criar_detector(tmp_path):
    return DateRegionDetector(
        output_dir=tmp_path,
    )


def palavra(
    texto,
    x=100,
    y=100,
    w=50,
    h=20,
    linha=1,
    block=1,
    paragraph=1,
    confidence=90,
):
    return {
        "text": texto,
        "normalized": DateRegionDetector._normalizar(texto),
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "confidence": confidence,
        "block": block,
        "paragraph": paragraph,
        "line": linha,
    }


def test_normaliza_rotulos():
    assert DateRegionDetector._normalizar(
        "Recebimento:"
    ) == "RECEBIMENTO"


def test_identifica_data_de_recebimento(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("DATA", x=100, linha=1),
        palavra("DE", x=155, linha=1),
        palavra("RECEBIMENTO", x=180, linha=1),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert len(resultado) == 1
    assert resultado[0]["model"] == "data_de_recebimento"
    assert resultado[0]["anchor"] == "DATA DE RECEBIMENTO"


def test_identifica_data_proxima_de_local_entrega(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),
        palavra("DATA", x=100, y=150, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert len(resultado) == 1
    assert resultado[0]["model"] == "local_de_entrega"


def test_ignora_data_prevista(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("DATA", x=100, y=100, linha=1),
        palavra("PREVISTA", x=155, y=100, linha=1),
        palavra("LOCAL", x=100, y=200, linha=2),
        palavra("DE", x=160, y=200, linha=2),
        palavra("ENTREGA", x=190, y=200, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert resultado == []


def test_ignora_data_do_cabecalho_acima_do_local(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        # Data impressa no cabeçalho.
        palavra("DATA", x=500, y=40, linha=1),

        # Campo de entrega mais abaixo.
        palavra("LOCAL", x=100, y=300, linha=2),
        palavra("DE", x=160, y=300, linha=2),
        palavra("ENTREGA", x=190, y=300, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert resultado == []


def test_ignora_data_muito_distante_do_local(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),

        # Distância vertical superior ao limite.
        palavra("DATA", x=100, y=500, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert resultado == []


def test_ignora_data_muito_distante_horizontalmente(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),

        # Campo em outra região horizontal da página.
        palavra("DATA", x=1500, y=110, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert resultado == []


def test_remove_deteccoes_duplicadas(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),

        # Duas ocorrências de DATA muito próximas.
        palavra("DATA", x=100, y=150, linha=2),
        palavra("DATA", x=105, y=153, linha=3),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert len(resultado) == 1
    assert resultado[0]["model"] == "local_de_entrega"


def test_preserva_dois_comprovantes_na_mesma_pagina(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        # Primeiro comprovante.
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),
        palavra("DATA", x=100, y=150, linha=2),

        # Segundo comprovante, em outra região.
        palavra("LOCAL", x=100, y=500, linha=3),
        palavra("DE", x=160, y=500, linha=3),
        palavra("ENTREGA", x=190, y=500, linha=3),
        palavra("DATA", x=100, y=550, linha=4),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert len(resultado) == 2
    assert all(
        item["model"] == "local_de_entrega"
        for item in resultado
    )


def test_prioriza_data_de_recebimento(tmp_path):
    detector = criar_detector(tmp_path)

    palavras = [
        palavra("LOCAL", x=100, y=100, linha=1),
        palavra("DE", x=160, y=100, linha=1),
        palavra("ENTREGA", x=190, y=100, linha=1),

        palavra("DATA", x=100, y=150, linha=2),
        palavra("DE", x=155, y=150, linha=2),
        palavra("RECEBIMENTO", x=180, y=150, linha=2),
    ]

    resultado = detector._encontrar_data_recebimento(
        palavras
    )

    assert len(resultado) == 1
    assert resultado[0]["model"] == "data_de_recebimento"


def test_cria_recorte_dentro_dos_limites(tmp_path):
    detector = criar_detector(tmp_path)

    deteccao = {
        "model": "data_de_recebimento",
        "word": palavra("DATA", x=100, y=100),
    }

    bbox = detector._criar_bbox(
        deteccao,
        (1000, 1000),
    )

    x0, y0, x1, y1 = bbox

    assert 0 <= x0 < x1 <= 1000
    assert 0 <= y0 < y1 <= 1000


def test_retorna_nao_encontrado_sem_rotulos(
    tmp_path,
    monkeypatch,
):
    detector = criar_detector(tmp_path)

    monkeypatch.setattr(
        detector,
        "_obter_palavras",
        lambda image, preprocessar=True: [],
    )

    imagem = tmp_path / "documento.png"
    Image.new("RGB", (500, 500), "white").save(imagem)

    resultado = detector.detectar(imagem)

    assert len(resultado) == 1
    assert resultado[0].found is False
    assert resultado[0].crop_path is None


def test_nao_aceita_formato_nao_suportado(tmp_path):
    detector = criar_detector(tmp_path)

    arquivo = tmp_path / "documento.pdf"
    arquivo.write_bytes(b"arquivo de teste")

    from services.ocr_engine import OCREngineError

    try:
        detector.detectar(arquivo)
    except OCREngineError as erro:
        assert "Formato não suportado" in str(erro)
    else:
        raise AssertionError(
            "Era esperado erro para formato não suportado."
        )
