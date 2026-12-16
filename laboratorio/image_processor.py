
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


class ImageProcessor:

    @staticmethod
    def carregar(caminho: str | Path) -> np.ndarray:

        with Image.open(caminho) as imagem:
            imagem = ImageOps.exif_transpose(imagem)
            return np.array(imagem.convert("RGB"))

    @staticmethod
    def escala_cinza(imagem: np.ndarray) -> np.ndarray:

        return cv2.cvtColor(
            imagem,
            cv2.COLOR_RGB2GRAY,
        )

    @staticmethod
    def melhorar_contraste(imagem: np.ndarray) -> np.ndarray:

        cinza = ImageProcessor.escala_cinza(imagem)

        clahe = cv2.createCLAHE(
            clipLimit=2.0,
            tileGridSize=(8, 8),
        )

        return clahe.apply(cinza)

    @staticmethod
    def isolar_tinta_azul(imagem: np.ndarray) -> np.ndarray:

        rgb = imagem.astype(np.int16)

        r = rgb[:, :, 0]
        g = rgb[:, :, 1]
        b = rgb[:, :, 2]

        mascara = (
            (b - r > 12)
            & (b - g > 8)
            & (r < 220)
        )

        return np.where(
            mascara,
            0,
            255,
        ).astype(np.uint8)

    @staticmethod
    def binarizar(imagem: np.ndarray) -> np.ndarray:

        cinza = ImageProcessor.escala_cinza(imagem)

        return cv2.adaptiveThreshold(
            cinza,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            11,
        )

    @staticmethod
    def remover_linhas(imagem: np.ndarray) -> np.ndarray:

        invertida = cv2.bitwise_not(imagem)

        largura = imagem.shape[1]

        kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (max(20, largura // 8), 1),
        )

        linhas = cv2.morphologyEx(
            invertida,
            cv2.MORPH_OPEN,
            kernel,
        )

        resultado = cv2.subtract(
            invertida,
            linhas,
        )

        return cv2.bitwise_not(resultado)

    @staticmethod
    def ampliar(
        imagem: np.ndarray,
        fator: float = 2.0,
    ) -> np.ndarray:

        return cv2.resize(
            imagem,
            None,
            fx=fator,
            fy=fator,
            interpolation=cv2.INTER_CUBIC,
        )

    def gerar_variacoes(
        self,
        caminho: str | Path,
    ) -> dict[str, np.ndarray]:

        original = self.carregar(caminho)

        cinza = self.escala_cinza(original)
        contraste = self.melhorar_contraste(original)
        azul = self.isolar_tinta_azul(original)
        binaria = self.binarizar(original)

        return {
            "original": original,
            "cinza": cinza,
            "contraste": contraste,
            "tinta_azul": azul,
            "binaria": binaria,
            "sem_linhas": self.remover_linhas(binaria),
            "azul_ampliada": self.ampliar(azul),
        }
