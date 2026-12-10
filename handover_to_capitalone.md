# BrandLens Python handover for Capital One

Created by: Sanish Bhochhibhoya (sbhochhi@vt.edu)
Date: 12/09/2026

These examples run BrandLens scoring directly in Python and display scores and measurements in Jupyter. Start with 8.2a to verify the setup with the bundled sample.

## Setup

From the BrandLens repository root, install BrandLens and JupyterLab in a Python 3.11 or newer environment.

```bash
python -m pip install -e . jupyterlab
python -m jupyterlab
```

Open a notebook below, select the kernel for that Python environment, set the inputs, and run the cells in order.

## Notebook examples

| Notebook | What it runs | What to set |
| --- | --- | --- |
| [8.2a — CV-only scoring](examples/8_2a_config_to_cv_only.ipynb) | Runs all five computer vision (CV) criteria on a bundled image with a known subject region. This example runs offline after installation. | Use the default sample and `SUBJECT_MODE = "fixture"` for the first run. |
| [8.2 — Local photo with CV and VLM](examples/8_2_cv_vlm_scoring_demo.ipynb) | Scores a local photo and includes a tone judgment from a vision-language model (VLM). | Set `IMAGE_PATH` and `CONFIG_PATH`. Set `MODEL_BASE_URL` to a reachable OpenAI-compatible vision endpoint and make the final `MODEL_NAME` assignment match the model it serves. |
| [9.3 — Website image scoring](examples/9_3_crawler_pipeline_example.ipynb) | Discovers and scores images from a webpage. The example uses a CV-only rubric by default. | Set `URL` to a reachable webpage. Set `SAVE_IMAGES = True` to keep the downloaded originals in `OUTPUT_DIR`. |

The examples use test rubrics from `config/test_config/`. Set `CONFIG_PATH` to the rubric you want to evaluate against.

To run 8.2a on your own photo with automatic subject detection, install the optional dependencies with `python -m pip install -e ".[subject]"`, set `IMAGE_PATH`, and choose `SUBJECT_MODE = "rtdetr"`. The detector may download weights on first use.

If any questions, feel free to ask us questions anytime.

- Capstone Group 4 Fall Team
