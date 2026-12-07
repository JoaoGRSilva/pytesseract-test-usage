
import hashlib
import json

import pytest

from repositories.processing_repository import (
    ProcessingRepository,
    ProcessingRepositoryError,
)


SHA256 = "a" * 64
SHA256_2 = "b" * 64


@pytest.fixture
def repository(tmp_path):

    return ProcessingRepository(
        db_path=tmp_path / "processing.db"
    )


@pytest.fixture
def documento(repository):

    repository.registrar_documento(
        SHA256,
        "comprovante.pdf",
        "2026-12-07T08:30:00-03:00",
    )

    return SHA256


@pytest.fixture
def resultado():

    return {
        "comprovantes": [
            {
                "numero_nf": "000909696",
                "serie": "4",
                "numero_frete": "3123677654",
            },
            {
                "numero_nf": "000909697",
                "serie": "4",
                "numero_frete": "3123677654",
            },
        ]
    }


def preparar_publicacao(
    repository, documento, resultado
):

    repository.iniciar_processamento(
        documento
    )

    repository.registrar_extracao(
        documento,
        resultado,
        "resultado.json",
    )

    repository.registrar_publicacao(
        documento,
        "publicado.pdf",
    )


def test_cria_banco(repository):

    assert repository.db_path.exists()


def test_calcula_sha256(
    repository, tmp_path
):

    arquivo = tmp_path / "documento.pdf"
    arquivo.write_bytes(b"comprovante")

    esperado = hashlib.sha256(
        b"comprovante"
    ).hexdigest()

    assert (
        repository.calcular_sha256(arquivo)
        == esperado
    )


def test_mesmo_conteudo_mesmo_hash(
    repository, tmp_path
):

    primeiro = tmp_path / "primeiro.pdf"
    segundo = tmp_path / "segundo.pdf"

    primeiro.write_bytes(b"conteudo")
    segundo.write_bytes(b"conteudo")

    assert (
        repository.calcular_sha256(primeiro)
        == repository.calcular_sha256(segundo)
    )


def test_conteudo_diferente_hash_diferente(
    repository, tmp_path
):

    primeiro = tmp_path / "primeiro.pdf"
    segundo = tmp_path / "segundo.pdf"

    primeiro.write_bytes(b"conteudo 1")
    segundo.write_bytes(b"conteudo 2")

    assert (
        repository.calcular_sha256(primeiro)
        != repository.calcular_sha256(segundo)
    )


def test_registra_documento(
    repository, documento
):

    registro = repository.buscar_documento(
        documento
    )

    assert registro["nome_arquivo"] == "comprovante.pdf"
    assert registro["status"] == "recebido"
    assert registro["tentativas"] == 0


def test_nao_duplica_documento(
    repository, documento
):

    retorno = repository.registrar_documento(
        documento,
        "outro_nome.pdf",
    )

    assert retorno is False

    assert len(
        repository.listar_documentos()
    ) == 1


def test_busca_documento_inexistente(
    repository
):

    assert (
        repository.buscar_documento(SHA256)
        is None
    )


def test_rejeita_sha256_invalido(
    repository
):

    with pytest.raises(
        ProcessingRepositoryError,
        match="SHA256 inválido",
    ):
        repository.registrar_documento(
            "invalido",
            "arquivo.pdf",
        )


def test_inicia_processamento(
    repository, documento
):

    assert repository.iniciar_processamento(
        documento
    )

    registro = repository.buscar_documento(
        documento
    )

    assert registro["status"] == "processando"
    assert registro["tentativas"] == 1


def test_nao_inicia_duas_vezes(
    repository, documento
):

    assert repository.iniciar_processamento(
        documento
    )

    assert not repository.iniciar_processamento(
        documento
    )


def test_registra_erro(
    repository, documento
):

    repository.iniciar_processamento(
        documento
    )

    repository.registrar_erro(
        documento,
        "Falha no OCR",
    )

    registro = repository.buscar_documento(
        documento
    )

    assert registro["status"] == "erro"
    assert registro["erro"] == "Falha no OCR"


def test_permite_nova_tentativa(
    repository, documento
):

    repository.iniciar_processamento(
        documento
    )

    repository.registrar_erro(
        documento,
        "Falha no OCR",
    )

    assert repository.iniciar_processamento(
        documento
    )

    registro = repository.buscar_documento(
        documento
    )

    assert registro["tentativas"] == 2
    assert registro["erro"] is None


def test_registra_extracao(
    repository, documento, resultado
):

    repository.iniciar_processamento(
        documento
    )

    inseridos = repository.registrar_extracao(
        documento,
        resultado,
        "resultado.json",
    )

    assert inseridos == 2

    registro = repository.buscar_documento(
        documento
    )

    assert registro["status"] == "extraido"
    assert registro["quantidade_comprovantes"] == 2
    assert registro["caminho_resultado"] == "resultado.json"


def test_preserva_dados_originais(
    repository, documento, resultado
):

    repository.iniciar_processamento(
        documento
    )

    repository.registrar_extracao(
        documento,
        resultado,
        "resultado.json",
    )

    comprovantes = repository.listar_comprovantes(
        documento
    )

    dados = json.loads(
        comprovantes[0]["dados_json"]
    )

    assert dados["numero_nf"] == "000909696"


def test_nao_duplica_comprovantes(
    repository, documento, resultado
):

    resultado["comprovantes"].append(
        resultado["comprovantes"][0].copy()
    )

    repository.iniciar_processamento(
        documento
    )

    inseridos = repository.registrar_extracao(
        documento,
        resultado,
        "resultado.json",
    )

    assert inseridos == 2


def test_ignora_comprovante_sem_nf(
    repository, documento
):

    repository.iniciar_processamento(
        documento
    )

    inseridos = repository.registrar_extracao(
        documento,
        {
            "comprovantes": [
                {"numero_nf": None}
            ]
        },
        "resultado.json",
    )

    assert inseridos == 0


def test_registra_publicacao(
    repository, documento, resultado
):

    preparar_publicacao(
        repository, documento, resultado
    )

    registro = repository.buscar_documento(
        documento
    )

    assert registro["status"] == "publicado"
    assert registro["caminho_publicado"] == "publicado.pdf"


def test_impede_publicacao_sem_extracao(
    repository, documento
):

    with pytest.raises(
        ProcessingRepositoryError
    ):
        repository.registrar_publicacao(
            documento,
            "publicado.pdf",
        )


def test_impede_excel_com_comprovantes_pendentes(
    repository, documento, resultado
):

    preparar_publicacao(
        repository, documento, resultado
    )

    repository.registrar_comprovante_excel(
        documento,
        "000909696",
        "4",
    )

    with pytest.raises(
        ProcessingRepositoryError
    ):
        repository.registrar_excel(
            documento
        )


def test_registra_excel(
    repository, documento, resultado
):

    preparar_publicacao(
        repository, documento, resultado
    )

    for comprovante in resultado["comprovantes"]:

        repository.registrar_comprovante_excel(
            documento,
            comprovante["numero_nf"],
            comprovante["serie"],
        )

    repository.registrar_excel(
        documento
    )

    registro = repository.buscar_documento(
        documento
    )

    assert registro["excel_registrado"] == 1
    assert registro["status"] == "registrado_excel"

    comprovantes = repository.listar_comprovantes(
        documento
    )

    assert all(
        c["excel_registrado"] == 1
        for c in comprovantes
    )


def test_impede_finalizacao_incompleta(
    repository, documento
):

    with pytest.raises(
        ProcessingRepositoryError
    ):
        repository.finalizar_documento(
            documento
        )


def test_finaliza_documento(
    repository, documento, resultado
):

    preparar_publicacao(
        repository, documento, resultado
    )

    for comprovante in resultado["comprovantes"]:

        repository.registrar_comprovante_excel(
            documento,
            comprovante["numero_nf"],
            comprovante["serie"],
        )

    repository.registrar_excel(
        documento
    )

    repository.finalizar_documento(
        documento
    )

    assert repository.documento_concluido(
        documento
    )

    assert not repository.iniciar_processamento(
        documento
    )


def test_documento_pendente_nao_e_concluido(
    repository, documento
):

    repository.atualizar_status(
        documento,
        "pendente",
    )

    assert not repository.documento_concluido(
        documento
    )


def test_rejeita_status_invalido(
    repository, documento
):

    with pytest.raises(
        ProcessingRepositoryError,
        match="Status inválido",
    ):
        repository.atualizar_status(
            documento,
            "inexistente",
        )


def test_lista_por_status(
    repository, documento
):

    repository.registrar_documento(
        SHA256_2,
        "segundo.pdf",
    )

    repository.atualizar_status(
        documento,
        "pendente",
    )

    registros = repository.listar_documentos(
        status="pendente"
    )

    assert len(registros) == 1
    assert registros[0]["sha256"] == documento


def test_obtem_resumo(
    repository, documento
):

    repository.registrar_documento(
        SHA256_2,
        "segundo.pdf",
    )

    repository.atualizar_status(
        documento,
        "pendente",
    )

    resumo = repository.obter_resumo()

    assert resumo["total"] == 2
    assert resumo["pendente"] == 1
    assert resumo["recebido"] == 1
    assert resumo["processado"] == 0


def test_persistencia_entre_instancias(
    repository, documento
):

    novo_repository = ProcessingRepository(
        db_path=repository.db_path
    )

    assert (
        novo_repository.buscar_documento(documento)
        is not None
    )


def test_nao_reinicia_documento_ja_extraido(
    repository, documento, resultado
):

    repository.iniciar_processamento(
        documento
    )

    repository.registrar_extracao(
        documento,
        resultado,
        "resultado.json",
    )

    repository.registrar_erro(
        documento,
        "Falha na publicação",
    )

    assert not repository.iniciar_processamento(
        documento
    )
