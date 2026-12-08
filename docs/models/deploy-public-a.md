# Option A — Public BrandLens (UI+API) + VLM on ARC

Anyone with the link can upload a photo. The model stays on ARC; a tunnel makes it reachable from the cloud app.

```text
Auditorium phones/laptops
        ↓  https://brandlens-public.fly.dev
Fly.io  (UI + API in one container)
        ↓  BRANDLENS_MODEL_BASE_URL
Cloudflare quick tunnel  (from your laptop)
        ↓  ssh -L 8000
ARC A100  (vLLM)
```

## Once: create the Fly app

1. Install [Flyctl](https://fly.io/docs/hands-on/install-flyctl/) and sign in: `fly auth login`
2. From the repo root:

```powershell
fly launch --no-deploy --copy-config --name brandlens-public --region iad
fly deploy --dockerfile Dockerfile.public
```

If the name is taken, change `app` in `fly.toml` and re-run.

3. After deploy, note the URL: `https://brandlens-public.fly.dev` (or whatever Fly prints).

## Every demo session: ARC + tunnel + secrets

### 1. Serve the VLM on ARC

```bash
ssh krishna2026@tinkercliffs1.arc.vt.edu
cd /scratch/krishna2026/vlm/finetune
sbatch scripts/serve_merged.slurm
squeue -u $USER
# wait for serve_ok; note NODE e.g. tc-dgx009
```

### 2. Tunnel ARC → laptop → public HTTPS

Laptop terminal A (leave open):

```powershell
ssh -L 8000:<NODE>:8000 krishna2026@tinkercliffs1.arc.vt.edu
```

Laptop terminal B:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Copy the `https://….trycloudflare.com` URL it prints.

Smoke:

```powershell
curl.exe https://….trycloudflare.com/v1/models
```

### 3. Point Fly at that tunnel

```powershell
fly secrets set `
  BRANDLENS_MODEL_BASE_URL=https://YOUR-SUBDOMAIN.trycloudflare.com/v1 `
  BRANDLENS_MODEL_NAME="/scratch/krishna2026/vlm/finetune/outputs/v1-merged" `
  BRANDLENS_CORS_ORIGINS=https://brandlens-public.fly.dev `
  BRANDLENS_ANALYZER=pipeline
```

Use the exact model id from `/v1/models`. Quick tunnels get a **new** hostname each time you restart `cloudflared` — update the secret when it changes.

### 4. Share the Fly URL

Open `https://brandlens-public.fly.dev`, upload a photo, enable tone. That is the auditorium link.

## Tear down

```powershell
# stop cloudflared + SSH tunnel (Ctrl+C)
ssh krishna2026@tinkercliffs1.arc.vt.edu "scancel -u krishna2026"
```

Fly can stay deployed; without the tunnel, tone scoring will fail until the next session.

## Auditorium checklist

- [ ] VT VPN on  
- [ ] ARC job `serve_ok`  
- [ ] SSH `-L 8000`  
- [ ] `cloudflared` URL works on `/v1/models`  
- [ ] `fly secrets` match that URL  
- [ ] Phone on auditorium Wi‑Fi can open the Fly URL and upload  

## If Fly deploy is not ready yet (same architecture, laptop as the “public box”)

```powershell
docker compose up --build
# API+UI on http://127.0.0.1  (port 80)
cloudflared tunnel --url http://127.0.0.1:80
```

Still use SSH `-L 8000` for ARC, and set compose env `BRANDLENS_MODEL_BASE_URL=http://host.docker.internal:8000/v1`. Share the Cloudflare URL instead of Fly. Swap to Fly when the image is deployed.
