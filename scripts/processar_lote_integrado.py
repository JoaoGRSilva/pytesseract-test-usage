from __future__ import annotations

import argparse
import json
import sys

from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from repositories.processing_repository import ProcessingRepository
from services.excel_writer import ExcelWriter
from services.pod_integration import PODIntegration
from services.pod_processor import PODProcessor


def main():
    parser = argparse.ArgumentParser(
        description="Processamento POD com histórico e Excel."
    )

    parser.add_argument(
        "documento",
        nargs="?",
        help="Arquivo específico para processar ou retomar.",
    )

    args = parser.parse_args()

    processador = PODProcessor(
        integracao=PODIntegration(
            ProcessingRepository(),
            ExcelWriter(),
        )
    )

    resultados = (
        [processador.processar_documento(args.documento)]
        if args.documento
        else processador.processar_lote()
    )

    print(
        json.dumps(
            resultados,
            ensure_ascii=False,
            indent=4,
        )
    )

    if any(
        not item.get("sucesso")
        for item in resultados
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()