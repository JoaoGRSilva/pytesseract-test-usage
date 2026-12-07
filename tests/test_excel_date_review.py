
from datetime import date

import pytest

from services.excel_writer import ExcelWriter


@pytest.fixture
def writer():
    return ExcelWriter.__new__(ExcelWriter)


def montar_linha(writer, data, status):

    comprovante = {
        "numero_nf": "000123456",
        "serie": "4",
        "numero_frete": "3123456789",
        "data_entrega": data,
        "data_entrega_status": status,
        "recebedor": "Recebedor Teste",
        "revisar_manualmente": False,
        "validacao": {
            "completo": True,
            "identificacao_valida": True,
            "apto_processamento_automatico": True,
            "campos_ausentes": [],
            "campos_invalidos": [],
        },
    }

    resultado = {
        "metadados_email": {
            "data_recebimento": "2026-11-01T10:00:00"
        }
    }

    return writer._montar_linha(
        comprovante,
        resultado,
        "https://example.com/comprovante.pdf",
    )


def test_data_valida(writer):

    linha = montar_linha(
        writer,
        "2026-10-20",
        "identificada",
    )

    assert linha[4] == date(2026, 10, 20)
    assert linha[7] == "Automática"


def test_data_ausente(writer):

    linha = montar_linha(
        writer,
        None,
        "ausente",
    )

    assert linha[4] is None
    assert linha[7] == "Pendente"
    assert linha[6] == "Parcial"


def test_data_incompleta(writer):

    linha = montar_linha(
        writer,
        "20/10",
        "incompleta",
    )

    assert linha[4] is None
    assert linha[7] == "Pendente"


def test_data_nao_reconhecida(writer):

    linha = montar_linha(
        writer,
        None,
        "nao_reconhecida",
    )

    assert linha[4] is None
    assert linha[7] == "Pendente"


@pytest.mark.parametrize(
    "data",
    [
        "3036-10-21",
        "3006-10-31",
        "3026-10-30",
        "2026-11-02",
    ],
)
def test_data_posterior_ao_recebimento(writer, data):

    linha = montar_linha(
        writer,
        data,
        "identificada",
    )

    assert linha[4] is None
    assert linha[7] == "Pendente"
    assert "posterior" in linha[8]


def test_preserva_nota_fiscal_sem_data(writer):

    linha = montar_linha(
        writer,
        None,
        "ausente",
    )

    assert linha[1] == "000123456"
    assert linha[4] is None
    assert linha[7] == "Pendente"
