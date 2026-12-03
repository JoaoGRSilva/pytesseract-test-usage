
from __future__ import annotations

import json
import re
from pathlib import Path


def _normalizar(texto: str) -> str:
    """Normaliza espaços sem eliminar as quebras de linha."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", texto).strip()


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
    """Evita confundir documentos de transporte com comprovantes."""

    sinais_entrega = re.search(
        r"COMPROVANTE\s+DE\s+ENTREGA"
        r"|DADOS\s+DA\s+ENTREGA"
        r"|TER\s+RECEBIDO\s+NESTA",
        texto,
        re.IGNORECASE,
    )

    if sinais_entrega:
        return True

    if re.search(
        r"CONHECIMENTO\s+DE\s+TRANSPORTE"
        r"|DOCUMENTO\s+AUXILIAR\s+DO\s+CONHECIMENTO"
        r"|\bCT-?E\b",
        texto,
        re.IGNORECASE,
    ):
        return False

    notas = _identificar_notas_fiscais(texto)
    fretes = _identificar_fretes(texto)

    if notas and fretes:
        return True

    if (
        re.search(r"ASSINATURA\s+DO\s+RECEBEDOR", texto, re.IGNORECASE)
        and notas
        and fretes
    ):
        return True

    return False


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

        campos_revisao.extend([
            "data_entrega",
            "recebedor",
        ])

        comprovantes.append({
            "arquivo_origem": nome_arquivo,
            "pagina": pagina,
            "segmento": segmento_numero,
            "numero_nf": nota,
            "serie": serie,
            "numero_frete": frete_unico,
            "data_documento": data_documento,
            "data_entrega": None,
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

    return {
        "arquivo": resultado.filename,
        "quantidade_comprovantes": len(comprovantes),
        "quantidade_pendencias": len(pendencias),
        "comprovantes": comprovantes,
        "pendencias": pendencias,
    }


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
