from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
RENDER_DIR = OUTPUT_DIR / "rendered"

SUPPORTED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
PDF_TEXT_MIN_CHARS = 20
PDF_RENDER_DPI = 200
