# Phase 2 — ML Data Acquisition & Real-Data Loader Scope

**Status:** Phase 1 of the ML-data tract complete (acquisition + real loaders +
offline tests). This note records the decisions (D1-D11), the actual acquisition
outcome, and what production training still needs. No dataset, checkpoint, or
credential is committed; only this note, the loaders, the config, the downloader,
and `services/training/data_manifest.json` (provenance metadata) ride the repo.

Companion: `ML_TRAINING_REPORT.md` (Phase 2 — training results), written after
the training runs.

---

## D1 — Data root (outside the Git working copy)

`ML_DATA_ROOT` defaults to `E:\AI PROJECT\ml-data` (override via the
`data_root` config key or `--data-root`). It is **deliberately outside** the repo
so no download, extracted file, split manifest, checkpoint, or artifact can ever
be swept into a push. Subdirs: `raw/<dataset>/`, `artifacts/`, `manifests/`.
The root `.gitignore` was **not** modified (task F4); the isolation is by
location, not by ignore rules.

## D2 — Disk policy (the binding constraint this session)

The task requires **>= 50 GB free** for a full acquisition. At run time the
target drive had **26.2 GB free** (< 50 GB), so the downloader applied its
small-dataset policy automatically (`small_only_policy: true` in the manifest):
only small/feasible datasets were fetched; the large ones were recorded as
`skipped` with the exact reason. This is the task's own rule, not a shortcut.
`download_datasets.py` re-checks free space on every run and re-derives the
policy, so a fuller disk would fetch more without a code change.

## D3 — Dataset acquisition status (actual, from data_manifest.json)

| # | Dataset | Source | Status | Bytes / rows | Notes |
|---|---------|--------|--------|--------------|-------|
| 1 | ZTF SNAD artefacts/nominals | Zenodo (title search) | **not_acquired** | - | 4 Zenodo queries (incl. the exact task title) surfaced SNAD papers/tools but **not** the artefact/nominal FITS cutout record. The real/bogus CNN falls back to the synthetic generator until the corpus is located. |
| 2 | PLAsTiCC light curves | Zenodo 2539456 | **skipped** | - | Large (hundreds of MB+); disk policy (D2). |
| 3 | Kepler KOI cumulative table | NASA Exoplanet Archive TAP | **downloaded** | 851,615 B / 9,564 rows | TAP table `cumulative` (discovered via TAP_SCHEMA, not guessed). Dispositions: CONFIRMED 2,748 / FALSE POSITIVE 4,839 / CANDIDATE 1,977. |
| 4 | TESS EB catalog | archive.stsci.edu HLSP | **downloaded** | 1,898,138 B / 4,584 rows | `hlsp_tess-ebs_tess_lcf-ffi_s0001-s0026_tess_v1.0_cat.csv` (URL discovered from the HLSP listing; files live under `hlsps/`). 28 columns; **no label column** (see D6). |
| 5 | Hourglass Roman sims | Zenodo 14262943 | **skipped** | - | Large; disk policy (D2). |
| 6 | OpenUniverse2024 images | anonymous S3 | **skipped (sampled: no)** | - | Full catalog ~1 PB (never). An S3 small-sample fetch was not completed this session; recorded `sampled: no` per the task. |
| 7 | ZTF DR3 SNAD anomaly table | (public download) | **not_acquired** | - | No public direct download identified; PLAsTiCC unlabelled + SNAD nominals were the intended background but are also not acquired, so the anomaly autoencoder has no real background this session. |

**Total committed-data footprint: 0 B** (data lives in `ML_DATA_ROOT`).
**Total downloaded: ~2.75 MB** (Kepler KOI + TESS EB).

## D4 — Licenses

Kepler KOI: public domain (NASA/Caltech Exoplanet Archive). TESS EB HLSP: public,
per the HLSP page. Zenodo records (SNAD/PLAsTiCC/Hourglass): license is per-record
(captured in the manifest when a record is found). OU24: public NASA/IRSA
simulations. **No credentials are used or stored anywhere** (D9).

## D5 — Split policy (deterministic, machine-independent)

Splits are by **hash-fold of each source/object id** (`deterministic_split` in
`datasets.py`: sha256 of `"{seed}|{id}"` -> bucket), **never** by machine RNG or
filesystem path. The same `(ids, fractions, seed)` yields the identical split on
every OS — applying the cross-machine determinism lesson from the CI evidence-hash
failure. Default fractions: train 0.70 / val 0.15 / calib 0.15, seed 20261217
(config `data.splits`). Covered by `test_split_determinism_and_coverage` +
`test_split_is_machine_independent`.

## D6 — Label mapping (explicit, no fabrication)

- **Kepler KOI (exoplanet vetting):** binary. `koi_disposition` CONFIRMED -> 1,
  FALSE POSITIVE -> 0; **CANDIDATE rows are dropped** from training (the task's
  rule) but counted (`disposition_counts`). Feature columns are intersected with
  what the table actually carries (all 9 present here: koi_period/depth/duration/
  model_snr/impact + steff/slogg/srad/kepmag). Missing/non-numeric -> 0.0,
  non-finite -> 0.0 (documented, never silently dropped).
- **TESS EB:** the catalog has **no label/class column** — it is a pure
  eclipsing-binary catalog, so the only honest mapping is *every row =
  ECLIPSING_BINARY* (a single class). The task's caution applies verbatim: do not
  fabricate a 5-class label the source does not support. The scaffold vetting
  classifier therefore trains **binary on KOI**; the TESS EB catalog is recorded
  as available ECLIPSING_BINARY examples/negatives, and folding it in as a third
  class (or as vetting negatives) is a documented extension, not done here.
- **PLAsTiCC (transient):** 14-class schema (object_id/mjd/passband/flux/flux_err/
  label) per the task; the loader maps whatever class labels the CSV carries
  (`label_names`), drops configured labels, and computes inverse-frequency class
  weights. **Not acquired this session** (D3), so this path is exercised only by
  the offline tiny-fixture tests.
- **Real/bogus (ZTF SNAD):** nominal/real -> 1, artefact/bogus -> 0, inferred from
  the directory name or a `labels.json` manifest; an undetermined label **raises**
  (E2: never guess). **Not acquired this session** (D3).

## D7 — Loaders implemented (`services/training/datasets.py`)

`RealBogusDataset` (SNAD FITS -> image+label+id), `TransitDataset` (PLAsTiCC ->
per-object aggregate features + label + class weights), `ExoplanetVettingDataset`
(KOI tabular + optional TESS EB), `AnomalyBackgroundDataset` (unlabelled feature
vectors, label -1), `RomanSampleDataset` (optional OU24 sample), and the
`build_dataset(kind, cfg)` factory selecting real vs synthetic by config. The
existing synthetic generators and the `RealDatasetInterface` boundary are
**preserved unchanged**. All returns are numpy (torch stays optional; `to_torch`
converts in the train loop).

## D8 — Dependencies

`astropy>=5.0` added to the **train** and **dev** extras (FITS I/O is core to the
real loaders; dev needs it for the offline FITS tests). torch remains an **optional
train extra** (never a default dependency). Core stays `numpy` + `pyyaml`.

## D9 — Security

Public/anonymous sources only. **No credentials, tokens, or keys** are used,
stored, or committed. The downloader uses a plain user-agent; S3 (OU24) would be
anonymous (no creds) if sampled.

## D10 — Disk usage

~2.75 MB downloaded (Kepler KOI 0.85 MB + TESS EB 1.9 MB). `ML_DATA_ROOT` holds
the data; nothing large is committed. Free space at run: 26.2 GB.

## D11 — What production training still needs

1. **The missing corpora:** ZTF SNAD (real/bogus), PLAsTiCC (transient +
   background), Hourglass (Roman domain), an OU24 sample, and the ZTF DR3 SNAD
   anomaly table — each gated on locating/downloading it (disk >= 50 GB or
   targeted small fetches).
2. **Full calibration + sign-off** of any trained model (the provisional-constant
   discipline from `CALIBRATION_SIGNOFF_PACKAGE.md`).
3. **Blind validation** (`BLIND_VALIDATION_PLAN.md`) before any discovery claim.
4. **Replacing the fixture adapters** in anomaly/exoplanet with trained artifacts
   (the scaffold's score-combination rule is a documented identity until then).
5. **GPU training** once torch+CUDA are installed (Phase 2 of this tract); the
   RTX 5050 (Blackwell, sm_120) needs a torch build with sm_120 kernels.