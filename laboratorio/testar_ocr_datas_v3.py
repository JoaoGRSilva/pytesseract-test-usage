from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path

import pymupdf as fitz

# Adiciona a raiz do projeto ao caminho de importação.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from laboratorio.date_region_detector_v3 import (
    DateRegionDetectorV3 as DateRegionDetector,
)


EXTENSOES_SUPORTADAS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def _identificador(caminho: Path) -> str:
    """Gera um identificador estável para evitar colisões entre arquivos."""
    return hashlib.sha256(
        str(caminho.resolve()).encode("utf-8")
    ).hexdigest()[:10]


def _serializar_deteccao(deteccao) -> dict:
    if is_dataclass(deteccao):
        return asdict(deteccao)

    return {
        "found": getattr(deteccao, "found", False),
        "model": getattr(deteccao, "model", None),
        "anchor": getattr(deteccao, "anchor", None),
        "bbox": getattr(deteccao, "bbox", None),
        "crop_path": getattr(deteccao, "crop_path", None),
        "confidence": getattr(deteccao, "confidence", None),
        "reason": getattr(deteccao, "reason", None),
    }


def _analisar_imagem(
    imagem_path: Path,
    arquivo_origem: Path,
    pagina: int | None,
    detector: DateRegionDetector,
) -> dict:
    deteccoes = detector.detectar(imagem_path)

    return {
        "arquivo": str(arquivo_origem),
        "pagina": pagina,
        "imagem_analisada": str(imagem_path),
        "deteccoes": [
            _serializar_deteccao(item)
            for item in deteccoes
        ],
        "total_regioes_encontradas": sum(
            1 for item in deteccoes
            if getattr(item, "found", False)
        ),
    }


def _processar_pdf(
    arquivo: Path,
    detector: DateRegionDetector,
    pasta_temporaria: Path,
    identificador: str,
    dpi: int,
) -> list[dict]:
    resultados = []

    with fitz.open(arquivo) as documento:
        for indice, pagina in enumerate(documento):
            numero_pagina = indice + 1

            pix = pagina.get_pixmap(
                matrix=fitz.Matrix(dpi / 72, dpi / 72),
                alpha=False,
            )

            imagem_path = (
                pasta_temporaria
                / f"{identificador}_pagina_{numero_pagina:03d}.png"
            )

            pix.save(str(imagem_path))

            resultados.append(
                _analisar_imagem(
                    imagem_path=imagem_path,
                    arquivo_origem=arquivo,
                    pagina=numero_pagina,
                    detector=detector,
                )
            )

    return resultados


def _processar_imagem(
    arquivo: Path,
    detector: DateRegionDetector,
    pasta_temporaria: Path,
    identificador: str,
) -> list[dict]:
    imagem_path = (
        pasta_temporaria
        / f"{identificador}_{arquivo.stem}{arquivo.suffix.lower()}"
    )

    shutil.copy2(arquivo, imagem_path)

    return [
        _analisar_imagem(
            imagem_path=imagem_path,
            arquivo_origem=arquivo,
            pagina=1,
            detector=detector,
        )
    ]


def testar_arquivos(
    pasta_entrada: Path,
    pasta_saida: Path,
    dpi: int = 300,
) -> dict:
    if not pasta_entrada.exists():
        raise FileNotFoundError(
            f"Pasta de entrada não encontrada: {pasta_entrada}"
        )

    if not pasta_entrada.is_dir():
        raise NotADirectoryError(
            f"A entrada precisa ser uma pasta: {pasta_entrada}"
        )

    pasta_saida.mkdir(parents=True, exist_ok=True)

    pasta_temporaria = pasta_saida / "_entrada_detector"
    pasta_temporaria.mkdir(parents=True, exist_ok=True)

    detector = DateRegionDetector(
        output_dir=str(pasta_saida)
    )

    arquivos = sorted(
        arquivo
        for arquivo in pasta_entrada.rglob("*")
        if arquivo.is_file()
        and arquivo.suffix.lower() in EXTENSOES_SUPORTADAS
    )

    relatorio = {
        "data_execucao": datetime.now().isoformat(timespec="seconds"),
        "pasta_entrada": str(pasta_entrada.resolve()),
        "dpi_pdf": dpi,
        "total_arquivos": len(arquivos),
        "total_paginas_analisadas": 0,
        "total_paginas_com_regiao": 0,
        "total_regioes_encontradas": 0,
        "total_erros": 0,
        "resultados": [],
        "erros": [],
    }

    for indice, arquivo in enumerate(arquivos, start=1):
        identificador = _identificador(arquivo)

        print(
            f"[{indice}/{len(arquivos)}] Analisando: {arquivo.name}"
        )

        try:
            if arquivo.suffix.lower() == ".pdf":
                resultados = _processar_pdf(
                    arquivo=arquivo,
                    detector=detector,
                    pasta_temporaria=pasta_temporaria,
                    identificador=identificador,
                    dpi=dpi,
                )
            else:
                resultados = _processar_imagem(
                    arquivo=arquivo,
                    detector=detector,
                    pasta_temporaria=pasta_temporaria,
                    identificador=identificador,
                )

            relatorio["resultados"].extend(resultados)

        except Exception as erro:
            relatorio["total_erros"] += 1
            relatorio["erros"].append({
                "arquivo": str(arquivo),
                "erro": str(erro),
                "tipo_erro": type(erro).__name__,
            })

            print(f"  ERRO: {erro}")

    relatorio["total_paginas_analisadas"] = len(
        relatorio["resultados"]
    )

    relatorio["total_paginas_com_regiao"] = sum(
        1
        for resultado in relatorio["resultados"]
        if resultado["total_regioes_encontradas"] > 0
    )

    relatorio["total_regioes_encontradas"] = sum(
        resultado["total_regioes_encontradas"]
        for resultado in relatorio["resultados"]
    )

    caminho_relatorio = pasta_saida / "relatorio_ocr_datas.json"

    caminho_relatorio.write_text(
        json.dumps(
            relatorio,
            ensure_ascii=False,
            indent=4,
            default=str,
        ),
        encoding="utf-8",
    )

    return relatorio


def main():
    parser = argparse.ArgumentParser(
        description="Testa a localização de regiões de datas em comprovantes."
    )

    parser.add_argument(
        "--entrada",
        required=True,
        help="Pasta com PDFs e imagens dos comprovantes.",
    )

    parser.add_argument(
        "--saida",
        default="output/date_regions_v3",
        help="Pasta onde serão salvos os recortes e o relatório.",
    )

    parser.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="Resolução usada para renderizar PDFs.",
    )

    args = parser.parse_args()

    relatorio = testar_arquivos(
        pasta_entrada=Path(args.entrada),
        pasta_saida=Path(args.saida),
        dpi=args.dpi,
    )

    print("\n========== RESULTADO ==========")
    print(f"Arquivos: {relatorio['total_arquivos']}")
    print(f"Páginas analisadas: {relatorio['total_paginas_analisadas']}")
    print(f"Páginas com região encontrada: {relatorio['total_paginas_com_regiao']}")
    print(f"Regiões encontradas: {relatorio['total_regioes_encontradas']}")
    print(f"Erros: {relatorio['total_erros']}")
    print(f"Relatório: {args.saida}/relatorio_ocr_datas.json")


if __name__ == "__main__":
    main()
