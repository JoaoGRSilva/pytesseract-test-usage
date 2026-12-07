from __future__ import annotations

import json
import os
import shutil
import tempfile

from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4


class IntegracaoOcupada(Exception):
    pass


@contextmanager
def bloqueio_local(caminho: Path):
    """
    Exclusão entre processos deste computador.

    Não é um bloqueio distribuído entre computadores.
    """
    caminho.parent.mkdir(parents=True, exist_ok=True)

    with caminho.open("a+b") as arquivo:
        arquivo.seek(0, os.SEEK_END)

        if arquivo.tell() == 0:
            arquivo.write(b"0")
            arquivo.flush()

        arquivo.seek(0)

        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(
                    arquivo.fileno(),
                    msvcrt.LK_NBLCK,
                    1,
                )

            else:
                import fcntl

                fcntl.flock(
                    arquivo.fileno(),
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )

        except OSError as exc:
            raise IntegracaoOcupada(
                "Outra execução está usando este controle."
            ) from exc

        try:
            yield

        finally:
            arquivo.seek(0)

            if os.name == "nt":
                msvcrt.locking(
                    arquivo.fileno(),
                    msvcrt.LK_UNLCK,
                    1,
                )

            else:
                fcntl.flock(
                    arquivo.fileno(),
                    fcntl.LOCK_UN,
                )


class PODIntegration:
    def __init__(
        self,
        repository,
        excel_writer,
        *,
        metadata_loader=None,
        extractor=None,
    ):
        self.repository = repository
        self.excel_writer = excel_writer
        self.metadata_loader = metadata_loader
        self.extractor = extractor

    def _metadados(self, documento):
        carregar = self.metadata_loader

        if carregar is None:
            from services.metadata_reader import carregar_metadados

            carregar = carregar_metadados

        return carregar(
            documento.with_suffix(".json"),
            arquivo_esperado=documento.name,
        )

    def _extrair(self, leitura):
        if self.extractor is not None:
            return self.extractor(leitura)

        from services.proof_extractor import extrair_do_resultado_documento
        from services.document_validator import validar_resultado_documento

        return validar_resultado_documento(
            extrair_do_resultado_documento(leitura)
        )

    @staticmethod
    def _elegiveis(resultado):
        return [
            comprovante
            for comprovante in resultado.get("comprovantes", [])
            if isinstance(comprovante.get("numero_nf"), str)
            and len(comprovante["numero_nf"]) == 9
            and comprovante["numero_nf"].isascii()
            and comprovante["numero_nf"].isdigit()
            and (comprovante.get("validacao") or {}).get(
                "identificacao_valida",
                False,
            )
        ]

    @staticmethod
    def _salvar_json(resultado, destino):
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporario = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=destino.parent,
                prefix=".pod-",
                suffix=".tmp",
                delete=False,
            ) as arquivo:
                temporario = Path(arquivo.name)

                json.dump(
                    resultado,
                    arquivo,
                    ensure_ascii=False,
                    indent=4,
                )

            os.replace(temporario, destino)

        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)

    def _publicar(
        self,
        file_manager,
        documento,
        resultado,
        sha256,
    ):
        data = datetime.fromisoformat(
            resultado["metadados_email"]["data_recebimento"]
            .replace("Z", "+00:00")
        )

        pasta = (
            Path(file_manager.destino_root)
            / f"{data.year:04d}"
            / f"{data.month:02d}"
            / f"{data.day:02d}"
            / sha256
        )

        pasta.mkdir(parents=True, exist_ok=True)

        existentes = [
            item
            for item in pasta.iterdir()
            if item.is_file()
            and not item.name.startswith(".pod-")
        ]

        for item in existentes:
            if self.repository.calcular_sha256(item) == sha256:
                return item

        if existentes:
            raise ValueError(
                "A pasta de publicação contém conteúdo "
                "diferente do hash esperado."
            )

        destino = pasta / documento.name
        temporario = pasta / f".pod-{uuid4().hex}.tmp"

        try:
            shutil.copy2(documento, temporario)

            if self.repository.calcular_sha256(temporario) != sha256:
                raise ValueError(
                    "O documento mudou durante a publicação."
                )

            os.replace(temporario, destino)

        finally:
            temporario.unlink(missing_ok=True)

        return destino

    def _verificar_historico(self, historico, sha256):
        caminho = historico["caminho_resultado"]

        if not caminho or not Path(caminho).is_file():
            raise ValueError(
                "O JSON registrado no histórico não está disponível."
            )

        salvo = json.loads(
            Path(caminho).read_text(encoding="utf-8")
        )

        if salvo.get("sha256") != sha256:
            raise ValueError(
                "O JSON registrado pertence a outro documento."
            )

        publicado = historico["caminho_publicado"]

        if publicado and (
            not Path(publicado).is_file()
            or self.repository.calcular_sha256(publicado) != sha256
        ):
            raise ValueError(
                "A publicação registrada não está disponível "
                "ou foi alterada."
            )

        if (
            historico["excel_registrado"]
            and not self.excel_writer.caminho_excel.is_file()
        ):
            raise ValueError(
                "A planilha registrada no histórico não está disponível."
            )

    def _origem_email(
        self,
        processador,
        documento,
        sha256,
        metadados,
    ):
        caminho = (
            Path(processador.resultados_dir)
            / sha256
            / "origem_email.json"
        )

        if not caminho.exists():
            self._salvar_json(
                {
                    "sha256": sha256,
                    "arquivo": documento.name,
                    "metadados_email": {
                        "data_recebimento": (
                            metadados["data_recebimento_dt"].isoformat()
                        ),
                        "remetente": metadados.get("remetente"),
                        "assunto": metadados.get("assunto"),
                        "id_email": metadados.get("id_email"),
                    },
                },
                caminho,
            )

        origem = json.loads(
            caminho.read_text(encoding="utf-8")
        )

        if origem.get("sha256") != sha256:
            raise ValueError(
                "Os metadados salvos pertencem a outro documento."
            )

        return origem

    @staticmethod
    def _arquivar(
        file_manager,
        documento,
        sha256,
        status,
        repetido=False,
    ):
        raiz = {
            "processado": file_manager.processados_dir,
            "pendente": file_manager.pendentes_dir,
            "erro": file_manager.erros_dir,
        }[status]

        pasta = Path(raiz) / sha256

        if documento.resolve().is_relative_to(pasta.resolve()):
            return documento

        if (
            repetido
            or (pasta / documento.name).exists()
            or (pasta / documento.with_suffix(".json").name).exists()
        ):
            pasta = pasta / "reenvios" / uuid4().hex

        pasta.mkdir(parents=True, exist_ok=True)

        destino, _ = file_manager.repository.mover_para_status(
            documento,
            pasta,
        )

        return Path(destino)

    def processar(self, processador, documento):
        documento = Path(documento)

        travas = {
            Path(
                str(self.repository.db_path.resolve())
                + ".pod.lock"
            ),
            Path(
                str(self.excel_writer.caminho_excel.resolve())
                + ".pod.lock"
            ),
        }

        try:
            with ExitStack() as pilha:
                for trava in sorted(travas, key=str):
                    pilha.enter_context(
                        bloqueio_local(trava)
                    )

                return self._processar(
                    processador,
                    documento,
                )

        except IntegracaoOcupada as exc:
            return {
                "sucesso": False,
                "status": "ocupado",
                "arquivo": documento.name,
                "erro": str(exc),
            }

        except Exception as exc:
            return {
                "sucesso": False,
                "status": "erro",
                "arquivo": documento.name,
                "erro": str(exc),
            }

    def _processar(self, processador, documento):
        banco = self.repository
        gestor = processador.file_manager

        atual = documento
        sha256 = None
        iniciado = False
        resumo_excel = None
        publicado = None

        try:
            metadados = self._metadados(documento)
            sha256 = banco.calcular_sha256(documento)

            origem = self._origem_email(
                processador,
                documento,
                sha256,
                metadados,
            )

            banco.registrar_documento(
                sha256,
                origem["arquivo"],
                origem["metadados_email"]["data_recebimento"],
            )

            historico = banco.buscar_documento(sha256)

            if historico["status"] in banco.STATUS_FINAIS:
                self._verificar_historico(
                    historico,
                    sha256,
                )

                atual = self._arquivar(
                    gestor,
                    atual,
                    sha256,
                    historico["status"],
                    repetido=True,
                )

                return {
                    "sucesso": True,
                    "status": "duplicado",
                    "arquivo": documento.name,
                    "arquivo_final": str(atual),
                    "status_original": historico["status"],
                    "resultado_json": historico["caminho_resultado"],
                    "arquivo_publicado": historico["caminho_publicado"],
                    "quantidade_comprovantes": (
                        historico["quantidade_comprovantes"]
                    ),
                }

            etapa = banco.preparar_retomada(sha256)

            if etapa is None:
                raise RuntimeError(
                    "O documento já foi finalizado."
                )

            iniciado = True

            if etapa == "processando":
                if (
                    documento.resolve().parent
                    != Path(gestor.processando_dir).resolve()
                ):
                    atual, _ = gestor.iniciar_processamento(
                        documento
                    )
                    atual = Path(atual)

                leitura = processador.document_reader.read(atual)

                if leitura.sha256 != sha256:
                    raise ValueError(
                        "O conteúdo mudou depois do início "
                        "do processamento."
                    )

                resultado = self._extrair(leitura)

                resultado["metadados_email"] = (
                    origem["metadados_email"]
                )
                resultado["sha256"] = sha256
                resultado["confianca_ocr_media"] = (
                    leitura.mean_confidence
                )

                caminho_json = (
                    Path(processador.resultados_dir)
                    / sha256
                    / "resultado.json"
                )

                self._salvar_json(
                    resultado,
                    caminho_json,
                )

                banco.registrar_extracao(
                    sha256,
                    {
                        "comprovantes": self._elegiveis(
                            resultado
                        )
                    },
                    caminho_json,
                )

                etapa = "extraido"

            else:
                self._verificar_historico(
                    historico,
                    sha256,
                )

                caminho_json = Path(
                    historico["caminho_resultado"]
                )

                resultado = json.loads(
                    caminho_json.read_text(
                        encoding="utf-8"
                    )
                )

                if resultado.get("sha256") != sha256:
                    raise ValueError(
                        "O resultado salvo não corresponde "
                        "ao documento."
                    )

            elegiveis = self._elegiveis(resultado)

            revisar = (
                processador._precisa_revisao(resultado)
                or len(elegiveis)
                != len(resultado.get("comprovantes", []))
                or any(
                    self.excel_writer.precisa_conferencia(
                        comprovante,
                        resultado,
                    )
                    for comprovante in elegiveis
                )
            )

            status_final = (
                "pendente"
                if revisar or not elegiveis
                else "processado"
            )

            if elegiveis:
                if etapa == "extraido":
                    publicado = self._publicar(
                        gestor,
                        atual,
                        resultado,
                        sha256,
                    )

                    banco.registrar_publicacao(
                        sha256,
                        publicado,
                    )

                    etapa = "publicado"

                else:
                    publicado = Path(
                        banco.buscar_documento(sha256)[
                            "caminho_publicado"
                        ]
                    )

                    if (
                        not publicado.is_file()
                        or banco.calcular_sha256(publicado)
                        != sha256
                    ):
                        raise ValueError(
                            "A publicação registrada não está "
                            "disponível ou foi alterada."
                        )

                if etapa == "publicado":
                    resumo_excel = (
                        self.excel_writer.registrar_resultado(
                            {
                                **resultado,
                                "comprovantes": elegiveis,
                            },
                            str(publicado.resolve()),
                        )
                    )

                    if (
                        resumo_excel.get("ignorados") != 0
                        or (
                            resumo_excel.get("inseridos", 0)
                            + resumo_excel.get("duplicados", 0)
                        )
                        != len(elegiveis)
                    ):
                        raise RuntimeError(
                            "O Excel não confirmou todos os "
                            "comprovantes elegíveis."
                        )

                    for comprovante in elegiveis:
                        banco.registrar_comprovante_excel(
                            sha256,
                            comprovante["numero_nf"],
                            comprovante.get("serie"),
                        )

                    banco.registrar_excel(sha256)

            atual = self._arquivar(
                gestor,
                atual,
                sha256,
                status_final,
            )

            if status_final == "pendente":
                banco.atualizar_status(
                    sha256,
                    "pendente",
                )

            else:
                banco.finalizar_documento(sha256)

            return {
                "sucesso": True,
                "status": status_final,
                "arquivo": documento.name,
                "arquivo_final": str(atual),
                "resultado_json": str(caminho_json),
                "arquivo_publicado": (
                    str(publicado)
                    if publicado
                    else None
                ),
                "quantidade_comprovantes": len(
                    resultado.get("comprovantes", [])
                ),
                "quantidade_pendencias": len(
                    resultado.get("pendencias", [])
                ),
                "quantidade_elegiveis_excel": len(elegiveis),
                "excel": resumo_excel,
            }

        except Exception as exc:
            erros = [str(exc)]

            if iniciado:
                try:
                    banco.registrar_erro(
                        sha256,
                        str(exc),
                    )

                except Exception as falha:
                    erros.append(
                        f"Histórico não atualizado: {falha}"
                    )

                if atual.is_file():
                    try:
                        atual = self._arquivar(
                            gestor,
                            atual,
                            sha256,
                            "erro",
                        )

                    except Exception as falha:
                        erros.append(
                            f"Documento preservado em "
                            f"{atual}: {falha}"
                        )

            return {
                "sucesso": False,
                "status": "erro",
                "arquivo": documento.name,
                "arquivo_final": (
                    str(atual)
                    if atual.is_file()
                    else None
                ),
                "erro": " | ".join(erros),
            }