
from __future__ import annotations

import os
import shutil
import re
import config
import logging
from datetime import timedelta
import tempfile

from copy import copy
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from config import (
    POD_EXCEL_PATH,
    POD_EXCEL_SHEET,
    POD_EXCEL_TABLE,
    POD_EXCEL_BACKUP_DIR,
)


class ExcelWriterError(Exception):
    """Erro durante a atualização do controle Excel."""


class ExcelWriter:

    COLUNAS = (
        "Recebido em",
        "Nota Fiscal",
        "Série",
        "Nº do Frete",
        "Data da Entrega",
        "Recebedor",
        "Qualidade Leitura",
        "Conferência",
        "Motivo Conferência",
        "Ocorrência na Entrega",
        "Tipo Ocorrencia",
        "Detalhes da Ocorrência",
        "Status Lançamento",
        "Comprovante",
    )

    def __init__(
        self,
        caminho_excel: str | Path = POD_EXCEL_PATH,
        nome_aba: str = POD_EXCEL_SHEET,
        nome_tabela: str = POD_EXCEL_TABLE,
        backup_dir: str | Path = POD_EXCEL_BACKUP_DIR,
    ):
        self.caminho_excel = Path(caminho_excel)
        self.nome_aba = nome_aba
        self.nome_tabela = nome_tabela
        self.backup_dir = Path(backup_dir)

    @staticmethod
    def _texto(valor) -> str | None:
        if valor is None:
            return None

        texto = str(valor).strip()

        return texto or None

    @staticmethod
    def _data(valor):
        from datetime import date

        if not valor:
            return None

        if isinstance(valor, datetime):
            return valor.date()

        if isinstance(valor, date):
            return valor

        texto = str(valor).strip()

        try:
            return datetime.fromisoformat(
                texto.replace("Z", "+00:00")
            ).date()

        except ValueError:
            pass

        formatos = (
            "%d/%m/%Y",
            "%d/%m/%y",
            "%d-%m-%Y",
            "%d.%m.%Y",
        )

        for formato in formatos:
            try:
                return datetime.strptime(
                    texto, formato
                ).date()

            except ValueError:
                continue

        return None

    @staticmethod
    def _normalizar_identificador(valor) -> str:
        if valor is None:
            return ""

        texto = str(valor).strip()

        if texto.isdigit():
            return texto.lstrip("0") or "0"

        return texto

    def _validar_estrutura(self, workbook):
        if self.nome_aba not in workbook.sheetnames:
            raise ExcelWriterError(
                f"Aba não encontrada: {self.nome_aba}"
            )

        aba = workbook[self.nome_aba]

        if self.nome_tabela not in aba.tables:
            raise ExcelWriterError(
                f"Tabela não encontrada: {self.nome_tabela}"
            )

        tabela = aba.tables[self.nome_tabela]

        min_col, min_row, max_col, max_row = (
            range_boundaries(tabela.ref)
        )

        cabecalhos = tuple(
            aba.cell(min_row, coluna).value
            for coluna in range(min_col, max_col + 1)
        )

        if cabecalhos != self.COLUNAS:
            raise ExcelWriterError(
                "As colunas da tabela não correspondem "
                "à estrutura esperada."
            )

        if tabela.totalsRowCount or tabela.totalsRowShown:
            raise ExcelWriterError(
                "Tabelas com linha de totais ainda "
                "não são suportadas."
            )

        return aba, tabela, min_col, min_row, max_col, max_row

    def _criar_backup(self) -> Path:
        self.backup_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        destino = self.backup_dir / (
            f"{self.caminho_excel.stem}_"
            f"{timestamp}.xlsx"
        )

        shutil.copy2(
            self.caminho_excel,
            destino,
        )

        return destino

    def _backups_vencidos(self, agora=None):
        """Usa a data do nome porque copy2 preserva a data do Excel original."""
        if not self.backup_dir.is_dir() or self.backup_dir.is_symlink():
            return []
        if getattr(self.backup_dir, "is_junction", lambda: False)():
            return []
        limite = (agora or datetime.now()) - timedelta(days=config.POD_BACKUP_DIAS)
        prefixo = self.caminho_excel.stem + "_"
        candidatos = []
        for item in self.backup_dir.iterdir():
            if not item.name.startswith(prefixo) or item.suffix != ".xlsx":
                continue
            marca = item.stem[len(prefixo):]
            if not re.fullmatch(r"[0-9]{8}_[0-9]{6}_[0-9]{6}", marca):
                continue
            if item.is_symlink() or not item.is_file() or item.samefile(self.caminho_excel):
                continue
            try:
                criado = datetime.strptime(marca, "%Y%m%d_%H%M%S_%f")
            except ValueError:
                continue
            candidatos.append((criado, item))
        candidatos.sort(reverse=True)
        return [p for data, p in candidatos[config.POD_BACKUP_MINIMO:] if data < limite]

    def _aplicar_retencao(self, atual):
        if not config.POD_LIMPAR_BACKUPS:
            return
        try:
            removidos = 0
            for item in self._backups_vencidos():
                if item != atual and not item.is_symlink():
                    item.unlink()
                    removidos += 1
            config.pod_logger().info("backups_removidos=%d", removidos)
        except OSError as exc:
            # A gravação do Excel já ocorreu. Não repetir a operação.
            logging.getLogger("pod.operacao").warning(
                "retencao_incompleta tipo=%s", type(exc).__name__
            )

    def _gerar_chave(
        self,
        numero_nf,
        serie,
        numero_frete,
        comprovante,
    ) -> tuple:

        return (
            self._normalizar_identificador(numero_nf),
            self._normalizar_identificador(serie),
        )

    def _listar_chaves_existentes(
        self,
        aba,
        min_col: int,
        min_row: int,
        max_row: int,
    ) -> set[tuple]:

        chaves = set()

        for linha in range(min_row + 1, max_row + 1):

            nf = aba.cell(linha, min_col + 1).value
            serie = aba.cell(linha, min_col + 2).value
            frete = aba.cell(linha, min_col + 3).value

            celula_link = aba.cell(
                linha,
                min_col + 13,
            )

            link = (
                celula_link.hyperlink.target
                if celula_link.hyperlink
                else celula_link.value
            )

            if nf is not None:
                chaves.add(
                    self._gerar_chave(
                        nf,
                        serie,
                        frete,
                        link,
                    )
                )

        return chaves


    def _montar_linha(
        self,
        comprovante: dict,
        resultado: dict,
        link_comprovante: str,
    ) -> list:

        metadados = resultado.get("metadados_email", {})
        validacao = comprovante.get("validacao", {})

        data_recebimento = self._data(
            metadados.get("data_recebimento")
        )

        data_entrega = self._data(
            comprovante.get("data_entrega")
        )

        status_data = comprovante.get(
            "data_entrega_status"
        )

        motivo_data = None

        if status_data == "incompleta":
            motivo_data = "Data da entrega incompleta"

        elif status_data == "invalida":
            motivo_data = "Data da entrega inválida"

        elif status_data == "nao_reconhecida":
            motivo_data = "Data da entrega não reconhecida"

        elif status_data == "ausente":
            motivo_data = "Data da entrega ausente"

        elif data_entrega is None:
            motivo_data = "Data da entrega ausente ou inválida"

        elif (
            data_recebimento is not None
            and data_entrega > data_recebimento
        ):
            motivo_data = (
                "Data da entrega posterior ao "
                "recebimento do comprovante"
            )

        if motivo_data:
            data_entrega = None

        revisar = (
            comprovante.get(
                "revisar_manualmente", False
            )
            or not validacao.get(
                "apto_processamento_automatico", False
            )
            or motivo_data is not None
        )

        motivos = []

        campos_ausentes = validacao.get(
            "campos_ausentes", []
        )

        campos_invalidos = validacao.get(
            "campos_invalidos", []
        )

        if campos_ausentes:
            motivos.append(
                "Campos ausentes: "
                + ", ".join(campos_ausentes)
            )

        if campos_invalidos:
            motivos.append(
                "Campos inválidos: "
                + ", ".join(campos_invalidos)
            )

        if motivo_data:
            motivos.append(motivo_data)

        if revisar and not motivos:
            motivos.append(
                "Necessária conferência manual"
            )

        qualidade = (
            "Completa"
            if validacao.get("completo")
            and motivo_data is None
            else "Parcial"
        )

        ocorrencia = comprovante.get(
            "possui_ocorrencia"
        )

        if ocorrencia is True:
            ocorrencia_excel = "Sim"

        elif ocorrencia is False:
            ocorrencia_excel = "Não"

        else:
            ocorrencia_excel = None

        return [
            data_recebimento,
            self._texto(comprovante.get("numero_nf")),
            self._texto(comprovante.get("serie")),
            self._texto(comprovante.get("numero_frete")),
            data_entrega,
            self._texto(comprovante.get("recebedor")),
            qualidade,
            "Pendente" if revisar else "Automática",
            "; ".join(motivos) if motivos else None,
            ocorrencia_excel,
            self._texto(comprovante.get("tipo_ocorrencia")),
            self._texto(comprovante.get("ocorrencia_descricao")),
            "Pendente",
            link_comprovante,
        ]

    @staticmethod
    def _copiar_formatacao(
        aba,
        linha_origem: int,
        linha_destino: int,
        min_col: int,
        max_col: int,
    ) -> None:

        for coluna in range(min_col, max_col + 1):

            origem = aba.cell(
                linha_origem,
                coluna,
            )

            destino = aba.cell(
                linha_destino,
                coluna,
            )

            if origem.has_style:
                destino._style = copy(origem._style)

        altura = aba.row_dimensions[
            linha_origem
        ].height

        if altura is not None:
            aba.row_dimensions[
                linha_destino
            ].height = altura

    def _salvar_atomicamente(
        self,
        workbook,
    ) -> None:

        temporario = None

        try:
            with tempfile.NamedTemporaryFile(
                suffix=".xlsx",
                dir=self.caminho_excel.parent,
                delete=False,
            ) as arquivo:
                temporario = Path(arquivo.name)

            workbook.save(temporario)

            os.replace(
                temporario,
                self.caminho_excel,
            )

        except PermissionError as exc:
            raise ExcelWriterError(
                "Não foi possível atualizar o Excel. "
                "Verifique se a planilha está aberta "
                "ou bloqueada."
            ) from exc

        finally:
            if temporario and temporario.exists():
                temporario.unlink()

    def registrar_resultado(
        self,
        resultado: dict,
        link_comprovante: str,
    ) -> dict:

        if not self.caminho_excel.is_file():
            raise ExcelWriterError(
                f"Planilha não encontrada: "
                f"{self.caminho_excel}"
            )

        if not link_comprovante:
            raise ExcelWriterError(
                "Link do comprovante não informado."
            )

        workbook = None

        inseridos = 0
        duplicados = 0
        ignorados = 0
        backup = None

        try:
            workbook = load_workbook(
                self.caminho_excel
            )

            (
                aba,
                tabela,
                min_col,
                min_row,
                max_col,
                max_row,
            ) = self._validar_estrutura(workbook)

            chaves = self._listar_chaves_existentes(
                aba,
                min_col,
                min_row,
                max_row,
            )

            for comprovante in resultado.get(
                "comprovantes", []
            ):

                validacao = comprovante.get(
                    "validacao", {}
                )

                if (
                    not comprovante.get("numero_nf")
                    or not validacao.get(
                        "identificacao_valida", False
                    )
                ):
                    ignorados += 1
                    continue

                chave = self._gerar_chave(
                    comprovante.get("numero_nf"),
                    comprovante.get("serie"),
                    comprovante.get("numero_frete"),
                    link_comprovante,
                )

                if chave in chaves:
                    duplicados += 1
                    continue

                nova_linha = max_row + 1

                # Evita sobrescrever dados existentes
                # abaixo da tabela.
                if any(
                    aba.cell(nova_linha, coluna).value
                    is not None
                    for coluna in range(
                        min_col, max_col + 1
                    )
                ):
                    raise ExcelWriterError(
                        "Existem dados abaixo da tabela."
                    )

                if max_row > min_row:
                    self._copiar_formatacao(
                        aba,
                        max_row,
                        nova_linha,
                        min_col,
                        max_col,
                    )

                valores = self._montar_linha(
                    comprovante,
                    resultado,
                    link_comprovante,
                )

                for indice, valor in enumerate(valores):
                    celula = aba.cell(
                        nova_linha,
                        min_col + indice,
                    )

                    celula.value = valor

                    # Impede que texto vindo do OCR
                    # seja interpretado como fórmula.
                    if isinstance(valor, str):
                        celula.data_type = "s"

                # Mantém identificadores como texto,
                # preservando zeros à esquerda.
                for indice in (1, 2, 3):
                    aba.cell(
                        nova_linha,
                        min_col + indice,
                    ).number_format = "@"

                for indice in (0, 4):
                    aba.cell(
                        nova_linha,
                        min_col + indice,
                    ).number_format = "dd/mm/yyyy"

                celula_link = aba.cell(
                    nova_linha,
                    min_col + 13,
                )

                celula_link.value = "Abrir comprovante"
                celula_link.hyperlink = link_comprovante

                max_row = nova_linha
                chaves.add(chave)
                inseridos += 1

            if inseridos:

                inicio = aba.cell(
                    min_row,
                    min_col,
                ).coordinate

                fim = aba.cell(
                    max_row,
                    max_col,
                ).coordinate

                tabela.ref = f"{inicio}:{fim}"

                if tabela.autoFilter:
                    tabela.autoFilter.ref = tabela.ref

                backup = self._criar_backup()

                self._salvar_atomicamente(
                    workbook
                )
                self._aplicar_retencao(backup)

            return {
                "inseridos": inseridos,
                "duplicados": duplicados,
                "ignorados": ignorados,
                "arquivo": str(self.caminho_excel),
                "backup": str(backup) if backup else None,
            }

        except ExcelWriterError:
            raise

        except Exception as exc:
            raise ExcelWriterError(
                f"Erro ao atualizar o controle: {exc}"
            ) from exc

        finally:
            if workbook is not None:
                workbook.close()

    def precisa_conferencia(
        self,
        comprovante: dict,
        resultado: dict,
    ) -> bool:
        """Aplica a mesma regra usada na coluna Conferência."""
        linha = self._montar_linha(
            comprovante,
            resultado,
            "",
        )

        return linha[7] == "Pendente"