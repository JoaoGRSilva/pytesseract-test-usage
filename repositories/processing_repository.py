
from __future__ import annotations

import hashlib
import json
import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from config import POD_DB_PATH


class ProcessingRepositoryError(Exception):
    """Erro no histórico de processamento."""


class ProcessingRepository:

    STATUS_VALIDOS = {
        "recebido",
        "processando",
        "extraido",
        "publicado",
        "registrado_excel",
        "processado",
        "pendente",
        "erro",
    }

    STATUS_FINAIS = {
        "processado",
        "pendente",
    }

    def __init__(
        self,
        db_path: str | Path = POD_DB_PATH,
    ):
        self.db_path = Path(db_path)

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._inicializar()

    @staticmethod
    def _agora() -> str:
        return datetime.now(
            timezone.utc
        ).isoformat()

    @contextmanager
    def _conectar(self):

        conexao = sqlite3.connect(
            self.db_path,
            timeout=30,
        )

        conexao.row_factory = sqlite3.Row

        try:
            conexao.execute(
                "PRAGMA foreign_keys = ON"
            )

            yield conexao

            conexao.commit()

        except Exception:
            conexao.rollback()
            raise

        finally:
            conexao.close()

    def _inicializar(self) -> None:

        with self._conectar() as conexao:

            conexao.executescript(
                """
                CREATE TABLE IF NOT EXISTS documentos (
                    sha256 TEXT PRIMARY KEY,
                    nome_arquivo TEXT NOT NULL,
                    status TEXT NOT NULL,
                    data_recebimento TEXT,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    tentativas INTEGER NOT NULL DEFAULT 0,
                    quantidade_comprovantes INTEGER
                        NOT NULL DEFAULT 0,
                    caminho_resultado TEXT,
                    caminho_publicado TEXT,
                    excel_registrado INTEGER
                        NOT NULL DEFAULT 0,
                    erro TEXT
                );

                CREATE TABLE IF NOT EXISTS comprovantes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    documento_sha256 TEXT NOT NULL,
                    numero_nf TEXT NOT NULL,
                    serie TEXT NOT NULL DEFAULT '',
                    numero_frete TEXT,
                    dados_json TEXT NOT NULL,
                    excel_registrado INTEGER
                        NOT NULL DEFAULT 0,
                    criado_em TEXT NOT NULL,

                    FOREIGN KEY (documento_sha256)
                        REFERENCES documentos(sha256),

                    UNIQUE (
                        documento_sha256,
                        numero_nf,
                        serie
                    )
                );

                CREATE INDEX IF NOT EXISTS
                    idx_documentos_status
                ON documentos(status);

                CREATE INDEX IF NOT EXISTS
                    idx_comprovantes_nf
                ON comprovantes(numero_nf, serie);
                """
            )

    @staticmethod
    def calcular_sha256(
        arquivo: str | Path,
    ) -> str:

        arquivo = Path(arquivo)

        hash_documento = hashlib.sha256()

        with arquivo.open("rb") as f:

            for bloco in iter(
                lambda: f.read(1024 * 1024),
                b"",
            ):
                hash_documento.update(bloco)

        return hash_documento.hexdigest()

    @staticmethod
    def _validar_sha256(sha256: str) -> str:

        sha256 = str(sha256).strip().lower()

        if (
            len(sha256) != 64
            or any(
                caractere not in "0123456789abcdef"
                for caractere in sha256
            )
        ):
            raise ProcessingRepositoryError(
                "SHA256 inválido."
            )

        return sha256

    @staticmethod
    def _identificador(valor) -> str:

        if valor is None:
            return ""

        texto = str(valor).strip()

        if texto.isdigit():
            return texto.lstrip("0") or "0"

        return texto

    def registrar_documento(
        self,
        sha256: str,
        nome_arquivo: str,
        data_recebimento: str | None = None,
    ) -> bool:

        sha256 = self._validar_sha256(sha256)
        agora = self._agora()

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                INSERT INTO documentos (
                    sha256,
                    nome_arquivo,
                    status,
                    data_recebimento,
                    criado_em,
                    atualizado_em
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(sha256) DO NOTHING
                """,
                (
                    sha256,
                    nome_arquivo,
                    "recebido",
                    data_recebimento,
                    agora,
                    agora,
                ),
            )

            return cursor.rowcount == 1

    def buscar_documento(
        self,
        sha256: str,
    ) -> dict | None:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            registro = conexao.execute(
                """
                SELECT *
                FROM documentos
                WHERE sha256 = ?
                """,
                (sha256,),
            ).fetchone()

            return (
                dict(registro)
                if registro is not None
                else None
            )

    def documento_concluido(
        self,
        sha256: str,
    ) -> bool:

        documento = self.buscar_documento(
            sha256
        )

        return bool(
            documento
            and documento["status"] == "processado"
            and documento["excel_registrado"]
        )

    def iniciar_processamento(
        self,
        sha256: str,
    ) -> bool:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE documentos
                SET
                    status = 'processando',
                    tentativas = tentativas + 1,
                    atualizado_em = ?,
                    erro = NULL
                WHERE sha256 = ?
                  AND status IN ('recebido', 'erro')
                  AND excel_registrado = 0
                  AND caminho_resultado IS NULL
                  AND caminho_publicado IS NULL
                """,
                (
                    self._agora(),
                    sha256,
                ),
            )

            return cursor.rowcount == 1

    def atualizar_status(
        self,
        sha256: str,
        status: str,
        erro: str | None = None,
    ) -> None:

        sha256 = self._validar_sha256(sha256)

        if status not in self.STATUS_VALIDOS:
            raise ProcessingRepositoryError(
                f"Status inválido: {status}"
            )

        # Esses estados exigem o registro das
        # respectivas evidências de processamento.
        if status not in {"pendente", "erro"}:
            raise ProcessingRepositoryError(
                "Utilize o método específico da etapa."
            )

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE documentos
                SET
                    status = ?,
                    atualizado_em = ?,
                    erro = ?
                WHERE sha256 = ?
                  AND status != 'processado'
                """,
                (
                    status,
                    self._agora(),
                    erro,
                    sha256,
                ),
            )

            if cursor.rowcount != 1:
                raise ProcessingRepositoryError(
                    "Documento inexistente ou concluído."
                )

    def registrar_extracao(
        self,
        sha256: str,
        resultado: dict,
        caminho_resultado: str | Path,
    ) -> int:

        sha256 = self._validar_sha256(sha256)

        inseridos = 0

        with self._conectar() as conexao:

            documento = conexao.execute(
                """
                SELECT status
                FROM documentos
                WHERE sha256 = ?
                """,
                (sha256,),
            ).fetchone()

            if (
                documento is None
                or documento["status"] != "processando"
            ):
                raise ProcessingRepositoryError(
                    "Documento não está em processamento."
                )

            for comprovante in resultado.get(
                "comprovantes", []
            ):

                nf = self._identificador(
                    comprovante.get("numero_nf")
                )

                serie = self._identificador(
                    comprovante.get("serie")
                )

                if not nf:
                    continue

                cursor = conexao.execute(
                    """
                    INSERT INTO comprovantes (
                        documento_sha256,
                        numero_nf,
                        serie,
                        numero_frete,
                        dados_json,
                        criado_em
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(
                        documento_sha256,
                        numero_nf,
                        serie
                    ) DO NOTHING
                    """,
                    (
                        sha256,
                        nf,
                        serie,
                        comprovante.get("numero_frete"),
                        json.dumps(
                            comprovante,
                            ensure_ascii=False,
                        ),
                        self._agora(),
                    ),
                )

                inseridos += cursor.rowcount

            quantidade = conexao.execute(
                """
                SELECT COUNT(*)
                FROM comprovantes
                WHERE documento_sha256 = ?
                """,
                (sha256,),
            ).fetchone()[0]

            conexao.execute(
                """
                UPDATE documentos
                SET
                    status = 'extraido',
                    quantidade_comprovantes = ?,
                    caminho_resultado = ?,
                    atualizado_em = ?
                WHERE sha256 = ?
                """,
                (
                    quantidade,
                    str(caminho_resultado),
                    self._agora(),
                    sha256,
                ),
            )

        return inseridos

    def registrar_publicacao(
        self,
        sha256: str,
        caminho_publicado: str | Path,
    ) -> None:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE documentos
                SET
                    status = 'publicado',
                    caminho_publicado = ?,
                    atualizado_em = ?
                WHERE sha256 = ?
                  AND status = 'extraido'
                """,
                (
                    str(caminho_publicado),
                    self._agora(),
                    sha256,
                ),
            )

            if cursor.rowcount != 1:
                raise ProcessingRepositoryError(
                    "Documento não está apto à publicação."
                )

    def registrar_comprovante_excel(
        self,
        sha256: str,
        numero_nf: str,
        serie: str | None = None,
    ) -> None:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE comprovantes
                SET excel_registrado = 1
                WHERE documento_sha256 = ?
                  AND numero_nf = ?
                  AND serie = ?
                  AND EXISTS (
                      SELECT 1
                      FROM documentos
                      WHERE sha256 = ?
                        AND status = 'publicado'
                  )
                """,
                (
                    sha256,
                    self._identificador(numero_nf),
                    self._identificador(serie),
                    sha256,
                ),
            )

            if cursor.rowcount != 1:
                raise ProcessingRepositoryError(
                    "Comprovante não encontrado ou "
                    "documento não publicado."
                )

    def registrar_excel(
        self,
        sha256: str,
    ) -> None:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE documentos
                SET
                    status = 'registrado_excel',
                    excel_registrado = 1,
                    atualizado_em = ?
                WHERE sha256 = ?
                  AND status = 'publicado'
                  AND quantidade_comprovantes > 0
                  AND NOT EXISTS (
                      SELECT 1
                      FROM comprovantes
                      WHERE documento_sha256 = ?
                        AND excel_registrado = 0
                  )
                """,
                (
                    self._agora(),
                    sha256,
                    sha256,
                ),
            )

            if cursor.rowcount != 1:
                raise ProcessingRepositoryError(
                    "Existem etapas ou comprovantes pendentes."
                )

    def finalizar_documento(
        self,
        sha256: str,
    ) -> None:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            cursor = conexao.execute(
                """
                UPDATE documentos
                SET
                    status = 'processado',
                    atualizado_em = ?,
                    erro = NULL
                WHERE sha256 = ?
                  AND status = 'registrado_excel'
                  AND excel_registrado = 1
                  AND caminho_publicado IS NOT NULL
                  AND caminho_resultado IS NOT NULL
                """,
                (
                    self._agora(),
                    sha256,
                ),
            )

            if cursor.rowcount != 1:
                raise ProcessingRepositoryError(
                    "Documento possui etapas pendentes."
                )

    def registrar_erro(
        self,
        sha256: str,
        erro: str,
    ) -> None:

        self.atualizar_status(
            sha256,
            status="erro",
            erro=erro,
        )

    def listar_comprovantes(
        self,
        sha256: str,
    ) -> list[dict]:

        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:

            registros = conexao.execute(
                """
                SELECT *
                FROM comprovantes
                WHERE documento_sha256 = ?
                ORDER BY id
                """,
                (sha256,),
            ).fetchall()

            return [
                dict(registro)
                for registro in registros
            ]

    def listar_documentos(
        self,
        status: str | None = None,
    ) -> list[dict]:

        with self._conectar() as conexao:

            if status is None:

                registros = conexao.execute(
                    """
                    SELECT *
                    FROM documentos
                    ORDER BY criado_em
                    """
                ).fetchall()

            else:

                registros = conexao.execute(
                    """
                    SELECT *
                    FROM documentos
                    WHERE status = ?
                    ORDER BY criado_em
                    """,
                    (status,),
                ).fetchall()

            return [
                dict(registro)
                for registro in registros
            ]

    def obter_resumo(self) -> dict:

        resumo = {
            status: 0
            for status in sorted(self.STATUS_VALIDOS)
        }

        with self._conectar() as conexao:

            registros = conexao.execute(
                """
                SELECT status, COUNT(*) AS quantidade
                FROM documentos
                GROUP BY status
                """
            ).fetchall()

            for registro in registros:

                resumo[registro["status"]] = (
                    registro["quantidade"]
                )

        resumo["total"] = sum(resumo.values())

        return resumo


    def preparar_retomada(self, sha256: str) -> str | None:
        """
        Restaura a etapa persistida.

        Deve ser chamado sob o bloqueio exclusivo da integração.
        """
        sha256 = self._validar_sha256(sha256)

        with self._conectar() as conexao:
            conexao.execute("BEGIN IMMEDIATE")

            registro = conexao.execute(
                "SELECT * FROM documentos WHERE sha256 = ?",
                (sha256,),
            ).fetchone()

            if registro is None:
                raise ProcessingRepositoryError(
                    "Documento não registrado."
                )

            if registro["status"] in self.STATUS_FINAIS:
                return None

            if registro["excel_registrado"]:
                if (
                    not registro["caminho_publicado"]
                    or not registro["caminho_resultado"]
                ):
                    raise ProcessingRepositoryError(
                        "Histórico de Excel inconsistente."
                    )

                etapa = "registrado_excel"

            elif registro["caminho_publicado"]:
                if not registro["caminho_resultado"]:
                    raise ProcessingRepositoryError(
                        "Publicação sem resultado salvo."
                    )

                etapa = "publicado"

            elif registro["caminho_resultado"]:
                etapa = "extraido"

            else:
                etapa = "processando"

            conexao.execute(
                """
                UPDATE documentos
                SET
                    status = ?,
                    tentativas = tentativas + 1,
                    atualizado_em = ?,
                    erro = NULL
                WHERE sha256 = ?
                """,
                (etapa, self._agora(), sha256),
            )

            return etapa