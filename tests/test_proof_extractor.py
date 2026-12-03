
import pytest

from services.proof_extractor import (
    extrair_comprovantes,
    extrair_do_resultado_documento,
    salvar_resultado_json,
)
from services.proof_extractor import _identificar_data_entrega_detalhada
from services.proof_extractor import _identificar_data_entrega

def test_extrai_nf_frete_serie_e_data():
    texto = """
    COMPROVANTE DE ENTREGA
    Nº Frete: 3123685148 Data: 08/10/2026
    Nota Fiscal: 000111175
    SÉRIE 4
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.pdf",
        2,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_nf"] == "000111175"
    assert resultado[0]["numero_frete"] == "3123685148"
    assert resultado[0]["serie"] == "4"
    assert resultado[0]["data_documento"] == "08/10/2026"


def test_preserva_zeros_a_esquerda_da_nf():
    texto = """
    Nº Frete: 3123685148
    Nota Fiscal: 000061217
    Série 5
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.png",
        1,
    )

    assert resultado[0]["numero_nf"] == "000061217"


def test_identifica_duas_notas_na_mesma_pagina():
    texto = """
    Nº Frete: 3123677791 Data: 29/08/2026
    Nota Fiscal: 000084205
    SÉRIE 3

    Nota Fiscal: 000084209
    SÉRIE 3
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.pdf",
        1,
    )

    notas = [item["numero_nf"] for item in resultado]

    assert len(resultado) == 2
    assert "000084205" in notas
    assert "000084209" in notas



def test_campos_opcionais_ausentes_nao_bloqueiam_processamento():
    texto = """
    Nº Frete: 3123685148
    Nota Fiscal: 000111175
    Série 4
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.pdf",
        1,
    )

    comprovante = resultado[0]

    assert comprovante["data_entrega"] is None
    assert comprovante["recebedor"] is None
    assert comprovante["revisar_manualmente"] is False
    assert comprovante["campos_revisao"] == []


def test_pagina_sem_nota_fiscal_nao_gera_comprovante():
    texto = """
    DOCUMENTO AUXILIAR DO CONHECIMENTO DE TRANSPORTE
    CNPJ: 87.548.038/0001-81
    """

    resultado = extrair_comprovantes(
        texto,
        "cte.pdf",
        1,
    )

    assert resultado == []


def test_salva_json(tmp_path):
    dados = {
        "arquivo": "comprovante.pdf",
        "quantidade_comprovantes": 0,
        "comprovantes": [],
    }

    caminho = salvar_resultado_json(
        dados,
        tmp_path,
    )

    assert caminho.exists()
    assert caminho.name == "comprovante.json"


def test_extrai_resultado_com_varias_paginas():
    class ResultadoFalso:
        filename = "comprovantes.pdf"
        page_results = [
            {
                "page": 1,
                "text": "Nº Frete: 3123685148 Nota Fiscal: 000111171 Série 4",
            },
            {
                "page": 2,
                "text": "Nº Frete: 3123685148 Nota Fiscal: 000111172 Série 4",
            },
        ]

    resultado = extrair_do_resultado_documento(
        ResultadoFalso()
    )

    assert resultado["quantidade_comprovantes"] == 2
    assert resultado["comprovantes"][0]["numero_nf"] == "000111171"
    assert resultado["comprovantes"][1]["numero_nf"] == "000111172"


def test_reconhece_nf_e_sem_rotulo_nota_fiscal():
    texto = """
    RECEBEMOS OS PRODUTOS CONSTANTES DA NOTA FISCAL
    NF-e
    Nº. 000909696
    SÉRIE 4
    """

    resultado = extrair_comprovantes(
        texto,
        "podsign.jpeg",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_nf"] == "000909696"
    assert resultado[0]["serie"] == "4"


def test_reconhece_nf_com_rotulo_recebimento():
    texto = """
    RECEBIMENTO
    NF-e
    Nº. 000061217
    3123504045 SÉRIE 5
    """

    resultado = extrair_comprovantes(
        texto,
        "imagem.png",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_nf"] == "000061217"


def test_reconhece_variacao_ocr_no_rotulo_frete():
    texto = """
    COMPROVANTE DE ENTREGA
    Nº Frato: 3123677544 Data: 28/08/2026
    Nota Fiscal: 000111175
    Série 4
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.pdf",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_frete"] == "3123677544"


def test_nao_associa_frete_quando_existirem_dois_no_mesmo_bloco():
    texto = """
    Nº Frete: 3123677544
    Nº Frete: 2492027844
    Nota Fiscal: 000111175
    Série 4
    """

    resultado = extrair_comprovantes(
        texto,
        "comprovante.pdf",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_frete"] is None
    assert "numero_frete" in resultado[0]["campos_revisao"]


def test_registra_pendencia_quando_nf_nao_for_identificada():
    class ResultadoFalso:
        filename = "documento.pdf"
        page_results = [
            {
                "page": 1,
                "text": "COMPROVANTE DE ENTREGA Nº Frete: 3123685148",
            }
        ]

    resultado = extrair_do_resultado_documento(
        ResultadoFalso()
    )

    assert resultado["quantidade_comprovantes"] == 0
    assert resultado["quantidade_pendencias"] == 1
    assert (
        resultado["pendencias"][0]["motivo"]
        == "nota_fiscal_nao_identificada"
    )

def test_identifica_data_entrega():
    texto = """
    COMPROVANTE DE ENTREGA Página: 1
    LOCAL DE ENTREGA: FAZENDA BOA VISTA
    DATA 15/10/2026
    ASSINATURA DO RECEBEDOR: JOAO
    Dados da Carga
    """

    resultado = _identificar_data_entrega(texto)

    assert resultado == "15/10/2026"


def test_nao_confunde_data_do_frete_com_data_entrega():
    texto = """
    Nº Frete: 3123677369 Data: 27/08/2026
    LOCAL DE ENTREGA: FAZENDA BOA VISTA
    ASSINATURA DO RECEBEDOR: JOAO
    """

    resultado = _identificar_data_entrega(texto)

    assert resultado is None


def test_nao_completa_data_entrega_sem_ano():
    texto = """
    LOCAL DE ENTREGA: FAZENDA BOA VISTA
    DATA 02,09
    ASSINATURA DO RECEBEDOR: JOAO
    """

    resultado = _identificar_data_entrega(texto)

    assert resultado is None

def test_separa_dois_comprovantes_na_mesma_imagem():
    texto = """
    COMPROVANTE DE ENTREGA Página: 1
    Nº Frete: 2492027844

    COMPROVANTE DE ENTREGA Página: 2
    Nº Frete: 3123677544
    Nota Fiscal: 000111175
    Série 4
    """

    resultado = extrair_comprovantes(
        texto,
        "podsign.jpeg",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_frete"] == "3123677544"
    assert resultado[0]["segmento"] == 2


def test_nao_divide_por_mencao_no_meio_de_instrucao():
    class ResultadoFalso:
        filename = "comprovante.pdf"
        page_results = [{
            "page": 1,
            "text": """
            COMPROVANTE DE ENTREGA Página: 1
            Nº Frete: 3123685148
            Nota Fiscal: 000111175
            Série 4
            VERIFICAR OS TELEFONES NO COMPROVANTE DE ENTREGA.
            """
        }]

    resultado = extrair_do_resultado_documento(ResultadoFalso())

    assert resultado["quantidade_comprovantes"] == 1
    assert resultado["quantidade_pendencias"] == 0


def test_nao_captura_digitos_da_linha_seguinte():
    texto = """
    RECEBIMENTO Nº. 000061217
    5 5.07 AMA 19 DI
    """

    resultado = extrair_comprovantes(
        texto,
        "imagem.png",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_nf"] == "000061217"


def test_reconhece_nf_com_virgula_apos_numero():
    texto = """
    COMPROVANTE DE ENTREGA
    NF-e
    Nº, 000909696
    Série 4
    """

    resultado = extrair_comprovantes(
        texto,
        "podsign.jpeg",
        1,
    )

    assert len(resultado) == 1
    assert resultado[0]["numero_nf"] == "000909696"


def test_reconhece_frote_como_variacao_de_frete():
    texto = """
    COMPROVANTE DE ENTREGA
    Nº Frote: 3123677791
    Nota Fiscal: 000084209
    Série 3
    """

    resultado = extrair_comprovantes(
        texto,
        "podsign.jpeg",
        1,
    )

    assert resultado[0]["numero_frete"] == "3123677791"


def test_extrai_varias_nfs_com_rotulo_numero():
    texto = """
    COMPROVANTE DE ENTREGA
    Nº Frete: 3123677791
    Nº DO FRETE Nº 000084205
    Nº. 000084209
    Nº. 000084208
    Nº. 000084207
    Série 3
    """

    resultado = extrair_comprovantes(
        texto,
        "podsign.jpeg",
        1,
    )

    notas = [item["numero_nf"] for item in resultado]

    assert len(notas) == 4
    assert "000084205" in notas
    assert "000084209" in notas
    assert "000084208" in notas
    assert "000084207" in notas


def test_cte_nao_e_classificado_como_comprovante():
    class ResultadoFalso:
        filename = "conhecimento.pdf"
        page_results = [{
            "page": 1,
            "text": """
            CONHECIMENTO DE TRANSPORTE ELETRÔNICO
            Nº. 000116583
            Série 1
            """
        }]

    resultado = extrair_do_resultado_documento(ResultadoFalso())

    assert resultado["quantidade_comprovantes"] == 0
    assert resultado["quantidade_pendencias"] == 1
    assert (
        resultado["pendencias"][0]["motivo"]
        == "documento_de_transporte"
    )



def test_nao_classifica_cte_com_mencao_incidental_a_comprovante():
    class ResultadoFalso:
        filename = "cte.pdf"
        page_results = [{
            "page": 1,
            "text": """
            DOCUMENTO AUXILIAR DO CONHECIMENTO DE TRANSPORTE ELETRÔNICO
            Instrução: verificar os telefones no COMPROVANTE DE ENTREGA.
            Nº Frete: 3123685148
            Nº. 000123456
            """
        }]

    resultado = extrair_do_resultado_documento(ResultadoFalso())

    assert resultado["quantidade_comprovantes"] == 0
    assert resultado["quantidade_pendencias"] == 1
    assert resultado["pendencias"][0]["motivo"] == "documento_de_transporte"



def test_mencao_a_cte_no_corpo_nao_desclassifica_pod():
    class ResultadoFalso:
        filename = "pod.pdf"
        page_results = [{
            "page": 1,
            "text": """
            COMPROVANTE DE ENTREGA Página: 1
            Nº Frete: 3123685148
            Nota Fiscal: 000111175
            Série 4
            Referência interna ao CT-e da transportadora.
            """
        }]

    resultado = extrair_do_resultado_documento(ResultadoFalso())

    assert resultado["quantidade_comprovantes"] == 1
    assert resultado["comprovantes"][0]["numero_nf"] == "000111175"



def test_data_entrega_completa_com_barra():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA\nDATA: 02/09/2026\n"
        "ASSINATURA DO RECEBEDOR"
    )

    assert resultado["data_entrega"] == "02/09/2026"
    assert resultado["data_entrega_status"] == "identificada"


def test_data_entrega_completa_com_ano_de_dois_digitos():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA DATA: 02/09/26"
    )

    assert resultado["data_entrega"] == "02/09/2026"
    assert resultado["data_entrega_status"] == "identificada"


def test_data_entrega_com_separadores_irregulares():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA DATA 02, 09, 2026"
    )

    assert resultado["data_entrega"] == "02/09/2026"


def test_data_entrega_incompleta_preserva_texto_ocr():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA DATA 02,09, Agropecuários Ltda."
    )

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_texto_ocr"] == "02,09"
    assert resultado["data_entrega_status"] == "incompleta"


def test_data_entrega_invalida_nao_e_aceita():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA DATA 31/02/2026"
    )

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_status"] == "invalida"


def test_data_do_frete_nao_e_utilizada_como_data_entrega():
    resultado = _identificar_data_entrega_detalhada(
        "Nº Frete: 3123677369 Data: 27/08/2026"
    )

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_status"] == "ausente"


def test_data_depois_do_limite_nao_e_utilizada():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA\n"
        "ASSINATURA DO RECEBEDOR\n"
        "DATA: 02/09/2026"
    )

    assert resultado["data_entrega"] is None


def test_data_entrega_ausente():
    resultado = _identificar_data_entrega_detalhada(
        "LOCAL DE ENTREGA\nRua das Flores, 100"
    )

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_texto_ocr"] is None
    assert resultado["data_entrega_status"] == "ausente"




from services.proof_extractor import _identificar_data_entrega_detalhada


def test_data_entrega_em_local_de_entrega_com_ano():
    texto = """
    LOCAL DE ENTREGA DATA 02/09/2026
    ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] == "02/09/2026"
    assert resultado["data_entrega_status"] == "identificada"


def test_data_entrega_parcial_em_local_de_entrega():
    texto = """
    LOCAL DE ENTREGA DATA 02,09, Agropecuários Ltda.
    ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_texto_ocr"] == "02,09"
    assert resultado["data_entrega_status"] == "incompleta"


def test_data_entrega_nao_confunde_data_do_frete():
    texto = """
    Nº Frete: 3123677283 Data: 27/08/2026
    Dados da Entrega
    LOCAL DE ENTREGA: endereço do cliente
    ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_status"] == "nao_reconhecida"


def test_data_entrega_nao_confunde_data_prevista():
    texto = """
    LOCAL DE ENTREGA: endereço do cliente
    ASSINATURA DO RECEBEDOR
    Data Prevista: 08/09/2026
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] is None


def test_data_recebimento_no_formulario_tradicional():
    texto = """
    DATA DE RECEBIMENTO 02/09/2026
    IDENTIFICAÇÃO E ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] == "02/09/2026"
    assert resultado["data_entrega_status"] == "identificada"


def test_data_recebimento_sem_leitura_confiavel():
    texto = """
    DATA DE RECEBIMENTO a IDENTIFICAÇÃO E ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_status"] == "nao_reconhecida"


def test_data_entrega_invalida():
    texto = """
    LOCAL DE ENTREGA DATA 31/02/2026
    ASSINATURA DO RECEBEDOR
    """

    resultado = _identificar_data_entrega_detalhada(texto)

    assert resultado["data_entrega"] is None
    assert resultado["data_entrega_status"] == "invalida"
