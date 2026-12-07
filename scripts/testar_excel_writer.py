
from __future__ import annotations

import argparse
import json
import sys

from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from config import POD_EXCEL_PATH
from services.excel_writer import ExcelWriter
from services.document_validator import (
    validar_resultado_documento,
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--entrada",
        default="output/reprocessed",
        help="Pasta com os JSONs extraídos pelo OCR",
    )

    parser.add_argument(
        "--excel",
        default=str(POD_EXCEL_PATH),
        help="Caminho da planilha de teste",
    )

    parser.add_argument(
        "--limite",
        type=int,
        default=0,
        help="Quantidade máxima de JSONs. Zero = todos.",
    )

    args = parser.parse_args()

    entrada = Path(args.entrada)
    caminho_excel = Path(args.excel)

    if not entrada.is_dir():
        print(f"Pasta não encontrada: {entrada}")
        return 1

    if not caminho_excel.is_file():
        print(f"Planilha não encontrada: {caminho_excel}")
        return 1

    if caminho_excel.name.casefold() != "controle_teste.xlsx":
        print("Por segurança, utilize Controle_teste.xlsx.")
        return 1

    arquivos = sorted(entrada.rglob("*.json"))

    if args.limite > 0:
        arquivos = arquivos[:args.limite]

    writer = ExcelWriter(
        caminho_excel=caminho_excel,
    )

    totais = {
        "arquivos": len(arquivos),
        "processados": 0,
        "inseridos": 0,
        "duplicados": 0,
        "ignorados": 0,
        "erros": 0,
    }

    for indice, arquivo in enumerate(arquivos, start=1):

        print(
            f"\n[{indice}/{len(arquivos)}] "
            f"Processando: {arquivo.name}"
        )

        try:
            with arquivo.open(
                "r",
                encoding="utf-8",
            ) as f:
                resultado = json.load(f)

            if "comprovantes" not in resultado:
                print("JSON sem comprovantes. Ignorado.")
                totais["ignorados"] += 1
                continue

            resultado = validar_resultado_documento(
                resultado
            )

            # Data simulada exclusivamente para o teste.
            metadados = resultado.setdefault(
                "metadados_email", {}
            )

            if not metadados.get("data_recebimento"):
                metadados["data_recebimento"] = (
                    datetime.now().astimezone().isoformat()
                )

            # Link provisório para testar a escrita.
            # Aponta para o JSON, não para o comprovante.
            link = arquivo.resolve().as_uri()

            retorno = writer.registrar_resultado(
                resultado,
                link_comprovante=link,
            )

            totais["processados"] += 1

            for campo in (
                "inseridos",
                "duplicados",
                "ignorados",
            ):
                totais[campo] += retorno[campo]

            print(f"Inseridos: {retorno['inseridos']}")
            print(f"Duplicados: {retorno['duplicados']}")
            print(f"Ignorados: {retorno['ignorados']}")

        except Exception as exc:
            totais["erros"] += 1
            print(f"ERRO: {exc}")

    print("\n========== RESULTADO ==========")

    for campo, valor in totais.items():
        print(f"{campo.capitalize()}: {valor}")

    print(f"\nPlanilha: {caminho_excel.resolve()}")

    return 1 if totais["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
