# Askora AI

Askora AI is a Streamlit workspace for searching and summarizing readable PDF
and Word documents. PDF extraction reads selectable digital text page by
page; Word extraction reads paragraphs and table rows.

**Scanned and handwritten documents are not supported.** The app does not run
OCR or convert PDFs to Word. Its notice links to
[handwritingtoword.com](https://handwritingtoword.com) as an external option
for converting notes to editable text before upload.

## Features

- Upload multiple readable PDFs and `.docx` files to a session workspace.
- Extract selectable PDF text page by page and preserve page references.
- Extract Word paragraphs and table rows with their source positions.
- Search documents with TF-IDF and cosine similarity.
- Open readable search results to view the extracted source page or paragraph;
  search terms are highlighted.
- Generate a concise extractive overview or a detailed topic-wise summary
  built from multiple source sentences, with page references.
- Open a page-by-page extractive summary with keywords and source numbers.
- Remove documents from the active workspace.
- Switch between dark and warm-light themes.

Summaries quote text from the uploaded file and are not AI-generated or
independently verified. Image-only pages in mixed PDFs are skipped and reported.
A PDF with no selectable text cannot be processed. Search and summaries remain
local; no document content is sent to an AI service.

## Limits

Defaults are 100 MB per file, 200 MB per upload batch, 10 documents per session,
500 pages per PDF, and a 180-second processing timeout per PDF.

Override positive integer limits with environment variables:

| Variable | Default | Description |
| --- | ---: | --- |
| `ASKORA_MAX_FILE_MB` | `100` | Maximum size of one PDF or DOCX |
| `ASKORA_MAX_BATCH_MB` | `200` | Maximum combined size of one upload batch |
| `ASKORA_MAX_PDF_PAGES` | `500` | Maximum PDF page count |
| `ASKORA_PROCESSING_TIMEOUT_SECONDS` | `180` | Per-PDF processing deadline; values above 180 seconds are capped |

## Run locally (Windows PowerShell)

Use Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

The app prints its local URL, usually `http://localhost:8501`. If PowerShell
blocks environment activation, run:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process
```

## Streamlit Community Cloud

1. Push the project to a public GitHub repository.
2. Create a Streamlit Community Cloud app for the repository and set the main
   file to `app.py`.
3. Select Python 3.11 and deploy.
4. Users can upload readable documents from their browser; no separate local
   dependencies are required.

## Tests

Run from the project directory:

```powershell
python -m unittest discover -s tests -v
```

The tests cover selectable-text extraction, scanned-page handling, processing
limits and cancellation, Word extraction, source citations, highlighted search
results, page summaries, and the notice banner.

## Project layout

```text
Askora-AI/
├── app.py
├── requirements.txt
├── README.md
├── .streamlit/
│   └── config.toml
├── utils/
│   ├── docx_processor.py
│   ├── pdf_processor.py
│   ├── processing_jobs.py
│   ├── retriever.py
│   ├── study_analyzer.py
│   └── text_chunker.py
└── tests/
```
