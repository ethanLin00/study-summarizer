# Study Summarizer

A local CLI + web app that converts STEM lecture notes (PDFs) into deeply structured, exam-ready summaries using Claude.

## Features

- **PDF ingestion** — layout-aware extraction, multi-column support, LaTeX preservation, scanned-page detection
- **Subject auto-detection** — classifies content and tunes prompts for Abstract Algebra, Algorithms, QM, etc.
- **7-section structured summaries** — Key Concepts, Theorems, Proof Intuition, Examples, Big Picture, Pitfalls, Cheat Sheet
- **Real-time streaming** — watch the summary build token-by-token in the browser
- **Large PDF chunking** — sections summarized independently, then a global Big Picture synthesized
- **Export** — download as Markdown or print to PDF
- **Dark/light mode** — dark by default

## Prerequisites

- Python 3.11+
- Node.js 18+
- An Anthropic API key ([get one here](https://console.anthropic.com))

## Setup

### 1. Clone & configure

```bash
git clone <repo>
cd study-summarizer
cp .env.example .env
# Edit .env and set ANTHROPIC_API_KEY=sk-ant-...
```

### 2. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Frontend

```bash
cd frontend
npm install
```

## Running

### Web App (recommended)

Open two terminals:

**Terminal 1 — backend:**
```bash
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

**Terminal 2 — frontend dev server:**
```bash
cd frontend
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

### CLI

```bash
# From project root (with virtualenv active)
source backend/.venv/bin/activate

# Basic usage (auto-detects subject, saves to ./outputs/)
python summarize.py --input notes.pdf

# With subject override
python summarize.py --input notes.pdf --subject "Abstract Algebra"

# Stream output in real time
python summarize.py --input notes.pdf --stream

# Custom output directory
python summarize.py --input notes.pdf --output ./my-summaries/

# All options
python summarize.py --help
```

Output is saved to `outputs/<pdf-name>/summary.md`.

## Project Structure

```
study-summarizer/
├── backend/
│   ├── main.py            FastAPI app (SSE endpoints)
│   ├── pdf_parser.py      pymupdf extraction + section splitting
│   ├── summarizer.py      Claude API calls, prompt caching, streaming
│   ├── subject_detect.py  Subject classification via Claude
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.jsx                Main app + streaming state machine
│   │   └── components/
│   │       ├── FileUpload.jsx     Drag-and-drop upload
│   │       ├── SummaryView.jsx    Markdown + KaTeX rendering
│   │       ├── TableOfContents.jsx  Sticky TOC from headings
│   │       └── ExportButtons.jsx  .md download + browser PDF
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── summarize.py           CLI entrypoint
├── outputs/               Auto-created; saved summaries go here
└── .env.example
```

## Summary Sections

Every summary contains:

| Section | Contents |
|---------|----------|
| **A. Key Concepts & Definitions** | Every definition with mental-image analogies |
| **B. Theorems & Results** | Precise statements + plain-English gloss |
| **C. Proof Sketches & Intuition** | The key trick, the non-obvious step |
| **D. Examples & Worked Problems** | What each example illustrates |
| **E. Connections & Big Picture** | How the material fits in, dependencies |
| **F. Common Pitfalls & Exam Traps** | Mistakes to avoid |
| **G. Quick-Reference Summary** | One-liner cheat sheet for each result |

For multi-section PDFs, a **Global Big Picture** synthesis is prepended.

## Notes on the Model

The app uses `claude-opus-4-7` by default (best reasoning for complex STEM content). This can be changed in `backend/summarizer.py` by updating the `model=` parameter.

Prompt caching is enabled on the system prompt, reducing costs significantly when summarizing multiple sections of the same document.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| "ANTHROPIC_API_KEY not set" | Add key to `.env` in the project root |
| "Cannot open PDF" | Check the file isn't password-protected |
| "Every page appears scanned" | Provide a text-based (not image-scan) PDF |
| Rate limit errors | The CLI retries automatically with backoff |
| Frontend shows blank page | Make sure backend is running on port 8000 |
