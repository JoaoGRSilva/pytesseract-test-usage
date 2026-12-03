
from pathlib import Path

PASTA = Path("output")

TERMOS = (
    "LOCAL DE ENTREGA",
    "ENTREGA",
    "ASSINATURA DO RECEBEDOR",
    "RECEBEDOR",
    "RECEBIDO POR",
    "DATA",
)

arquivos = sorted(PASTA.rglob("*.txt"))

if not arquivos:
    print("Nenhum arquivo .txt encontrado em output.")
    raise SystemExit(0)

print(f"Arquivos encontrados: {len(arquivos)}")

for arquivo in arquivos:
    texto = arquivo.read_text(encoding="utf-8", errors="replace")
    linhas = texto.splitlines()

    indices = [
        i for i, linha in enumerate(linhas)
        if any(termo in linha.upper() for termo in TERMOS)
    ]

    if not indices:
        continue

    print("\n" + "=" * 80)
    print(f"ARQUIVO: {arquivo}")
    print("=" * 80)

    exibidas = set()

    for indice in indices:
        inicio = max(0, indice - 2)
        fim = min(len(linhas), indice + 4)

        for i in range(inicio, fim):
            if i not in exibidas:
                print(f"{i + 1:04}: {linhas[i]}")
                exibidas.add(i)

        print("-" * 40)
