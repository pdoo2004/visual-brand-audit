# visual-brand-audit

AI-enabled tool for evaluating marketing photography against visual brand standards. Built as a VT Capstone project.

## What it does

Users upload photos or submit a website URL. The system crawls the site for images, filters out non-photographic assets, and runs each photograph through two analysis layers:

- **Computer vision** (OpenCV, scikit-learn) — measures brightness, contrast, dominant colors, and framing
- **Vision-language model** (Gemma 4) — judges tone, approachability, and brand fit, returning structured reasoning

A scoring engine combines both layers against a configurable rubric and produces criterion-level scores with human-readable explanations. The tone criterion uses `settings.target_tone` from the rubric: those words go into the VLM prompt, so changing the target tone changes the fit score for the same photo. Results are displayed in a React dashboard where reviewers can mark agreement or disagreement with the AI's assessment.

## Current status

| Component | Status |
|---|---|
| Image preprocessing | Built |
| CV analyzer (brightness, contrast, color palette, framing, sharpness) | Built |
| VLM model client (Ollama / vLLM) | Built |
| Scoring engine | Built |
| FastAPI backend | Built |
| React/TypeScript UI (upload, job polling, results dashboard) | Built |
| Docker Compose (frontend + API + GPU model service) | Built |
| Test dataset (12 fixture images, pytest fixtures) | Built |
| MVP regression suite (46 tests, `pytest -m regression`) | Built |
| Worker pipeline integration (CV + VLM wired into job worker) | Built |
| Web crawler (URL submission, downloader, bounded page traversal) | Built |
| Rubric threshold calibration | In progress |

## Getting started

Requires Python 3.11+.

```bash
pip install -e ".[dev]"
```

Run the full test suite:

```bash
pytest tests/
```

Run only the MVP regression suite (46 tests, no external dependencies, ~4 s):

```bash
pytest -m regression
```

The regression suite covers 10 backend MVP acceptance criteria (preprocessing, CV, VLM, scoring, API, persistence, and batch orchestration). The React frontend and URL-submission workflow are not included in this selection. Criteria are derived from the completed SCRUM backlog items:

| Acceptance criterion | SCRUM tickets |
|---|---|
| Photo filter rejects images by geometry | SCRUM-117 |
| Images standardized before analysis | SCRUM-118, 128 |
| CV criteria each produce a score and explanation | SCRUM-129, 130, 131, 132 |
| VLM client sends a valid request and parses the reply | SCRUM-137, 138 |
| VLM failure falls back to CV-only with a needs-review flag | SCRUM-139 |
| Scoring engine combines CV + VLM into an overall score | SCRUM-121, 122, 123 |
| API accepts an image upload and returns a job ID | SCRUM-152, 153, 154, 155 |
| Results and feedback are persisted and retrievable | SCRUM-158, 159, 160 |
| Full pipeline completes end-to-end on representative images | SCRUM-166, 169 |
| Batch orchestration processes multiple images and isolates failures | SCRUM-167 |

Run only the fixture image smoke tests:

```bash
pytest tests/fixtures/ -v
```

The `tests/fixtures/images/` directory contains 12 representative images (10 scoreable + 2 filter-rejection cases) covering all six scoring criteria. See `tests/fixtures/images/manifest.json` for per-image source attribution and expected verdicts.

### VLM tone scoring (local)

Requires [Ollama](https://ollama.com). Pull the development model (~6.6 GB) once:

```bash
ollama pull gemma4:e4b
```

If your machine does not have enough GPU memory, pull a lighter alternative instead:

```bash
ollama pull gemma4:e2b
ollama pull qwen2.5vl:3b
```

Run the B1 (tone and approachability) scorer on one photograph (use `python3` on Mac, `python` on Windows):

**Mac:**
```bash
python3 vlm/run_local.py vlm/samples/01-coffee-shop.jpg
```

**Windows:**
```powershell
python vlm/run_local.py vlm/samples/01-coffee-shop.jpg
```

To use a different model, pass `--model`:

```bash
python3 vlm/run_local.py --model qwen2.5vl:3b vlm/samples/01-coffee-shop.jpg
```

See `vlm/OLLAMA.md` for setup details and `vlm/BENCHMARK.md` for the model selection rationale. Do not pull `gemma4:26b` or `gemma4:31b` on a laptop — those weights are for the GPU host.

## Running with Docker

Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/).

### 1. Configure environment

```bash
cp .env.example .env
```

Edit `.env` if needed. The defaults point the API at Ollama running on the host machine (`host.docker.internal:11434`). Pull the model first if you haven't:

```bash
ollama pull gemma4:e4b
```

### 2. Start the stack

```bash
docker compose up --build
```

- Frontend: http://localhost
- API: http://localhost:8000
- API docs: http://localhost:8000/docs

### 3. GPU host (vLLM instead of Ollama)

On a machine with a GPU and the NVIDIA Container Toolkit, the `gpu` profile starts a vLLM server instead:

```bash
HF_TOKEN=<your-token> \
BRANDLENS_MODEL_BASE_URL=http://vlm:8000/v1 \
BRANDLENS_MODEL_NAME=google/gemma-4-E4B-it \
docker compose --profile gpu up --build
```

Gemma 4 E4B weights are gated on Hugging Face — `HF_TOKEN` is required on the first run. Weights are cached in the `hf-cache` Docker volume so subsequent starts skip the download.

### Upload limits

The API refuses oversized or malformed uploads before any job is created. The limits can be changed with environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `BRANDLENS_MAX_FILE_BYTES` | `10485760` (10 MB) | Largest single image |
| `BRANDLENS_MAX_FILES_PER_REQUEST` | `20` | Images per upload request |
| `BRANDLENS_MAX_TOTAL_BYTES` | `104857600` (100 MB) | Total size of one upload request |
| `BRANDLENS_MAX_IMAGE_PIXELS` | `25000000` (25 MP) | Largest image by pixel count |

The frontend shows the 10 MB, 20-file and 100 MB limits (`frontend/src/lib/validation.ts`). If you change the API limits, update that file to match.

### Job image retention

Manual file deletion is disabled by default. Set `BRANDLENS_ENABLE_JOB_FILE_CLEANUP=1` in a trusted local API environment to let **New analysis** remove a terminal job's raw and processed files. When enabled, any caller with a terminal job ID can delete its files. Keep the flag disabled on public or shared deployments unless access is restricted to callers authorized to delete that job's files. Scores, explanations, measurements, and feedback remain available after cleanup. Results pages show a placeholder when a preview is gone.

The API sweeps terminal jobs older than 24 hours on startup. For a continuously running API, schedule the command below hourly using cron, Windows Task Scheduler, or your deployment scheduler. Give it the same `BRANDLENS_DB_PATH`, `BRANDLENS_UPLOAD_DIR`, and `BRANDLENS_PROCESSED_DIR` as the API. The command works independently of the **New analysis** setting.

```bash
python -m brandlens.api.cleanup
# For the Docker Compose deployment
docker compose exec -T api python -m brandlens.api.cleanup
```

## Architecture

| Component | Role |
|---|---|
| React/TypeScript UI | Upload, job status, dashboard, reviewer feedback |
| FastAPI backend | Coordinates all components, manages background jobs |
| Web Crawler | Playwright + BeautifulSoup, bounded page traversal |
| Image Preprocessor | Filters logos/icons, standardizes photos for analysis |
| Computer Vision Analyzer | OpenCV/NumPy/scikit-learn — quantifiable attributes |
| Model Serving | vLLM over `POST /v1/chat/completions`. Local default is Ollama `gemma4:e4b`; demos serve the fine-tuned Gemma 4 12B on VT ARC |
| Scoring Engine | Combines CV + VLM output against JSON rubric |
| Data Storage | SQLite for results + file cache for images |

### Run the fine-tuned VLM (handoff)

**Start here:** [`docs/models/run-finetuned-vlm.md`](docs/models/run-finetuned-vlm.md) — how the UI wires to the API, how to point the API at ARC / AWS / GCP / any GPU host, and the default ports (`8000` model · `8001` API · `5173` UI).

**CapOne B1 LoRA on Hugging Face:** [`krishna1644/brandlens-gemma4-12b-b1-lora`](https://huggingface.co/krishna1644/brandlens-gemma4-12b-b1-lora) (merge onto `google/gemma-4-12B-it`, then serve with vLLM).

| Doc | What it covers |
|---|---|
| `docs/models/run-finetuned-vlm.md` | **Handoff:** frontend wiring + ARC + cloud (AWS/GCP) pattern |
| `vlm/finetune/ARC.md` | Train / merge on VT ARC |
| `vlm/finetune/DEMO.md` | Demo-day serve + SSH tunnel + laptop API/UI |
| `vlm/finetune/VERSIONS.md` | V1 (demo default) vs V2 checkpoints |
| `vlm/finetune/INFERENCE.md` | Frozen prompt and sampling knobs |
| `docs/models/model-serving-arc.md` | Backend connection to the ARC endpoint |
| `docs/architecture/` | Interface and data contracts |

Local Vite proxies `/api` to `http://127.0.0.1:8001` by default so port `8000` stays free for the model tunnel. Override with `BRANDLENS_API_PROXY_TARGET` if needed.

## CI

Three GitHub Actions workflows run on every push and pull request to `main`:

| Workflow | What it checks |
|---|---|
| `lint` | Ruff static analysis |
| `tests` | Full pytest suite (500 tests) |
| `docker-smoke` | Builds the API image and confirms `GET /health` returns `{"status":"ok"}` |

To run only the MVP acceptance criteria gate locally before pushing:

```bash
pytest -m regression
```

## Stack

Python 3.11+, FastAPI, React, OpenCV, Pillow, NumPy, scikit-learn, BeautifulSoup, Playwright, Gemma 4 E4B (31B remains the larger-host candidate). No paid APIs or licenses required.
