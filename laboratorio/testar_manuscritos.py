
from __future__ import annotations

import argparse
import json
import sys
import time

from pathlib import Path
from datetime import datetime


BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))

from laboratorio.handwriting_engine import (
    HandwritingEngine,
)

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--entrada",
        default="output/date_regions",
    )

    parser.add_argument(
        "--saida",
        default="output/handwriting",
    )

    parser.add_argument(
        "--limite",
        type=int,
        default=0,
    )

    args = parser.parse_args()

    entrada = Path(args.entrada)
    saida = Path(args.saida)

    saida.mkdir(
        parents=True,
        exist_ok=True,
    )

    extensoes = {
        ".png",
        ".jpg",
        ".jpeg",
    }

    arquivos = sorted(
        arquivo
        for arquivo in entrada.rglob("*")
        if arquivo.is_file()
        and arquivo.suffix.lower() in extensoes
    )

    if args.limite > 0:
        arquivos = arquivos[:args.limite]

    if not arquivos:
        print("Nenhuma imagem encontrada.")
        return 1

    print(
        f"Imagens encontradas: {len(arquivos)}"
    )

    engine = HandwritingEngine()

    resultados = []
    inicio = time.perf_counter()

    for indice, arquivo in enumerate(
        arquivos,
        start=1,
    ):

        print(
            f"\n[{indice}/{len(arquivos)}] "
            f"{arquivo.name}"
        )

        try:

            leitura = engine.reconhecer(arquivo)

            registro = {
                "arquivo": str(arquivo),
                "texto_manuscrito": leitura.text,
                "tempo_segundos": (
                    leitura.processing_time
                ),
                "modelo": leitura.model,
                "sucesso": True,
            }

            print(f"Texto: {leitura.text!r}")

            print(
                f"Tempo: "
                f"{leitura.processing_time}s"
            )

        except Exception as exc:

            registro = {
                "arquivo": str(arquivo),
                "sucesso": False,
                "erro": str(exc),
            }

            print(f"ERRO: {exc}")

        resultados.append(registro)

    sucessos = sum(
        1
        for item in resultados
        if item["sucesso"]
    )

    relatorio = {
        "executado_em": (
            datetime.now().isoformat()
        ),
        "total_imagens": len(arquivos),
        "sucessos": sucessos,
        "erros": len(arquivos) - sucessos,
        "tempo_total_segundos": round(
            time.perf_counter() - inicio,
            2,
        ),
        "resultados": resultados,
    }

    caminho_saida = (
        saida / "relatorio_manuscritos.json"
    )

    caminho_saida.write_text(
        json.dumps(
            relatorio,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )

    print("\n========== RESULTADO ==========")

    print(f"Imagens: {len(arquivos)}")
    print(f"Sucessos: {sucessos}")
    print(f"Erros: {relatorio['erros']}")

    print(
        f"Tempo total: "
        f"{relatorio['tempo_total_segundos']}s"
    )

    print(f"Relatório: {caminho_saida}")

    return 1 if relatorio["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
