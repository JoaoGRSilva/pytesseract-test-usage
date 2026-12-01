import hashlib
import pytest
import fitz
from PIL import Image

from services.document_reader import DocumentReader, DocumentReadError


def test_le_imagem_png(tmp_path):
    arquivo = tmp_path / "comprovante.png"
    Image.new("RGB", (100, 150), "white").save(arquivo)

    resultado = DocumentReader(tmp_path / "render").read(arquivo)

    assert resultado.document_type == "imagem"
    assert resultado.page_count == 1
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
