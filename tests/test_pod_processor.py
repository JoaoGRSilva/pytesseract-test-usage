
import json
import os
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.pod_processor as modulo
from repositories.local_pod_repository import LocalPODRepository
from services.file_manager import FileManager
from services.pod_processor import PODProcessor


@pytest.fixture
def ambiente(tmp_path):
    recebidos = tmp_path / "01_Recebidos"
    processando = tmp_path / "02_Processando"
    pendentes = tmp_path / "03_Pendentes"
    processados = tmp_path / "04_Processados"
    erros = tmp_path / "05_Erros"
    resultados = tmp_path / "06_Resultados"
    destino = tmp_path / "Canhotos"

    pastas = [
        recebidos,
        processando,
        pendentes,
        processados,
        erros,
    ]

    repository = LocalPODRepository(
        recebidos_dir=recebidos,
        pastas=pastas,
        extensoes={".pdf", ".jpg", ".jpeg", ".png"},
        tempo_estabilidade=0,
    )

    manager = FileManager(
        repository=repository,
        processando_dir=processando,
        pendentes_dir=pendentes,
        processados_dir=processados,
        erros_dir=erros,
        destino_root=destino,
    )
    manager.preparar_estrutura()

    return {
        "manager": manager,
        "recebidos": recebidos,
        "processando": processando,
        "pendentes": pendentes,
        "processados": processados,
        "erros": erros,
        "resultados": resultados,
    }


def criar_documento(pasta, nome="pod_teste.pdf"):
    documento = pasta / nome
    documento.write_bytes(b"documento de teste")

    documento.with_suffix(".json").write_text(
        json.dumps({
            "arquivo": nome,
            "data_recebimento": "2026-12-03T08:15:00",
            "remetente": "transportadora@empresa.com",
            "assunto": "Comprovantes",
            "id_email": "email-123",
        }),
        encoding="utf-8",
    )

    instante = time.time() - 60
    os.utime(documento, (instante, instante))
    os.utime(
        documento.with_suffix(".json"),
        (instante, instante),
    )

    return documento


def criar_leitura(nome):
    return SimpleNamespace(
        filename=nome,
        sha256="a" * 64,
        mean_confidence=85.0,
        page_results=[
            {
                "page": 1,
                "text": "COMPROVANTE DE ENTREGA",
                "confidence": 85.0,
                "recognized_words": 10,
                "total_words": 12,
            }
        ],
    )


def resultado_valido(nome):
    return {
        "arquivo": nome,
        "quantidade_comprovantes": 1,
        "quantidade_pendencias": 0,
        "comprovantes": [
            {
                "numero_nf": "000111175",
                "serie": "4",
                "numero_frete": "3123685148",
                "data_entrega": "03/12/2026",
                "recebedor": "Maria da Silva",
                "revisar_manualmente": False,
                "campos_revisao": [],
            }
        ],
        "pendencias": [],
    }


def resultado_pendente(nome):
    return {
        "arquivo": nome,
        "quantidade_comprovantes": 1,
        "quantidade_pendencias": 0,
        "comprovantes": [
            {
                "numero_nf": "000111175",
                "serie": "4",
                "numero_frete": None,
                "revisar_manualmente": True,
                "campos_revisao": ["numero_nf_duvidosa"],
            }
        ],
        "pendencias": [],
    }


def configurar_leitura(monkeypatch, resultado):
    monkeypatch.setattr(
        modulo,
        "extrair_do_resultado_documento",
        lambda leitura: resultado,
    )


def test_processa_documento_valido_e_move_para_processados(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])
    configurar_leitura(monkeypatch, resultado_valido(documento.name))

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["sucesso"] is True
    assert resultado["status"] == "processado"
    assert resultado["quantidade_comprovantes"] == 1

    assert (
        ambiente["processados"] / documento.name
    ).exists()

    assert (
        ambiente["processados"] / documento.with_suffix(".json").name
    ).exists()

    assert Path(resultado["resultado_json"]).exists()


def test_processa_documento_com_revisao_e_move_para_pendentes(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])
    configurar_leitura(monkeypatch, resultado_pendente(documento.name))

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["sucesso"] is True
    assert resultado["status"] == "pendente"
    assert (ambiente["pendentes"] / documento.name).exists()


def test_arquivo_sem_comprovantes_fica_pendente(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])

    resultado_ocr = {
        "arquivo": documento.name,
        "quantidade_comprovantes": 0,
        "quantidade_pendencias": 1,
        "comprovantes": [],
        "pendencias": [
            {"motivo": "sinais_de_comprovante_insuficientes"}
        ],
    }

    configurar_leitura(monkeypatch, resultado_ocr)

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["status"] == "pendente"
    assert (ambiente["pendentes"] / documento.name).exists()


def test_pendencia_de_cte_nao_bloqueia_comprovante_valido(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])
    resultado_ocr = resultado_valido(documento.name)
    resultado_ocr["pendencias"] = [
        {"motivo": "documento_de_transporte"}
    ]
    resultado_ocr["quantidade_pendencias"] = 1

    configurar_leitura(monkeypatch, resultado_ocr)

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["status"] == "processado"


def test_erro_no_ocr_move_documento_para_erros(
    ambiente,
):
    documento = criar_documento(ambiente["recebidos"])

    def falhar_leitura(caminho):
        raise RuntimeError("Falha simulada no OCR")

    leitor = SimpleNamespace(read=falhar_leitura)

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["sucesso"] is False
    assert resultado["status"] == "erro"
    assert "Falha simulada" in resultado["erro"]

    assert (ambiente["erros"] / documento.name).exists()
    assert (
        ambiente["erros"] / documento.with_suffix(".json").name
    ).exists()


def test_resultado_preserva_metadados_do_email(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])
    configurar_leitura(monkeypatch, resultado_valido(documento.name))

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    dados = json.loads(
        Path(resultado["resultado_json"]).read_text(
            encoding="utf-8"
        )
    )

    assert dados["metadados_email"]["remetente"] == (
        "transportadora@empresa.com"
    )
    assert dados["metadados_email"]["id_email"] == "email-123"
    assert dados["sha256"] == "a" * 64


def test_lote_processa_documentos_prontos(
    ambiente,
    monkeypatch,
):
    primeiro = criar_documento(
        ambiente["recebidos"],
        "pod_001.pdf",
    )
    segundo = criar_documento(
        ambiente["recebidos"],
        "pod_002.pdf",
    )

    def extrair(leitura):
        return resultado_valido(leitura.filename)

    monkeypatch.setattr(
        modulo,
        "extrair_do_resultado_documento",
        extrair,
    )

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultados = processor.processar_lote()

    assert len(resultados) == 2
    assert all(item["sucesso"] for item in resultados)
    assert (ambiente["processados"] / primeiro.name).exists()
    assert (ambiente["processados"] / segundo.name).exists()



def test_validador_permite_processamento_com_campos_opcionais_ausentes(
    ambiente,
    monkeypatch,
):
    documento = criar_documento(ambiente["recebidos"])
    resultado_ocr = resultado_valido(documento.name)

    comprovante = resultado_ocr["comprovantes"][0]
    comprovante["data_entrega"] = None
    comprovante["recebedor"] = None
    comprovante["serie"] = None

    comprovante["revisar_manualmente"] = False
    comprovante["campos_revisao"] = []

    configurar_leitura(monkeypatch, resultado_ocr)

    leitor = SimpleNamespace(
        read=lambda caminho: criar_leitura(caminho.name)
    )

    processor = PODProcessor(
        file_manager=ambiente["manager"],
        document_reader=leitor,
        resultados_dir=ambiente["resultados"],
    )

    resultado = processor.processar_documento(documento)

    assert resultado["status"] == "processado"
    assert (ambiente["processados"] / documento.name).exists()

    dados = json.loads(
        Path(resultado["resultado_json"]).read_text(encoding="utf-8")
    )

    comprovante = dados["comprovantes"][0]

    assert comprovante["numero_nf"] == "000111175"
    assert comprovante["serie"] is None
    assert comprovante["data_entrega"] is None
    assert comprovante["recebedor"] is None
    assert comprovante["revisar_manualmente"] is False