# Run the BrandLens fine-tuned VLM

BrandLens does **not** embed the model. The UI talks to the API; the API talks to any **OpenAI-compatible** chat endpoint (`POST /v1/chat/completions`).

```text
Browser  →  UI  →  /api  →  BrandLens API
                              ↓
                    BRANDLENS_MODEL_BASE_URL
                              ↓
                    vLLM (or any /v1 host) on AWS, GCP, Azure, …
```

If you can put Gemma + the BrandLens LoRA behind `/v1` on a GPU host, BrandLens can use it. No app code changes.

| Doc | Use when |
|---|---|
| This page | Deploy / reuse the fine-tune on cloud or a GPU VM |
| [`INFERENCE.md`](../../vlm/finetune/INFERENCE.md) | Frozen prompt + sampling |
| [`VERSIONS.md`](../../vlm/finetune/VERSIONS.md) | V1 vs V2 checkpoints |

---

## What you need

| Piece | Notes |
|---|---|
| This repo | BrandLens API + frontend |
| GPU | ~40+ GB VRAM for Gemma 4 12B (A100 / H100 / A10G-class). Smaller GPUs: Ollama `gemma4:e4b` (not the BrandLens adapter). |
| LoRA | [`krishna1644/brandlens-gemma4-12b-b1-lora`](https://huggingface.co/krishna1644/brandlens-gemma4-12b-b1-lora) |
| Base model | `google/gemma-4-12B-it` (gated — accept the HF license, set `HF_TOKEN`) |

We tested with **Pexels** and **sponsor brand-portal** photos. This is a VT Capstone **BrandLens** model, not a sponsor-owned release.

---

## Fast path — AWS or GCP (recommended)

Same three steps on any corporate GPU host.

### 1. Start a GPU VM

| Cloud | Typical choice |
|---|---|
| **AWS** | EC2 G5 / P4 / P5 (A10G, A100, H100) |
| **GCP** | GCE VM with A100/H100 (or Vertex custom container later) |
| **Azure** | NC / ND GPU VM |

Install NVIDIA drivers + Docker with GPU support. Open only the ports you need (SSH now; 8000 for vLLM if the API is remote).

### 2. Download LoRA, merge, serve with vLLM

```bash
export HF_TOKEN=hf_...   # Gemma license accepted on your HF account

huggingface-cli download krishna1644/brandlens-gemma4-12b-b1-lora \
  --local-dir ./brandlens-b1-lora

# From the BrandLens repo (Python env with train/merge deps):
python vlm/finetune/merge_lora.py \
  --base google/gemma-4-12B-it \
  --adapter ./brandlens-b1-lora \
  --output ./v1-merged

docker run --gpus all -p 8000:8000 \
  -v "$PWD/v1-merged:/model:ro" \
  vllm/vllm-openai:latest \
  --model /model \
  --served-model-name brandlens-v1
```

Use a vLLM build that supports **Gemma 4**. Smoke test:

```bash
curl http://127.0.0.1:8000/v1/models
```

### 3. Point BrandLens at the model

```bash
export BRANDLENS_MODEL_BASE_URL=http://127.0.0.1:8000/v1          # or https://vlm.your-company.com/v1
export BRANDLENS_MODEL_NAME=brandlens-v1                          # must match /v1/models
export BRANDLENS_PORT=8001
export BRANDLENS_ANALYZER=pipeline
export PYTHONPATH=src
python -m brandlens.api
```

If the API runs on another machine than vLLM, use the GPU VM’s private IP or an HTTPS load balancer URL for `BRANDLENS_MODEL_BASE_URL`.

**Slide line:** GPU VM → HF LoRA → merge → vLLM on `:8000` → set two env vars → start API + UI.

---

## Wire the frontend

Default ports:

| Service | Port |
|---|---|
| vLLM | **8000** |
| BrandLens API | **8001** |
| Vite UI | **5173** |

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173/ — Vite proxies `/api` → `http://127.0.0.1:8001` (`frontend/vite.config.ts`). Override with `BRANDLENS_API_PROXY_TARGET` if the API is elsewhere.

The browser never talks to vLLM. Only the API does.

Checklist:

1. `curl …:8000/v1/models` → model up  
2. `curl …:8001/health` → API up  
3. Upload a photo with **Tone and approachability**  
4. Optional: change rubric `settings.target_tone` and re-run — fit should move  

### Deploy the UI (static host)

Yes — the frontend is a normal Vite/React app.

1. Build: `cd frontend && npm run build` → `frontend/dist/`
2. Host `dist/` on **S3 + CloudFront**, **Cloud Storage + HTTPS load balancer**, **Vercel**, **Netlify**, **Cloudflare Pages**, etc.
3. The UI calls relative `/api/...`. In production you must reverse-proxy `/api` to the BrandLens API (nginx, CloudFront behavior, API Gateway, …), **or** put UI + API behind the same origin (as `docker compose` does).

Docker one-box (UI + API together): `docker compose up --build`, then set `BRANDLENS_MODEL_*` to your cloud vLLM URL. The compose `gpu` profile serves a small **base** Gemma, not the BrandLens 12B LoRA, unless you mount your merged weights.

---

## Local without the fine-tune

For UI/CV work only: Ollama + `gemma4:e4b` (see root README). Tone scores will not match the BrandLens adapter.

---

## Configurable target tone

Rubric `settings.target_tone` (e.g. `premium, minimalist`) is passed into the VLM prompt. Changing only that setting changes fit for the same image.

---

## Not automated (on purpose)

No Terraform / Vertex templates in-repo yet. The **contract** is enough for any host: OpenAI-compatible `/v1` + `BRANDLENS_MODEL_BASE_URL` + `BRANDLENS_MODEL_NAME` + UI proxy to the API.
