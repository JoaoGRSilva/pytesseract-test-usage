
from __future__ import annotations

import shutil
from pathlib import Path

from config import (
    POD_PROCESSANDO_DIR,
    POD_PENDENTES_DIR,
    POD_PROCESSADOS_DIR,
    POD_ERROS_DIR,
    POD_DESTINO_ROOT,
)
from repositories.local_pod_repository import LocalPODRepository
from services.metadata_reader import carregar_metadados


class FileManager:
    def __init__(
        self,
        repository: LocalPODRepository | None = None,
        processando_dir: Path = POD_PROCESSANDO_DIR,
        pendentes_dir: Path = POD_PENDENTES_DIR,
        processados_dir: Path = POD_PROCESSADOS_DIR,
        erros_dir: Path = POD_ERROS_DIR,
        destino_root: Path = POD_DESTINO_ROOT,
    ):
        self.repository = repository or LocalPODRepository()
        self.processando_dir = Path(processando_dir)
        self.pendentes_dir = Path(pendentes_dir)
        self.processados_dir = Path(processados_dir)
        self.erros_dir = Path(erros_dir)
        self.destino_root = Path(destino_root)

    def preparar_estrutura(self) -> None:
        self.repository.preparar_estrutura()

        for pasta in (
            self.processando_dir,
            self.pendentes_dir,
            self.processados_dir,
            self.erros_dir,
            self.destino_root,
        ):
            pasta.mkdir(parents=True, exist_ok=True)

    def listar_documentos_prontos(self) -> list[dict]:
        documentos = []

        for arquivo in self.repository.listar_documentos_recebidos():
            caminho_json = arquivo.with_suffix(".json")

            try:
                metadados = carregar_metadados(
                    caminho_json,
                    arquivo_esperado=arquivo.name,
                )
            except Exception:
                # O documento permanece em Recebidos.
                # Não vamos processar sem metadados válidos.
                continue

            documentos.append({
                "arquivo": arquivo,
                "metadados": metadados,
            })

        return documentos

    def iniciar_processamento(
        self,
        documento: Path,
    ) -> tuple[Path, Path]:
        # Valida os metadados antes de retirar o arquivo
        # da pasta de recebimento.
        carregar_metadados(
            Path(documento).with_suffix(".json"),
            arquivo_esperado=Path(documento).name,
        )

        return self.repository.mover_para_processamento(
            documento,
            self.processando_dir,
        )

    def finalizar_pendente(self, documento: Path) -> tuple[Path, Path]:
        return self.repository.mover_para_status(
            documento,
            self.pendentes_dir,
        )

    def finalizar_processado(self, documento: Path) -> tuple[Path, Path]:
        return self.repository.mover_para_status(
            documento,
            self.processados_dir,
        )

    def registrar_erro(self, documento: Path) -> tuple[Path, Path]:
        return self.repository.mover_para_status(
            documento,
            self.erros_dir,
        )

    def publicar_documento(
        self,
        documento: Path,
        metadados: dict,
    ) -> Path:
        documento = Path(documento)

        if not documento.exists() or not documento.is_file():
            raise FileNotFoundError(documento)

        data = metadados.get("data_recebimento_dt")

        if data is None:
            data = carregar_metadados(
                documento.with_suffix(".json"),
                arquivo_esperado=documento.name,
            )["data_recebimento_dt"]

        # Estrutura: Canhotos / ano / mês / dia
        pasta_destino = (
            self.destino_root
            / f"{data.year:04d}"
            / f"{data.month:02d}"
            / f"{data.day:02d}"
        )
        pasta_destino.mkdir(parents=True, exist_ok=True)

        destino = pasta_destino / documento.name

        # Não sobrescreve um comprovante já publicado.
        if destino.exists():
            contador = 1

            while True:
                nome = (
                    f"{documento.stem}_{contador:03d}"
                    f"{documento.suffix}"
                )
                destino = pasta_destino / nome

                if not destino.exists():
                    break

                contador += 1

        shutil.copy2(documento, destino)

        return destino
