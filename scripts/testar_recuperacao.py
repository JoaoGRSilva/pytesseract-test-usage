from __future__ import annotations

import json
import sys
from pathlib import Path
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from services.receipt_recovery import ReceiptRecovery


INPUT_DIR = ROOT / "input"

RESULTADOS_DIR = ROOT / "output" / "reprocessed"

OUTPUT_DIR = ROOT / "output" / "recovery"


def main():

    inicio = perf_counter()

    recovery = ReceiptRecovery(
        language="eng",
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    arquivos = sorted(
        RESULTADOS_DIR.glob("*.json")
    )

    if not arquivos:
        print("Nenhum JSON de extração encontrado.")
        return

    resultados = []
    erros = []

    nfs_existentes = set()
    nfs_recuperadas = set()

    documentos = []

    for arquivo in arquivos:
        dados = json.loads(
            arquivo.read_text(encoding="utf-8-sig")
        )

        comprovantes = dados.get("comprovantes", [])

        for comprovante in comprovantes:
            nf = comprovante.get("numero_nf")

            if nf:
                nfs_existentes.add(nf)

        if comprovantes:
            continue

        caminho = INPUT_DIR / Path(
            dados["arquivo"]
        ).name

        if caminho.suffix.lower() not in recovery.EXTENSIONS:
            continue

        documentos.append(caminho)

    print("=" * 65)
    print("RECUPERAÇÃO DE COMPROVANTES")
    print("=" * 65)

    print(f"Documentos selecionados: {len(documentos)}")
    print(f"NFs distintas existentes: {len(nfs_existentes)}")
    print()

    for indice, caminho in enumerate(
        documentos,
        start=1,
    ):

        print(
            f"[{indice}/{len(documentos)}] "
            f"{caminho.name}"
        )

        try:
            resultado = recovery.recuperar(caminho)

            resultados.append(resultado.to_dict())

            print(f"  Rotação: {resultado.giro}°")

            for regiao in resultado.regioes:

                print(f"  Região: {regiao.regiao}")
                print(f"  Leituras: {regiao.leituras}")
                print(f"  NF sugerida: {regiao.sugestao_nf}")
                print(f"  Motivo: {regiao.motivo}")

                if regiao.sugestao_nf:
                    nfs_recuperadas.add(
                        regiao.sugestao_nf
                    )

            print("-" * 65)

        except Exception as exc:
            erros.append({
                "arquivo": caminho.name,
                "erro": str(exc),
            })

            print(f"  ERRO: {exc}")

    novas_nfs = nfs_recuperadas - nfs_existentes

    duplicadas = nfs_recuperadas & nfs_existentes

    tempo = round(
        perf_counter() - inicio,
        2,
    )

    relatorio = {
        "resumo": {
            "documentos_selecionados": len(documentos),
            "documentos_analisados": len(resultados),
            "nfs_distintas_existentes": len(nfs_existentes),
            "novas_nfs_candidatas": len(novas_nfs),
            "nfs_ja_existentes": len(duplicadas),
            "total_potencial_nfs_distintas": len(
                nfs_existentes | nfs_recuperadas
            ),
            "erros": len(erros),
            "tempo_segundos": tempo,
        },
        "nfs_candidatas": sorted(novas_nfs),
        "nfs_duplicadas": sorted(duplicadas),
        "documentos": resultados,
        "erros": erros,
    }

    caminho_relatorio = (
        OUTPUT_DIR / "relatorio_recuperacao.json"
    )

    caminho_relatorio.write_text(
        json.dumps(
            relatorio,
            ensure_ascii=False,
            indent=4,
        ),
        encoding="utf-8",
    )

    print()
    print("=" * 65)
    print("RESULTADO FINAL")
    print("=" * 65)

    print(f"Documentos analisados: {len(resultados)}")
    print(f"NFs existentes: {len(nfs_existentes)}")
    print(f"Novas NFs candidatas: {len(novas_nfs)}")
    print(f"NFs duplicadas: {len(duplicadas)}")

    print(
        "Total potencial de NFs distintas: "
        f"{len(nfs_existentes | nfs_recuperadas)}"
    )

    print(f"Erros: {len(erros)}")
    print(f"Tempo: {tempo}s")
    print(f"Relatório: {caminho_relatorio}")

    if erros:
        raise SystemExit(1)


if __name__ == "__main__":
    main()