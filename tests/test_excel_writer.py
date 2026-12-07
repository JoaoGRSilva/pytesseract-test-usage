
from datetime import datetime

import pytest

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from services.excel_writer import (
    ExcelWriter,
    ExcelWriterError,
)


@pytest.fixture
def planilha(tmp_path):

    caminho = tmp_path / "Controle.xlsx"

    workbook = Workbook()
    aba = workbook.active
    aba.title = "Sheet1"

    aba.append(list(ExcelWriter.COLUNAS))

    aba.append([
        datetime(2026, 12, 1),
        "000111111",
        "4",
        "3123677000",
        None,
        None,
        "Parcial",
        "Automática",
        None,
        None,
        None,
        None,
        "Pendente",
        "Abrir comprovante",
    ])

    aba["N2"].hyperlink = (
        "https://example.com/antigo.pdf"
    )

    aba.add_table(
        Table(
            displayName="tb_canhotos",
            ref="A1:N2",
        )
    )

    resumo = workbook.create_sheet("Planilha1")
    resumo["A1"] = "Resumo existente"

    workbook.save(caminho)
    workbook.close()

    return caminho


@pytest.fixture
def writer(planilha, tmp_path):

    return ExcelWriter(
        caminho_excel=planilha,
        backup_dir=tmp_path / "backups",
    )


@pytest.fixture
def resultado():

    return {
        "metadados_email": {
            "data_recebimento": (
                "2026-12-07T08:30:00-03:00"
            ),
        },
        "comprovantes": [
            {
                "numero_nf": "000909696",
                "serie": "4",
                "numero_frete": "3123677654",
                "data_entrega": "2026-12-06",
                "recebedor": None,
                "revisar_manualmente": False,
                "validacao": {
                    "identificacao_valida": True,
                    "apto_processamento_automatico": True,
                    "completo": False,
                    "campos_ausentes": ["recebedor"],
                    "campos_invalidos": [],
                },
            }
        ],
    }


LINK = "https://example.com/comprovante.pdf"


def test_insere_comprovante(
    writer, resultado, planilha
):
    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 1

    wb = load_workbook(planilha)

    assert wb["Sheet1"]["B3"].value == "000909696"
    assert wb["Sheet1"]["D3"].value == "3123677654"

    wb.close()


def test_expande_tabela(
    writer, resultado, planilha
):
    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    tabela = wb["Sheet1"].tables["tb_canhotos"]

    assert tabela.ref == "A1:N3"

    wb.close()


def test_preserva_outras_abas(
    writer, resultado, planilha
):
    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    assert "Planilha1" in wb.sheetnames

    assert (
        wb["Planilha1"]["A1"].value
        == "Resumo existente"
    )

    wb.close()


def test_cria_hyperlink(
    writer, resultado, planilha
):
    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    assert wb["Sheet1"]["N3"].hyperlink.target == LINK

    assert (
        wb["Sheet1"]["N2"].hyperlink.target
        == "https://example.com/antigo.pdf"
    )

    wb.close()


def test_preserva_zeros_a_esquerda(
    writer, resultado, planilha
):
    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    celula = wb["Sheet1"]["B3"]

    assert celula.value == "000909696"
    assert celula.number_format == "@"

    wb.close()


def test_nao_duplica_comprovante(
    writer, resultado
):
    primeiro = writer.registrar_resultado(
        resultado, LINK
    )

    segundo = writer.registrar_resultado(
        resultado, LINK
    )

    assert primeiro["inseridos"] == 1
    assert segundo["inseridos"] == 0
    assert segundo["duplicados"] == 1


def test_insere_multiplas_notas(
    writer, resultado
):
    segundo = dict(
        resultado["comprovantes"][0]
    )

    segundo["numero_nf"] = "000909697"

    resultado["comprovantes"].append(segundo)

    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 2


def test_ignora_nf_ausente(
    writer, resultado
):
    resultado["comprovantes"][0][
        "numero_nf"
    ] = None

    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 0
    assert retorno["ignorados"] == 1


def test_ignora_nf_invalida(
    writer, resultado
):
    resultado["comprovantes"][0]["validacao"][
        "identificacao_valida"
    ] = False

    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 0
    assert retorno["ignorados"] == 1


def test_permite_campos_opcionais_ausentes(
    writer, resultado, planilha
):
    comprovante = resultado["comprovantes"][0]

    comprovante["serie"] = None
    comprovante["numero_frete"] = None
    comprovante["data_entrega"] = None

    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 1

    wb = load_workbook(planilha)

    assert wb["Sheet1"]["C3"].value is None
    assert wb["Sheet1"]["D3"].value is None
    assert wb["Sheet1"]["E3"].value is None

    wb.close()


def test_cria_backup(
    writer, resultado
):
    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["backup"] is not None

    arquivos = list(
        writer.backup_dir.glob("*.xlsx")
    )

    assert len(arquivos) == 1

    wb = load_workbook(arquivos[0])

    assert wb["Sheet1"].max_row == 2

    wb.close()


def test_nao_cria_backup_sem_insercao(
    writer, resultado
):
    resultado["comprovantes"] = []

    retorno = writer.registrar_resultado(
        resultado, LINK
    )

    assert retorno["inseridos"] == 0
    assert retorno["backup"] is None


def test_planilha_inexistente(tmp_path):

    writer = ExcelWriter(
        caminho_excel=tmp_path / "inexistente.xlsx"
    )

    with pytest.raises(
        ExcelWriterError,
        match="Planilha não encontrada",
    ):
        writer.registrar_resultado({}, LINK)


def test_aba_inexistente(planilha):

    writer = ExcelWriter(
        caminho_excel=planilha,
        nome_aba="Inexistente",
    )

    with pytest.raises(
        ExcelWriterError,
        match="Aba não encontrada",
    ):
        writer.registrar_resultado({}, LINK)


def test_tabela_inexistente(planilha):

    writer = ExcelWriter(
        caminho_excel=planilha,
        nome_tabela="Inexistente",
    )

    with pytest.raises(
        ExcelWriterError,
        match="Tabela não encontrada",
    ):
        writer.registrar_resultado({}, LINK)


def test_ocorrencia_desconhecida_fica_em_branco(
    writer, resultado, planilha
):
    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    assert wb["Sheet1"]["J3"].value is None

    wb.close()


def test_preserva_dados_abaixo_da_tabela(
    writer, resultado, planilha
):
    wb = load_workbook(planilha)

    wb["Sheet1"]["A3"] = "Não sobrescrever"

    wb.save(planilha)
    wb.close()

    with pytest.raises(
        ExcelWriterError,
        match="Existem dados abaixo",
    ):
        writer.registrar_resultado(
            resultado, LINK
        )


def test_texto_ocr_nao_vira_formula(
    writer, resultado, planilha
):
    resultado["comprovantes"][0][
        "recebedor"
    ] = "=1+1"

    writer.registrar_resultado(resultado, LINK)

    wb = load_workbook(planilha)

    celula = wb["Sheet1"]["F3"]

    assert celula.value == "=1+1"
    assert celula.data_type == "s"

    wb.close()


def test_nao_duplica_com_link_diferente(
    writer, resultado
):
    primeiro = writer.registrar_resultado(
        resultado,
        "https://example.com/documento1.pdf",
    )

    segundo = writer.registrar_resultado(
        resultado,
        "https://example.com/documento2.pdf",
    )

    assert primeiro["inseridos"] == 1
    assert segundo["inseridos"] == 0
    assert segundo["duplicados"] == 1


def test_nao_duplica_ao_identificar_frete(
    writer, resultado
):
    comprovante = resultado["comprovantes"][0]

    comprovante["numero_frete"] = None

    primeiro = writer.registrar_resultado(
        resultado, LINK
    )

    comprovante["numero_frete"] = "3123677654"

    segundo = writer.registrar_resultado(
        resultado, LINK
    )

    assert primeiro["inseridos"] == 1
    assert segundo["inseridos"] == 0
    assert segundo["duplicados"] == 1


def test_permite_mesma_nf_com_serie_diferente(
    writer, resultado
):
    primeiro = writer.registrar_resultado(
        resultado, LINK
    )

    resultado["comprovantes"][0]["serie"] = "5"

    segundo = writer.registrar_resultado(
        resultado, LINK
    )

    assert primeiro["inseridos"] == 1
    assert segundo["inseridos"] == 1


def test_nao_duplica_nf_sem_serie(
    writer, resultado
):
    resultado["comprovantes"][0]["serie"] = None

    primeiro = writer.registrar_resultado(
        resultado, LINK
    )

    segundo = writer.registrar_resultado(
        resultado,
        "https://example.com/outro.pdf",
    )

    assert primeiro["inseridos"] == 1
    assert segundo["inseridos"] == 0
    assert segundo["duplicados"] == 1

@pytest.mark.parametrize(
    "valor",
    [
        "03/12/2026",
        "2026-12-03",
        "03/12/26",
        "03-12-2026",
        "03.12.2026",
    ],
)
def test_converte_formatos_de_data(valor):

    assert (
        ExcelWriter._data(valor)
        == datetime(2026, 12, 3).date()
    )


def test_nao_aceita_data_invalida():

    assert ExcelWriter._data(
        "31/02/2026"
    ) is None