
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import torch

from PIL import Image, ImageOps
from transformers import (
    TrOCRProcessor,
    VisionEncoderDecoderModel,
)


@dataclass
class HandwritingResult:
    text: str
    processing_time: float
    model: str


class HandwritingEngine:

    def __init__(
        self,
        model_name: str = (
            "microsoft/trocr-small-handwritten"
        ),
        num_threads: int = 2,
    ):
        self.model_name = model_name
        self.device = torch.device("cpu")

        torch.set_num_threads(num_threads)

        self.processor = None
        self.model = None

    def _carregar_modelo(self) -> None:

        if self.model is not None:
            return

        print(
            f"Carregando modelo: {self.model_name}"
        )

        self.processor = (
            TrOCRProcessor.from_pretrained(
                self.model_name
            )
        )

        self.model = (
            VisionEncoderDecoderModel
            .from_pretrained(self.model_name)
            .to(self.device)
        )

        self.model.eval()

    @staticmethod
    def preprocessar(
        imagem: Image.Image,
    ) -> Image.Image:

        imagem = ImageOps.exif_transpose(imagem)

        imagem = ImageOps.grayscale(imagem)

        imagem = ImageOps.autocontrast(imagem)

        imagem = ImageOps.expand(
            imagem,
            border=10,
            fill=255,
        )

        return imagem.convert("RGB")

    def reconhecer(
        self,
        caminho_imagem: str | Path,
    ) -> HandwritingResult:

        caminho = Path(caminho_imagem)

        if not caminho.is_file():
            raise FileNotFoundError(caminho)

        self._carregar_modelo()

        inicio = time.perf_counter()

        with Image.open(caminho) as original:

            imagem = self.preprocessar(original)

        pixel_values = self.processor(
            images=imagem,
            return_tensors="pt",
        ).pixel_values.to(self.device)

        with torch.inference_mode():

            generated_ids = self.model.generate(
                pixel_values,
                max_new_tokens=24,
                num_beams=1,
                do_sample=False,
            )

        texto = self.processor.batch_decode(
            generated_ids,
            skip_special_tokens=True,
        )[0].strip()

        return HandwritingResult(
            text=texto,
            processing_time=round(
                time.perf_counter() - inicio,
                3,
            ),
            model=self.model_name,
        )
