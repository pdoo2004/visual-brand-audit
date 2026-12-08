# SCRUM-162: Model Serving on ARC with vLLM

VT Capstone Group 4 (Capital One BrandLens) | Task 7.10, Story SCRUM-229 | Author: Bilal Masood | Sprint 4

## 1. Purpose

This document records where and how the BrandLens vision-language model (VLM) is hosted, how the backend connects to it, and how to prove it works. The model is served from Virginia Tech's Advanced Research Computing (ARC) cluster, not from a public cloud service or a public hosted endpoint.

**Acceptance criteria for SCRUM-162:** (1) the backend reaches the model endpoint using documented configuration, and (2) a smoke inference succeeds.

## 2. Hosting Summary

| Item | Value |
| --- | --- |
| Environment | VT ARC, TinkerCliffs cluster, A100 GPU nodes |
| Allocation | Capital One PBL account `pbl_r8h19uj7to6v` |
| Slurm partition | `a100_normal_q` |
| Model | Fine-tuned Gemma 4 12B (merged weights) |
| Model server | vLLM, run from an Apptainer image (`.sif`) |
| API style | OpenAI-compatible HTTP API on port 8000 |
| Access from a laptop | SSH tunnel to the GPU node |
| Public exposure | None. The endpoint is reachable only through the tunnel. |

## 3. Files and Locations

The files are read in place from the team's ARC scratch space. They should not be copied, because the merged model is about 23 GB.

- Merged model (V1 demo default): `/scratch/krishna2026/vlm/finetune/outputs/v1-merged/` (also linked as `gemma4-12b-b1-merged/`)
- vLLM container image: `/scratch/krishna2026/vlm/vllm-openai_gemma4_unified.sif`
- Serve script: `scripts/serve_merged.slurm` (see `vlm/finetune/VERSIONS.md` and `vlm/finetune/DEMO.md` for the exact location and options)

## 4. Prerequisites

- An ARC account that is a member of the `pbl_r8h19uj7to6v` allocation.
- Read access to the scratch paths above. Check with `ls` on a TinkerCliffs login node. If access is denied, ask the model owner to grant it.
- SSH access to `tinkercliffs1.arc.vt.edu`, with VT network or VPN access if required.
- The BrandLens repository checked out locally.

## 5. Start the Model Server

1. Log in to TinkerCliffs: `ssh <your-VT-username>@tinkercliffs1.arc.vt.edu`.
2. From the directory that contains the serve script, submit the job: `sbatch scripts/serve_merged.slurm`. The script uses account `pbl_r8h19uj7to6v` and partition `a100_normal_q`.
3. Check the queue with `squeue -u $USER` and note the job ID.
4. Watch the job's log output until it prints `serve_ok`. This means vLLM has loaded the model and is accepting requests.
5. Record the GPU node name from `squeue` (for example `tc-gpu###`). It changes on every run.

## 6. Connect from a Laptop

Open an SSH tunnel from your laptop to the GPU node. Keep this terminal open while using the model:

```
ssh -L 8000:<NODE>:8000 <your-VT-username>@tinkercliffs1.arc.vt.edu
```

Replace `<NODE>` with the GPU node from the previous step. The model API is now available at `http://127.0.0.1:8000/v1` on the laptop.

## 7. Configure the BrandLens Backend

Set these environment variables before starting the BrandLens API:

| Variable | Value |
| --- | --- |
| `BRANDLENS_MODEL_BASE_URL` | `http://127.0.0.1:8000/v1` |
| `BRANDLENS_MODEL_NAME` | `/scratch/krishna2026/vlm/finetune/outputs/v1-merged` (or the `gemma4-12b-b1-merged` alias; confirm with `/v1/models`) |
| `BRANDLENS_PORT` | `8001` (keep `8000` for the tunnel) |

No other backend code changes are needed. The rest of the system only knows the endpoint, so the model can be swapped without changing other components, as described in the design document.

## 8. Smoke Test

1. Confirm the server is up and see the served model name:

```
curl http://127.0.0.1:8000/v1/models
```

2. Submit one image through the BrandLens UI or API (`POST /api/v1/analyses/uploads`), then poll the job until it finishes and fetch the results.
3. Confirm that the criterion-level scores and explanations come back as valid structured JSON, and that no image is marked as failed because of a model error.

**Smoke test evidence:**

- Date and time: 2026-12-07 (symposium demo prep)
- GPU node and job ID: `tc-dgx009`, Slurm job `9347393`
- Model id served: `/scratch/krishna2026/vlm/finetune/outputs/v1-merged`
- BrandLens result summary: same park photo scored fit **5** under `family, casual, candid` and fit **1** under `premium, minimalist` when only `settings.target_tone` changed; 583 unit tests passed including the new prompt/pipeline coverage.

## 9. Stopping and Restarting

- Stop the server by cancelling the job: `scancel <JOBID>`. This also frees the GPU for other users.
- The job has a Slurm time limit. When it ends, the endpoint disappears and the job must be resubmitted.
- After any restart the GPU node changes, so the SSH tunnel must be reopened with the new node name.

## 10. Known Limitations

- This is a demo-grade deployment, not an always-on service. It depends on a running Slurm job and an open SSH tunnel.
- GPU queue wait times vary. Start the job well before a demo or presentation and confirm `serve_ok` first.
- Do not let the time limit expire during a live demo. Check the remaining time with `squeue` and resubmit if needed.
- The endpoint is intentionally private. It is not reachable from the public internet.

## 11. Troubleshooting

| Symptom | Likely cause and fix |
| --- | --- |
| Permission denied on the model or `.sif` path | Scratch access is not granted. Ask the owner to open read access. |
| Job stays pending | GPU queue is busy. Check `squeue` and the reason column; retry later. |
| `connection refused` on port 8000 | Job not running, `serve_ok` not yet printed, or the tunnel points at an old node. Recheck the node name and reopen the tunnel. |
| Backend returns model errors | Confirm `BRANDLENS_MODEL_BASE_URL` and the model name match `/v1/models`. |
| Slow first response | The first request after startup can be slower. Retry once before investigating. |

## 12. Hugging Face Hub (Optional, Not Required for This Ticket)

Uploading the model to the Hugging Face Hub is not needed to meet the acceptance criteria. If the team later wants a backup copy, it should be a private repository containing the LoRA adapter first. Before uploading anything, confirm that Capital One approves it and that the training data and base model licenses allow redistribution.

## 13. Status

- [x] Scratch access confirmed
- [x] Serve job submitted and `serve_ok` seen
- [x] Tunnel open and `/v1/models` returns the model
- [x] BrandLens backend configured against the endpoint
- [x] Smoke inference succeeded and evidence added above
- [x] Ticket SCRUM-162 Done; reproducibility notes kept current for SCRUM-176
