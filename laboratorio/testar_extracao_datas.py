
from __future__ import annotations

import argparse
import json
import sys
import time

from pathlib import Path

import cv2
import pytesseract

from PIL import Image


BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))

from laboratorio.image_processor import ImageProcessor
from services.ocr_engine import OCREngine


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--entrada",
        default="output/date_regions_v2",
    )

    parser.add_argument(
        "--saida",
        default="output/date_experiments",
    )

    parser.add_argument(
        "--limite",
        type=int,
        default=0,
    )

    args = parser.parse_args()

    entrada = Path(args.entrada)
    saida = Path(args.saida)

    saida.mkdir(parents=True, exist_ok=True)

    cv2.setNumThreads(1)

    processor = ImageProcessor()

    ocr = OCREngine(language="por")
    ocr._configure()

    # Somente recortes, sem documentos inteiros.
    arquivos = sorted(
        entrada.glob("*_data_*.png")
    )

    if args.limite > 0:
        arquivos = arquivos[:args.limite]

    if not arquivos:
        print("Nenhum recorte encontrado.")
        return 1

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

        pasta = saida / arquivo.stem
        pasta.mkdir(parents=True, exist_ok=True)

        variacoes = processor.gerar_variacoes(
            arquivo
        )

        registro = {
            "arquivo": arquivo.name,
            "resultados": [],
        }

        for nome, imagem in variacoes.items():

            caminho = pasta / f"{nome}.png"

            pil_image = Image.fromarray(imagem)

            pil_image.save(caminho)

            for psm in (6, 7, 11):

                config = (
                    f"--oem 3 --psm {psm} "
                    "-c tessedit_char_whitelist=0123456789/.,-"
                )

                try:
                    texto = pytesseract.image_to_string(
                        pil_image,
                        lang="por",
                        config=config,
                        timeout=15,
                    ).strip()

                    registro["resultados"].append({
                        "tratamento": nome,
                        "psm": psm,
                        "texto": texto,
                        "imagem": str(caminho),
                    })

                    print(
                        f"  {nome:16} "
                        f"PSM {psm:2}: {texto!r}"
                    )

                except Exception as exc:

                    registro["resultados"].append({
                        "tratamento": nome,
                        "psm": psm,
                        "erro": str(exc),
                    })

        resultados.append(registro)

    relatorio = {
        "total_recortes": len(arquivos),
        "tempo_total_segundos": round(
            time.perf_counter() - inicio,
            2,
        ),
        "resultados": resultados,
    }

    caminho_relatorio = (
        saida / "relatorio_extracao_datas.json"
    )

    caminho_relatorio.write_text(
        json.dumps(
            relatorio,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )

    print("\n========== RESULTADO ==========")
    print(f"Recortes: {len(arquivos)}")
    print(
        f"Tempo total: "
        f"{relatorio['tempo_total_segundos']}s"
    )
    print(f"Relatório: {caminho_relatorio}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
