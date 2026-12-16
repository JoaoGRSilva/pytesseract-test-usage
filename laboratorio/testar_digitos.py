
from __future__ import annotations

import json
import os
import sys
import time

from datetime import date
from pathlib import Path, PureWindowsPath

os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import cv2
import numpy as np

from PIL import Image, ImageDraw


BASE = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE))

from laboratorio.digit_recognizer import DigitRecognizer
from laboratorio.date_digit_segmenter import (
    DateDigitSegmenter,
)


def interpretar_data(texto):

    if len(texto) != 8 or not texto.isdigit():
        return None

    try:

        return date(
            int(texto[4:8]),
            int(texto[2:4]),
            int(texto[0:2]),
        ).isoformat()

    except ValueError:
        return None


def main():

    cv2.setNumThreads(1)

    inicio = time.perf_counter()

    entrada = BASE / "output" / "date_benchmark"

    saida = BASE / "output" / "digit_benchmark"

    saida.mkdir(
        parents=True,
        exist_ok=True,
    )

    relatorio_anterior = json.loads(
        (entrada / "relatorio.json").read_text(
            encoding="utf-8"
        )
    )

    reconhecedor = DigitRecognizer(
        amostras_por_digito=500
    )

    reconhecedor.treinar()

    avaliacao_mnist = reconhecedor.avaliar_mnist(
        quantidade=200
    )

    print("\n===== TESTE MNIST =====")

    print(json.dumps(
        avaliacao_mnist,
        indent=4,
    ))

    segmentador = DateDigitSegmenter()

    resultados = []

    for item in relatorio_anterior["resultados"]:

        pagina = item["pagina"]
        data_real = item["data_real"]

        registro = {
            "arquivo": item["arquivo"],
            "pagina": pagina,
            "data_real": data_real,
            "data_reconhecida": None,
            "status": "erro",
        }

        print(f"\n===== PAGINA {pagina} =====")

        try:

            regiao = item["regioes"].get(
                "superior"
            )

            if not regiao:
                registro["status"] = "sem_regiao"
                resultados.append(registro)
                continue

            nome = PureWindowsPath(
                regiao["imagem"]
            ).name

            caminho = entrada / nome

            pasta = saida / caminho.stem

            pasta.mkdir(
                parents=True,
                exist_ok=True,
            )

            with Image.open(caminho) as imagem:

                rgb = np.array(
                    imagem.convert("RGB")
                )

            segmentos = segmentador.segmentar(
                rgb
            )

            mascara = segmentos["mascara"]

            Image.fromarray(
                255 - mascara
            ).save(pasta / "mascara.png")

            visual = Image.fromarray(
                255 - mascara
            ).convert("RGB")

            desenho = ImageDraw.Draw(visual)

            for corte in segmentos["cortes"]:

                desenho.line(
                    (
                        corte, 0,
                        corte, visual.height - 1,
                    ),
                    fill="red",
                    width=2,
                )

            visual.save(
                pasta / "segmentacao.png"
            )

            leituras = []

            for indice, digito in enumerate(
                segmentos["digitos"],
                start=1,
            ):

                normalizado = (
                    reconhecedor.normalizar(
                        digito
                    )
                )

                Image.fromarray(
                    255 - normalizado
                ).resize(
                    (112, 112)
                ).save(
                    pasta / f"digito_{indice:02d}.png"
                )

                leitura = reconhecedor.reconhecer(
                    digito
                )

                leituras.append(leitura)

            texto = "".join(
                leitura["digito"]
                for leitura in leituras
            )

            data_reconhecida = interpretar_data(
                texto
            )

            registro["texto_bruto"] = texto

            registro["digitos"] = leituras

            registro["data_reconhecida"] = (
                data_reconhecida
            )

            if data_reconhecida is None:

                registro["status"] = "data_invalida"

            elif data_reconhecida == data_real:

                registro["status"] = "correto"

            else:

                registro["status"] = "incorreto"

            print(f"Numeros: {texto}")
            print(f"Data real: {data_real}")
            print(f"Reconhecida: {data_reconhecida}")
            print(f"Status: {registro['status']}")

        except Exception as exc:

            registro["erro"] = str(exc)

            print(f"ERRO: {exc}")

        resultados.append(registro)

    total = len(resultados)

    resumo = {
        "total": total,
        "correto": sum(
            r["status"] == "correto"
            for r in resultados
        ),
        "incorreto": sum(
            r["status"] == "incorreto"
            for r in resultados
        ),
        "data_invalida": sum(
            r["status"] == "data_invalida"
            for r in resultados
        ),
        "sem_regiao": sum(
            r["status"] == "sem_regiao"
            for r in resultados
        ),
        "erro": sum(
            r["status"] == "erro"
            for r in resultados
        ),
    }

    resumo["acuracia_datas"] = round(
        resumo["correto"] / max(total, 1) * 100,
        2,
    )

    resumo["tempo_segundos"] = round(
        time.perf_counter() - inicio,
        2,
    )

    relatorio = {
        "avaliacao_mnist": avaliacao_mnist,
        "resumo": resumo,
        "resultados": resultados,
    }

    (saida / "relatorio.json").write_text(
        json.dumps(
            relatorio,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )

    print("\n========== RESULTADO ==========")

    print(json.dumps(
        resumo,
        indent=4,
    ))


if __name__ == "__main__":
    main()
