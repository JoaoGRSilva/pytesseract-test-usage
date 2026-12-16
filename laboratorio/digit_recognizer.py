
from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np


class DigitRecognizer:

    def __init__(self, amostras_por_digito=500):

        self.amostras_por_digito = amostras_por_digito

        self.dataset = (
            Path(os.getenv("LOCALAPPDATA", str(Path.home())))
            / "PODAutomation"
            / "mnist.npz"
        )

        self.features = None
        self.labels = None
        self.treinado = False

    @staticmethod
    def normalizar(imagem):

        imagem = np.asarray(
            imagem,
            dtype=np.uint8,
        )

        if imagem.ndim != 2:
            raise ValueError(
                "O digito deve estar em escala de cinza."
            )

        ys, xs = np.nonzero(imagem)

        if len(xs) == 0:
            raise ValueError("Digito sem pixels.")

        x0, x1 = xs.min(), xs.max() + 1
        y0, y1 = ys.min(), ys.max() + 1

        recorte = imagem[y0:y1, x0:x1]

        h, w = recorte.shape

        escala = 20 / max(w, h)

        nova_largura = max(
            1,
            round(w * escala),
        )

        nova_altura = max(
            1,
            round(h * escala),
        )

        interpolacao = (
            cv2.INTER_AREA
            if escala < 1
            else cv2.INTER_LINEAR
        )

        recorte = cv2.resize(
            recorte,
            (nova_largura, nova_altura),
            interpolation=interpolacao,
        )

        canvas = np.zeros(
            (28, 28),
            dtype=np.uint8,
        )

        x0 = (28 - nova_largura) // 2
        y0 = (28 - nova_altura) // 2

        canvas[
            y0:y0 + nova_altura,
            x0:x0 + nova_largura
        ] = recorte

        return canvas

    def extrair_caracteristicas(self, imagem):

        imagem = self.normalizar(
            imagem
        ).astype(np.float32) / 255.0

        # Gradientes da imagem.

        gy, gx = np.gradient(imagem)

        magnitude = np.sqrt(
            gx ** 2 + gy ** 2
        )

        angulos = (
            np.degrees(np.arctan2(gy, gx))
            % 180
        )

        # HOG simplificado com nove orientacoes.

        posicoes = angulos / 20.0

        inferior = np.floor(
            posicoes
        ).astype(np.int32)

        fracao = posicoes - inferior

        inferior = inferior % 9

        superior = (inferior + 1) % 9

        histograma = np.zeros(
            (4, 4, 9),
            dtype=np.float32,
        )

        # Divide a imagem em celulas de 7x7 pixels.

        for linha in range(4):

            for coluna in range(4):

                y = linha * 7
                x = coluna * 7

                regiao = (
                    slice(y, y + 7),
                    slice(x, x + 7),
                )

                mag = magnitude[regiao]
                frac = fracao[regiao]

                hist_inferior = np.bincount(
                    inferior[regiao].ravel(),
                    weights=(
                        mag * (1 - frac)
                    ).ravel(),
                    minlength=9,
                )

                hist_superior = np.bincount(
                    superior[regiao].ravel(),
                    weights=(
                        mag * frac
                    ).ravel(),
                    minlength=9,
                )

                histograma[linha, coluna] = (
                    hist_inferior
                    + hist_superior
                )

        # Normalizacao dos blocos de 2x2 celulas.

        blocos = []

        for linha in range(3):

            for coluna in range(3):

                bloco = histograma[
                    linha:linha + 2,
                    coluna:coluna + 2,
                ].ravel()

                norma = np.sqrt(
                    np.sum(bloco ** 2) + 1e-6
                )

                bloco = bloco / norma

                bloco = np.minimum(
                    bloco,
                    0.2,
                )

                bloco = bloco / np.sqrt(
                    np.sum(bloco ** 2) + 1e-6
                )

                blocos.append(bloco)

        return np.concatenate(
            blocos
        ).astype(np.float32)

    def treinar(self):

        if not self.dataset.exists():
            raise FileNotFoundError(self.dataset)

        print("Carregando base MNIST...")

        rng = np.random.default_rng(42)

        with np.load(
            self.dataset,
            allow_pickle=False,
        ) as dados:

            imagens = dados["x_train"]
            labels = dados["y_train"]

            indices = []

            for digito in range(10):

                candidatos = np.where(
                    labels == digito
                )[0]

                selecionados = rng.choice(
                    candidatos,
                    size=self.amostras_por_digito,
                    replace=False,
                )

                indices.extend(
                    selecionados.tolist()
                )

            total = len(indices)

            print(
                f"Preparando {total} digitos..."
            )

            self.features = np.empty(
                (total, 324),
                dtype=np.float32,
            )

            for posicao, indice in enumerate(
                indices
            ):

                self.features[posicao] = (
                    self.extrair_caracteristicas(
                        imagens[indice]
                    )
                )

                if (posicao + 1) % 500 == 0:

                    print(
                        f"  {posicao + 1}/{total}"
                    )

            self.labels = labels[
                indices
            ].astype(np.int32)

        self.treinado = True

        print("Classificador preparado.")

    def reconhecer(self, imagem):

        if not self.treinado:
            self.treinar()

        features = self.extrair_caracteristicas(
            imagem
        )

        # Distancia euclidiana quadratica.

        diferencas = (
            self.features - features
        )

        distancias = np.einsum(
            "ij,ij->i",
            diferencas,
            diferencas,
        )

        # Seleciona os cinco vizinhos mais proximos.

        k = min(5, len(distancias))

        indices = np.argpartition(
            distancias,
            k - 1,
        )[:k]

        vizinhos = self.labels[indices]

        votos = np.bincount(
            vizinhos,
            minlength=10,
        )

        digito = int(
            np.argmax(votos)
        )

        concordancia = float(
            votos[digito] / k
        )

        distancia_media = float(
            np.mean(distancias[indices])
        )

        return {
            "digito": str(digito),
            "concordancia": concordancia,
            "distancia_media": distancia_media,
        }

    def avaliar_mnist(self, quantidade=200):

        if not self.treinado:
            self.treinar()

        rng = np.random.default_rng(123)

        with np.load(
            self.dataset,
            allow_pickle=False,
        ) as dados:

            imagens = dados["x_test"]
            labels = dados["y_test"]

            indices = rng.choice(
                len(labels),
                size=quantidade,
                replace=False,
            )

            acertos = 0

            for i in indices:

                resultado = self.reconhecer(
                    imagens[i]
                )

                if (
                    int(resultado["digito"])
                    == labels[i]
                ):
                    acertos += 1

        return {
            "total": quantidade,
            "acertos": acertos,
            "acuracia": round(
                acertos / quantidade * 100,
                2,
            ),
        }
