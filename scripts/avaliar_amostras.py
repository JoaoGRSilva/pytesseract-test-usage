from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.document_validator import validar_resultado_documento
from services.quality_report import gerar_relatorio_qualidade


def main():
    parser = argparse.ArgumentParser(
        description="Avalia completude e consistência estrutural dos JSONs POD."
    )
    parser.add_argument(
        "--entrada",
        type=Path,
        default=Path("output/extracted"),
        help="Pasta com os JSONs de extração.",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=Path("output/quality/relatorio_qualidade.json"),
        help="Caminho do relatório JSON.",
    )
    args = parser.parse_args()

    arquivos = sorted(args.entrada.glob("*.json"))
    if not arquivos:
        print(f"Nenhum JSON encontrado em: {args.entrada}")
        return

    resultados = []
    for arquivo in arquivos:
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            resultados.append(validar_resultado_documento(dados))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Arquivo ignorado ({arquivo.name}): {exc}")

    if not resultados:
        print("Nenhum resultado válido para avaliar.")
        return

    relatorio = gerar_relatorio_qualidade(resultados, args.saida)
    print(f"Documentos avaliados: {relatorio['total_documentos']}")
    print(f"Comprovantes: {relatorio['total_comprovantes']}")
    print(f"Pendências: {relatorio['total_pendencias']}")
    print(f"Elegíveis para o Excel: {relatorio['total_elegiveis_excel']}")
    print(f"Sem NF elegível: {relatorio['total_nao_elegiveis_excel']}")
    print(f"Conferência pendente no Excel: {relatorio['total_conferencia_pendente_excel']}")
    print(f"Aptos automaticamente: {relatorio['total_aptos_automaticamente']}")
    print(f"Relatório salvo em: {args.saida}")


if __name__ == "__main__":
    main()
