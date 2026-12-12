import hashlib
from collections.abc import Callable
from dataclasses import dataclass
import os
from pathlib import PurePath
import time

import pymupdf


def _positive_int_setting(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError as error:
        raise RuntimeError(f"{name} must be a positive integer.") from error
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive integer.")
    return value


MAX_FILE_SIZE_MB = _positive_int_setting("ASKORA_MAX_FILE_MB", 100)
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
MAX_BATCH_SIZE_MB = _positive_int_setting("ASKORA_MAX_BATCH_MB", 200)
MAX_BATCH_SIZE_BYTES = MAX_BATCH_SIZE_MB * 1024 * 1024
MAX_PDF_PAGES = _positive_int_setting("ASKORA_MAX_PDF_PAGES", 500)
MAX_PROCESSING_SECONDS = min(
    _positive_int_setting("ASKORA_PROCESSING_TIMEOUT_SECONDS", 180),
    180,
)


class PDFProcessingError(ValueError):
    """Raised when a PDF is invalid or has no selectable text."""


class PDFProcessingTimeoutError(PDFProcessingError):
    """Raised when PDF processing exceeds its configured time budget."""


class PDFProcessingCancelledError(PDFProcessingError):
    """Raised when the user cancels PDF processing."""


@dataclass(frozen=True)
class ProcessingProgress:
    stage: str
    page_number: int
    total_pages: int
    percent: int
    elapsed_seconds: float
    estimated_remaining_seconds: float | None = None


def extract_pdf(
    filename: str,
    file_bytes: bytes,
    progress_callback: Callable[[ProcessingProgress], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    timeout_seconds: int = MAX_PROCESSING_SECONDS,
) -> dict:
    """Extract selectable PDF text page by page; leave image-only pages unread."""
    started_at = time.monotonic()
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero.")

    def check_processing_state() -> None:
        if cancel_check is not None and cancel_check():
            raise PDFProcessingCancelledError("Processing was cancelled.")
        if time.monotonic() - started_at >= timeout_seconds:
            raise PDFProcessingTimeoutError(
                f"Processing exceeded the {timeout_seconds}-second limit. "
                "Try a smaller PDF or split it into fewer pages."
            )

    if PurePath(filename).suffix.lower() != ".pdf":
        raise PDFProcessingError("Only files with a .pdf extension are supported.")
    if not file_bytes:
        raise PDFProcessingError("The selected file is empty.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        limit_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise PDFProcessingError(f"File exceeds the {limit_mb} MB per-file limit.")
    if b"%PDF-" not in file_bytes[:1024]:
        raise PDFProcessingError("This file does not have a valid PDF signature.")

    try:
        with pymupdf.open(stream=file_bytes, filetype="pdf") as pdf:
            if pdf.is_encrypted:
                raise PDFProcessingError(
                    "This PDF is password-protected. Upload an unlocked copy."
                )
            page_count = pdf.page_count
            if not page_count:
                raise PDFProcessingError("This PDF contains no pages.")
            if page_count > MAX_PDF_PAGES:
                raise PDFProcessingError(
                    f"This PDF has {page_count} pages; the configured limit is "
                    f"{MAX_PDF_PAGES}."
                )

            pages = []
            unreadable_pages = []
            for page_number in range(1, page_count + 1):
                check_processing_state()
                text = pdf.load_page(page_number - 1).get_text("text").strip()
                has_text = bool(text)
                pages.append(
                    {
                        "page_number": page_number,
                        "source_label": "Page",
                        "text": text,
                        "recognition_status": (
                            "direct_text" if has_text else "no_selectable_text"
                        ),
                    }
                )
                if not has_text:
                    unreadable_pages.append(page_number)
                if progress_callback is not None:
                    elapsed = time.monotonic() - started_at
                    remaining_pages = page_count - page_number
                    eta = (
                        elapsed / page_number * remaining_pages
                        if page_number >= 3 and remaining_pages
                        else None
                    )
                    progress_callback(
                        ProcessingProgress(
                            stage="Extracting selectable text",
                            page_number=page_number,
                            total_pages=page_count,
                            percent=round(100 * page_number / page_count),
                            elapsed_seconds=elapsed,
                            estimated_remaining_seconds=eta,
                        )
                    )
            check_processing_state()
    except PDFProcessingError:
        raise
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        raise PDFProcessingError(
            "The PDF could not be opened. It may be damaged or unsupported."
        ) from error

    if len(unreadable_pages) == len(pages):
        raise PDFProcessingError(
            "This PDF has no selectable text. Askora AI does not process scanned "
            "or handwritten pages. Convert them to editable text or Word first, "
            "then upload the converted file."
        )

    return {
        "id": hashlib.sha256(file_bytes).hexdigest(),
        "name": PurePath(filename).name,
        "size_bytes": len(file_bytes),
        "page_count": len(pages),
        "pages": pages,
        "unreadable_page_numbers": unreadable_pages,
        "document_type": "digital",
        "source_label": "Page",
    }
