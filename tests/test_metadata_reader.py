
import json

import pytest

from services.metadata_reader import (
    MetadataError,
    carregar_metadados,
    ler_data_recebimento,
)


def test_le_data_recebimento():
    data = ler_data_recebimento("2026-12-03T08:15:00")

    assert data.year == 2026
    assert data.month == 12
    assert data.day == 3


def test_le_data_recebimento_com_timezone():
    data = ler_data_recebimento("2026-12-03T08:15:00-03:00")

    assert data.hour == 8
    assert data.utcoffset().total_seconds() == -10800


def test_data_recebimento_vazia_gera_erro():
    with pytest.raises(MetadataError):
        ler_data_recebimento("")


def test_data_recebimento_invalida_gera_erro():
    with pytest.raises(MetadataError):
        ler_data_recebimento("03/12/2026")


def test_carrega_metadados_validos(tmp_path):
    caminho = tmp_path / "comprovante_001.json"

    caminho.write_text(
        json.dumps({
            "arquivo": "comprovante_001.pdf",
            "data_recebimento": "2026-12-03T08:15:00",
            "remetente": "transportadora@empresa.com",
            "assunto": "Comprovantes",
            "id_email": "email-123",
        }),
        encoding="utf-8",
    )

    resultado = carregar_metadados(
        caminho,
        arquivo_esperado="comprovante_001.pdf",
    )

    assert resultado["arquivo"] == "comprovante_001.pdf"
    assert resultado["remetente"] == "transportadora@empresa.com"
    assert resultado["data_recebimento_dt"].day == 3


def test_json_inexistente_gera_erro(tmp_path):
    with pytest.raises(MetadataError):
        carregar_metadados(tmp_path / "inexistente.json")


def test_json_invalido_gera_erro(tmp_path):
    caminho = tmp_path / "invalido.json"
    caminho.write_text("{json inválido", encoding="utf-8")

    with pytest.raises(MetadataError):
        carregar_metadados(caminho)


def test_nome_do_arquivo_diferente_gera_erro(tmp_path):
    caminho = tmp_path / "comprovante.json"

    caminho.write_text(
        json.dumps({
            "arquivo": "outro.pdf",
            "data_recebimento": "2026-12-03T08:15:00",
        }),
        encoding="utf-8",
    )

    with pytest.raises(MetadataError):
        carregar_metadados(
            caminho,
            arquivo_esperado="comprovante.pdf",
        )


def test_data_ausente_gera_erro(tmp_path):
    caminho = tmp_path / "comprovante.json"

    caminho.write_text(
        json.dumps({"arquivo": "comprovante.pdf"}),
        encoding="utf-8",
    )

    with pytest.raises(MetadataError):
        carregar_metadados(caminho)
