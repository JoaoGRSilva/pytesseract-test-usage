
from __future__ import annotations

import re
from datetime import datetime


CAMPOS_OBRIGATORIOS = ("numero_nf",)

CAMPOS_OPCIONAIS = (
    "serie",
    "numero_frete",
    "data_entrega",
    "recebedor",
)

CAMPOS_AVALIADOS = CAMPOS_OBRIGATORIOS + CAMPOS_OPCIONAIS


def _validar_data(valor: object) -> bool:
    if not isinstance(valor, str) or not valor.strip():
        return False

    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            datetime.strptime(valor.strip(), formato)
            return True
        except ValueError:
            continue

    return False


def _classificar_campo(
    valor: object,
    campo: str,
) -> str:
    """Classifica um campo como válido, ausente ou inválido."""

    if valor is None or (
        isinstance(valor, str) and not valor.strip()
    ):
        return "ausente"

    if campo == "numero_nf":
        return (
            "valido"
            if isinstance(valor, str)
            and re.fullmatch(r"\d{9}", valor)
            else "invalido"
        )

    if campo == "serie":
        return (
            "valido"
            if isinstance(valor, str)
            and re.fullmatch(r"\d{1,2}", valor)
            else "invalido"
        )

    if campo == "numero_frete":
        return (
            "valido"
            if isinstance(valor, str)
            and re.fullmatch(r"\d{10}", valor)
            else "invalido"
        )

    if campo == "data_entrega":
        return "valido" if _validar_data(valor) else "invalido"

    if campo == "recebedor":
        return (
            "valido"
            if isinstance(valor, str) and valor.strip()
            else "invalido"
        )

    return "invalido"


def validar_comprovante(comprovante: dict) -> dict:
    """Valida a identificação e a completude do comprovante.

    Apenas a NF é obrigatória para o lançamento automático.
    Os demais campos podem permanecer em branco.
    """

    campos = {
        campo: _classificar_campo(
            comprovante.get(campo),
            campo,
        )
        for campo in CAMPOS_AVALIADOS
    }

    ausentes = [
        campo
        for campo, status in campos.items()
        if status == "ausente"
    ]

    invalidos = [
        campo
        for campo, status in campos.items()
        if status == "invalido"
    ]

    identificacao_valida = (
        campos["numero_nf"] == "valido"
    )

    completo = all(
        campos[campo] == "valido"
        for campo in CAMPOS_AVALIADOS
    )

    erros = []

    if campos["numero_nf"] == "ausente":
        erros.append("Nota Fiscal não identificada.")

    elif campos["numero_nf"] == "invalido":
        erros.append("Nota Fiscal com formato inválido.")

    return {
        "campos": campos,
        "campos_ausentes": ausentes,
        "campos_invalidos": invalidos,
        "identificacao_valida": identificacao_valida,
        "completo": completo,
        "apto_processamento_automatico": identificacao_valida,
        "erros": erros,
    }


def validar_resultado_documento(resultado: dict) -> dict:
    """Valida todos os comprovantes sem bloquear campos opcionais ausentes."""

    comprovantes = resultado.get("comprovantes", [])

    for comprovante in comprovantes:
        validacao = validar_comprovante(comprovante)

        comprovante["validacao"] = validacao

        campos_revisao_originais = list(
            comprovante.get("campos_revisao") or []
        )

        # Remove apenas os campos opcionais da lista de revisão.
        campos_revisao = [
            campo
            for campo in campos_revisao_originais
            if campo not in CAMPOS_OPCIONAIS
        ]

        if not validacao["identificacao_valida"]:
            if "numero_nf" not in campos_revisao:
                campos_revisao.append("numero_nf")

        comprovante["campos_revisao"] = campos_revisao

        # A revisão anterior só é descartada quando todos os motivos
        # registrados eram campos opcionais.
        revisao_previa = bool(
            comprovante.get("revisar_manualmente")
        )

        revisao_por_outro_motivo = (
            revisao_previa
            and (
                not campos_revisao_originais
                or bool(campos_revisao)
            )
        )

        comprovante["revisar_manualmente"] = (
            revisao_por_outro_motivo
            or not validacao["apto_processamento_automatico"]
        )

    resultado["quantidade_comprovantes"] = len(comprovantes)

    resultado["quantidade_pendencias"] = len(
        resultado.get("pendencias", [])
    )

    resultado["quantidade_revisao"] = sum(
        bool(item.get("revisar_manualmente"))
        for item in comprovantes
    )

    resultado["quantidade_apto_automatico"] = sum(
        bool(
            item.get("validacao", {}).get(
                "apto_processamento_automatico"
            )
        )
        and not item.get("revisar_manualmente", False)
        for item in comprovantes
    )

    return resultado
