from pathlib import Path

import pytest
from PIL import Image
from pytesseract.pytesseract import TesseractError, TesseractNotFoundError

import services.ocr_engine as ocr_module
from services.document_reader import DocumentReader
from services.ocr_engine import OCREngine, OCREngineError, OCRResult


def test_ocr_result_armazena_metricas():
    resultado = OCRResult(
        text="Nota Fiscal 123",
        mean_confidence=92.5,
        recognized_words=3,
        total_words=3,
    )

    assert resultado.text == "Nota Fiscal 123"
    assert resultado.mean_confidence == 92.5
    assert resultado.recognized_words == 3
    assert resultado.total_words == 3


def test_confidence_media_considera_quantidade_de_palavras():
    paginas = [
        {"page": 1, "text": "texto da página 1", "confidence": 90.0, "recognized_words": 10, "total_words": 10},
        {"page": 2, "text": "texto da página 2", "confidence": 50.0, "recognized_words": 2, "total_words": 2},
    ]
    resultado = DocumentReader._calculate_mean_confidence(paginas)
    assert resultado == pytest.approx(83.33, abs=0.01)


def test_confidence_media_sem_palavras_retorna_zero():
    paginas = [{"page": 1, "text": "", "confidence": 0.0, "recognized_words": 0, "total_words": 0}]
    assert DocumentReader._calculate_mean_confidence(paginas) == 0.0


def test_confidence_ignora_paginas_sem_ocr():
    paginas = [
        {"page": 1, "text": "texto digital", "confidence": None, "recognized_words": 0, "total_words": 0},
        {"page": 2, "text": "texto reconhecido", "confidence": 80.0, "recognized_words": 5, "total_words": 5},
    ]
    assert DocumentReader._calculate_mean_confidence(paginas) == 80.0


def test_init_prioriza_comando_recebido(monkeypatch):
    monkeypatch.setattr(ocr_module.pytesseract.pytesseract, "tesseract_cmd", "original")
    engine = OCREngine(tesseract_cmd="C:/OCR/tesseract.exe", psm=4)
    assert ocr_module.pytesseract.pytesseract.tesseract_cmd == "C:/OCR/tesseract.exe"
    assert engine.psm == 4


def test_init_usa_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv("TESSERACT_CMD", "D:/OCR/tesseract.exe")
    monkeypatch.setattr(ocr_module.pytesseract.pytesseract, "tesseract_cmd", "original")
    OCREngine()
    assert ocr_module.pytesseract.pytesseract.tesseract_cmd == "D:/OCR/tesseract.exe"


def test_configure_valida_tesseract_e_idioma_e_cacheia(monkeypatch):
    chamadas = []
    monkeypatch.setattr(ocr_module.pytesseract, "get_tesseract_version", lambda: chamadas.append("version"))
    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", lambda config: chamadas.append(config) or ["por", "eng"])
    engine = OCREngine(language="por")

    engine._configure()
    engine._configure()

    assert engine._configured is True
    assert chamadas == ["version", ""]


def test_configure_traduz_tesseract_nao_encontrado(monkeypatch):
    monkeypatch.setattr(ocr_module.pytesseract, "get_tesseract_version", lambda: (_ for _ in ()).throw(TesseractNotFoundError()))
    engine = OCREngine()
    with pytest.raises(OCREngineError, match="Tesseract não encontrado"):
        engine._configure()


def test_configure_traduz_erro_de_inicializacao(monkeypatch):
    erro = TesseractError(1, "falha de inicialização")
    monkeypatch.setattr(ocr_module.pytesseract, "get_tesseract_version", lambda: (_ for _ in ()).throw(erro))
    engine = OCREngine()
    with pytest.raises(OCREngineError, match="Não foi possível inicializar"):
        engine._configure()


def test_configure_rejeita_idioma_nao_instalado(monkeypatch):
    monkeypatch.setattr(ocr_module.pytesseract, "get_tesseract_version", lambda: "5.0")
    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", lambda config: ["eng"])
    engine = OCREngine(language="por")
    with pytest.raises(OCREngineError, match="Idioma OCR 'por' não instalado"):
        engine._configure()
    assert engine._configured is False


def test_extract_rejeita_arquivo_inexistente(tmp_path):
    engine = OCREngine()
    with pytest.raises(OCREngineError, match="Imagem não encontrada"):
        engine.extract_text_with_confidence(tmp_path / "ausente.png")


def _preparar_ocr_fake(monkeypatch, tmp_path, data=None, texto=" NF 123 "):
    caminho = tmp_path / "documento.png"
    caminho.write_bytes(b"imagem")
    imagem = Image.new("RGB", (10, 10), "white")

    class ImageContext:
        def __enter__(self):
            return imagem

        def __exit__(self, *args):
            imagem.close()

    monkeypatch.setattr(ocr_module.Image, "open", lambda path: ImageContext())
    monkeypatch.setattr(OCREngine, "preprocess", staticmethod(lambda img: img))
    monkeypatch.setattr(OCREngine, "_configure", lambda self: None)
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda *args, **kwargs: data or {"text": ["NF", "123", ""], "conf": [90, 80, -1]})
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_string", lambda *args, **kwargs: texto)
    return caminho


def test_extract_text_with_confidence_calcula_metricas(monkeypatch, tmp_path):
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path)
    resultado = OCREngine().extract_text_with_confidence(caminho)

    assert resultado == OCRResult(
        text="NF 123",
        mean_confidence=85.0,
        recognized_words=2,
        total_words=2,
    )


def test_extract_ignora_confiancas_invalidas_e_palavras_sem_texto(monkeypatch, tmp_path):
    data = {"text": ["A", "B", "C", ""], "conf": ["ruim", None, "-1", "90"]}
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path, data=data, texto="texto")
    resultado = OCREngine().extract_text_with_confidence(caminho)

    assert resultado.mean_confidence == 0.0
    assert resultado.recognized_words == 0
    assert resultado.total_words == 3


def test_extract_sem_palavras_reconhecidas_retorna_confianca_zero(monkeypatch, tmp_path):
    data = {"text": ["", "   "], "conf": ["-1", "-1"]}
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path, data=data, texto="")
    resultado = OCREngine().extract_text_with_confidence(caminho)

    assert resultado.text == ""
    assert resultado.mean_confidence == 0.0
    assert resultado.recognized_words == 0
    assert resultado.total_words == 0


@pytest.mark.parametrize("falha", ["data", "string"])
def test_extract_traduz_erro_do_tesseract(monkeypatch, tmp_path, falha):
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path)
    erro = TesseractError(2, "erro OCR")
    if falha == "data":
        monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda *args, **kwargs: (_ for _ in ()).throw(erro))
    else:
        monkeypatch.setattr(ocr_module.pytesseract, "image_to_string", lambda *args, **kwargs: (_ for _ in ()).throw(erro))

    with pytest.raises(OCREngineError, match="Erro durante o reconhecimento OCR"):
        OCREngine().extract_text_with_confidence(caminho)


def test_extract_traduz_tesseract_nao_encontrado_durante_ocr(monkeypatch, tmp_path):
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path)
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda *args, **kwargs: (_ for _ in ()).throw(TesseractNotFoundError()))
    with pytest.raises(OCREngineError, match="Executável do Tesseract não encontrado"):
        OCREngine().extract_text_with_confidence(caminho)


def test_extract_traduz_erro_ao_abrir_imagem(monkeypatch, tmp_path):
    caminho = tmp_path / "corrompida.png"
    caminho.write_bytes(b"imagem")
    monkeypatch.setattr(OCREngine, "_configure", lambda self: None)
    monkeypatch.setattr(ocr_module.Image, "open", lambda path: (_ for _ in ()).throw(OSError("arquivo corrompido")))

    with pytest.raises(OCREngineError, match="Não foi possível abrir a imagem"):
        OCREngine().extract_text_with_confidence(caminho)


def test_extract_text_retorna_somente_texto(monkeypatch, tmp_path):
    caminho = _preparar_ocr_fake(monkeypatch, tmp_path, texto="  comprovante  ")
    assert OCREngine().extract_text(caminho) == "comprovante"


def test_init_usa_caminho_padrao_quando_executavel_existe(monkeypatch):
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    monkeypatch.setattr(ocr_module.Path, "exists", lambda self: True)
    monkeypatch.setattr(ocr_module.pytesseract.pytesseract, "tesseract_cmd", "original")

    OCREngine()

    assert ocr_module.pytesseract.pytesseract.tesseract_cmd.endswith("tesseract.exe")


def test_preprocess_redimensiona_imagem_pequena_e_converte_para_cinza():
    imagem = Image.new("RGB", (800, 400), "white")
    try:
        resultado = OCREngine.preprocess(imagem)
        assert resultado.mode == "L"
        assert resultado.size == (1600, 800)
    finally:
        imagem.close()


def test_preprocess_preserva_largura_de_imagem_grande():
    imagem = Image.new("RGB", (1800, 900), "white")
    try:
        resultado = OCREngine.preprocess(imagem)
        assert resultado.mode == "L"
        assert resultado.size == (1800, 900)
    finally:
        imagem.close()
