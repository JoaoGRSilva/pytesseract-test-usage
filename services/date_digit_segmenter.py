
from __future__ import annotations

import cv2
import numpy as np


class DateDigitSegmenter:

    @staticmethod
    def preparar_imagem(rgb):

        r, g, b = rgb.astype(
            np.int16
        ).transpose(2, 0, 1)

        mascara = (
            (b - r > 12)
            & (b - g > 8)
            & (r < 220)
        ).astype(np.uint8) * 255

        altura, largura = mascara.shape

        if altura < 20 or largura < 20:
            raise ValueError("Recorte muito pequeno.")

        # Procura a separacao entre a linha da
        # data e a escrita do recebedor.

        projecao = (
            mascara > 0
        ).sum(axis=1)

        suavizada = np.convolve(
            projecao,
            np.ones(5) / 5,
            mode="same",
        )

        inicio = int(altura * 0.58)
        fim = int(altura * 0.80)

        corte = inicio + int(
            np.argmin(suavizada[inicio:fim])
        )

        mascara = mascara[:corte, :]

        # Remove pequenos pontos isolados.

        quantidade, labels, stats, _ = (
            cv2.connectedComponentsWithStats(
                mascara
            )
        )

        for i in range(1, quantidade):

            area = stats[i, cv2.CC_STAT_AREA]

            if area < 12:
                mascara[labels == i] = 0

        # Corrige parcialmente a inclinacao.

        altura, largura = mascara.shape

        inclinacao = 0.45

        matriz = np.float32([
            [1, inclinacao, 0],
            [0, 1, 0],
        ])

        mascara = cv2.warpAffine(
            mascara,
            matriz,
            (
                largura + int(
                    altura * inclinacao
                ) + 2,
                altura,
            ),
            flags=cv2.INTER_NEAREST,
        )

        pontos = cv2.findNonZero(mascara)

        if pontos is None:
            raise ValueError(
                "Nenhuma escrita azul localizada."
            )

        x, y, w, h = cv2.boundingRect(pontos)

        return mascara[y:y+h, x:x+w]

    @staticmethod
    def encontrar_cortes(mascara):

        altura, largura = mascara.shape

        quantidade = 8

        projecao = (
            mascara > 0
        ).sum(axis=0)

        integral = np.r_[
            0,
            np.cumsum(projecao)
        ]

        esperado = largura / quantidade

        minimo = max(
            5,
            int(esperado * 0.27),
        )

        maximo = int(esperado * 2.05) + 1

        custos = np.full(
            (quantidade + 1, largura + 1),
            np.inf,
        )

        anteriores = np.full(
            (quantidade + 1, largura + 1),
            -1,
            dtype=int,
        )

        custos[0, 0] = 0

        for k in range(1, quantidade + 1):

            for fim in range(
                k * minimo,
                min(largura, k * maximo) + 1,
            ):

                inicios = np.arange(
                    max(
                        (k - 1) * minimo,
                        fim - maximo,
                    ),
                    min(
                        (k - 1) * maximo,
                        fim - minimo,
                    ) + 1,
                )

                if not len(inicios):
                    continue

                larguras = fim - inicios

                tinta = (
                    integral[fim]
                    - integral[inicios]
                )

                custo_corte = (
                    (
                        projecao[fim - 1]
                        + projecao[fim]
                    ) / (2 * altura)
                    if fim < largura
                    else 0
                )

                valores = (
                    custos[k - 1, inicios]
                    + 0.20 * (
                        (larguras - esperado)
                        / esperado
                    ) ** 2
                    + 3 * custo_corte
                )

                valores[
                    tinta < max(15, altura * 0.4)
                ] = np.inf

                melhor = int(
                    np.argmin(valores)
                )

                custos[k, fim] = valores[melhor]

                anteriores[k, fim] = (
                    inicios[melhor]
                )

        if not np.isfinite(
            custos[quantidade, largura]
        ):
            raise ValueError(
                "Nao foi possivel segmentar a data."
            )

        cortes = [largura]

        for k in range(quantidade, 0, -1):

            cortes.append(
                int(anteriores[k, cortes[-1]])
            )

        cortes.reverse()

        return cortes

    def segmentar(self, rgb):

        mascara = self.preparar_imagem(rgb)

        cortes = self.encontrar_cortes(
            mascara
        )

        digitos = [
            mascara[:, inicio:fim].copy()
            for inicio, fim in zip(
                cortes[:-1],
                cortes[1:],
            )
        ]

        return {
            "mascara": mascara,
            "cortes": cortes,
            "digitos": digitos,
        }
