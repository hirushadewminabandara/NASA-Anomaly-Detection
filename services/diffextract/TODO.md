# diffextract TODO - categorized gap ledger (E2 policy)

Every gap is one of: **real parent-schema gap** | **deferred scope
note** | **invented-field workaround**. Parent claims verified against
`ASTRA_Implementation_Architecture.md` (read-only) on 2026-12-16.

## Real parent-schema gaps (6)

1. **UUIDv5 namespace undefined (section 4.1, line 776).** The parent
   defines `detection_id` as UUIDv5 over `source_id +
   source_product_id + native_detection_id + normalization_version` but
   defines no namespace (and no concatenation separator - the scaffold
   reproduces the literal formula as written). The scaffold pins a
   declared namespace in config: `identity.namespace_uuid =
   d01023d8-8e95-51d2-9ded-a12ec1a6785e`. Parent revision should fix
   the namespace (and the separator convention).
2. **SFFT/ZOGY not implemented (section 3.4, line 552).** The parent
   names "SFFT default and ZOGY fallback after benchmark". The scaffold
   implements simplified PSF-matched Gaussian-kernel subtraction,
   recorded as `differencing_algorithm: "simplified_psf_match"` in
   config and in every DifferenceProduct. Benchmarking SFFT vs ZOGY is
   future work.
3. **Distortion-aware registration not implemented (section 3.4, line
   552).** The parent requires "Distortion-aware WCS registration to
   Gaia; spatially varying kernel". The scaffold uses a WCS-derived
   global offset + scipy spline shift (`registration_algorithm:
   "wcs_shift_v0.1.0"`) and a single global kernel; it does not measure
   pixel-content vs WCS-model disagreement.
4. **PSF-mismatch bounds not fixed by the parent (sections 3.4/3.6).**
   The parent names "PSF mismatch" as a failure mode without numeric
   kernel-width bounds. Scaffold provisional config defaults:
   `psf.width_ratio_min: 0.80`, `psf.width_ratio_max: 1.25`.
5. **Section 4.3 -> 4.4 field mapping is a spec question.** The
   section 4.4 Parquet columns `source_id`, `observation_date`,
   `survey`, `bandpass_version`, `ingested_at_ms` are not in the
   section 4.3 Avro record. The scaffold emits them under a documented
   `"extension"` key of `to_dict()` (never inside `to_avro_dict()`).
   Which artifact carries which fields (Avro event vs Iceberg row) needs
   a parent decision.
6. **`ingested_at_ms` is REQUIRED (section 4.4, line 950) but cannot be
   known by this module.** The ingestion pipeline assigns it; the
   scaffold leaves it `None` and the Parquet writer must populate it.

## Deferred scope notes (16)

7.  No persistence, no Kafka, no API endpoints: the engine is pure
    in-memory (R11); the CLI writes JSON to stdout only.
8.  `features_uri` / `run_manifest_uri` are `memory://` placeholders -
    Phase 2 has no object storage.
9.  PSF is an isotropic Gaussian; the real Roman PSF is asymmetric and
    position-dependent. Persistence/ghost masks come from upstream
    calibration; the scaffold accepts optional mask inputs (stubs).
10. Forced-photometry persistence to the `science.forced_photometry`
    companion table (section 4.4, line 954: `object_id`,
    `requested_position`, `anchor_detection_id`) is deferred;
    `ForcedResult` is in-memory only.
11. No GPU.
12. Trail fitting deferred: `trail_length_arcsec` is always None
    (section 3.5 point 5 moving-source handling is future work).
13. `shape_theta_deg` is the major-axis angle in IMAGE coordinates
    (deg, from +x toward +y), not a true sky position angle.
14. UTC->TDB: fixtures store MJD-TDB directly in the `MJD-TDB` header
    keyword; the conversion is the normalization module's job.
15. `observation_date` = Unix days = MJD-TDB - 40587 is a documented
    scaffold conversion; the parent does not define the derivation.
16. `deblend_sources(nlevels=...)` is deprecated in photutils 3.x
    (removal in 4.0, use `n_levels`); kept for photutils 2.x compat.
17. Median/MAD sigma clipping is conservative at small n: stacked
    variance runs above the R1 ideal on the fixture stack (mean ~5.85
    vs 5.0) - documented, safe-side (under- over over-detection).
18. Kron-moment truncation band: the 5-sigma-contour segment biases
    the Kron moment low for extended sources; tests assert a documented
    band (0.10-0.30 arcsec for the sigma=5 fixture); flux recovery
    stays within 10%.
19. `native_detection_id` format (`diffextract-<exposure_id>-<index>`)
    is a scaffold choice; the parent says native IDs remain strings
    with a `source_id` namespace (line 776) without fixing the format.
20. `object_id` is always None here: linking detections into objects
    is the association module's job.
21. Negative-residual flux: Kron/PSF on negative data fall back to the
    polarity-aware CoG-corrected aperture (verified within 10% on the
    fixture); a production pipeline would fit negative PSF profiles
    directly.
22. The background annulus is not source-masked; a neighbor within
    `bg_outer_pix` contaminates the local background (fixture positions
    are chosen clear of neighbors).

## Invented-field workarounds: ZERO

Every emitted field is either a section 4.3 field (in
`to_avro_dict()`, validated by a real fastavro round-trip against the
vendored avsc) or a section 4.4 column under the documented extension
key (gap 5/6 above). Nothing was invented into a parent schema.
