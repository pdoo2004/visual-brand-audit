# Run the fine-tuned BrandLens VLM (handoff)

BrandLens does **not** embed the model. The UI talks to the API; the API talks to any **OpenAI-compatible** chat endpoint (`POST /v1/chat/completions`).

```text
Browser  →  Vite UI (:5173)  →  /api proxy  →  BrandLens API (:8001)
                                                      ↓
                                          BRANDLENS_MODEL_BASE_URL
                                                      ↓
                                          vLLM / Ollama  (/v1)
```

If you can put Gemma (base or fine-tuned) behind `/v1` on a GPU host, BrandLens can use it. No app code changes.

Frozen prompt / sampling: [`../../vlm/finetune/INFERENCE.md`](../../vlm/finetune/INFERENCE.md)  
Checkpoint versions: [`../../vlm/finetune/VERSIONS.md`](../../vlm/finetune/VERSIONS.md)  
ARC demo day steps: [`../../vlm/finetune/DEMO.md`](../../vlm/finetune/DEMO.md)

---

## What you need

| Piece | Notes |
|---|---|
| BrandLens repo | This repository |
| GPU | ~40+ GB VRAM for Gemma 4 12B merged (A100 / H100 / similar). Smaller GPUs: use Ollama `gemma4:e4b` (not the CapOne adapter). |
| Weights | **V1 merged** (demo default) or base `google/gemma-4-12B-it` + LoRA adapter |
| HF license | Accept Gemma ToS on Hugging Face if you download the base model |

Weights are **not** in GitHub. Get them from:

| Artifact | Where |
|---|---|
| **LoRA adapter (portable)** | [`krishna1644/brandlens-gemma4-12b-b1-lora`](https://huggingface.co/krishna1644/brandlens-gemma4-12b-b1-lora) on Hugging Face |
| Merged serve folder (ARC demos) | `/scratch/krishna2026/vlm/finetune/outputs/v1-merged/` (alias `gemma4-12b-b1-merged/`) |
| LoRA on ARC | `/scratch/krishna2026/vlm/finetune/outputs/v1-lora/` |

Teammates with ARC access can also read scratch in place: [`../../vlm/finetune/SHARE.md`](../../vlm/finetune/SHARE.md).

For AWS/GCP: download the HF LoRA (or copy the ARC merged folder), merge onto `google/gemma-4-12B-it` if you need a single vLLM checkpoint, then serve as below. Base Gemma is still gated — accept the HF license and set `HF_TOKEN`.

---

## Path A — UI + API only (no fine-tune)

Good for frontend work and CV scoring.

1. Start Ollama and pull `gemma4:e4b` (see root `README.md`).
2. Run API with defaults (or Docker Compose without the `gpu` profile).
3. Run the frontend (below). Tone scores will **not** match the CapOne fine-tune.

---

## Path B — CapOne fine-tune on VT ARC (what we demo)

1. On ARC: `sbatch` `vlm/finetune/scripts/serve_merged.slurm`, wait for `serve_ok`, note the GPU node.
2. On your laptop, tunnel port 8000:

```powershell
ssh -L 8000:<NODE>:8000 <you>@tinkercliffs1.arc.vt.edu
curl.exe http://127.0.0.1:8000/v1/models
```

3. Start BrandLens API on **8001** (keep 8000 for the tunnel):

```powershell
cd visual-brand-audit
$env:BRANDLENS_MODEL_BASE_URL = "http://127.0.0.1:8000/v1"
$env:BRANDLENS_MODEL_NAME = "/scratch/krishna2026/vlm/finetune/outputs/v1-merged"
$env:BRANDLENS_PORT = "8001"
$env:BRANDLENS_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
$env:BRANDLENS_ANALYZER = "pipeline"
$env:PYTHONPATH = "src"
python -m brandlens.api
```

4. Start the frontend (next section). Full checklist: [`DEMO.md`](../../vlm/finetune/DEMO.md).

---

## Path C — CapOne fine-tune on AWS, GCP, or any GPU VM

Same three steps everywhere: **host weights → serve with vLLM → point BrandLens at the URL.**

### 1. Provision a GPU machine

Examples (pick one; names change over time):

| Cloud | Typical choice |
|---|---|
| **AWS** | EC2 G5 / P4 / P5 (A10G / A100 / H100), or SageMaker real-time endpoint with a custom container |
| **GCP** | GCE VM with A100/H100, or Vertex AI custom prediction container |
| **Azure** | NC / ND GPU VM |
| **On-prem** | Any box with Docker + NVIDIA drivers |

Open inbound only as needed (often just SSH). Prefer private networking; use a tunnel or load balancer for HTTPS if the API is remote.

### 2. Get the CapOne B1 adapter onto the machine

**Option A — Hugging Face LoRA (easiest to share):**

```bash
huggingface-cli download krishna1644/brandlens-gemma4-12b-b1-lora --local-dir ./brandlens-b1-lora
# Then merge onto the base (needs HF_TOKEN + Gemma license):
#   python vlm/finetune/merge_lora.py \
#     --base google/gemma-4-12B-it \
#     --adapter ./brandlens-b1-lora \
#     --output ./v1-merged
```

**Option B — copy an already-merged folder** from ARC or your own bucket:

```bash
# aws s3 sync s3://YOUR_BUCKET/brandlens-v1-merged/ ./v1-merged/
# gsutil -m rsync -r gs://YOUR_BUCKET/brandlens-v1-merged ./v1-merged/
```

vLLM demos in this project use the **merged** folder. Loading the LoRA dynamically is possible but not our frozen path.

### 3. Serve with vLLM (OpenAI-compatible)

Conceptually:

```bash
# Docker example — adjust image tag / flags for your CUDA stack
docker run --gpus all -p 8000:8000 \
  -v "$PWD/v1-merged:/model:ro" \
  vllm/vllm-openai:latest \
  --model /model \
  --served-model-name brandlens-v1
```

On ARC we use an Apptainer image that supports Gemma 4 (`vllm-openai_gemma4_unified.sif`). On cloud, use a vLLM build that supports **`google/gemma-4-12B-it` / Gemma 4 unified**. If `/v1/models` fails to load, the image is usually the problem—not BrandLens.

Smoke:

```bash
curl http://127.0.0.1:8000/v1/models
```

### 4. Point BrandLens at it

**Model on the same laptop/VM as the API:**

```bash
export BRANDLENS_MODEL_BASE_URL=http://127.0.0.1:8000/v1
export BRANDLENS_MODEL_NAME=brandlens-v1   # or the path/id /v1/models returns
export BRANDLENS_PORT=8001
```

**Model on another host (e.g. AWS private IP):**

```bash
export BRANDLENS_MODEL_BASE_URL=http://10.0.1.20:8000/v1
export BRANDLENS_MODEL_NAME=brandlens-v1
```

**HTTPS load balancer / tunnel:**

```bash
export BRANDLENS_MODEL_BASE_URL=https://vlm.example.com/v1
export BRANDLENS_MODEL_NAME=brandlens-v1
# optional if the gateway needs a key:
# export BRANDLENS_MODEL_API_KEY=...
```

Then start the API and frontend as usual. No frontend code changes.

### AWS one-liner (for slides)

> Spin up a GPU EC2 → copy `v1-merged` onto the instance → run vLLM on `:8000` → set `BRANDLENS_MODEL_BASE_URL` / `BRANDLENS_MODEL_NAME` on the BrandLens API → open the UI.

### GCP one-liner (for slides)

> Same pattern on a GPU GCE VM (or Vertex custom container): host merged weights, expose OpenAI-compatible `/v1`, point BrandLens env vars at that URL.

---

## Wire the frontend (neat, default layout)

Ports we standardize on for demos:

| Service | Port | Role |
|---|---|---|
| vLLM / Ollama | **8000** | Model |
| BrandLens API | **8001** | Backend |
| Vite UI | **5173** | Frontend |

### Dev UI (recommended)

```powershell
cd visual-brand-audit/frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173/

Vite proxies browser calls from `/api` → `http://127.0.0.1:8001` by default (`frontend/vite.config.ts`). Override if your API is elsewhere:

```powershell
# frontend/.env.local  (or shell env before npm run dev)
$env:BRANDLENS_API_PROXY_TARGET = "http://127.0.0.1:8001"
```

You do **not** point the frontend at vLLM. Only the API talks to the model.

### Checklist

1. `curl http://127.0.0.1:8000/v1/models` → model up  
2. `curl http://127.0.0.1:8001/health` → API up  
3. UI at `:5173` → upload a photo with **Tone and approachability** enabled  
4. Optional: change rubric `settings.target_tone` and re-run the same photo — fit score should move  

### Docker UI + API

`docker compose up` builds the bundled frontend + API. Set model env in `.env` (see `.env.example`). For the CapOne 12B fine-tune, run vLLM on a GPU host (Path B or C) and set:

```bash
BRANDLENS_MODEL_BASE_URL=http://host.docker.internal:8000/v1   # or the cloud URL
BRANDLENS_MODEL_NAME=brandlens-v1
```

The compose `gpu` profile serves the **base** E4B model, not the CapOne adapter, unless you change `VLM_MODEL` / mount the merged weights yourself.

---

## Configurable target tone

The rubric field `criteria[].settings.target_tone` (e.g. `premium, minimalist`) is passed into the VLM prompt. Changing only that setting changes fit for the same image. See root README and `config/brand_standards.json`.

---

## What is intentionally not automated yet

- No Terraform / CloudFormation / Vertex template in this repo  
- No always-on hosted GPU — ARC jobs are session-based  

The LoRA is on Hugging Face (`krishna1644/brandlens-gemma4-12b-b1-lora`). The **application contract** is cloud-agnostic: OpenAI-compatible `/v1` + two env vars + UI proxy to the API.
