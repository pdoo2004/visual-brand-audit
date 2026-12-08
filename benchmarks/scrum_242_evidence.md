# SCRUM-242 crawler, preprocessing, and cleanup verification

Measured December 5, 2026 on `feat/9-5-final-cleanup` at `5fe1813` with the local SCRUM-242 changes. Windows build 26200, Intel Core i7-1195G7, Python 3.12.0, Node 24.21.0. Uvicorn used isolated SQLite and image storage. The pipeline scored **Contrast** with the default rubric, using real preprocessing and CV on the CPU. The subject detector was off and Contrast does not invoke the VLM.

## Performance

One observation per case on the final working tree, from just before the HTTP submit to the first terminal response on the status endpoint. The status poll interval was 50 ms. Throughput counts scored images. The full pytest suite ran during this measurement pass, so the timings include local CPU contention.

| Case | Pages visited | Image URLs discovered | Downloaded | Duplicate downloads skipped | Scored | Filtered | Download failures | Analysis failures | Wall time (s) | Scored images/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Public webpage](https://www.w3schools.com/html/html_images.asp) | 1 | 20 | 19 | 0 | 13 | 6 | 1 | 0 | 2.471 | 5.26 |
| Paginated fixture with one page followed | 2 | 4 | 4 | 0 | 4 | 0 | 0 | 0 | 0.520 | 7.70 |
| Duplicate fixture | 1 | 3 | 3 | 1 | 2 | 0 | 0 | 0 | 0.280 | 7.14 |
| Mixed-download fixture | 1 | 4 | 1 | 0 | 1 | 0 | 3 | 0 | 0.183 | 5.46 |
| Failed URL fixture | 1 | 2 | 0 | 0 | 0 | 0 | 2 | 0 | 0.051 | 0 |
| 10-image upload | — | — | — | — | 10 | 0 | — | 0 | 8.447 | 1.18 |

The public page rejected one animated WebP. The duplicate fixture reused an image URL in the HTML and returned identical bytes at a second URL. Discovery emitted the reused URL once and download deduplication skipped the second copy. The mixed fixture rejected a response over 10 MiB, invalid image bytes, and an HTTP 404. The failed fixture contained only the invalid image and the 404. The upload accepted all ten files (4,021,648 input bytes).

The earlier [3.9 benchmark](3_9/README.md) measured a 2.182 s optimized median for ten photos in its preprocessing and CV workload. Its inputs, criteria, and timing boundaries differ from these API jobs. The SCRUM-242 figures establish a branch baseline. A same-workload comparison against `main` and model-backed timings were outside this run.

## Browser cleanup and expiry

Headless Chromium exercised the built React UI against the live local API with `BRANDLENS_ENABLE_JOB_FILE_CLEANUP=1`. Cleanup time measures the click through return to the submission page.

| Job | Raw files / bytes removed | Processed files / bytes removed | Time (s) |
| --- | ---: | ---: | ---: |
| Completed upload | 1 / 23,609 | 1 / 196,851 | 0.059 |
| Completed three-image URL fixture | 3 / 155,066 | 3 / 1,057,968 | 0.057 |
| URL job completed with errors | 1 / 23,609 | 1 / 196,851 | 0.057 |
| Failed URL job with no saved images | 0 / 0 | 0 / 0 | 0.057 |

- **Completed upload and URL jobs.** Both job directories disappeared and stored file paths became null. Full results matched before and after cleanup. A saved reviewer verdict remained available through the feedback API and on the original image detail page. The file endpoint returned 404, and the UI showed **Preview not available** alongside the score. Repeat DELETE returned 204.
- **Active job.** A verification-only gate paused the real analyzer after the worker wrote its processed file. In the follow-up browser run, **New analysis** returned directly to the input page from the progress screen without issuing DELETE. A direct DELETE returned 409, and clicking **New analysis** from a view without the active status also navigated after the server rejected cleanup. Both file trees remained intact, and releasing the gate let the job finish with a score. With the feature flag off, **New analysis** navigated and the existing files were preserved.
- **24-hour command.** `python -m brandlens.api.cleanup` removed the files for one 25-hour-old terminal job, preserved the 23-hour-old terminal job and a synthetically aged active job, and retained the expired job's results and reviewer comment. A repeat run reported zero. The startup sweep separately removed another 25-hour-old terminal job and preserved the 23-hour-old job. The [retention instructions](../README.md#job-image-retention) describe hourly scheduling for a continuously running API.
- **Thumbnail race.** The first browser pass exposed a 500 when cleanup removed a file during a preview request. The image endpoint now reads the response from one open handle, returns 404 if the file is already gone, and disables preview caching so a later visit shows the placeholder. The final browser pass completed without that error.

## Reproduction

1. Set `BRANDLENS_DB_PATH`, `BRANDLENS_UPLOAD_DIR`, and `BRANDLENS_PROCESSED_DIR` to disposable paths. Set `BRANDLENS_ENABLE_JOB_FILE_CLEANUP=1`, `BRANDLENS_ANALYZER=pipeline`, and `BRANDLENS_SUBJECT_DETECTOR=0`. Start `python -m uvicorn brandlens.api.app:create_app --factory` and the Vite frontend.
2. Submit the linked public page with `max_pages=1` to `POST /api/v1/analyses/urls`. Separately submit the first ten numbered JPEGs from [the image fixtures](../tests/fixtures/images/) as multipart `files` to `POST /api/v1/analyses/uploads`. Use `rubric_id=default-v1-draft` and `criterion_ids=contrast` for both requests. Start `time.perf_counter()` immediately before each POST and stop when polling `GET /api/v1/jobs/{job_id}` first returns a terminal state. Read image outcomes from `GET /api/v1/jobs/{job_id}/results` and page, download, and deduplication counts from the URL worker log.
3. For deterministic crawl runs, supply `httpx.MockTransport` clients and a resolver returning a public address to the real discovery and download functions, then submit the fixture URLs to the same URL analysis endpoint. Serve fixtures 01 and 02 on the first page, plus a `rel="next"` link to `?page=2` with fixtures 03 and 04. Submit with `max_pages=2`. For deduplication, serve images 01 and 02, repeat the first URL in the HTML, and serve image 01 again at a second URL. For rejected downloads, serve one valid JPEG, a 200 response declaring `Content-Length: 10485761`, a 200 with invalid JPEG bytes, and a 404. For the all-failed case serve only the invalid JPEG and 404.
4. Submit an upload and a fixture URL through the browser. Record raw and processed counts and bytes before cleanup. Save feedback on a scored image, click **New analysis**, and revisit the results. Compare the results and feedback responses before and after, then repeat the DELETE. To reproduce active-job behavior deterministically, let the worker reach its analyzer with both job file trees populated, hold that call, click **New analysis** on the progress page, and then release the analysis.
5. In the disposable database, backdate a terminal job's `created_at` and `updated_at` to 25 hours ago and another to 23 hours ago. Run the expiry command while a third job is paused in analysis. Check that only the 25-hour job loses its files. Repeat the command, then backdate a different terminal job to 25 hours and restart the API to exercise startup expiry.

## Regression checks

| Check | Result |
| --- | --- |
| Targeted pytest for cleanup, URL pipeline, jobs, images, crawler, and preprocessing | 153 passed, 1 skipped, 92 subtests passed |
| Full `python -m pytest tests/ -q` | 579 passed, 2 skipped, 271 subtests passed |
| `ruff check .` | Passed |
| Frontend `npm run build` and `npm run lint` via `npm.cmd` | Passed |
| `git diff --check` | Passed |

Windows did not permit the test process to create directory symlinks, so that case skipped. The tests verified that an unsafe storage target returns a controlled error before either job directory is deleted.
