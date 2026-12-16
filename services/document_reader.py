
from __future__ import annotations

import hashlib
from copy import copy
from tempfile import TemporaryDirectory
import config
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from services.ocr_engine import OCREngine, OCREngineError


class DocumentReadError(Exception):
    """Erro esperado durante a leitura de documentos."""


@dataclass
class DocumentReadResult:
    filename: str
    file_path: str
    extension: str
    document_type: str
    sha256: str
    text: str
    page_count: int
    is_scanned: bool
    rendered_pages: list[Path] = field(default_factory=list)
    page_results: list[dict] = field(default_factory=list)
    has_scanned_pages: bool = False
    mean_confidence: float = 0.0
    ocr_text_path: str | None = None


class DocumentReader:
    EXTENSIONS_IMAGE = {".jpg", ".jpeg", ".png"}
    EXTENSIONS_PDF = {".pdf"}

    def __init__(
        self,
        render_dir: str | Path = "output/rendered",
        ocr_enabled: bool = False,
        ocr_language: str = "por",
        render_dpi: int = 300,
        ocr_psm: int = 6,
        ocr_text_dir: str | Path = "output/ocr",
    ):
        self.render_dir = Path(render_dir)
        self.ocr_enabled = ocr_enabled
        self.render_dpi = render_dpi
        self.ocr_text_dir = Path(ocr_text_dir)

        self.ocr = (
            OCREngine(
                language=ocr_language,
                psm=ocr_psm,
            )
            if ocr_enabled
            else None
        )

    @staticmethod
    def _calculate_sha256(path: Path) -> str:
        digest = hashlib.sha256()

        with path.open("rb") as file:
            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)

        return digest.hexdigest()

    def read(self, file_path: str | Path) -> DocumentReadResult:
        if not config.POD_PRODUCAO:
            return self._ler_arquivo(file_path)

        log = config.pod_logger()
        try:
            config.POD_TEMP_DIR.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix="pod-", dir=config.POD_TEMP_DIR) as pasta:
                leitor = copy(self)
                leitor.render_dir = Path(pasta) / "rendered"
                leitor.ocr_text_dir = Path(pasta) / "ocr"
                resultado = leitor._ler_arquivo(file_path)
                resultado.rendered_pages = []
                resultado.ocr_text_path = None
        except Exception as exc:
            log.error("falha_leitura tipo=%s", type(exc).__name__)
            if isinstance(exc, OSError):
                raise DocumentReadError("Erro no diretório temporário local.") from exc
            raise
        log.info("leitura_ok paginas=%s", resultado.page_count)
        return resultado

    def _ler_arquivo(self, file_path: str | Path) -> DocumentReadResult:
        path = Path(file_path)

        if not path.exists() or not path.is_file():
            raise DocumentReadError(
                f"Arquivo não encontrado: {path}"
            )

        extension = path.suffix.lower()

        if extension not in (
            self.EXTENSIONS_IMAGE | self.EXTENSIONS_PDF
        ):
            raise DocumentReadError(
                f"Formato não suportado: {extension}"
            )

        sha256 = self._calculate_sha256(path)

        try:
            if extension in self.EXTENSIONS_IMAGE:
                return self._read_image(path, sha256)

            return self._read_pdf(path, sha256)

        except OCREngineError as exc:
            raise DocumentReadError(str(exc)) from exc

        except Exception as exc:
            if isinstance(exc, DocumentReadError):
                raise

            raise DocumentReadError(
                f"Erro ao processar {path.name}: {exc}"
            ) from exc

    def _read_image(
        self,
        path: Path,
        sha256: str,
    ) -> DocumentReadResult:
        try:
            with Image.open(path) as image:
                image.verify()

        except Exception as exc:
            raise DocumentReadError(
                f"Arquivo não contém uma imagem válida: {path.name}"
            ) from exc

        text = ""
        page_results = []

        if self.ocr_enabled:
            result = self.ocr.extract_text_with_confidence(path)
            text = result.text

            page_results.append(
                {
                    "page": 1,
                    "text": result.text,
                    "confidence": result.mean_confidence,
                    "recognized_words": result.recognized_words,
                    "total_words": result.total_words,
                }
            )

        text_path = self._save_ocr_text(
            sha256,
            page_results,
        )

        return DocumentReadResult(
            filename=path.name,
            file_path=str(path),
            extension=path.suffix.lower(),
            document_type="imagem",
            sha256=sha256,
            text=text,
            page_count=1,
            is_scanned=True,
            page_results=page_results,
            mean_confidence=self._calculate_mean_confidence(
                page_results
            ),
            ocr_text_path=text_path,
            has_scanned_pages=True,
        )

    def _read_pdf(
        self,
        path: Path,
        sha256: str,
    ) -> DocumentReadResult:
        try:
            document = fitz.open(path)
        except Exception as exc:
            raise DocumentReadError(
                f"Não foi possível abrir o PDF: {path.name}"
            ) from exc

        with document:
            page_count = len(document)
            if page_count == 0:
                raise DocumentReadError(f"PDF sem páginas: {path.name}")

            textos_digitais = [
                page.get_text("text").strip()
                for page in document
            ]
            precisa_ocr = [
                len("".join(texto.split())) < 20
                for texto in textos_digitais
            ]
            has_scanned_pages = any(precisa_ocr)
            is_scanned = all(precisa_ocr)

            indices_escaneados = [
                indice
                for indice, precisa in enumerate(precisa_ocr)
                if precisa
            ]
            rendered_pages = (
                self._render_pdf(document, sha256, indices_escaneados)
                if has_scanned_pages
                else []
            )
            imagens_por_pagina = {
                indice: imagem
                for indice, imagem in zip(
                    indices_escaneados,
                    rendered_pages,
                )
            }

            page_results = []
            if self.ocr_enabled:
                for indice, texto_digital in enumerate(textos_digitais):
                    if precisa_ocr[indice]:
                        imagem = imagens_por_pagina[indice]
                        ocr_result = self.ocr.extract_text_with_confidence(
                            imagem
                        )
                        texto_pagina = ocr_result.text
                        confianca = ocr_result.mean_confidence
                        palavras_reconhecidas = ocr_result.recognized_words
                        total_palavras = ocr_result.total_words
                    else:
                        texto_pagina = texto_digital
                        confianca = None
                        palavras_reconhecidas = 0
                        total_palavras = 0

                    page_results.append({
                        "page": indice + 1,
                        "text": texto_pagina,
                        "confidence": confianca,
                        "recognized_words": palavras_reconhecidas,
                        "total_words": total_palavras,
                    })

                text = "\\n\\n".join(
                    item["text"] for item in page_results
                )
            else:
                # Mantém o comportamento sem OCR: texto digital disponível,
                # páginas escaneadas são renderizadas para processamento futuro.
                text = "\\n\\n".join(
                    texto for texto in textos_digitais if texto
                )

        text_path = self._save_ocr_text(sha256, page_results)

        return DocumentReadResult(
            filename=path.name,
            file_path=str(path),
            extension=path.suffix.lower(),
            document_type="pdf",
            sha256=sha256,
            text=text,
            page_count=page_count,
            is_scanned=is_scanned,
            rendered_pages=rendered_pages,
            page_results=page_results,
            mean_confidence=self._calculate_mean_confidence(page_results),
            ocr_text_path=text_path,
            has_scanned_pages=has_scanned_pages,
        )

    def _render_pdf(
        self,
        document: fitz.Document,
        sha256: str,
        page_indices: list[int] | None = None,
    ) -> list[Path]:
        output_dir = self.render_dir / sha256
        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        rendered_pages = []

        zoom = self.render_dpi / 72
        matrix = fitz.Matrix(zoom, zoom)

        indices = (
            page_indices
            if page_indices is not None
            else list(range(len(document)))
        )

        for indice in indices:
            page = document[indice]
            numero_pagina = indice + 1
            pixmap = page.get_pixmap(
                matrix=matrix,
                alpha=False,
            )

            output_path = (
                output_dir / f"pagina_{numero_pagina:03d}.png"
            )

            pixmap.save(output_path)
            rendered_pages.append(output_path)

        return rendered_pages

    def _save_ocr_text(
        self,
        sha256: str,
        page_results: list[dict],
    ) -> str | None:
        if config.POD_PRODUCAO or not page_results:
            return None

        output_dir = self.ocr_text_dir / sha256
        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        for result in page_results:
            output_path = (
                output_dir
                / f"pagina_{result['page']:03d}.txt"
            )

            output_path.write_text(
                result["text"],
                encoding="utf-8",
            )

        return str(output_dir)

    @staticmethod
    def _calculate_mean_confidence(
        page_results: list[dict],
    ) -> float:
        valid_results = [
            result
            for result in page_results
            if result["confidence"] is not None
            and result["recognized_words"] > 0
        ]

        total_words = sum(
            result["recognized_words"]
            for result in valid_results
        )

        if total_words == 0:
            return 0.0

        weighted_confidence = sum(
            result["confidence"] * result["recognized_words"]
            for result in valid_results
        )

        return round(
            weighted_confidence / total_words,
            2,
        )
