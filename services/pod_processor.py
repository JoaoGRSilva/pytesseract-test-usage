
from __future__ import annotations

from pathlib import Path
import config

from config import (
    POD_RESULTADOS_DIR,
)
from repositories.local_pod_repository import LocalPODRepository
from services.document_reader import DocumentReader
from services.file_manager import FileManager
from services.proof_extractor import (
    extrair_do_resultado_documento,
    salvar_resultado_json,
)
from services.document_validator import validar_resultado_documento


class PODProcessor:
    def __init__(
        self,
        file_manager: FileManager | None = None,
        document_reader: DocumentReader | None = None,
        resultados_dir: Path = POD_RESULTADOS_DIR,
        integracao=None,
    ):
        self.file_manager = file_manager or FileManager()

        self.document_reader = (
            document_reader
            or DocumentReader(
                render_dir="output/rendered",
                ocr_enabled=True,
                ocr_language="por",
                render_dpi=300,
                ocr_text_dir="output/ocr",
            )
        )

        self.resultados_dir = Path(resultados_dir)
        self.integracao = integracao

    @staticmethod
    def _precisa_revisao(resultado: dict) -> bool:
        comprovantes = resultado.get("comprovantes", [])
        pendencias = resultado.get("pendencias", [])

        if not comprovantes:
            return True

        if any(
            comprovante.get("revisar_manualmente", False)
            or not comprovante.get("validacao", {}).get(
                "apto_processamento_automatico", False
            )
            for comprovante in comprovantes
        ):
            return True

        # Uma página identificada como CT-e não significa
        # necessariamente que o comprovante do mesmo arquivo
        # precisa de revisão.
        pendencias_relevantes = [
            pendencia
            for pendencia in pendencias
            if pendencia.get("motivo") != "documento_de_transporte"
        ]

        return bool(pendencias_relevantes)
    
    def processar_documento(self, documento: str | Path) -> dict:
        if not config.POD_PRODUCAO:
            return self._processar(documento)
        log = config.pod_logger()
        log.info("processamento_iniciado")
        try:
            retorno = self._processar(documento)
        except Exception as exc:
            log.error("processamento_falhou tipo=%s", type(exc).__name__)
            raise
        registrar = log.info if retorno.get("sucesso") else log.error
        registrar("processamento_finalizado status=%s", retorno.get("status"))
        return retorno

    def _processar(self, documento: str | Path) -> dict:
        if self.integracao is not None:
            return self.integracao.processar(self, documento)

        documento = Path(documento)
        documento_processado = None

        try:
            # 1. Move o documento e seus metadados para processamento.
            documento_processado, caminho_metadados = (
                self.file_manager.iniciar_processamento(documento)
            )

            # 2. Lê os metadados originais do e-mail.
            from services.metadata_reader import carregar_metadados

            metadados_email = carregar_metadados(
                caminho_metadados,
                arquivo_esperado=documento_processado.name,
            )

            # 3. Executa leitura e OCR.
            leitura = self.document_reader.read(documento_processado)

            # 4. Extrai os comprovantes.
            resultado = extrair_do_resultado_documento(leitura)

            # 5. Valida os campos independentemente do extrator.
            resultado = validar_resultado_documento(resultado)

            # 6. Acrescenta rastreabilidade do e-mail.
            resultado["metadados_email"] = {
                "data_recebimento": (
                    metadados_email["data_recebimento_dt"].isoformat()
                ),
                "remetente": metadados_email.get("remetente"),
                "assunto": metadados_email.get("assunto"),
                "id_email": metadados_email.get("id_email"),
            }

            resultado["sha256"] = leitura.sha256
            resultado["confianca_ocr_media"] = leitura.mean_confidence

            # 7. Salva o resultado em uma pasta identificada pelo hash.
            pasta_resultado = self.resultados_dir / leitura.sha256
            caminho_resultado = salvar_resultado_json(
                resultado,
                diretorio=pasta_resultado,
            )

            # 8. Decide o destino conforme a necessidade de revisão.
            if self._precisa_revisao(resultado):
                destino, _ = self.file_manager.finalizar_pendente(
                    documento_processado
                )
                status = "pendente"
            else:
                destino, _ = self.file_manager.finalizar_processado(
                    documento_processado
                )
                status = "processado"

            return {
                "sucesso": True,
                "status": status,
                "arquivo": documento.name,
                "arquivo_final": str(destino),
                "resultado_json": str(caminho_resultado),
                "quantidade_comprovantes": resultado.get(
                    "quantidade_comprovantes", 0
                ),
                "quantidade_pendencias": resultado.get(
                    "quantidade_pendencias", 0
                ),
            }

        except Exception as exc:
            # Se o documento já entrou em processamento,
            # tenta preservar o arquivo e seus metadados na pasta de erros.
            if (
                documento_processado is not None
                and documento_processado.exists()
            ):
                try:
                    self.file_manager.registrar_erro(
                        documento_processado
                    )
                except Exception:
                    pass

            return {
                "sucesso": False,
                "status": "erro",
                "arquivo": documento.name,
                "erro": str(exc),
            }

    def processar_lote(self) -> list[dict]:
        documentos = self.file_manager.listar_documentos_prontos()
        resultados = []

        for item in documentos:
            resultado = self.processar_documento(item["arquivo"])
            resultados.append(resultado)

        return resultados
