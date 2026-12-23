import os

MODEL = "PP-StructureV3"
DEVICE = os.getenv("OCR_DEVICE", "gpu:0")
HOST = os.getenv("OCR_HOST", os.getenv("GLM_OCR_HOST", "127.0.0.1"))
PORT = int(os.getenv("OCR_PORT", os.getenv("GLM_OCR_PORT", "8081")))
LIMIT = 10 * 1024 * 1024
PDF_LIMIT = 50 * 1024 * 1024
