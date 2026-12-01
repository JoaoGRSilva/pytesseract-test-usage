
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytesseract
from PIL import Image, ImageOps, ImageEnhance
from pytesseract import Output, TesseractError
from pytesseract.pytesseract import TesseractNotFoundError


class OCREngineError(Exception):
    """Erro esperado durante o reconhecimento OCR."""


@dataclass
class OCRResult:
    text: str
    mean_confidence: float
    recognized_words: int
    total_words: int


class OCREngine:
    def __init__(
        self,
        language: str = "por",
        tesseract_cmd: str | None = None,
        psm: int = 6,
    ):
        self.language = language
        self.psm = psm
        self._configured = False

        command = tesseract_cmd or os.getenv("TESSERACT_CMD")

        if command:
            pytesseract.pytesseract.tesseract_cmd = command
        else:
            windows_path = Path(
                r"C:\Users\316364\AppData\Local\Tesseract-OCR\tesseract.exe"
            )
            if windows_path.exists():
                pytesseract.pytesseract.tesseract_cmd = str(windows_path)

    def _configure(self):
        if self._configured:
            return

        try:
            pytesseract.get_tesseract_version()
            languages = pytesseract.get_languages(config="")

        except TesseractNotFoundError as exc:
            raise OCREngineError(
                "Tesseract não encontrado. Verifique a instalação."
            ) from exc

        except TesseractError as exc:
            raise OCREngineError(
                f"Não foi possível inicializar o Tesseract: {exc}"
            ) from exc

        if self.language not in languages:
            raise OCREngineError(
                f"Idioma OCR '{self.language}' não instalado. "
                f"Idiomas disponíveis: {languages}"
            )

        self._configured = True

    @staticmethod
    def preprocess(image: Image.Image) -> Image.Image:
        """Prepara a imagem para melhorar o reconhecimento."""

        image = ImageOps.exif_transpose(image)
        image = image.convert("L")
        image = ImageOps.autocontrast(image)

        if image.width < 1600:
            scale = 1600 / image.width
            new_size = (
                1600,
                round(image.height * scale),
            )
            image = image.resize(
                new_size,
                Image.Resampling.LANCZOS,
            )

        image = ImageEnhance.Sharpness(image).enhance(1.5)

        return image

    def extract_text_with_confidence(
        self,
        image_path: str | Path,
    ) -> OCRResult:
        path = Path(image_path)

        if not path.exists() or not path.is_file():
            raise OCREngineError(f"Imagem não encontrada: {path}")

        self._configure()

        try:
            with Image.open(path) as original:
                image = self.preprocess(original)

                config = f"--oem 3 --psm {self.psm}"

                data = pytesseract.image_to_data(
                    image,
                    lang=self.language,
                    config=config,
                    output_type=Output.DICT,
                )

            words = []
            confidences = []

            for word, confidence in zip(
                data["text"],
                data["conf"],
            ):
                word = word.strip()

                try:
                    confidence = float(confidence)
                except (TypeError, ValueError):
                    continue

                if word and confidence >= 0:
                    words.append(word)
                    confidences.append(confidence)

            text = pytesseract.image_to_string(
                image,
                lang=self.language,
                config=config,
            ).strip()

            mean_confidence = (
                sum(confidences) / len(confidences)
                if confidences
                else 0.0
            )

            return OCRResult(
                text=text,
                mean_confidence=round(mean_confidence, 2),
                recognized_words=len(words),
                total_words=len(
                    [
                        word
                        for word in data["text"]
                        if word.strip()
                    ]
                ),
            )

        except TesseractNotFoundError as exc:
            raise OCREngineError(
                "Executável do Tesseract não encontrado."
            ) from exc

        except TesseractError as exc:
            raise OCREngineError(
                f"Erro durante o reconhecimento OCR: {exc}"
            ) from exc

        except OSError as exc:
            raise OCREngineError(
                f"Não foi possível abrir a imagem: {path}"
            ) from exc

    def extract_text(self, image_path: str | Path) -> str:
        """Mantém a interface simples usada anteriormente."""

        return self.extract_text_with_confidence(image_path).text
