"""打印服务商与打印平台 PDF 原生内容比对。第一阶段只做预检、文本和页面匹配。"""

from app.services.pdf_compare.engine import compare_pdf_bytes

__all__ = ["compare_pdf_bytes"]
