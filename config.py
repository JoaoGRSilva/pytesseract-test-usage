from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
RENDER_DIR = OUTPUT_DIR / "rendered"

SUPPORTED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
PDF_TEXT_MIN_CHARS = 20
PDF_RENDER_DPI = 200




import os
from pathlib import Path

POD_ROOT = Path(
    os.getenv(
        "POD_ROOT",
        r"C:\Users\316364\dsm-firmenich\Supply Chain ANH - Comprovantes POD"
    )
)

POD_DESTINO_ROOT = Path(
    os.getenv(
        "POD_DESTINO_ROOT",
        r"C:\Users\316364\dsm-firmenich\Supply Chain ANH - Documentos\Supply Chain ANH\Logística (WH + TRANSP)\POD\Canhotos"
    )
)

# Pastas da biblioteca de processamento
POD_RECEBIDOS_DIR = POD_ROOT / "01_Recebidos"
POD_PROCESSANDO_DIR = POD_ROOT / "02_Processando"
POD_PENDENTES_DIR = POD_ROOT / "03_Pendentes"
POD_PROCESSADOS_DIR = POD_ROOT / "04_Processados"
POD_ERROS_DIR = POD_ROOT / "05_Erros"
POD_RESULTADOS_DIR = POD_ROOT / "06_Resultados"

POD_PASTAS = [
    POD_RECEBIDOS_DIR,
    POD_PROCESSANDO_DIR,
    POD_PENDENTES_DIR,
    POD_PROCESSADOS_DIR,
    POD_ERROS_DIR,
    POD_RESULTADOS_DIR,
]

POD_EXTENSOES_SUPORTADAS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}

# Tempo mínimo desde a última alteração para considerar
# que o OneDrive terminou de sincronizar o arquivo.
POD_TEMPO_ESTABILIDADE_SEGUNDOS = 30


# ============================================================
# CONTROLE EXCEL
# ============================================================

POD_EXCEL_PATH = Path(
    os.getenv(
        "POD_EXCEL_PATH",
        str(INPUT_DIR / "Controle_teste.xlsx"),
    )
)

POD_EXCEL_SHEET = "Sheet1"
POD_EXCEL_TABLE = "tb_canhotos"

POD_EXCEL_BACKUP_DIR = OUTPUT_DIR / "backups"


# ============================================================
# HISTÓRICO DE PROCESSAMENTO
# ============================================================

POD_DB_PATH = Path(
    os.getenv(
        "POD_DB_PATH",
        str(
            Path(os.getenv("LOCALAPPDATA", str(BASE_DIR)))
            / "PODAutomation"
            / "processing.db"
        ),
    )
)

# Bloco 01. Variáveis de ambiente são lidas ao iniciar o processo.
import tempfile
import logging
from logging.handlers import RotatingFileHandler

POD_MODO = os.getenv("POD_MODO", "desenvolvimento").strip().lower()
if POD_MODO not in {"desenvolvimento", "producao"}:
    raise ValueError("POD_MODO deve ser desenvolvimento ou producao.")

POD_PRODUCAO = POD_MODO == "producao"
POD_LOCAL_DIR = Path(os.getenv("LOCALAPPDATA") or tempfile.gettempdir()) / "PODAutomation"
POD_TEMP_DIR = POD_LOCAL_DIR / "temp"
POD_LOG_DIR = POD_LOCAL_DIR / "logs"
POD_LOG_BYTES = 2 * 1024 * 1024
POD_LOG_COPIAS = 5
POD_BACKUP_DIAS = int(os.getenv("POD_BACKUP_DIAS", "30"))
POD_BACKUP_MINIMO = int(os.getenv("POD_BACKUP_MINIMO", "10"))
POD_LIMPAR_BACKUPS = POD_PRODUCAO and os.getenv("POD_LIMPAR_BACKUPS") == "1"
if min(POD_BACKUP_DIAS, POD_BACKUP_MINIMO) < 1:
    raise ValueError("Dias e quantidade mínima de backups devem ser positivos.")


def pod_logger():
    """Log local com rotação para a instância de processamento."""
    logger = logging.getLogger("pod.operacao")
    if not logger.handlers:
        POD_LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            POD_LOG_DIR / "operacao.log", maxBytes=POD_LOG_BYTES,
            backupCount=POD_LOG_COPIAS, encoding="utf-8", delay=True,
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
