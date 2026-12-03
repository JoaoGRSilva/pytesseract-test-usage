
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


class MetadataError(Exception):
    """Erro na leitura ou validação dos metadados do documento."""


def ler_data_recebimento(valor: str) -> datetime:
    if not isinstance(valor, str) or not valor.strip():
        raise MetadataError("Data de recebimento não informada.")

    try:
        return datetime.fromisoformat(
            valor.strip().replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise MetadataError(
            f"Data de recebimento inválida: {valor}"
        ) from exc


def carregar_metadados(
    caminho_json: str | Path,
    arquivo_esperado: str | None = None,
) -> dict:
    caminho = Path(caminho_json)

    if not caminho.exists() or not caminho.is_file():
        raise MetadataError(
            f"Arquivo de metadados não encontrado: {caminho}"
        )

    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MetadataError(
            f"Não foi possível ler o JSON: {caminho.name}"
        ) from exc

    if not isinstance(dados, dict):
        raise MetadataError("O JSON precisa conter um objeto.")

    arquivo = dados.get("arquivo")

    if not isinstance(arquivo, str) or not arquivo.strip():
        raise MetadataError("Campo 'arquivo' não informado.")

    if arquivo_esperado and Path(arquivo).name != Path(
        arquivo_esperado
    ).name:
        raise MetadataError(
            "O nome do arquivo no JSON não corresponde "
            "ao documento recebido."
        )

    data_recebimento = ler_data_recebimento(
        dados.get("data_recebimento")
    )

    dados["arquivo"] = Path(arquivo).name
    dados["data_recebimento_dt"] = data_recebimento

    return dados
