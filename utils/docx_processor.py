import hashlib
from io import BytesIO
from pathlib import PurePath
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P

from utils.pdf_processor import MAX_FILE_SIZE_BYTES


class DOCXProcessingError(ValueError):
    """Raised when a Word document is invalid or contains no readable text."""


def extract_docx(filename: str, file_bytes: bytes) -> dict:
    """Extract editable Word text into searchable paragraph/row references."""
    if PurePath(filename).suffix.lower() != ".docx":
        raise DOCXProcessingError("Only .docx Word documents are supported.")
    if not file_bytes:
        raise DOCXProcessingError("The selected Word document is empty.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        limit_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise DOCXProcessingError(
            f"Word document exceeds the {limit_mb} MB per-file limit."
        )
    if not file_bytes.startswith(b"PK"):
        raise DOCXProcessingError("This file is not a valid .docx document.")

    try:
        word_document = Document(BytesIO(file_bytes))
    except (BadZipFile, PackageNotFoundError, KeyError, ValueError, OSError) as error:
        raise DOCXProcessingError(
            "The Word document could not be opened. It may be damaged or unsupported."
        ) from error

    text_blocks = []
    for block in word_document.element.body.iterchildren():
        if isinstance(block, CT_P):
            text = Paragraph(block, word_document).text.strip()
            source_label = "Paragraph"
        elif isinstance(block, CT_Tbl):
            table = Table(block, word_document)
            for row in table.rows:
                text = " | ".join(
                    cell.text.strip()
                    for cell in row.cells
                    if cell.text.strip()
                )
                if text:
                    text_blocks.append((text, "Table row"))
            continue
        else:
            continue

        if text:
            text_blocks.append((text, source_label))

    if not text_blocks:
        raise DOCXProcessingError(
            "No readable text was found in the Word document."
        )

    return {
        "id": hashlib.sha256(file_bytes).hexdigest(),
        "name": PurePath(filename).name,
        "size_bytes": len(file_bytes),
        "page_count": len(text_blocks),
        "pages": [
            {
                "page_number": index,
                "text": text,
                "source_label": source_label,
                "recognition_status": "direct_text",
            }
            for index, (text, source_label) in enumerate(text_blocks, start=1)
        ],
        "document_type": "word",
        "source_label": "Paragraph",
    }
