
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


CAMPOS = (
    "numero_nf",
    "serie",
    "numero_frete",
    "data_entrega",
    "recebedor",
)


def gerar_relatorio_qualidade(
    resultados: list[dict],
    caminho_saida: str | Path | None = None,
) -> dict:
    """Gera indicadores de completude e validação estrutural."""

    por_campo = {
        campo: Counter()
        for campo in CAMPOS
    }

    documentos = []

    for resultado in resultados:
        comprovantes = resultado.get("comprovantes", [])
        quantidade_revisao = 0
        quantidade_aptos = 0

        for comprovante in comprovantes:
            validacao = comprovante.get("validacao") or {}
            status_campos = validacao.get("campos", {})

            precisa_revisao = bool(
                comprovante.get("revisar_manualmente")
            )

            if precisa_revisao:
                quantidade_revisao += 1

            apto = (
                validacao.get("apto_processamento_automatico", False)
                if validacao
                else (
                    isinstance(comprovante.get("numero_nf"), str)
                    and len(comprovante["numero_nf"]) == 9
                    and comprovante["numero_nf"].isdigit()
                )
            )

            if apto and not precisa_revisao:
                quantidade_aptos += 1

            for campo in CAMPOS:
                status = status_campos.get(campo)

                if status not in {"valido", "ausente", "invalido"}:
                    valor = comprovante.get(campo)

                    if valor is None or (
                        isinstance(valor, str) and not valor.strip()
                    ):
                        status = "ausente"
                    else:
                        status = "valido"

                por_campo[campo][status] += 1

        documentos.append({
            "arquivo": resultado.get("arquivo"),
            "comprovantes": len(comprovantes),
            "pendencias": len(resultado.get("pendencias", [])),
            "comprovantes_revisao": quantidade_revisao,
            "comprovantes_aptos_automaticamente": quantidade_aptos,
        })

    total_comprovantes = sum(
        item["comprovantes"]
        for item in documentos
    )

    campos = {}

    for campo, contagem in por_campo.items():
        total = sum(contagem.values())

        campos[campo] = {
            "validos": contagem["valido"],
            "ausentes": contagem["ausente"],
            "invalidos": contagem["invalido"],
            "total_avaliado": total,
            "percentual_completude": (
                round(contagem["valido"] / total * 100, 2)
                if total
                else 0.0
            ),
        }

    relatorio = {
        "tipo_indicador": "completude_e_validacao_estrutural",
        "observacao": (
            "Estes indicadores não representam acurácia do OCR. "
            "Acurácia exige comparação com gabarito conferido manualmente."
        ),
        "total_documentos": len(resultados),
        "total_comprovantes": total_comprovantes,
        "total_pendencias": sum(
            len(item.get("pendencias", []))
            for item in resultados
        ),
        "total_comprovantes_revisao": sum(
            item["comprovantes_revisao"]
            for item in documentos
        ),
        "total_aptos_automaticamente": sum(
            item["comprovantes_aptos_automaticamente"]
            for item in documentos
        ),
        "campos": campos,
        "documentos": documentos,
    }

    if caminho_saida is not None:
        caminho = Path(caminho_saida)
        caminho.parent.mkdir(parents=True, exist_ok=True)

        caminho.write_text(
            json.dumps(
                relatorio,
                ensure_ascii=False,
                indent=4,
            ),
            encoding="utf-8",
        )

    return relatorio
