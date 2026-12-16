import hashlib
from pathlib import Path
import pytest
import fitz
from PIL import Image

from services.document_reader import DocumentReader, DocumentReadError

import config


@pytest.fixture(autouse=True)
def configurar_modo_desenvolvimento(monkeypatch):
    """
    Garante que os testes do leitor que verificam arquivos
    renderizados utilizem o modo desenvolvimento.
    """

    monkeypatch.setattr(
        config,
        "POD_PRODUCAO",
        False,
    )

    monkeypatch.setattr(
        config,
        "POD_MODO",
        "desenvolvimento",
    )


def test_le_imagem_png(tmp_path):
    arquivo = tmp_path / "comprovante.png"
    Image.new("RGB", (100, 150), "white").save(arquivo)

    resultado = DocumentReader(tmp_path / "render").read(arquivo)

    assert resultado.document_type == "imagem"
    assert resultado.page_count == 1
    assert resultado.has_scanned_pages is True
    assert resultado.sha256 == hashlib.sha256(arquivo.read_bytes()).hexdigest()


def test_rejeita_extensao_nao_suportada(tmp_path):
    arquivo = tmp_path / "arquivo.txt"
    arquivo.write_text("conteudo")

    with pytest.raises(DocumentReadError, match="Formato não suportado"):
        DocumentReader(tmp_path / "render").read(arquivo)


def test_rejeita_imagem_corrompida(tmp_path):
    arquivo = tmp_path / "falso.png"
    arquivo.write_text("nao sou png")

    with pytest.raises(DocumentReadError, match="imagem válida"):
        DocumentReader(tmp_path / "render").read(arquivo)


def test_pdf_com_texto_selecionavel(tmp_path):
    arquivo = tmp_path / "digital.pdf"
    pdf = fitz.open()
    pagina = pdf.new_page()
    pagina.insert_text((72, 72), "Comprovante de entrega - Nota Fiscal 123456")
    pdf.save(arquivo)
    pdf.close()

    resultado = DocumentReader(tmp_path / "render").read(arquivo)

    assert resultado.document_type == "pdf"
    assert resultado.page_count == 1
    assert resultado.is_scanned is False
    assert "Nota Fiscal 123456" in resultado.text
    assert resultado.rendered_pages == []


def test_pdf_sem_texto_e_renderizado(tmp_path):
    arquivo = tmp_path / "escaneado.pdf"
    pdf = fitz.open()
    pdf.new_page()
    pdf.new_page()
    pdf.save(arquivo)
    pdf.close()

    resultado = DocumentReader(tmp_path / "render").read(arquivo)

    assert resultado.is_scanned is True
    assert resultado.page_count == 2
    assert len(resultado.rendered_pages) == 2
    assert all(p.exists() for p in resultado.rendered_pages)


def test_arquivo_inexistente(tmp_path):
    with pytest.raises(DocumentReadError, match="Arquivo não encontrado"):
        DocumentReader(tmp_path / "render").read(tmp_path / "nao_existe.jpg")


def test_hash_igual_para_arquivos_identicos(tmp_path):
    primeiro = tmp_path / "a.jpg"
    segundo = tmp_path / "b.jpg"
    Image.new("RGB", (20, 20), "white").save(primeiro)
    segundo.write_bytes(primeiro.read_bytes())

    reader = DocumentReader(tmp_path / "render")
    assert reader.read(primeiro).sha256 == reader.read(segundo).sha256



def test_pdf_misto_usa_texto_digital_e_ocr_nas_paginas_escaneadas(
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    arquivo = tmp_path / "misto.pdf"
    pdf = fitz.open()
    pagina_digital = pdf.new_page()
    pagina_digital.insert_text(
        (72, 72),
        "COMPROVANTE DE ENTREGA - NOTA FISCAL 000123456",
    )
    pdf.new_page()
    pdf.save(arquivo)
    pdf.close()

    reader = DocumentReader(
        render_dir=tmp_path / "render",
        ocr_enabled=True,
        ocr_text_dir=tmp_path / "ocr",
    )
    chamadas = []

    def ocr_fake(caminho):
        chamadas.append(Path(caminho).name)
        return SimpleNamespace(
            text="TEXTO OCR DA PAGINA ESCANEADA",
            mean_confidence=88.0,
            recognized_words=5,
            total_words=6,
        )

    reader.ocr = SimpleNamespace(
        extract_text_with_confidence=ocr_fake
    )

    resultado = reader.read(arquivo)

    assert resultado.is_scanned is False
    assert resultado.has_scanned_pages is True
    assert len(resultado.rendered_pages) == 1
    assert chamadas == ["pagina_002.png"]
    assert "COMPROVANTE DE ENTREGA" in resultado.page_results[0]["text"]
    assert "TEXTO OCR DA PAGINA ESCANEADA" in resultado.page_results[1]["text"]
    assert resultado.page_results[0]["confidence"] is None
    assert resultado.page_results[1]["confidence"] == 88.0
