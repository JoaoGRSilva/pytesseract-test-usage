import pytest

from PIL import Image

from services.receipt_recovery import ReceiptRecovery
from services.ocr_engine import OCREngineError


def test_identifica_nf():
    texto = "NF-e N°. 000242072 SERIE 2"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == ["000242072"]


def test_preserva_zeros_esquerda():
    texto = "Nº 000000123"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == ["000000123"]


def test_identifica_variacao_ocr():
    texto = "N*, 000909262"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == ["000909262"]


def test_ignora_numero_frete():
    texto = "Nº 3123676864"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == []


def test_ignora_nf_zerada():
    texto = "Nº 000000000"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == []


def test_ignora_numero_sem_rotulo():
    texto = "000242072"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == []


def test_remove_duplicidades():
    texto = "Nº 000242072 Nº 000242072"

    assert ReceiptRecovery._extrair_nfs(
        texto
    ) == ["000242072"]


def test_corrige_imagem_vertical():
    imagem = Image.new(
        "RGB",
        (450, 800),
        "white",
    )

    resultado, giro = (
        ReceiptRecovery._corrigir_orientacao(imagem)
    )

    assert resultado.size == (800, 450)
    assert giro == 90


def test_preserva_imagem_horizontal():
    imagem = Image.new(
        "RGB",
        (800, 450),
        "white",
    )

    resultado, giro = (
        ReceiptRecovery._corrigir_orientacao(imagem)
    )

    assert resultado.size == (800, 450)
    assert giro == 0


def test_aceita_duas_leituras_iguais(monkeypatch):
    recovery = ReceiptRecovery()

    respostas = iter([
        "Nº 000242072",
        "Nº 000242072",
        "",
    ])

    monkeypatch.setattr(
        recovery,
        "_executar_ocr",
        lambda imagem: next(respostas),
    )

    imagem = Image.new("L", (300, 100), 255)

    resultado = recovery._analisar_regiao(
        imagem,
        "superior",
    )

    assert resultado.sugestao_nf == "000242072"
    assert resultado.revisar_manualmente is True
    assert resultado.motivo == "leituras_concordantes"


def test_rejeita_leituras_divergentes(monkeypatch):
    recovery = ReceiptRecovery()

    respostas = iter([
        "Nº 000242072",
        "Nº 000242073",
        "Nº 000242072",
    ])

    monkeypatch.setattr(
        recovery,
        "_executar_ocr",
        lambda imagem: next(respostas),
    )

    imagem = Image.new("L", (300, 100), 255)

    resultado = recovery._analisar_regiao(
        imagem,
        "superior",
    )

    assert resultado.sugestao_nf is None
    assert resultado.motivo == "leituras_divergentes"


def test_rejeita_leitura_unica(monkeypatch):
    recovery = ReceiptRecovery()

    respostas = iter([
        "Nº 000242072",
        "",
        "",
    ])

    monkeypatch.setattr(
        recovery,
        "_executar_ocr",
        lambda imagem: next(respostas),
    )

    imagem = Image.new("L", (300, 100), 255)

    resultado = recovery._analisar_regiao(
        imagem,
        "superior",
    )

    assert resultado.sugestao_nf is None
    assert resultado.motivo == "evidencia_insuficiente"


def test_imagem_sem_nf(monkeypatch):
    recovery = ReceiptRecovery()

    monkeypatch.setattr(
        recovery,
        "_executar_ocr",
        lambda imagem: "",
    )

    imagem = Image.new("L", (300, 100), 255)

    resultado = recovery._analisar_regiao(
        imagem,
        "superior",
    )

    assert resultado.sugestao_nf is None
    assert resultado.motivo == "nenhuma_nf_identificada"


def test_recupera_duas_regioes(tmp_path, monkeypatch):
    recovery = ReceiptRecovery()

    caminho = tmp_path / "documento.png"

    Image.new(
        "RGB",
        (800, 450),
        "white",
    ).save(caminho)

    respostas = iter([
        "Nº 000242072",
        "Nº 000242072",
        "",
        "Nº 000242073",
        "Nº 000242073",
        "",
    ])

    monkeypatch.setattr(
        recovery,
        "_executar_ocr",
        lambda imagem: next(respostas),
    )

    resultado = recovery.recuperar(caminho)

    assert len(resultado.regioes) == 2

    assert (
        resultado.regioes[0].sugestao_nf
        == "000242072"
    )

    assert (
        resultado.regioes[1].sugestao_nf
        == "000242073"
    )


def test_arquivo_inexistente(tmp_path):
    recovery = ReceiptRecovery()

    with pytest.raises(OCREngineError):
        recovery.recuperar(
            tmp_path / "inexistente.png"
        )


def test_formato_nao_suportado(tmp_path):
    recovery = ReceiptRecovery()

    arquivo = tmp_path / "documento.txt"

    arquivo.write_text("teste")

    with pytest.raises(OCREngineError):
        recovery.recuperar(arquivo)