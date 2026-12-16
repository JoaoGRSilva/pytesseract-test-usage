
from __future__ import annotations

import json
import re
from pathlib import Path
from datetime import datetime

def _normalizar(texto: str) -> str:
    """Normaliza espaços sem eliminar as quebras de linha."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", texto).strip()


def _identificar_data_entrega_detalhada(texto: str) -> dict:
    """
    Identifica a data efetiva de entrega somente em campos próprios
    de recebimento.

    Não utiliza datas do cabeçalho, emissão ou previsão.
    Não completa anos ausentes nem corrige caracteres ambíguos.
    """

    resultado = {
        "data_entrega": None,
        "data_entrega_texto_ocr": None,
        "data_entrega_status": "ausente",
    }

    padroes_campos = [
        r"LOCAL\s+DE\s+ENTREGA",
        r"DATA\s+DE\s+RECEBIMENTO",
    ]

    ocorrencias = []

    for padrao in padroes_campos:
        for match in re.finditer(padrao, texto, re.IGNORECASE):
            ocorrencias.append(match)

    if not ocorrencias:
        return resultado

    campo = min(ocorrencias, key=lambda item: item.start())

    trecho = texto[campo.start():]

    limite = re.search(
        r"ASSINATURA\s+DO\s+RECEBEDOR"
        r"|IDENTIFICAÇÃO\s+E\s+ASSINATURA",
        trecho,
        re.IGNORECASE,
    )

    if limite:
        trecho = trecho[:limite.start()]

    trecho = trecho[:350]

    eh_local_entrega = bool(
        re.search(
            r"LOCAL\s+DE\s+ENTREGA",
            campo.group(),
            re.IGNORECASE,
        )
    )

    if eh_local_entrega:
        match_data = re.search(
            r"\bDATA\b\s*[:\-]?",
            trecho,
            re.IGNORECASE,
        )

        if match_data:
            trecho = trecho[match_data.end():]
        else:
            texto_apos_campo = texto[campo.end():]

            tem_valor_apos_dois_pontos = bool(
                re.match(r"\s*:", texto_apos_campo)
            )

            if tem_valor_apos_dois_pontos:
                resultado["data_entrega_status"] = "nao_reconhecida"

            return resultado

    else:
        # Formulário tradicional: DATA DE RECEBIMENTO.
        trecho = trecho[campo.end() - campo.start():]

    padrao_completo = re.compile(
        r"(?<!\d)"
        r"(\d{1,2})"
        r"\s*[./,\-\s]\s*"
        r"(\d{1,2})"
        r"\s*[./,\-\s]\s*"
        r"(\d{2,4})"
        r"(?!\d)"
    )

    data_invalida = None

    for match in padrao_completo.finditer(trecho):
        dia, mes, ano_original = match.groups()
        ano = int(ano_original)

        if len(ano_original) == 2:
            ano += 2000

        try:
            data = datetime(ano, int(mes), int(dia))
        except ValueError:
            data_invalida = match.group(0)
            continue

        return {
            "data_entrega": data.strftime("%d/%m/%Y"),
            "data_entrega_texto_ocr": match.group(0),
            "data_entrega_status": "identificada",
        }

    # Se encontrou uma data completa, mas impossível.
    if data_invalida:
        resultado.update({
            "data_entrega_texto_ocr": data_invalida,
            "data_entrega_status": "invalida",
        })
        return resultado

    # Data parcial: dia e mês, sem completar o ano.
    padrao_incompleto = re.compile(
        r"(?<!\d)"
        r"(\d{1,2})"
        r"\s*[./,\-\s]\s*"
        r"(\d{1,2})"
        r"(?!\s*[./,\-\s]\s*\d)"
        r"(?!\d)"
    )

    match = padrao_incompleto.search(trecho)

    if match:
        dia, mes = match.groups()

        try:
            datetime(2024, int(mes), int(dia))

            resultado.update({
                "data_entrega_texto_ocr": match.group(0),
                "data_entrega_status": "incompleta",
            })

        except ValueError:
            resultado.update({
                "data_entrega_texto_ocr": match.group(0),
                "data_entrega_status": "invalida",
            })

        return resultado

    resultado["data_entrega_status"] = "nao_reconhecida"
    return resultado



def _identificar_data_entrega(texto: str) -> str | None:
    """Mantém compatibilidade com a interface anterior."""
    return _identificar_data_entrega_detalhada(texto)["data_entrega"]


def _dividir_comprovantes(texto: str) -> list[str]:
    """
    Divide somente em cabeçalhos de comprovante acompanhados
    de número de página.

    Evita dividir quando a expressão aparece em instruções.
    """
    padrao = re.compile(
        r"(?im)^[^\r\n]{0,24}?"
        r"\bCOMPROVANTE\s+DE\s+ENTREGA\b"
        r"(?=[^\r\n]{0,80}\bP[ÁA]GINA\s*[:;.,]?\s*\d+)"
    )

    encontrados = list(padrao.finditer(texto))

    if len(encontrados) <= 1:
        return [texto]

    segmentos = []

    for indice, match in enumerate(encontrados):
        inicio = match.start()

        if indice + 1 < len(encontrados):
            fim = encontrados[indice + 1].start()
        else:
            fim = len(texto)

        segmento = texto[inicio:fim].strip()

        if segmento:
            segmentos.append(segmento)

    return segmentos

def _identificar_fretes(texto: str) -> list[str]:
    """Identifica números de frete, inclusive com erros comuns do OCR."""

    padrao = re.compile(
        r"N[º°o.]?\s*(?:DO\s*)?"
        r"FR(?:E|A|O)T(?:E|O)?\s*[:.,]?\s*"
        r"(\d(?:[ \t.-]?\d){9})(?![ \t.-]?\d)",
        re.IGNORECASE,
    )

    encontrados = []

    for match in padrao.finditer(texto):
        numero = re.sub(r"\D", "", match.group(1))

        if len(numero) == 10 and numero not in encontrados:
            encontrados.append(numero)

    # Alguns documentos não apresentam o rótulo do frete
    # corretamente, mas o número aparece antes de SÉRIE.
    padrao_alternativo = re.compile(
        r"(?<!\d)(\d{10})(?!\d)(?=[ \t]+S[ÉE]RIE\b)",
        re.IGNORECASE,
    )

    for match in padrao_alternativo.finditer(texto):
        numero = match.group(1)

        if numero not in encontrados:
            encontrados.append(numero)

    return encontrados


def _identificar_notas_fiscais(texto: str) -> list[str]:
    """
    Identifica NFs de nove dígitos.

    Aceita números separados por espaços, pontos ou hífens,
    mas nunca atravessa uma quebra de linha.
    """
    encontrados = []

    padroes = [
        re.compile(
            r"NOTA\s+FISCAL\s*[:.,]?\s*"
            r"(\d(?:[ \t.-]?\d){8})(?![ \t.-]?\d)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?<![A-Z0-9])N[º°o.]\s*[,.:]?\s*"
            r"(\d(?:[ \t.-]?\d){8})(?![ \t.-]?\d)",
            re.IGNORECASE,
        ),
    ]

    for padrao in padroes:
        for match in padrao.finditer(texto):
            numero = re.sub(r"\D", "", match.group(1))

            if len(numero) == 9 and numero not in encontrados:
                encontrados.append(numero)

    return encontrados


def _identificar_serie(texto: str) -> str | None:
    padrao = re.compile(
        r"\bS[ÉE]RIE\s*[:.]?\s*(\d{1,2})(?!\d)",
        re.IGNORECASE,
    )

    series = list(dict.fromkeys(
        match.group(1)
        for match in padrao.finditer(texto)
    ))

    return series[0] if len(series) == 1 else None


def _identificar_data_documento(texto: str) -> str | None:
    """
    Identifica a data impressa junto ao frete.
    Não assume que seja a data efetiva da entrega.
    """
    padrao = re.compile(
        r"N[º°o.]?\s*(?:DO\s*)?"
        r"FR(?:E|A|O)T(?:E|O)?"
        r"[^\r\n]{0,50}?"
        r"\bDATA\s*[:.]?\s*(\d{2}/\d{2}/\d{4})",
        re.IGNORECASE,
    )

    match = padrao.search(texto)

    return match.group(1) if match else None


def _eh_comprovante(texto: str) -> bool:
    """Identifica POD sem aceitar CT-e por menções incidentais."""

    eh_cte = re.search(
        r"CONHECIMENTO\s+DE\s+TRANSPORTE"
        r"|DOCUMENTO\s+AUXILIAR\s+DO\s+CONHECIMENTO"
        r"|^\s*(?:CT-?E|DACTE)\b",
        texto,
        re.IGNORECASE | re.MULTILINE,
    )
    if eh_cte:
        return False

    # O cabeçalho pode vir com ou sem número de página dependendo do OCR.
    cabecalho_pod = re.search(
        r"(?im)^\s*[^\r\n]{0,24}?COMPROVANTE\s+DE\s+ENTREGA\b",
        texto,
    )
    if cabecalho_pod:
        return True

    sinais_entrega = re.search(
        r"DADOS\s+DA\s+ENTREGA|TER\s+RECEBIDO\s+NESTA",
        texto,
        re.IGNORECASE,
    )
    if sinais_entrega:
        return True

    # Em páginas nas quais o cabeçalho não foi reconhecido pelo OCR,
    # a combinação NF + frete é suficiente para análise como POD.
    notas = _identificar_notas_fiscais(texto)
    fretes = _identificar_fretes(texto)
    return bool(notas and fretes)



def _extrair_segmento(
    texto: str,
    nome_arquivo: str,
    pagina: int,
    segmento_numero: int,
) -> tuple[list[dict], dict | None]:

    texto = _normalizar(texto)

    fretes = _identificar_fretes(texto)
    notas = _identificar_notas_fiscais(texto)
    serie = _identificar_serie(texto)
    data_documento = _identificar_data_documento(texto)
    dados_data_entrega = _identificar_data_entrega_detalhada(texto)
    data_entrega = dados_data_entrega["data_entrega"]

    comprovantes = []

    if not notas:
        return comprovantes, {
            "arquivo_origem": nome_arquivo,
            "pagina": pagina,
            "segmento": segmento_numero,
            "motivo": "nota_fiscal_nao_identificada",
            "fretes_encontrados": fretes,
        }

    # Só associa automaticamente quando existe um único frete.
    frete_unico = fretes[0] if len(fretes) == 1 else None

    for nota in notas:
        campos_revisao = []

        if not frete_unico:
            campos_revisao.append("numero_frete")

        if not serie:
            campos_revisao.append("serie")

        comprovantes.append({
            "arquivo_origem": nome_arquivo,
            "pagina": pagina,
            "segmento": segmento_numero,
            "numero_nf": nota,
            "serie": serie,
            "numero_frete": frete_unico,
            "data_documento": data_documento,
            "data_entrega": data_entrega,
            "data_entrega_texto_ocr": dados_data_entrega[
                "data_entrega_texto_ocr"
            ],
            "data_entrega_status": dados_data_entrega[
                "data_entrega_status"
            ],
            "recebedor": None,
            "documento_valido": None,
            "revisar_manualmente": bool(campos_revisao),
            "campos_revisao": campos_revisao,
        })

    return comprovantes, None


def extrair_comprovantes(
    texto: str,
    nome_arquivo: str,
    pagina: int,
) -> list[dict]:

    if not texto or not texto.strip():
        return []

    segmentos = _dividir_comprovantes(texto)
    comprovantes = []

    for indice, segmento in enumerate(segmentos, start=1):
        registros, _ = _extrair_segmento(
            segmento,
            nome_arquivo,
            pagina,
            indice,
        )

        comprovantes.extend(registros)

    return comprovantes


def _recuperar_nf(leitura, pendencias):
    """Só sugere NFs para imagens sem registros. Não vincula fretes por posição."""
    import os

    caminho = getattr(leitura, "file_path", None)
    if not caminho or Path(caminho).suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        return None
    if any(p.get("motivo") == "documento_de_transporte" for p in pendencias):
        return None
    if os.getenv("POD_RECUPERAR_NF", "1") != "1":
        return None

    dados = {"status": "sem_sugestao", "revisar_manualmente": True,
             "nfs_candidatas": [], "regioes": []}
    try:
        from services.receipt_recovery import ReceiptRecovery
        motor = ReceiptRecovery(language=os.getenv("POD_IDIOMA_RECUPERACAO", "eng"))
        leitura_extra = motor.recuperar(caminho)
        dados.update(leitura_extra.to_dict())
        numeros = []
        for regiao in leitura_extra.regioes:
            nf = regiao.sugestao_nf
            if (regiao.motivo == "leituras_concordantes"
                    and isinstance(nf, str) and re.fullmatch(r"[0-9]{9}", nf)
                    and nf != "000000000" and nf not in numeros):
                numeros.append(nf)
        if numeros:
            dados["status"] = "aguardando_conferencia"
            dados["nfs_candidatas"] = numeros
    except Exception as exc:
        # Falha da leitura auxiliar não invalida o diagnóstico do OCR principal.
        dados.update(status="erro", tipo_erro=type(exc).__name__, erro=str(exc)[:300])
    return dados


def extrair_do_resultado_documento(resultado) -> dict:
    comprovantes = []
    pendencias = []

    for pagina in resultado.page_results:
        segmentos = _dividir_comprovantes(pagina["text"])

        for indice, segmento in enumerate(segmentos, start=1):

            if not _eh_comprovante(segmento):
                eh_cte = bool(re.search(
                    r"CONHECIMENTO\s+DE\s+TRANSPORTE"
                    r"|DOCUMENTO\s+AUXILIAR\s+DO\s+CONHECIMENTO"
                    r"|\bCT-?E\b",
                    segmento,
                    re.IGNORECASE,
                ))

                pendencias.append({
                    "arquivo_origem": resultado.filename,
                    "pagina": pagina["page"],
                    "segmento": indice,
                    "motivo": (
                        "documento_de_transporte"
                        if eh_cte
                        else "sinais_de_comprovante_insuficientes"
                    ),
                    "fretes_encontrados": _identificar_fretes(segmento),
                })

                continue

            registros, pendencia = _extrair_segmento(
                segmento,
                resultado.filename,
                pagina["page"],
                indice,
            )

            comprovantes.extend(registros)

            if pendencia:
                pendencias.append(pendencia)

    dados = {
        "arquivo": resultado.filename,
        "quantidade_comprovantes": len(comprovantes),
        "quantidade_pendencias": len(pendencias),
        "comprovantes": comprovantes,
        "pendencias": pendencias,
    }
    if not comprovantes:
        recuperacao = _recuperar_nf(resultado, pendencias)
        if recuperacao is not None:
            dados["recuperacao_nf"] = recuperacao
    return dados


def salvar_resultado_json(
    resultado: dict,
    diretorio: str | Path = "output/extracted",
) -> Path:

    diretorio = Path(diretorio)
    diretorio.mkdir(parents=True, exist_ok=True)

    nome = Path(resultado["arquivo"]).stem
    caminho = diretorio / f"{nome}.json"

    caminho.write_text(
        json.dumps(
            resultado,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )

    return caminho
