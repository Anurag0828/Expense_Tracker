# Multi-Modal AI Expense Pipeline

> **Vision-Language Model + OCR** — End-to-end multi-modal AI pipeline processing WhatsApp images and chat data

[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-green)](https://fastapi.tiangolo.com)
[![NVIDIA](https://img.shields.io/badge/NVIDIA-NIM_API-76b900)](https://build.nvidia.com)

## Overview

A production-grade AI pipeline that processes WhatsApp group chat exports (ZIP files containing receipt images and text messages) to automatically extract, verify, and deduplicate expense transactions — outputting a clean, structured Excel report.

### Key Features

| Feature | Description |
|:---|:---|
| 🔍 **OCR Extraction** | NVIDIA Nemotron OCR v2 extracts text from receipt images |
| 🤖 **VLM Verification** | Meta Llama 3.2 11B Vision verifies and corrects OCR output |
| 🔄 **Self-Learning OCR** | VLM corrections are stored so OCR improves over time |
| 💬 **Chat Parsing** | Extracts cash transactions from messages ("paid ₹500 for groceries") |
| 🧹 **Smart Dedup** | Multi-signal deduplication (image hash, amount, vendor, time window) |
| 📊 **Excel Output** | Styled Excel with transactions + summary analytics |
| ⚡ **Incremental** | Only processes new data — handles daily WhatsApp exports efficiently |
| 🌐 **Web UI** | Premium dark theme with drag-drop upload and real-time progress |

### Architecture

```
WhatsApp ZIP → Extract → OCR (NVIDIA) → VLM Verification (Llama 3.2) → Dedup → Excel
                  ↓                          ↓
              Chat Parser ──────→ Cash Transactions ──→ Merge
                                     ↓
                              VLM→OCR Feedback Loop (self-learning)
```

## Quick Start

### 1. Clone & Setup

```bash
git clone <repo-url>
cd "Expense project"

# Create virtual environment
python -m venv venv
venv\Scripts\activate     # Windows
# source venv/bin/activate  # macOS/Linux

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure

```bash
# Copy example env and add your NVIDIA API keys
copy .env.example .env
# Edit .env with your API keys
```

### 3. Run

```bash
uvicorn src.main:app --reload
```

Open **http://localhost:8000** in your browser.

### 4. Use

1. Export your WhatsApp group chat (with media) → get a `.zip` file
2. Upload the ZIP via the web UI
3. Watch the progress bar as the AI pipeline processes each image
4. Download the generated Excel report

## Tech Stack

| Layer | Technology |
|:---|:---|
| **Frontend** | Vanilla HTML/CSS/JS, Glassmorphism UI |
| **Backend** | FastAPI, WebSocket, BackgroundTasks |
| **OCR** | NVIDIA Nemotron OCR v2 (Cloud API) |
| **VLM** | Meta Llama 3.2 11B Vision via NVIDIA NIM |
| **Database** | SQLite (async) via SQLAlchemy |
| **Excel** | openpyxl (styled output) |
| **Dedup** | imagehash, rapidfuzz |

## Project Structure

```
├── src/
│   ├── main.py                    # FastAPI entry point
│   ├── core/                      # Config, logging
│   ├── db/                        # Models, engine, repositories
│   ├── schemas/                   # Pydantic data models
│   ├── api/                       # REST + WebSocket endpoints
│   ├── services/                  # AI pipeline services
│   │   ├── ocr_service.py         # NVIDIA OCR wrapper
│   │   ├── vlm_service.py         # Llama Vision wrapper
│   │   ├── vlm_ocr_feedback.py    # Self-learning feedback loop
│   │   ├── chat_parser.py         # WhatsApp message parser
│   │   ├── deduplication.py       # Multi-signal dedup
│   │   ├── expense_extractor.py   # Pipeline orchestrator
│   │   └── excel_generator.py     # Styled Excel output
│   └── utils/                     # Helpers
├── static/                        # Web UI (HTML/CSS/JS)
├── docker-compose.yml
└── requirements.txt
```

## API Endpoints

| Method | Endpoint | Description |
|:---|:---|:---|
| `POST` | `/api/upload` | Upload WhatsApp ZIP |
| `GET` | `/api/tasks/{id}` | Check processing status |
| `GET` | `/api/tasks/{id}/expenses` | Get extracted expenses |
| `GET` | `/api/download/{id}` | Download Excel report |
| `WS` | `/ws/progress/{id}` | Real-time progress updates |
| `GET` | `/health` | Health check |

## License

MIT
