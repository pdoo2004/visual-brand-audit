# BrandLens B1 VLM versions

| Version | What | Checkpoint paths | Notes |
|---|---|---|---|
| **V1** | First QLoRA (Nov 7) — BrandLens B1 tone fine-tune | `outputs/v1-lora` → `gemma4-12b-b1-lora/` · `outputs/v1-merged` → `gemma4-12b-b1-merged/` · HF: [`krishna1644/brandlens-gemma4-12b-b1-lora`](https://huggingface.co/krishna1644/brandlens-gemma4-12b-b1-lora) | **Demo / serve default.** We used Pexels and sponsor brand-portal photos to test; not a sponsor-owned model. |
| **V2** | Pexels-229 retrain (Nov 30) | `outputs/v2-lora` → `gemma4-12b-b1-lora-pexels229/` | Experiment; not merged for serve yet. Weaker than V1 on the brand-portal blind check. |

Demo day serves **V1 merged** (HF LoRA + merge, or a local merged folder) behind vLLM.
