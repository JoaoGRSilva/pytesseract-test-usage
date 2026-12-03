
from pathlib import Path

from services.document_reader import (
    DocumentReader,
    DocumentReadError,
)
from services.proof_extractor import (
    extrair_do_resultado_documento,
    salvar_resultado_json,
)

ROOT = Path(__file__).resolve().parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output" / "rendered"
OCR_TEXT_DIR = ROOT / "output" / "ocr"

EXTENSOES_SUPORTADAS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}


def main():
    reader = DocumentReader(
        render_dir=OUTPUT_DIR,
        ocr_enabled=True,
        ocr_language="por",
        render_dpi=300,
        ocr_psm=6,
        ocr_text_dir=OCR_TEXT_DIR,
    )

    arquivos = sorted(
        p
        for p in INPUT_DIR.iterdir()
        if p.is_file()
        and p.suffix.lower() in EXTENSOES_SUPORTADAS
    )

    if not arquivos:
        print(f"Nenhum documento encontrado em: {INPUT_DIR}")
        print(
            "Coloque arquivos PDF, JPG, JPEG ou PNG "
            "na pasta input e execute novamente."
        )
        return

    sucessos = 0
    falhas = 0

    for arquivo in arquivos:
        try:
            resultado = reader.read(arquivo)
            dados_extraidos = extrair_do_resultado_documento(resultado)

            caminho_json = salvar_resultado_json(dados_extraidos)

            print("\nEXTRAÇÃO ESTRUTURADA")
            print(f"Comprovantes identificados: {dados_extraidos['quantidade_comprovantes']}")
            print(f"JSON gerado: {caminho_json}")

            for comprovante in dados_extraidos["comprovantes"]:
                print(
                    f"NF: {comprovante['numero_nf']} | "
                    f"Frete: {comprovante['numero_frete']} | "
                    f"Série: {comprovante['serie']} | "
                    f"Revisão: {comprovante['revisar_manualmente']}"
                )
            sucessos += 1

            print("\n" + "=" * 75)
            print(f"Arquivo: {resultado.filename}")
            print(f"Tipo: {resultado.document_type}")
            print(f"SHA-256: {resultado.sha256}")
            print(f"Páginas: {resultado.page_count}")
            print(f"PDF escaneado: {resultado.is_scanned}")
            print(
                f"Confiança média: "
                f"{resultado.mean_confidence:.2f}%"
            )

            if resultado.ocr_text_path:
                print(
                    f"Textos por página: "
                    f"{resultado.ocr_text_path}"
                )

            for pagina in resultado.page_results:
                confianca = pagina["confidence"]

                if confianca is None:
                    confianca_texto = "Não aplicável (texto digital)"
                else:
                    confianca_texto = f"{confianca:.2f}%"

                print("\n" + "-" * 60)
                print(f"Página: {pagina['page']}")
                print(f"Confiança: {confianca_texto}")
                print(
                    f"Palavras reconhecidas: "
                    f"{pagina['recognized_words']}"
                )
                print("Texto:")
                print(pagina["text"][:1000] or "[nenhum texto]")

            if resultado.rendered_pages:
                print("\nPáginas renderizadas:")
                for pagina in resultado.rendered_pages:
                    print(f" - {pagina}")

        except DocumentReadError as exc:
            falhas += 1
            print(f"\nFalha em {arquivo.name}: {exc}")

    print("\n" + "=" * 75)
    print("RESUMO DO PROCESSAMENTO")
    print(f"Documentos encontrados: {len(arquivos)}")
    print(f"Processados: {sucessos}")
    print(f"Com falha: {falhas}")
    print(
        f"Comprovantes identificados: "
        f"{dados_extraidos['quantidade_comprovantes']}"
    )

    print(
        f"Pendências de identificação: "
        f"{dados_extraidos['quantidade_pendencias']}"
    )


if __name__ == "__main__":
    main()
