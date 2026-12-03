
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.document_reader import DocumentReader
from services.document_validator import validar_resultado_documento
from services.proof_extractor import extrair_do_resultado_documento


EXTENSOES_SUPORTADAS = {".pdf", ".png", ".jpg", ".jpeg"}


def salvar_json(resultado: dict, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)

    destino.write_text(
        json.dumps(
            resultado,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )


def processar_amostras(
    entrada: Path,
    saida: Path,
) -> None:
    documentos = sorted(
        arquivo
        for arquivo in entrada.iterdir()
        if arquivo.is_file()
        and arquivo.suffix.lower() in EXTENSOES_SUPORTADAS
    )

    if not documentos:
        print(f"Nenhum documento encontrado em: {entrada}")
        return

    leitor = DocumentReader(
        render_dir=ROOT / "output" / "rendered",
        ocr_enabled=True,
        ocr_language="por",
        render_dpi=300,
        ocr_text_dir=ROOT / "output" / "ocr",
    )

    saida.mkdir(parents=True, exist_ok=True)

    sucessos = 0
    erros = 0
    total_comprovantes = 0
    total_pendencias = 0

    print(f"Documentos encontrados: {len(documentos)}")
    print("-" * 70)

    for indice, documento in enumerate(documentos, start=1):
        print(
            f"[{indice}/{len(documentos)}] "
            f"Processando: {documento.name}"
        )

        try:
            # 1. Executa leitura e OCR novamente.
            leitura = leitor.read(documento)

            # 2. Executa a extração com o código atualizado.
            resultado = extrair_do_resultado_documento(leitura)

            # 3. Valida os campos uma única vez.
            resultado = validar_resultado_documento(resultado)

            # 4. Acrescenta informações de rastreabilidade.
            resultado["arquivo"] = documento.name
            resultado["sha256"] = leitura.sha256
            resultado["confianca_ocr_media"] = leitura.mean_confidence
            resultado["quantidade_paginas"] = leitura.page_count
            resultado["ocr_text_path"] = leitura.ocr_text_path

            # 5. Salva em uma pasta separada dos resultados anteriores.
            destino = saida / f"{documento.stem}.json"
            salvar_json(resultado, destino)

            quantidade = resultado.get("quantidade_comprovantes", 0)
            pendencias = resultado.get("quantidade_pendencias", 0)

            sucessos += 1
            total_comprovantes += quantidade
            total_pendencias += pendencias

            print(
                f"  OK | Comprovantes: {quantidade} "
                f"| Pendências: {pendencias}"
            )
            print(f"  JSON: {destino}")

        except Exception as exc:
            erros += 1
            print(f"  ERRO: {exc}")

    print("\n" + "=" * 70)
    print("RESUMO DO REPROCESSAMENTO")
    print("=" * 70)
    print(f"Documentos encontrados: {len(documentos)}")
    print(f"Processados com sucesso: {sucessos}")
    print(f"Erros: {erros}")
    print(f"Comprovantes identificados: {total_comprovantes}")
    print(f"Pendências identificadas: {total_pendencias}")
    print(f"Resultados salvos em: {saida}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reprocessa documentos POD usando OCR e extrator atualizados."
    )

    parser.add_argument(
        "--entrada",
        type=Path,
        default=ROOT / "input",
        help="Pasta com os documentos originais.",
    )

    parser.add_argument(
        "--saida",
        type=Path,
        default=ROOT / "output" / "reprocessed",
        help="Pasta para salvar os novos JSONs.",
    )

    args = parser.parse_args()

    entrada = args.entrada.resolve()
    saida = args.saida.resolve()

    if not entrada.exists() or not entrada.is_dir():
        print(f"Pasta de entrada não encontrada: {entrada}")
        return

    if entrada == saida or entrada in saida.parents:
        print("A pasta de saída não pode ser a pasta de entrada.")
        return

    processar_amostras(entrada, saida)


if __name__ == "__main__":
    main()
