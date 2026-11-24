# API

FastAPI 服务。默认使用仓库根目录 `.data/print_platform.db`（SQLite），无需 Docker / Postgres。

日常请在仓库根目录运行 `start.bat` 或 `start.sh`。细节见 `docs/architecture.md`。

新旧 PDF 比对接口前缀是 `/api/v1/pdf-compare`。主依赖包含 PyMuPDF 1.x、pdfplumber、RapidFuzz、OpenCV 和 zxing-cpp。PaddleOCR 在可选扩展 `ocr` 里，RapidOCR 随该扩展安装但不调用。文本、表格、图形、视觉、OCR 与二维码都在这个接口里计算，原件和热力图在仓库根目录 `.data/pdf-compare/`。
