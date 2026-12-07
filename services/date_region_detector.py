
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pytesseract
from PIL import Image
from pytesseract import Output, TesseractError
from PIL import Image, ImageOps
from services.ocr_engine import OCREngine, OCREngineError


@dataclass
class DateRegionDetection:
    found: bool
    model: str | None
    anchor: str | None
    bbox: tuple[int, int, int, int] | None
    crop_path: str | None
    confidence: float
    reason: str


class DateRegionDetector:
    """
    Localiza regiões candidatas à data de recebimento.

    Não identifica nem valida a data. Apenas localiza e recorta
    a região para uma etapa posterior de OCR especializado.
    """

    EXTENSIONS = {".png", ".jpg", ".jpeg"}

    def __init__(
        self,
        ocr: OCREngine | None = None,
        output_dir: str | Path = "output/date_regions",
        psm: int = 11,
        crop_width_ratio: float = 0.30,
        crop_height_ratio: float = 0.12,
    ):
        self.ocr = ocr or OCREngine(language="por")
        self.output_dir = Path(output_dir)
        self.psm = psm
        self.crop_width_ratio = crop_width_ratio
        self.crop_height_ratio = crop_height_ratio

    @staticmethod
    def _normalizar(texto: str) -> str:
        texto = unicodedata.normalize("NFKD", texto)
        texto = "".join(
            char for char in texto
            if not unicodedata.combining(char)
        )
        return re.sub(r"[^A-Z0-9]", "", texto.upper())


    def _obter_palavras(
        self,
        image: Image.Image,
        preprocessar: bool = True,
    ) -> list[dict]:
        self.ocr._configure()

        prepared = (
            self.ocr.preprocess(image)
            if preprocessar
            else image
        )

        # Comprovantes muito horizontais precisam de mais resolução
        # para que o Tesseract consiga reconhecer os rótulos.
        fator_escala = 1.0

        proporcao = (
            prepared.width / max(prepared.height, 1)
        )

        if proporcao >= 3.5 and prepared.height < 500:
            fator_escala = 3.0

            nova_largura = int(
                prepared.width * fator_escala
            )
            nova_altura = int(
                prepared.height * fator_escala
            )

            prepared = prepared.resize(
                (nova_largura, nova_altura),
                Image.Resampling.LANCZOS,
            )

        try:
            data = pytesseract.image_to_data(
                prepared,
                lang=self.ocr.language,
                config=f"--oem 3 --psm {self.psm}",
                output_type=Output.DICT,
            )
        except TesseractError as exc:
            raise OCREngineError(
                f"Erro ao localizar campos do documento: {exc}"
            ) from exc

        palavras = []

        for i, texto in enumerate(data["text"]):
            texto = texto.strip()

            if not texto:
                continue

            try:
                confianca = float(data["conf"][i])
            except (TypeError, ValueError):
                confianca = -1

            # Converte as coordenadas para a imagem original.
            palavras.append({
                "text": texto,
                "normalized": self._normalizar(texto),
                "x": round(int(data["left"][i]) / fator_escala),
                "y": round(int(data["top"][i]) / fator_escala),
                "w": round(int(data["width"][i]) / fator_escala),
                "h": max(
                    1,
                    round(int(data["height"][i]) / fator_escala),
                ),
                "confidence": confianca,
                "block": int(data["block_num"][i]),
                "paragraph": int(data["par_num"][i]),
                "line": int(data["line_num"][i]),
            })

        return palavras


    @staticmethod
    def _mesma_linha(a: dict, b: dict) -> bool:
        return (
            a["block"],
            a["paragraph"],
            a["line"],
        ) == (
            b["block"],
            b["paragraph"],
            b["line"],
        )

    @staticmethod
    def _texto_da_linha(
        palavra: dict,
        palavras: list[dict],
    ) -> str:
        itens = [
            item for item in palavras
            if DateRegionDetector._mesma_linha(
                palavra,
                item,
            )
        ]

        itens.sort(key=lambda item: item["x"])

        return "".join(
            item["normalized"] for item in itens
        )

    @staticmethod
    def _centro(palavra: dict) -> tuple[float, float]:
        return (
            palavra["x"] + palavra["w"] / 2,
            palavra["y"] + palavra["h"] / 2,
        )

    @staticmethod
    def _distancia(a: dict, b: dict) -> tuple[float, float]:
        centro_a = DateRegionDetector._centro(a)
        centro_b = DateRegionDetector._centro(b)

        return (
            abs(centro_a[0] - centro_b[0]),
            abs(centro_a[1] - centro_b[1]),
        )

    @staticmethod
    def _proximas(
        origem: dict,
        candidata: dict,
        margem_horizontal: float,
        margem_vertical: float,
    ) -> bool:
        dx, dy = DateRegionDetector._distancia(
            origem,
            candidata,
        )

        return (
            dx <= margem_horizontal
            and dy <= margem_vertical
        )

    def _localizar_ancoras_local_entrega(
        self,
        palavras: list[dict],
    ) -> list[dict]:
        """
        Localiza LOCAL e ENTREGA próximos espacialmente.

        Não exige que as palavras estejam na mesma linha ou bloco.
        A palavra DE é opcional porque pode não ser reconhecida.
        """
        ancoras = []

        locais = [
            palavra for palavra in palavras
            if palavra["normalized"] == "LOCAL"
        ]

        entregas = [
            palavra for palavra in palavras
            if palavra["normalized"] == "ENTREGA"
        ]

        for palavra_local in locais:
            altura = max(palavra_local["h"], 1)

            margem_horizontal = max(500, altura * 35)
            margem_vertical = max(100, altura * 4)

            candidatas = []

            for palavra_entrega in entregas:
                if not self._proximas(
                    palavra_local,
                    palavra_entrega,
                    margem_horizontal,
                    margem_vertical,
                ):
                    continue

                dx, dy = self._distancia(
                    palavra_local,
                    palavra_entrega,
                )

                # Dá preferência à palavra ENTREGA à direita
                # ou logo abaixo de LOCAL.
                penalidade_direcao = (
                    0
                    if (
                        palavra_entrega["x"]
                        >= palavra_local["x"] - altura
                    )
                    else altura * 3
                )

                score = dy + dx * 0.15 + penalidade_direcao

                candidatas.append({
                    "word": palavra_entrega,
                    "score": score,
                })

            if not candidatas:
                continue

            candidatas.sort(
                key=lambda item: item["score"]
            )

            palavra_entrega = candidatas[0]["word"]

            # Mantém também a linha original para compatibilidade
            # com a lógica de busca da região da DATA.
            linha = [
                item for item in palavras
                if self._mesma_linha(
                    palavra_local,
                    item,
                )
            ]

            grupo = [
                palavra_local,
                palavra_entrega,
            ]

            ancoras.append({
                "word": palavra_local,
                "delivery_word": palavra_entrega,
                "line": linha,
                "words": grupo,
                "model": "local_de_entrega",
            })

        return ancoras

    def _esta_proxima_de_texto(
        self,
        palavra: dict,
        texto_alvo: str,
        palavras: list[dict],
        margem_horizontal: float | None = None,
        margem_vertical: float | None = None,
    ) -> bool:
        altura = max(palavra["h"], 1)

        margem_horizontal = (
            margem_horizontal
            if margem_horizontal is not None
            else max(500, altura * 35)
        )

        margem_vertical = (
            margem_vertical
            if margem_vertical is not None
            else max(100, altura * 4)
        )

        for outra in palavras:
            if outra is palavra:
                continue

            if outra["normalized"] != texto_alvo:
                continue

            if self._proximas(
                palavra,
                outra,
                margem_horizontal,
                margem_vertical,
            ):
                return True

        return False

    def _localizar_data_proxima(
        self,
        ancora: dict,
        palavras: list[dict],
    ) -> dict | None:
        """
        Procura DATA na região associada a LOCAL DE ENTREGA.

        Considera proximidade horizontal e vertical, mesmo quando
        o Tesseract separa os rótulos em linhas ou blocos distintos.
        """
        palavra_local = ancora["word"]
        palavra_entrega = ancora["delivery_word"]

        grupo = [
            palavra_local,
            palavra_entrega,
        ]

        x_min = min(item["x"] for item in grupo)
        x_max = max(
            item["x"] + item["w"]
            for item in grupo
        )

        y_min = min(item["y"] for item in grupo)
        y_max = max(
            item["y"] + item["h"]
            for item in grupo
        )

        altura = max(
            palavra_local["h"],
            palavra_entrega["h"],
            1,
        )

        margem_vertical = max(150, altura * 10)
        margem_horizontal = max(600, altura * 40)

        candidatos = []

        for palavra in palavras:
            if palavra["normalized"] != "DATA":
                continue

            texto_linha = self._texto_da_linha(
                palavra,
                palavras,
            )

            if "FRETE" in texto_linha or "CARGA" in texto_linha:
                continue

            # DATA PREVISTA não representa a data efetiva.
            if self._esta_proxima_de_texto(
                palavra,
                "PREVISTA",
                palavras,
                margem_horizontal=max(250, altura * 20),
                margem_vertical=max(50, altura * 3),
            ):
                continue

            # Não confundir com DATA DE RECEBIMENTO.
            if self._esta_proxima_de_texto(
                palavra,
                "RECEBIMENTO",
                palavras,
                margem_horizontal=max(500, altura * 35),
                margem_vertical=max(80, altura * 4),
            ):
                continue

            diferenca_y = palavra["y"] - y_min

            # Rejeita datas localizadas muito acima do rótulo.
            if diferenca_y < -altura * 1.5:
                continue

            if diferenca_y > margem_vertical:
                continue

            x_data = palavra["x"]

            if x_data < x_min - altura * 3:
                continue

            if x_data > x_max + margem_horizontal:
                continue

            # Penaliza DATA muito distante do grupo de rótulos.
            distancia_vertical = min(
                abs(palavra["y"] - y_min),
                abs(palavra["y"] - y_max),
            )

            distancia_horizontal = min(
                abs(x_data - x_min),
                abs(x_data - x_max),
            )

            score = (
                distancia_vertical
                + distancia_horizontal * 0.20
            )

            candidatos.append({
                "word": palavra,
                "score": score,
            })

        if not candidatos:
            return None

        candidatos.sort(
            key=lambda item: item["score"]
        )

        return candidatos[0]["word"]

    def _localizar_data_de_recebimento(
        self,
        palavras: list[dict],
    ) -> list[dict]:
        """
        Localiza DATA DE RECEBIMENTO mesmo quando o OCR
        separa as palavras em linhas ou blocos diferentes.
        """
        deteccoes = []

        palavras_data = [
            palavra for palavra in palavras
            if palavra["normalized"] == "DATA"
        ]

        palavras_recebimento = [
            palavra for palavra in palavras
            if palavra["normalized"] == "RECEBIMENTO"
        ]

        for palavra_data in palavras_data:
            altura = max(palavra_data["h"], 1)

            candidatas = []

            for palavra_recebimento in palavras_recebimento:
                margem_horizontal = max(700, altura * 45)
                margem_vertical = max(100, altura * 4)

                if not self._proximas(
                    palavra_data,
                    palavra_recebimento,
                    margem_horizontal,
                    margem_vertical,
                ):
                    continue

                dx, dy = self._distancia(
                    palavra_data,
                    palavra_recebimento,
                )

                # RECEBIMENTO normalmente aparece à direita
                # ou logo abaixo de DATA.
                penalidade_direcao = (
                    0
                    if (
                        palavra_recebimento["x"]
                        >= palavra_data["x"] - altura
                    )
                    else altura * 3
                )

                candidatas.append(
                    dy + dx * 0.15 + penalidade_direcao
                )

            if not candidatas:
                continue

            deteccoes.append({
                "model": "data_de_recebimento",
                "anchor": "DATA DE RECEBIMENTO",
                "word": palavra_data,
                "confidence": palavra_data["confidence"],
            })

        return deteccoes

    def _remover_duplicidades(
        self,
        deteccoes: list[dict],
    ) -> list[dict]:
        """
        Remove detecções praticamente sobrepostas.

        Campos distintos, em regiões diferentes da página,
        continuam sendo preservados.
        """
        resultado = []

        deteccoes_ordenadas = sorted(
            deteccoes,
            key=lambda item: (
                item["word"]["y"],
                item["word"]["x"],
            ),
        )

        for deteccao in deteccoes_ordenadas:
            palavra_atual = deteccao["word"]
            duplicada = False

            for existente in resultado:
                palavra_existente = existente["word"]

                if deteccao["model"] != existente["model"]:
                    continue

                centro_atual = self._centro(
                    palavra_atual
                )

                centro_existente = self._centro(
                    palavra_existente
                )

                altura = max(
                    palavra_atual["h"],
                    palavra_existente["h"],
                    1,
                )

                distancia = (
                    abs(centro_atual[0] - centro_existente[0])
                    + abs(centro_atual[1] - centro_existente[1])
                )

                if distancia <= altura * 3:
                    duplicada = True
                    break

            if not duplicada:
                resultado.append(deteccao)

        return resultado

    def _encontrar_data_recebimento(
        self,
        palavras: list[dict],
    ) -> list[dict]:
        # Primeiro: DATA DE RECEBIMENTO.
        deteccoes = self._localizar_data_de_recebimento(
            palavras
        )

        # Segundo: LOCAL DE ENTREGA / DATA.
        ancoras_local = self._localizar_ancoras_local_entrega(
            palavras
        )

        for ancora in ancoras_local:
            palavra_data = self._localizar_data_proxima(
                ancora,
                palavras,
            )

            if palavra_data is None:
                continue

            deteccoes.append({
                "model": "local_de_entrega",
                "anchor": "LOCAL DE ENTREGA / DATA",
                "word": palavra_data,
                "confidence": palavra_data["confidence"],
            })

        deteccoes = self._remover_duplicidades(
            deteccoes
        )

        # DATA DE RECEBIMENTO tem prioridade quando os modelos
        # identificam praticamente a mesma região.
        deteccoes.sort(
            key=lambda item: (
                item["word"]["y"],
                item["word"]["x"],
                0 if item["model"] == "data_de_recebimento" else 1,
            )
        )

        resultado = []

        for deteccao in deteccoes:
            palavra_atual = deteccao["word"]
            sobrepoe_recebimento = False

            for existente in resultado:
                if existente["model"] != "data_de_recebimento":
                    continue

                palavra_existente = existente["word"]

                centro_atual = self._centro(palavra_atual)
                centro_existente = self._centro(palavra_existente)

                altura = max(
                    palavra_atual["h"],
                    palavra_existente["h"],
                    1,
                )

                distancia = (
                    abs(centro_atual[0] - centro_existente[0])
                    + abs(centro_atual[1] - centro_existente[1])
                )

                if distancia <= altura * 5:
                    sobrepoe_recebimento = True
                    break

            if not sobrepoe_recebimento:
                resultado.append(deteccao)

        return resultado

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
            x0 = max(
                0,
                x - int(largura * 0.015),
            )

            y0 = y + h

            x1 = min(
                largura,
                x + w + int(largura * 0.20),
            )

            y1 = min(
                altura,
                y0 + int(
                    altura * self.crop_height_ratio
                ),
            )

        else:
            x0 = max(
                0,
                x - int(largura * 0.01),
            )

            y0 = max(
                0,
                y - int(h * 0.5),
            )

            x1 = min(
                largura,
                x + int(
                    largura * self.crop_width_ratio
                ),
            )

            y1 = min(
                altura,
                y + int(
                    altura * self.crop_height_ratio
                ),
            )

        return x0, y0, x1, y1

    def detectar(
        self,
        image_path: str | Path,
    ) -> list[DateRegionDetection]:
        path = Path(image_path)

        if not path.exists() or not path.is_file():
            raise OCREngineError(
                f"Imagem não encontrada: {path}"
            )

        if path.suffix.lower() not in self.EXTENSIONS:
            raise OCREngineError(
                f"Formato não suportado pelo detector: {path.suffix}"
            )

        try:

            with Image.open(path) as original:

                imagem_original = ImageOps.exif_transpose(
                    original
                ).convert("RGB")

                image = self.ocr.preprocess(
                    imagem_original
                ).copy()

                imagem_colorida = imagem_original.resize(
                    image.size,
                    Image.Resampling.LANCZOS,
                )

        except OSError as exc:
            raise OCREngineError(
                f"Não foi possível abrir a imagem: {path}"
            ) from exc

        palavras = self._obter_palavras(
            image,
            preprocessar=False,
        )

        deteccoes = self._encontrar_data_recebimento(
            palavras
        )

        resultados = []

        self.output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        for indice, deteccao in enumerate(
            deteccoes,
            start=1,
        ):
            bbox = self._criar_bbox(
                deteccao,
                image.size,
            )

            x0, y0, x1, y1 = bbox

            if x1 <= x0 or y1 <= y0:
                continue

            crop = imagem_colorida.crop(bbox)

            crop_path = (
                self.output_dir
                / f"{path.stem}_data_{indice:02d}.png"
            )

            crop.save(crop_path)

            resultados.append(
                DateRegionDetection(
                    found=True,
                    model=deteccao["model"],
                    anchor=deteccao["anchor"],
                    bbox=bbox,
                    crop_path=str(crop_path),
                    confidence=deteccao["confidence"],
                    reason="Rótulo de data localizado.",
                )
            )

        if not resultados:
            return [
                DateRegionDetection(
                    found=False,
                    model=None,
                    anchor=None,
                    bbox=None,
                    crop_path=None,
                    confidence=0,
                    reason=(
                        "Não foi encontrado um rótulo compatível "
                        "com os padrões conhecidos."
                    ),
                )
            ]

        return resultados
