# Dependency and License Audit

**Audit date:** 2026-11-30  
**Auditor:** automated + manual review  
**Project license:** GPL-3.0-only (`LICENSE.txt`)

All software libraries are open-source with permissive licenses (MIT, BSD-3-Clause, Apache-2.0, PSF/HPND). Every license listed here is compatible with the project's GPL-3.0 when used as an upstream library dependency. No proprietary software licenses, no paid APIs. The AI model ships under a custom Google license described in the [AI model](#ai-model) section.

---

## Python runtime dependencies

| Package | Version | License | SPDX |
|---|---|---|---|
| numpy | 2.5.4 | BSD 3-Clause | `BSD-3-Clause` |
| matplotlib | 3.11.2 | Matplotlib/PSF (permissive) | `LicenseRef-matplotlib` |
| scipy | 1.18.1 | BSD 3-Clause | `BSD-3-Clause` |
| pandas | 3.1.0 | BSD 3-Clause | `BSD-3-Clause` |
| Pillow | 13.0.0 | PIL/HPND (permissive) | `HPND` |
| fastapi | 0.162.0 | MIT | `MIT` |
| pydantic | 2.14.1 | MIT | `MIT` |
| uvicorn | 0.54.0 | BSD 3-Clause | `BSD-3-Clause` |
| python-multipart | 0.0.32 | Apache 2.0 | `Apache-2.0` |
| httpx | 0.28.1 | BSD 3-Clause | `BSD-3-Clause` |
| jsonschema | 4.26.0 | MIT | `MIT` |
| scikit-image | 0.26.0 | BSD 3-Clause | `BSD-3-Clause` |
| scikit-learn | 1.9.1 | BSD 3-Clause | `BSD-3-Clause` |
| opencv-python | 5.0.0.93 | Apache 2.0 | `Apache-2.0` |

## Python dev/build dependencies

These are only required to run tests or build docs. They are not distributed with the package.

| Package | Version | License | SPDX |
|---|---|---|---|
| pytest | 9.1.1 | MIT | `MIT` |
| coverage | 7.17.0 | Apache 2.0 | `Apache-2.0` |
| Sphinx | 9.2.0 | BSD 2-Clause | `BSD-2-Clause` |
| sphinx-rtd-theme | 3.1.0 | MIT | `MIT` |

## JavaScript / TypeScript runtime dependencies

Bundled into the static frontend assets served by nginx. None are linked into the Python backend.

| Package | Version | License |
|---|---|---|
| react | 19.3.0 | MIT |
| react-dom | 19.3.0 | MIT |
| react-router-dom | 7.18.4 | MIT |
| tailwindcss | 4.3.3 | MIT |
| @tailwindcss/vite | 4.3.3 | MIT |
| zod | 4.6.7 | MIT |

## JavaScript / TypeScript build tools

Used only during `npm run build`. Not included in the production Docker image.

| Package | Version | License |
|---|---|---|
| vite | 8.3.4 | MIT |
| typescript | 6.0.3 | Apache-2.0 |
| eslint | 10.12.0 | MIT |
| eslint-plugin-react-hooks | 7.1.1 | MIT |
| eslint-plugin-react-refresh | 0.5.7 | MIT |
| @eslint/js | 10.0.1 | MIT |
| @vitejs/plugin-react | 6.1.2 | MIT |
| typescript-eslint | 8.71.1 | MIT |
| globals | 17.13.0 | MIT |
| @types/react | 19.3.0 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @types/node | 24.19.2 | MIT |

## CI tooling

GitHub Actions workflows use:

| Tool | License |
|---|---|
| `actions/checkout@v4` | MIT (GitHub) |
| `actions/setup-python@v5` | MIT (GitHub) |
| `ruff` (lint workflow) | MIT |

## AI model

| Model | Source | License |
|---|---|---|
| Gemma 4 E4B Instruct (`google/gemma-4-E4B-it`) | HuggingFace (gated) | Google Gemma Terms of Service |

**Key terms of the Gemma ToS** (as of this audit):

- Academic and commercial use is permitted.
- The model weights may not be used to train a competing general-purpose AI model.
- Redistribution of the weights requires passing through the same ToS gate; weights may not be bundled directly into a container image for public distribution.
- Attribution is required when publishing results.
- Full terms: <https://ai.google.dev/gemma/terms>

**Access requirement:** Weights are gated on Hugging Face. Each developer must accept the Gemma ToS on huggingface.co under their own account and set `HF_TOKEN` before the first `docker compose --profile gpu up`. The token is documented in `README.md` and `vlm/serve/README.md`.

**Deployment note:** The Docker Compose configuration does not bundle model weights; it downloads them from Hugging Face at first start and caches them in the `hf-cache` named volume. This satisfies the ToS requirement that weights not be pre-packaged.

---

## Findings and action items

| # | Severity | Finding | Action |
|---|---|---|---|
| F-1 | Low | `h5py` was declared as a runtime dependency in `pyproject.toml` but is not imported anywhere in `src/`. | Removed from `pyproject.toml` in this audit. |
| F-2 | Low | `LICENSE.txt` copyright notice named only one team member (Sanish Bhochhibhoya) rather than all five authors listed in `pyproject.toml`. | Updated in this audit to include all contributors. |
| F-3 | Info | The README architecture table mentions "Playwright + BeautifulSoup" for the web crawler. Neither library is imported in `src/` and neither is a declared dependency. The URL pipeline currently uses `httpx` for image downloading without full page rendering. If Playwright-based crawling is added in a future sprint, `playwright` and `beautifulsoup4` must be added to `pyproject.toml` before that code is merged. | No change needed now; note for future sprint. |
| F-4 | Info | No transitive dependency auditing was performed. The packages listed above are direct dependencies only. If a thorough supply-chain audit is required, run `pip-audit` and `npm audit` against the installed versions. | Out of scope for this sprint. |
