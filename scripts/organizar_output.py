from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

OUTPUT_DIR = ROOT / "output"

ARCHIVE_DIR = ROOT / "experiments" / "archives"


PASTAS_ARQUIVAVEIS = (
    "date_experiments",
    "digit_benchmark",
    "handwriting",
    "rendered",
)


def calcular_tamanho(pasta: Path) -> tuple[int, float]:
    arquivos = [
        arquivo
        for arquivo in pasta.rglob("*")
        if arquivo.is_file()
    ]

    tamanho = sum(
        arquivo.stat().st_size
        for arquivo in arquivos
    )

    return len(arquivos), tamanho / (1024 * 1024)


def organizar(executar: bool = False):

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    destino = ARCHIVE_DIR / timestamp

    total_arquivos = 0
    total_mb = 0.0

    selecionadas = []

    print("=" * 65)
    print("ORGANIZAÇÃO DO OUTPUT - POD")
    print("=" * 65)

    print(
        "Modo:",
        "ARQUIVAMENTO" if executar else "SIMULAÇÃO",
    )

    for nome in PASTAS_ARQUIVAVEIS:

        pasta = OUTPUT_DIR / nome

        if not pasta.is_dir():
            continue

        if pasta.is_symlink() or pasta.is_junction():
            raise ValueError(
                f"Pasta vinculada não permitida: {pasta}"
            )

        quantidade, tamanho = calcular_tamanho(pasta)

        total_arquivos += quantidade
        total_mb += tamanho

        selecionadas.append(pasta)

        print(
            f"{nome:<25} "
            f"{quantidade:>5} arquivos | "
            f"{tamanho:>8.2f} MB"
        )

    print("-" * 65)
    print(f"Total de arquivos: {total_arquivos}")
    print(f"Tamanho total: {total_mb:.2f} MB")

    if not selecionadas:
        print("Nenhuma pasta para arquivar.")
        return

    if not executar:
        print()
        print("Simulação concluída.")
        print("Nenhum arquivo foi movimentado.")
        return

    destino.mkdir(
        parents=True,
        exist_ok=False,
    )

    print(f"Destino: {destino}")

    for pasta in selecionadas:

        novo_caminho = destino / pasta.name

        pasta.rename(novo_caminho)

        print(f"Arquivado: {pasta.name}")

    print()
    print("Arquivamento concluído.")
    print(f"Identificador: {timestamp}")


def restaurar(identificador: str):

    datetime.strptime(
        identificador,
        "%Y%m%d_%H%M%S_%f",
    )

    origem = ARCHIVE_DIR / identificador

    if not origem.is_dir():
        raise FileNotFoundError(
            f"Arquivo histórico não encontrado: {origem}"
        )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    pastas = [
        origem / nome
        for nome in PASTAS_ARQUIVAVEIS
        if (origem / nome).is_dir()
    ]

    for pasta in pastas:

        destino = OUTPUT_DIR / pasta.name

        if destino.exists():
            raise FileExistsError(
                f"A pasta {destino} já existe. "
                "Restauração interrompida para evitar sobrescrita."
            )

    for pasta in pastas:

        destino = OUTPUT_DIR / pasta.name

        pasta.rename(destino)

        print(f"Restaurado: {pasta.name}")

    print("Restauração concluída.")


def main():

    parser = argparse.ArgumentParser(
        description="Organiza os arquivos experimentais do POD."
    )

    grupo = parser.add_mutually_exclusive_group()

    grupo.add_argument(
        "--executar",
        action="store_true",
        help="Executa o arquivamento.",
    )

    grupo.add_argument(
        "--restaurar",
        type=str,
        help="Restaura um arquivamento pelo identificador.",
    )

    args = parser.parse_args()

    if args.restaurar:
        restaurar(args.restaurar)
    else:
        organizar(args.executar)


if __name__ == "__main__":
    main()