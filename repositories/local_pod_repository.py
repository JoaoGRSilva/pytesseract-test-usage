
from __future__ import annotations

import shutil
import time
from pathlib import Path

from config import (
    POD_EXTENSOES_SUPORTADAS,
    POD_PASTAS,
    POD_RECEBIDOS_DIR,
    POD_TEMPO_ESTABILIDADE_SEGUNDOS,
)


class LocalPODRepository:
    def __init__(
        self,
        recebidos_dir: Path = POD_RECEBIDOS_DIR,
        pastas: list[Path] | None = None,
        extensoes: set[str] | None = None,
        tempo_estabilidade: int = POD_TEMPO_ESTABILIDADE_SEGUNDOS,
    ):
        self.recebidos_dir = Path(recebidos_dir)
        self.pastas = pastas or POD_PASTAS
        self.extensoes = extensoes or POD_EXTENSOES_SUPORTADAS
        self.tempo_estabilidade = tempo_estabilidade

    def preparar_estrutura(self) -> None:
        for pasta in self.pastas:
            Path(pasta).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _arquivo_disponivel_localmente(caminho: Path) -> bool:
        try:
            atributos = caminho.stat().st_file_attributes
        except (AttributeError, OSError):
            return True

        # Atributos do Windows:
        # OFFLINE: arquivo não disponível localmente.
        # RECALL_ON_OPEN / RECALL_ON_DATA_ACCESS:
        # arquivo sob demanda do OneDrive.
        atributos_somente_online = (
            0x1000 | 0x00040000 | 0x00400000
        )

        return not bool(atributos & atributos_somente_online)

    def arquivo_estavel(self, caminho: Path) -> bool:
        caminho = Path(caminho)

        if not caminho.exists() or not caminho.is_file():
            return False

        try:
            stat = caminho.stat()

            if stat.st_size <= 0:
                return False

            idade = time.time() - stat.st_mtime

            if idade < self.tempo_estabilidade:
                return False

            if not self._arquivo_disponivel_localmente(caminho):
                return False

            return True

        except OSError:
            return False

    def listar_documentos_recebidos(self) -> list[Path]:
        if not self.recebidos_dir.exists():
            return []

        documentos = []

        for caminho in self.recebidos_dir.iterdir():
            if not caminho.is_file():
                continue

            if caminho.suffix.lower() not in self.extensoes:
                continue

            if not self.arquivo_estavel(caminho):
                continue

            caminho_json = caminho.with_suffix(".json")

            if not self.arquivo_estavel(caminho_json):
                continue

            documentos.append(caminho)

        return sorted(documentos, key=lambda p: p.name.lower())

    @staticmethod
    def _mover_par(
        documento: Path,
        destino_dir: Path,
    ) -> tuple[Path, Path]:
        documento = Path(documento)
        json_origem = documento.with_suffix(".json")
        destino_dir = Path(destino_dir)

        if not documento.exists():
            raise FileNotFoundError(documento)

        if not json_origem.exists():
            raise FileNotFoundError(
                f"Metadados não encontrados: {json_origem}"
            )

        destino_dir.mkdir(parents=True, exist_ok=True)

        novo_documento = destino_dir / documento.name
        novo_json = destino_dir / json_origem.name

        if novo_documento.exists() or novo_json.exists():
            raise FileExistsError(
                f"Já existe um arquivo com esse nome em {destino_dir}"
            )

        # Move o documento e depois o JSON.
        shutil.move(str(documento), str(novo_documento))

        try:
            shutil.move(str(json_origem), str(novo_json))
        except Exception:
            # Tenta devolver o documento à origem.
            if novo_documento.exists():
                shutil.move(str(novo_documento), str(documento))
            raise

        return novo_documento, novo_json

    def mover_para_processamento(
        self,
        documento: Path,
        destino_dir: Path,
    ) -> tuple[Path, Path]:
        if not self.arquivo_estavel(documento):
            raise RuntimeError(
                f"Documento ainda não está pronto: {documento.name}"
            )

        json_origem = Path(documento).with_suffix(".json")

        if not self.arquivo_estavel(json_origem):
            raise RuntimeError(
                f"Metadados ainda não estão prontos: {json_origem.name}"
            )

        return self._mover_par(documento, destino_dir)

    def mover_para_status(
        self,
        documento: Path,
        destino_dir: Path,
    ) -> tuple[Path, Path]:
        return self._mover_par(documento, destino_dir)
