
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

STATUS_DATA_ENTREGA = (
    "identificada",
    "incompleta",
    "invalida",
    "nao_reconhecida",
    "ausente",
)


def _classificar_data_entrega(comprovante: dict) -> str:
    """Classifica a situação da data de entrega, preservando o diagnóstico do OCR."""
    status = comprovante.get("data_entrega_status")

    if status in STATUS_DATA_ENTREGA:
        return status

    # Compatibilidade com resultados JSON antigos.
    valor = comprovante.get("data_entrega")

    if valor is not None and str(valor).strip():
        return "identificada"

    return "ausente"


def _gerar_metricas_datas(contagem: Counter) -> dict:
    identificadas = contagem["identificada"]
    incompletas = contagem["incompleta"]
    invalidas = contagem["invalida"]
    nao_reconhecidas = contagem["nao_reconhecida"]
    ausentes = contagem["ausente"]

    total = sum(contagem.values())
    com_informacao = total - ausentes

    return {
        "identificadas": identificadas,
        "incompletas": incompletas,
        "invalidas": invalidas,
        "nao_reconhecidas": nao_reconhecidas,
        "ausentes": ausentes,
        "total_avaliado": total,
        "campos_com_informacao": com_informacao,
        "percentual_identificacao_sobre_campos_com_informacao": (
            round(identificadas / com_informacao * 100, 2)
            if com_informacao
            else 0
        ),
        "percentual_identificacao_sobre_total": (
            round(identificadas / total * 100, 2)
            if total
            else 0
        ),
    }


def gerar_relatorio_qualidade(resultados, caminho_saida=None):
    por_campo = {campo: Counter() for campo in CAMPOS}
    datas_entrega = Counter()
    documentos = []

    for resultado in resultados:
        comprovantes = resultado.get("comprovantes", [])
        quantidade_revisao = 0
        quantidade_aptos = 0
        datas_documento = Counter()

        for comprovante in comprovantes:
            validacao = comprovante.get("validacao") or {}
            status_campos = validacao.get("campos", {})
            precisa_revisao = bool(
                comprovante.get("revisar_manualmente")
            )

            if precisa_revisao:
                quantidade_revisao += 1

            if (
                validacao.get("apto_processamento_automatico")
                and not precisa_revisao
            ):
                quantidade_aptos += 1

            for campo in CAMPOS:
                status = status_campos.get(campo)

                if status not in {"valido", "ausente", "invalido"}:
                    valor = comprovante.get(campo)
                    status = (
                        "ausente"
                        if valor is None or not str(valor).strip()
                        else "valido"
                    )

                por_campo[campo][status] += 1

            status_data = _classificar_data_entrega(comprovante)
            datas_entrega[status_data] += 1
            datas_documento[status_data] += 1

        documentos.append({
            "arquivo": resultado.get("arquivo"),
            "comprovantes": len(comprovantes),
            "pendencias": len(resultado.get("pendencias", [])),
            "comprovantes_revisao": quantidade_revisao,
            "comprovantes_aptos_automaticamente": quantidade_aptos,
            "datas_entrega": _gerar_metricas_datas(datas_documento),
        })

    campos = {}

    for campo, contagem in por_campo.items():
        validos = contagem["valido"]
        ausentes = contagem["ausente"]
        invalidos = contagem["invalido"]
        total = validos + ausentes + invalidos

        campos[campo] = {
            "validos": validos,
            "ausentes": ausentes,
            "invalidos": invalidos,
            "total_avaliado": total,
            "percentual_completude": (
                round(validos / total * 100, 2)
                if total
                else 0
            ),
        }

    relatorio = {
        "tipo_indicador": "completude_e_validacao_estrutural",
        "observacao": (
            "Estes indicadores não representam acurácia do OCR. "
            "Acurácia exige comparação com gabarito validado manualmente."
        ),
        "total_documentos": len(resultados),
        "total_comprovantes": sum(
            len(resultado.get("comprovantes", []))
            for resultado in resultados
        ),
        "total_pendencias": sum(
            len(resultado.get("pendencias", []))
            for resultado in resultados
        ),
        "total_comprovantes_revisao": sum(
            documento["comprovantes_revisao"]
            for documento in documentos
        ),
        "total_aptos_automaticamente": sum(
            documento["comprovantes_aptos_automaticamente"]
            for documento in documentos
        ),
        "campos": campos,
        "datas_entrega": _gerar_metricas_datas(datas_entrega),
        "documentos": documentos,
    }

    if caminho_saida:
        caminho = Path(caminho_saida)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=4),
            encoding="utf-8",
        )

    return relatorio
