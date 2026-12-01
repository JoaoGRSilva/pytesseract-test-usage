
from __future__ import annotations

import hashlib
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
                raise DocumentReadError(
                    f"PDF sem páginas: {path.name}"
                )

            digital_text = "\n".join(
                page.get_text("text")
                for page in document
            ).strip()

            compact_text = "".join(digital_text.split())
            is_scanned = len(compact_text) < 20

            rendered_pages = []
            page_results = []

            if is_scanned:
                rendered_pages = self._render_pdf(
                    document,
                    sha256,
                )

                if self.ocr_enabled:
                    for index, page_path in enumerate(
                        rendered_pages,
                        start=1,
                    ):
                        result = self.ocr.extract_text_with_confidence(
                            page_path
                        )

                        page_results.append(
                            {
                                "page": index,
                                "text": result.text,
                                "confidence": result.mean_confidence,
                                "recognized_words": result.recognized_words,
                                "total_words": result.total_words,
                            }
                        )

                    text = "\n\n".join(
                        result["text"]
                        for result in page_results
                    )

                else:
                    text = ""

            else:
                text = digital_text

                if self.ocr_enabled:
                    page_results = [
                        {
                            "page": index,
                            "text": page.get_text("text").strip(),
                            "confidence": None,
                            "recognized_words": 0,
                            "total_words": 0,
                        }
                        for index, page in enumerate(
                            document,
                            start=1,
                        )
                    ]

        text_path = self._save_ocr_text(
            sha256,
            page_results,
        )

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
            mean_confidence=self._calculate_mean_confidence(
                page_results
            ),
            ocr_text_path=text_path,
        )

    def _render_pdf(
        self,
        document: fitz.Document,
        sha256: str,
    ) -> list[str]:
        output_dir = self.render_dir / sha256
        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        rendered_pages = []

        zoom = self.render_dpi / 72
        matrix = fitz.Matrix(zoom, zoom)

        for index, page in enumerate(
            document,
            start=1,
        ):
            pixmap = page.get_pixmap(
                matrix=matrix,
                alpha=False,
            )

            output_path = (
                output_dir / f"pagina_{index:03d}.png"
            )

            pixmap.save(output_path)
            rendered_pages.append(output_path)

        return rendered_pages

    def _save_ocr_text(
        self,
        sha256: str,
        page_results: list[dict],
    ) -> str | None:
        if not page_results:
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
