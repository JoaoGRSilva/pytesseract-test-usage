from pathlib import Path
from types import SimpleNamespace
import os
import shutil
import time

import pytest

from repositories.local_pod_repository import LocalPODRepository


def criar_par(pasta: Path, nome: str = "comprovante.pdf", conteudo: bytes = b"pdf"):
    pasta.mkdir(parents=True, exist_ok=True)
    documento = pasta / nome
    documento.write_bytes(conteudo)
    documento.with_suffix(".json").write_text('{"arquivo":"comprovante.pdf"}', encoding="utf-8")
    # Deixa os dois arquivos mais antigos que a janela de estabilidade.
    antigo = time.time() - 120
    os.utime(documento, (antigo, antigo))
    os.utime(documento.with_suffix(".json"), (antigo, antigo))
    return documento


def repositorio(recebidos: Path, estabilidade: int = 0):
    return LocalPODRepository(
        recebidos_dir=recebidos,
        pastas=[],
        extensoes={".pdf", ".png"},
        tempo_estabilidade=estabilidade,
    )


def test_preparar_estrutura_cria_todas_as_pastas(tmp_path):
    pastas = [tmp_path / "recebidos", tmp_path / "processando"]
    repo = LocalPODRepository(recebidos_dir=tmp_path, pastas=pastas)

    repo.preparar_estrutura()

    assert all(pasta.is_dir() for pasta in pastas)


def test_arquivo_estavel_rejeita_caminho_inexistente(tmp_path):
    assert repositorio(tmp_path).arquivo_estavel(tmp_path / "nao-existe.pdf") is False


def test_arquivo_estavel_rejeita_diretorio(tmp_path):
    pasta = tmp_path / "pasta.pdf"
    pasta.mkdir()

    assert repositorio(tmp_path).arquivo_estavel(pasta) is False


def test_arquivo_estavel_rejeita_arquivo_vazio(tmp_path):
    arquivo = tmp_path / "vazio.pdf"
    arquivo.write_bytes(b"")

    assert repositorio(tmp_path).arquivo_estavel(arquivo) is False


def test_arquivo_estavel_rejeita_arquivo_recente(tmp_path):
    arquivo = tmp_path / "recente.pdf"
    arquivo.write_bytes(b"conteudo")

    assert repositorio(tmp_path, estabilidade=60).arquivo_estavel(arquivo) is False


def test_arquivo_estavel_rejeita_arquivo_somente_online(tmp_path, monkeypatch):
    arquivo = tmp_path / "online.pdf"
    arquivo.write_bytes(b"conteudo")
    stat_real = Path.stat
    stat_arquivo = arquivo.stat()
    monkeypatch.setattr(
        Path,
        "stat",
        lambda self, *args, **kwargs: SimpleNamespace(
            st_size=stat_arquivo.st_size,
            st_mtime=stat_arquivo.st_mtime,
            st_file_attributes=0x1000,
        ) if self == arquivo else stat_real(self, *args, **kwargs),
    )

    assert LocalPODRepository._arquivo_disponivel_localmente(arquivo) is False


def test_disponibilidade_local_retorna_true_sem_atributos_windows(tmp_path, monkeypatch):
    arquivo = tmp_path / "local.pdf"
    arquivo.write_bytes(b"x")
    stat = arquivo.stat()
    monkeypatch.setattr(Path, "stat", lambda self: SimpleNamespace(st_file_attributes=0) if self == arquivo else stat)

    assert LocalPODRepository._arquivo_disponivel_localmente(arquivo) is True


def test_disponibilidade_local_retorna_true_quando_stat_nao_tem_atributo(tmp_path, monkeypatch):
    arquivo = tmp_path / "local.pdf"
    arquivo.write_bytes(b"x")
    monkeypatch.setattr(Path, "stat", lambda self: SimpleNamespace())

    assert LocalPODRepository._arquivo_disponivel_localmente(arquivo) is True


def test_disponibilidade_local_retorna_true_quando_stat_falha(tmp_path, monkeypatch):
    arquivo = tmp_path / "local.pdf"
    arquivo.write_bytes(b"x")
    monkeypatch.setattr(Path, "stat", lambda self, *args, **kwargs: (_ for _ in ()).throw(OSError("falha")))

    assert LocalPODRepository._arquivo_disponivel_localmente(arquivo) is True


@pytest.mark.parametrize("atributo", [0x1000, 0x00040000, 0x00400000])
def test_disponibilidade_local_rejeita_todos_atributos_sob_demanda(tmp_path, monkeypatch, atributo):
    arquivo = tmp_path / "online.pdf"
    arquivo.write_bytes(b"x")
    monkeypatch.setattr(Path, "stat", lambda self: SimpleNamespace(st_file_attributes=atributo))

    assert LocalPODRepository._arquivo_disponivel_localmente(arquivo) is False


def test_arquivo_estavel_retorna_false_quando_stat_falha(tmp_path, monkeypatch):
    arquivo = tmp_path / "erro.pdf"
    arquivo.write_bytes(b"x")
    stat_real = Path.stat
    chamadas = {"arquivo": 0}

    def stat_com_falha_depois_da_validacao(self, *args, **kwargs):
        if self == arquivo:
            chamadas["arquivo"] += 1
            if chamadas["arquivo"] >= 3:
                raise OSError("falha")
        return stat_real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat_com_falha_depois_da_validacao)

    assert repositorio(tmp_path).arquivo_estavel(arquivo) is False


def test_listar_retorna_vazio_quando_pasta_nao_existe(tmp_path):
    assert repositorio(tmp_path / "ausente").listar_documentos_recebidos() == []


def test_listar_documentos_filtra_extensao_e_exige_json_estavel(tmp_path):
    repo = repositorio(tmp_path)
    valido = criar_par(tmp_path, "b.PDF")
    (tmp_path / "sem_json.pdf").write_bytes(b"pdf")
    (tmp_path / "texto.txt").write_bytes(b"txt")
    (tmp_path / "pasta.pdf").mkdir()

    resultado = repo.listar_documentos_recebidos()

    assert resultado == [valido]


def test_listar_documentos_ordena_por_nome_sem_diferenciar_maiusculas(tmp_path):
    repo = repositorio(tmp_path)
    criar_par(tmp_path, "z.pdf")
    criar_par(tmp_path, "A.pdf")
    criar_par(tmp_path, "b.pdf")

    assert [p.name for p in repo.listar_documentos_recebidos()] == ["A.pdf", "b.pdf", "z.pdf"]


def test_mover_para_processamento_rejeita_documento_instavel(tmp_path, monkeypatch):
    documento = criar_par(tmp_path / "recebidos")
    repo = repositorio(documento.parent)
    monkeypatch.setattr(repo, "arquivo_estavel", lambda caminho: caminho.suffix == ".json")

    with pytest.raises(RuntimeError, match="Documento ainda não está pronto"):
        repo.mover_para_processamento(documento, tmp_path / "processando")


def test_mover_para_processamento_rejeita_json_instavel(tmp_path, monkeypatch):
    documento = criar_par(tmp_path / "recebidos")
    repo = repositorio(documento.parent)
    monkeypatch.setattr(repo, "arquivo_estavel", lambda caminho: caminho.suffix == ".pdf")

    with pytest.raises(RuntimeError, match="Metadados ainda não estão prontos"):
        repo.mover_para_processamento(documento, tmp_path / "processando")


def test_mover_par_rejeita_documento_ausente(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalPODRepository._mover_par(tmp_path / "ausente.pdf", tmp_path / "destino")


def test_mover_par_rejeita_json_ausente(tmp_path):
    documento = tmp_path / "sem_json.pdf"
    documento.write_bytes(b"pdf")

    with pytest.raises(FileNotFoundError, match="Metadados não encontrados"):
        LocalPODRepository._mover_par(documento, tmp_path / "destino")


def test_mover_par_rejeita_conflito_de_nome_sem_mover_origem(tmp_path):
    documento = criar_par(tmp_path / "origem")
    destino = tmp_path / "destino"
    destino.mkdir()
    (destino / documento.name).write_bytes(b"existente")

    with pytest.raises(FileExistsError):
        LocalPODRepository._mover_par(documento, destino)

    assert documento.exists()
    assert documento.with_suffix(".json").exists()


def test_mover_par_move_documento_e_json_juntos(tmp_path):
    documento = criar_par(tmp_path / "origem")
    destino = tmp_path / "destino"

    novo_documento, novo_json = LocalPODRepository._mover_par(documento, destino)

    assert novo_documento.read_bytes() == b"pdf"
    assert novo_json.exists()
    assert not documento.exists()
    assert not documento.with_suffix(".json").exists()


def test_mover_par_faz_rollback_se_movimentacao_do_json_falhar(tmp_path, monkeypatch):
    documento = criar_par(tmp_path / "origem")
    destino = tmp_path / "destino"
    mover_real = shutil.move

    def mover_com_falha_no_json(origem, destino_final):
        if str(origem).endswith(".json"):
            raise OSError("falha ao mover metadados")
        return mover_real(origem, destino_final)

    monkeypatch.setattr("repositories.local_pod_repository.shutil.move", mover_com_falha_no_json)

    with pytest.raises(OSError, match="falha ao mover metadados"):
        LocalPODRepository._mover_par(documento, destino)

    assert documento.exists()
    assert documento.with_suffix(".json").exists()
    assert not (destino / documento.name).exists()


def test_mover_para_status_move_par_sem_validar_estabilidade(tmp_path):
    documento = criar_par(tmp_path / "origem")
    repo = repositorio(documento.parent)

    novo_documento, novo_json = repo.mover_para_status(documento, tmp_path / "pendentes")

    assert novo_documento.exists()
    assert novo_json.exists()
