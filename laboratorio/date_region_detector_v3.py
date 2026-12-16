
from __future__ import annotations

from laboratorio.date_region_detector import (
    DateRegionDetector,
)


class DateRegionDetectorV3(DateRegionDetector):

    @staticmethod
    def _alinhadas(a: dict, b: dict) -> bool:

        centro_a = a["y"] + a["h"] / 2
        centro_b = b["y"] + b["h"] / 2

        altura = max(a["h"], b["h"], 1)

        return abs(centro_a - centro_b) <= altura * 1.2

    @staticmethod
    def _direita(origem: dict, candidata: dict) -> float:

        return candidata["x"] - (
            origem["x"] + origem["w"]
        )

    def _localizar_canhotos(
        self,
        palavras: list[dict],
    ) -> list[dict]:

        deteccoes = []

        for data in palavras:

            if data["normalized"] != "DATA":
                continue

            h = max(data["h"], 1)

            candidatas = [
                item
                for item in palavras
                if item["normalized"] == "RECEBIMENTO"
                and self._alinhadas(data, item)
                and -h <= self._direita(data, item) <= h * 12
            ]

            if not candidatas:
                continue

            recebimento = min(
                candidatas,
                key=lambda item: abs(
                    self._direita(data, item)
                ),
            )

            fim_rotulo = (
                recebimento["x"] + recebimento["w"]
            )

            limites = [
                item["x"]
                for item in palavras
                if item["normalized"] in {
                    "IDENTIFICACAO",
                    "ASSINATURA",
                    "FRETE",
                }
                and self._alinhadas(data, item)
                and item["x"] > fim_rotulo
            ]

            deteccoes.append({
                "model": "data_de_recebimento",
                "anchor": "DATA DE RECEBIMENTO",
                "word": data,
                "label_end": fim_rotulo,
                "right_limit": min(limites) if limites else None,
                "confidence": min(
                    data["confidence"],
                    recebimento["confidence"],
                ),
            })

        return deteccoes

    def _localizar_comprovantes(
        self,
        palavras: list[dict],
    ) -> list[dict]:

        deteccoes = []

        for local in palavras:

            if local["normalized"] != "LOCAL":
                continue

            h = max(local["h"], 1)

            entregas = [
                item
                for item in palavras
                if item["normalized"] == "ENTREGA"
                and self._alinhadas(local, item)
                and -h <= self._direita(local, item) <= h * 12
            ]

            if not entregas:
                continue

            entrega = min(
                entregas,
                key=lambda item: abs(
                    self._direita(local, item)
                ),
            )

            datas = []

            for data in palavras:

                if data["normalized"] != "DATA":
                    continue

                if not self._alinhadas(local, data):
                    continue

                distancia = self._direita(
                    entrega, data
                )

                if not 0 <= distancia <= h * 80:
                    continue

                texto_linha = self._texto_da_linha(
                    data, palavras
                )

                if any(
                    termo in texto_linha
                    for termo in (
                        "PREVISTA",
                        "FRETE",
                        "EMISSAO",
                        "RECEBIMENTO",
                    )
                ):
                    continue

                datas.append(data)

            if not datas:
                continue

            data = min(
                datas,
                key=lambda item: (
                    abs(item["y"] - local["y"])
                    + self._direita(entrega, item) * 0.05
                ),
            )

            deteccoes.append({
                "model": "local_de_entrega",
                "anchor": "LOCAL DE ENTREGA / DATA",
                "word": data,
                "confidence": min(
                    local["confidence"],
                    entrega["confidence"],
                    data["confidence"],
                ),
            })

        return deteccoes

    def _encontrar_data_recebimento(
        self,
        palavras: list[dict],
    ) -> list[dict]:

        deteccoes = (
            self._localizar_canhotos(palavras)
            + self._localizar_comprovantes(palavras)
        )

        return self._remover_duplicidades(
            deteccoes
        )

    def _criar_bbox(
        self,
        deteccao: dict,
        image_size: tuple[int, int],
    ) -> tuple[int, int, int, int]:

        largura, altura = image_size

        palavra = deteccao["word"]

        x = palavra["x"]
        y = palavra["y"]
        w = palavra["w"]
        h = max(palavra["h"], 1)

        if deteccao["model"] == "data_de_recebimento":

            x0 = x - h * 0.5
            y0 = y + h * 0.7

            x1 = max(
                x + h * 22,
                deteccao.get("label_end", x + w) + h * 2,
            )

            limite = deteccao.get("right_limit")

            if limite is not None:
                x1 = min(
                    x1,
                    limite - h * 0.5,
                )

            y1 = y + h * 5

        else:

            x0 = x + w - h * 0.1
            y0 = y - h * 1.2

            x1 = x + w + h * 19
            y1 = y + h * 1.8

        return (
            max(0, int(x0)),
            max(0, int(y0)),
            min(largura, int(x1)),
            min(altura, int(y1)),
        )
