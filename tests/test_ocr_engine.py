
from services.ocr_engine import OCREngine, OCRResult
import pytest

from services.document_reader import DocumentReader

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
        {
            "page": 1,
            "text": "texto da página 1",
            "confidence": 90.0,
            "recognized_words": 10,
            "total_words": 10,
        },
        {
            "page": 2,
            "text": "texto da página 2",
            "confidence": 50.0,
            "recognized_words": 2,
            "total_words": 2,
        },
    ]

    resultado = DocumentReader._calculate_mean_confidence(paginas)

    assert resultado == pytest.approx(83.33, abs=0.01)


def test_confidence_media_sem_palavras_retorna_zero():
    paginas = [
        {
            "page": 1,
            "text": "",
            "confidence": 0.0,
            "recognized_words": 0,
            "total_words": 0,
        },
    ]

    resultado = DocumentReader._calculate_mean_confidence(paginas)

    assert resultado == 0.0


def test_confidence_ignora_paginas_sem_ocr():
    paginas = [
        {
            "page": 1,
            "text": "texto digital",
            "confidence": None,
            "recognized_words": 0,
            "total_words": 0,
        },
        {
            "page": 2,
            "text": "texto reconhecido",
            "confidence": 80.0,
            "recognized_words": 5,
            "total_words": 5,
        },
    ]

    resultado = DocumentReader._calculate_mean_confidence(paginas)

    assert resultado == 80.0
