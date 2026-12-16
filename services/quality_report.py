
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from services.document_validator import validar_comprovante
from services.excel_writer import ExcelWriter
from services.pod_integration import PODIntegration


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

    # Simula a conferência sem abrir ou gravar a planilha.
    writer = ExcelWriter()
    for resultado in resultados:
        comprovantes = resultado.get("comprovantes", [])
        quantidade_aptos = 0
        datas_documento = Counter()
        registros = []
        for original in comprovantes:
            comprovante = dict(original)
            validacao = original.get("validacao") or validar_comprovante(original)
            comprovante["validacao"] = validacao
            registros.append(comprovante)

        elegiveis = PODIntegration._elegiveis({"comprovantes": registros})
        for comprovante in elegiveis:
            if not writer.precisa_conferencia(comprovante, resultado):
                quantidade_aptos += 1

        for comprovante in registros:
            status_campos = comprovante["validacao"].get("campos", {})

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
            "comprovantes_revisao": len(registros) - quantidade_aptos,
            "elegiveis_excel": len(elegiveis),
            "nao_elegiveis_excel": len(registros) - len(elegiveis),
            "conferencia_pendente_excel": len(elegiveis) - quantidade_aptos,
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
        "total_elegiveis_excel": sum(d["elegiveis_excel"] for d in documentos),
        "total_nao_elegiveis_excel": sum(d["nao_elegiveis_excel"] for d in documentos),
        "total_conferencia_pendente_excel": sum(
            d["conferencia_pendente_excel"] for d in documentos
        ),
        "criterio": (
            "Aptos automaticamente são registros elegíveis com conferência automática "
            "no Excel. Revisão inclui os inelegíveis e os pendentes de conferência. "
            "Simulação anterior à deduplicação e sem confirmação de lançamento."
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
