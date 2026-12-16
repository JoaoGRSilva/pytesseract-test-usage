from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

import pytesseract
from PIL import Image, ImageOps
from pytesseract import TesseractError

from services.ocr_engine import OCREngine, OCREngineError


@dataclass
class RecoveryRegion:
    regiao: str
    leituras: dict[str, list[int]]
    sugestao_nf: str | None
    revisar_manualmente: bool
    motivo: str


@dataclass
class RecoveryResult:
    arquivo: str
    giro: int
    regioes: list[RecoveryRegion]

    def to_dict(self) -> dict:
        return asdict(self)


class ReceiptRecovery:
    """
    Executa uma segunda leitura de canhotos de NF-e.

    As sugestões produzidas por este serviço exigem
    conferência antes de qualquer lançamento.
    """

    EXTENSIONS = {".png", ".jpg", ".jpeg"}

    PADRAO_NF = re.compile(
        r'\bN[°º*"., ]{1,6}'
        r'([0-9]{9})'
        r'(?![0-9])',
        re.IGNORECASE,
    )

    def __init__(
        self,
        language: str = "eng",
        angles: tuple[int, ...] = (0, -2, -5),
        scale: int = 3,
        min_votes: int = 2,
    ):
        self.language = language
        self.angles = tuple(dict.fromkeys(angles))
        self.scale = scale
        self.min_votes = min_votes

        if self.scale < 1:
            raise ValueError("Escala inválida.")

        if not 1 <= self.min_votes <= len(self.angles):
            raise ValueError("Quantidade de votos inválida.")

        self.ocr = OCREngine(language=language)

    @staticmethod
    def _corrigir_orientacao(
        imagem: Image.Image,
    ) -> tuple[Image.Image, int]:
        """
        Aplica a orientação EXIF e trata fotos verticais
        como candidatas a canhotos fotografados de lado.
        """

        imagem = ImageOps.exif_transpose(imagem)
        imagem = imagem.convert("L")

        if imagem.height > imagem.width:
            return imagem.rotate(90, expand=True), 90

        return imagem, 0

    @staticmethod
    def _extrair_nfs(texto: str) -> list[str]:
        numeros = ReceiptRecovery.PADRAO_NF.findall(
            texto
        )

        return sorted({
            numero
            for numero in numeros
            if numero != "000000000"
        })

    def _executar_ocr(
        self,
        imagem: Image.Image,
    ) -> str:
        self.ocr._configure()

        try:
            return pytesseract.image_to_string(
                imagem,
                lang=self.language,
                config="--psm 11",
                timeout=30,
            )

        except (TesseractError, RuntimeError) as exc:
            raise OCREngineError(
                f"Erro no OCR de recuperação: {exc}"
            ) from exc

    def _analisar_regiao(
        self,
        imagem: Image.Image,
        nome_regiao: str,
    ) -> RecoveryRegion:

        imagem = ImageOps.autocontrast(imagem)

        imagem = imagem.resize((
            imagem.width * self.scale,
            imagem.height * self.scale,
        ))

        votos: dict[str, list[int]] = {}

        for angulo in self.angles:
            inclinada = imagem.rotate(
                angulo,
                fillcolor=255,
            )

            texto = self._executar_ocr(inclinada)

            numeros = self._extrair_nfs(texto)

            for numero in numeros:
                votos.setdefault(
                    numero, []
                ).append(angulo)

        sugestao_nf = None

        if not votos:
            motivo = "nenhuma_nf_identificada"

        elif len(votos) > 1:
            motivo = "leituras_divergentes"

        else:
            numero, angulos = next(iter(votos.items()))

            if len(angulos) >= self.min_votes:
                sugestao_nf = numero
                motivo = "leituras_concordantes"

            else:
                motivo = "evidencia_insuficiente"

        return RecoveryRegion(
            regiao=nome_regiao,
            leituras=votos,
            sugestao_nf=sugestao_nf,
            revisar_manualmente=True,
            motivo=motivo,
        )

    def recuperar(
        self,
        caminho_imagem: str | Path,
    ) -> RecoveryResult:

        caminho = Path(caminho_imagem)

        if not caminho.is_file():
            raise OCREngineError(
                f"Imagem não encontrada: {caminho}"
            )

        if caminho.suffix.lower() not in self.EXTENSIONS:
            raise OCREngineError(
                f"Formato não suportado: {caminho.suffix}"
            )

        try:
            with Image.open(caminho) as original:
                imagem, giro = self._corrigir_orientacao(
                    original
                )

        except OSError as exc:
            raise OCREngineError(
                f"Não foi possível abrir a imagem: {caminho}"
            ) from exc

        largura, altura = imagem.size

        if largura < 50 or altura < 50:
            raise OCREngineError(
                "Imagem muito pequena para recuperação."
            )

        regioes = []

        for indice, nome in enumerate(
            ("superior", "inferior")
        ):
            x0 = int(largura * 0.70)
            x1 = largura

            y0 = indice * altura // 2
            y1 = (indice + 1) * altura // 2

            recorte = imagem.crop((
                x0,
                y0,
                x1,
                y1,
            ))

            resultado = self._analisar_regiao(
                recorte,
                nome,
            )

            regioes.append(resultado)

        return RecoveryResult(
            arquivo=caminho.name,
            giro=giro,
            regioes=regioes,
        )