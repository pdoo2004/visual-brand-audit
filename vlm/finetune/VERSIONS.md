# BrandLens B1 VLM versions

| Version | What | ARC paths | Notes |
|---|---|---|---|
| **V1** | First QLoRA (Nov 7) — Pexels + CapOne in train | `outputs/v1-lora` → `gemma4-12b-b1-lora/` · `outputs/v1-merged` → `gemma4-12b-b1-merged/` · HF: [`krishna1644/brandlens-gemma4-12b-b1-lora`](https://huggingface.co/krishna1644/brandlens-gemma4-12b-b1-lora) | **Demo / serve default.** Best CapOne + Pexels holdout so far. |
| **V2** | CapOne-free Pexels-229 retrain (Nov 30) | `outputs/v2-lora` → `gemma4-12b-b1-lora-pexels229/` | Experiment; not merged for serve yet. Weaker on CapOne blind vs V1. |

Demo day serves **V1 merged** via `scripts/serve_merged.slurm`.
