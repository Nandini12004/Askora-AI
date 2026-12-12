from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from pathlib import PurePath
from queue import Queue
from threading import Event

from utils.docx_processor import DOCXProcessingError, extract_docx
from utils.pdf_processor import (
    PDFProcessingCancelledError,
    PDFProcessingError,
    ProcessingProgress,
    extract_pdf,
)


_PROCESSING_POOL = ThreadPoolExecutor(
    max_workers=1,
    thread_name_prefix="askora-document",
)


def submit_pdf_processing(
    files: list[tuple[str, bytes]],
    progress_queue: Queue[dict],
    cancel_event: Event,
) -> Future[dict]:
    """Extract a bounded batch of documents without blocking the UI thread."""
    return _PROCESSING_POOL.submit(
        _process_files,
        files,
        progress_queue,
        cancel_event,
    )


def _process_files(
    files: list[tuple[str, bytes]],
    progress_queue: Queue[dict],
    cancel_event: Event,
) -> dict:
    documents = []
    errors = []
    cancelled = False

    for file_index, (filename, file_bytes) in enumerate(files, start=1):
        if cancel_event.is_set():
            cancelled = True
            break

        def report(progress: ProcessingProgress) -> None:
            progress_queue.put(
                {
                    "filename": filename,
                    "file_index": file_index,
                    "file_count": len(files),
                    **asdict(progress),
                }
            )

        try:
            if PurePath(filename).suffix.lower() == ".docx":
                documents.append(extract_docx(filename, file_bytes))
            else:
                documents.append(
                    extract_pdf(
                        filename,
                        file_bytes,
                        progress_callback=report,
                        cancel_check=cancel_event.is_set,
                    )
                )
        except PDFProcessingCancelledError:
            cancelled = True
            break
        except (PDFProcessingError, DOCXProcessingError) as error:
            errors.append({"filename": filename, "message": str(error)})

    return {
        "documents": documents,
        "errors": errors,
        "cancelled": cancelled or cancel_event.is_set(),
    }
