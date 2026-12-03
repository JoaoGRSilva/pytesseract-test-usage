
import json
import os
import time

import pytest
from services.metadata_reader import MetadataError
from repositories.local_pod_repository import LocalPODRepository
from services.file_manager import FileManager


def criar_documento(pasta, nome="comprovante.pdf"):
    pasta.mkdir(parents=True, exist_ok=True)

    documento = pasta / nome
    documento.write_bytes(b"%PDF-1.4 documento de teste")

    metadados = documento.with_suffix(".json")
    metadados.write_text(
        json.dumps({
            "arquivo": nome,
            "data_recebimento": "2026-12-03T08:15:00",
            "remetente": "transportadora@empresa.com",
            "assunto": "Comprovantes",
            "id_email": "email-123",
        }),
        encoding="utf-8",
    )

    # Deixa os arquivos antigos o suficiente para os testes.
    instante = time.time() - 60
    os.utime(documento, (instante, instante))
    os.utime(metadados, (instante, instante))

    return documento


@pytest.fixture
def estrutura(tmp_path):
    recebidos = tmp_path / "01_Recebidos"
    processando = tmp_path / "02_Processando"
    pendentes = tmp_path / "03_Pendentes"
    processados = tmp_path / "04_Processados"
    erros = tmp_path / "05_Erros"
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
        "destino": destino,
    }


def test_prepara_estrutura(estrutura):
    for chave in (
        "recebidos",
        "processando",
        "pendentes",
        "processados",
        "erros",
        "destino",
    ):
        assert estrutura[chave].exists()


def test_lista_documento_com_metadados_validos(estrutura):
    documento = criar_documento(estrutura["recebidos"])

    resultado = estrutura["manager"].listar_documentos_prontos()

    assert len(resultado) == 1
    assert resultado[0]["arquivo"] == documento
    assert resultado[0]["metadados"]["arquivo"] == documento.name


def test_nao_lista_documento_sem_json(estrutura):
    documento = estrutura["recebidos"] / "sem_json.pdf"
    documento.write_bytes(b"conteudo")

    resultado = estrutura["manager"].listar_documentos_prontos()

    assert resultado == []


def test_nao_lista_documento_com_json_invalido(estrutura):
    documento = estrutura["recebidos"] / "invalido.pdf"
    documento.write_bytes(b"conteudo")
    documento.with_suffix(".json").write_text(
        "{invalido",
        encoding="utf-8",
    )

    resultado = estrutura["manager"].listar_documentos_prontos()

    assert resultado == []


def test_nao_lista_arquivo_com_extensao_nao_suportada(estrutura):
    arquivo = estrutura["recebidos"] / "planilha.xlsx"
    arquivo.write_bytes(b"conteudo")

    resultado = estrutura["manager"].repository.listar_documentos_recebidos()

    assert resultado == []


def test_inicia_processamento_movendo_documento_e_json(estrutura):
    documento = criar_documento(estrutura["recebidos"])

    novo_documento, novo_json = (
        estrutura["manager"].iniciar_processamento(documento)
    )

    assert novo_documento.exists()
    assert novo_json.exists()
    assert novo_documento.parent == estrutura["processando"]
    assert not documento.exists()


def test_finaliza_como_pendente(estrutura):
    documento = criar_documento(estrutura["recebidos"])
    documento, _ = estrutura["manager"].iniciar_processamento(documento)

    novo_documento, novo_json = (
        estrutura["manager"].finalizar_pendente(documento)
    )

    assert novo_documento.parent == estrutura["pendentes"]
    assert novo_documento.exists()
    assert novo_json.exists()


def test_finaliza_como_processado(estrutura):
    documento = criar_documento(estrutura["recebidos"])
    documento, _ = estrutura["manager"].iniciar_processamento(documento)

    novo_documento, novo_json = (
        estrutura["manager"].finalizar_processado(documento)
    )

    assert novo_documento.parent == estrutura["processados"]
    assert novo_documento.exists()
    assert novo_json.exists()


def test_registra_erro(estrutura):
    documento = criar_documento(estrutura["recebidos"])
    documento, _ = estrutura["manager"].iniciar_processamento(documento)

    novo_documento, novo_json = (
        estrutura["manager"].registrar_erro(documento)
    )

    assert novo_documento.parent == estrutura["erros"]
    assert novo_documento.exists()
    assert novo_json.exists()


def test_publica_na_estrutura_ano_mes_dia(estrutura):
    documento = criar_documento(estrutura["recebidos"])
    documento, _ = estrutura["manager"].iniciar_processamento(documento)

    from services.metadata_reader import carregar_metadados

    metadados = carregar_metadados(
        documento.with_suffix(".json"),
        arquivo_esperado=documento.name,
    )

    publicado = estrutura["manager"].publicar_documento(
        documento,
        metadados,
    )

    assert publicado.exists()
    assert publicado.parent == (
        estrutura["destino"] / "2026" / "12" / "03"
    )

    # O original continua preservado.
    assert documento.exists()


def test_publicacao_nao_sobrescreve_arquivo_existente(estrutura):
    documento = criar_documento(estrutura["recebidos"])
    documento, _ = estrutura["manager"].iniciar_processamento(documento)

    from services.metadata_reader import carregar_metadados

    metadados = carregar_metadados(
        documento.with_suffix(".json"),
        arquivo_esperado=documento.name,
    )

    primeiro = estrutura["manager"].publicar_documento(
        documento,
        metadados,
    )
    segundo = estrutura["manager"].publicar_documento(
        documento,
        metadados,
    )

    assert primeiro != segundo
    assert primeiro.exists()
    assert segundo.exists()
    assert segundo.stem == "comprovante_001"


def test_nao_move_documento_sem_json(estrutura):
    documento = estrutura["recebidos"] / "sem_json.pdf"
    documento.write_bytes(b"conteudo")

    with pytest.raises(MetadataError):
        estrutura["manager"].iniciar_processamento(documento)

    # O documento original deve permanecer no recebimento.
    assert documento.exists()
    assert not (
        estrutura["processando"] / documento.name
    ).exists()



def test_nao_sobrescreve_documento_no_destino(estrutura):
    documento = criar_documento(estrutura["recebidos"])

    primeiro, _ = estrutura["manager"].iniciar_processamento(
        documento
    )

    estrutura["manager"].finalizar_processado(primeiro)

    # Cria outro arquivo com o mesmo nome.
    outro = criar_documento(estrutura["recebidos"])

    segundo, _ = estrutura["manager"].iniciar_processamento(
        outro
    )

    # Deve impedir a sobrescrita na pasta de processados.
    with pytest.raises(FileExistsError):
        estrutura["manager"].finalizar_processado(segundo)

    # O segundo documento continua em processamento.
    assert segundo.exists()

    # O primeiro documento permanece preservado.
    assert (
        estrutura["processados"] / documento.name
    ).exists()