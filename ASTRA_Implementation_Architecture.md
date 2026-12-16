# ASTRA: Autonomous Survey Triage, Review, and Analysis

## Implementation-grade software and science architecture

| Document control | Value |
|---|---|
| Version | 1.0 implementation baseline |
| Date | 2026-12-14 |
| Status | Proposed for implementation; not yet science-validated or production-approved |
| Primary scope | Extragalactic and wide-survey anomaly detection |
| Secondary scopes | Exoplanet transit discovery using MAST TESS/Kepler/K2 products and Lightkurve; Solar-system discovery and mandatory contaminant screening |
| Human gate | ON for `CONFIRMED_UNIDENTIFIED` and every external discovery report |
| Working copy | `E:\AI PROJECT\NASA` |
| Normative language | “Shall” denotes a requirement; “should” denotes a strong default; numeric thresholds are proposed starting values pending validation |

> **Input corrections and integration boundary.** Roman WFI documentation gives **0.11 arcsec/pixel** and **0.281 deg² effective field area**; 0.281 arcsec/pixel in the supplied brief is therefore not used. The current filter identifiers are F062, F087, F106, F129, F146, F158, F184, and F213, with G150 grism and P127 prism modes.[1]
>
> Current HLTDS documentation describes an approximately **five-day**, not six-day, cadence.[25]
>
> RAPID documents Kafka/Avro alerts, but its schema remains under development and explicitly warns against production consumers; the Roman adapter shall therefore support replay and simulation before a frozen production contract is available.[2][3] Current RAPID planning estimates can greatly exceed the requested 10⁷ alerts/year, so this design includes a separate high-volume stress profile.[3]

---

# 1. Executive summary

ASTRA shall be a cloud-native, Kubernetes-deployable system that turns streamed alerts, archival imaging, and MAST time-series products into reproducible, reviewable candidates. It shall autonomously ingest, normalize, difference images, extract point and extended sources, associate detections, screen artifacts and Solar-system objects, cross-match catalogs, score anomalies, assign provisional classes, and prioritize review. An isolated exoplanet track shall retrieve TESS, Kepler, and K2 light curves, target pixel files, and data-validation products; run BLS/TLS searches; perform centroid, odd/even, pixel-level, and contamination vetting; and reject known planets or eclipsing binaries before review. MAST batch work shall have independent queues and resource quotas so it cannot block the alert path. ASTRA shall not autonomously convert an outlier or transit score into a discovery claim.

The scientific unit of work is a versioned **candidate assertion**, not a mutable row keyed only by coordinates. Every assertion shall link to immutable exposure products, reference images, WCS/PSF/calibration versions, catalog releases and responses, coverage and depth evidence, ephemerides, features, model and threshold versions, container digests, and human actions. Reprocessing shall append a superseding assertion. An offline or isolated replay shall reproduce decisions bitwise where supported, otherwise within declared numeric tolerances.

“Unidentified” shall mean that no identity match reaches the Probable tier, the combined known-object posterior is below 0.10, required catalog and ephemeris queries reached terminal states, coverage/depth evidence is sufficient, detection and reality gates pass, artifact and moving-object rejection pass, and a reviewer confirms the current evidence hash. A catalog outage, missing footprint, shallow local coverage, or unavailable Solar-system screen shall produce `INCOMPLETE_EVIDENCE`, never increased novelty confidence. A host-galaxy association shall remain contextual and shall not be mistaken for a previously known transient.

The architecture uses Kafka with Schema Registry for at-least-once transport, deterministic idempotency for committed effects, S3-compatible object storage for immutable pixels and reports, Iceberg/Parquet for the science lake, PostgreSQL for candidates/review/audit, and ClickHouse for high-volume detections and analytics. Argo Workflows handles batch image processing, Flink handles event-time stream state, KEDA scales lag-sensitive consumers, and MLflow plus LakeFS supplies governed model and data versions. The same OCI containers shall run on managed cloud Kubernetes or on-prem HPC through Slurm-to-Kubernetes adapters.

The web application shall use Next.js/React/TypeScript with a Fastify BFF, OIDC SSO, deny-by-default service authorization, SSE live updates, Plotly/D3 visualizations, Aladin Lite sky views, and server-rendered FITS cutouts. Operators, reviewers, PI/admins, and read-only collaborators receive distinct permissions. Review leases, entity versions, idempotency keys, and evidence hashes prevent lost updates and stale confirmations. Offline review is read-first; final offline decisions require signed bundles and server reconciliation, never optimistic publication.

Delivery proceeds through simulated/replayed MVP, archive pilot, blind science validation, shadow operations, and production. Production promotion requires measured injection–recovery efficiency, calibration, coverage stress tests, concurrency and recovery tests, WCAG 2.1 AA evaluation, and explicit astronomer sign-off. TNS or another authoritative registry assigns official names; ASTRA never invents an AT or SN designation.[19]

---

# 2. System architecture

## 2.1 Architecture decisions and measurable scale

| Decision | Implementation baseline |
|---|---|
| Delivery semantics | At-least-once transport; idempotent database and object-store effects; no claim of exactly-once delivery |
| Stream backbone | Apache Kafka, Avro, Confluent-compatible Schema Registry, `FULL_TRANSITIVE` compatibility after v1 freeze |
| Batch orchestration | Argo Workflows; Spark on Kubernetes for large reprocessing; separate backfill queues and quotas |
| Stream state | Flink event-time windows, watermarks, savepoints, and HEALPix/object partitioning |
| Immutable science data | S3-compatible versioned object store; SHA-256 content manifests; Object Lock/WORM for audit and report packages |
| Science lake | Apache Iceberg on Parquet, partitioned by survey, observation date, and HEALPix index |
| Transactional store | PostgreSQL HA with pgSphere, PITR, row-level security where appropriate |
| Detection analytics | ClickHouse for detections/features; PostgreSQL remains authoritative for candidate and review state |
| Cache | Redis for short-lived catalog responses, sessions, rate limits, and SSE resume state; persistent evidence goes to object storage |
| Deployment | Kubernetes, Argo CD, KEDA, Prometheus/Grafana, OpenTelemetry; on-prem Slurm adapter for GPU/batch placement |
| Frontend | Next.js, React, TypeScript, TanStack Query, MUI, Plotly/D3, Aladin Lite, Fastify BFF |
| Audit | Append-only SQL records plus canonical event payloads in WORM storage, hash chain, daily signed Merkle root |

### Workload profiles

| Profile | Derivation | Engineering use |
|---|---:|---|
| Required baseline | 10⁷/year = **0.317 alerts/s average**; 100× burst = **31.7/s** | Functional capacity floor from the brief |
| Baseline normalized records | Assumed 50 KiB/alert = **0.466 TiB/year** | Initial metadata-lake allowance; measure real packets |
| Baseline cutouts | Assumed 1 MiB/alert = **9.54 TiB/year** | Initial object-store allowance; excludes raw/reference images |
| High-volume stress | RAPID planning example of 12.5 billion over five years = **79.2/s average**; 100× = **7,922/s** | Stress design, not a guaranteed mission rate.[3] |
| Load-test target | **10,000 normalized alerts/s for 60 min**, then 1.5× modeled image-processing peak for 24 h | Proposed acceptance target; horizontal scale and backpressure required |
| Image volume | Derived from actual exposure manifests, detector count, product sizes, reference rebuilds, and reprocessing factor | Must be benchmarked separately from alert throughput |

## 2.2 Component diagram

```mermaid
flowchart LR
  subgraph EXT[External surveys and archives]
    ROMAN[Roman MAST IRSA SDC RAPID]
    RUBIN[Rubin brokers and RSP]
    ARCHIVE[Gaia ZTF WISE PS1 SDSS DESI JWST HST]
    XCAT[NED SIMBAD MPC and reference catalogs]
    MASTLC[MAST TESS Kepler K2 light curves TPF and DV]
    EXOREG[NASA Exoplanet Archive TESS-EBs and ExoFOP]
  end
  subgraph INGEST[Ingestion plane]
    ADAPT[DataSource adapters]
    RAW[Immutable raw inbox]
    NORM[Normalization and validation]
  end
  subgraph SCIENCE[Science plane]
    DIFF[Registration differencing extraction]
    ASSOC[Detection and object association]
    XMATCH[Bayesian cross-match and coverage]
    SCORE[Artifact anomaly and class models]
    TRANSIT[Isolated BLS TLS and transit vetting]
    TRIAGE[Triage and prioritization]
  end
  subgraph CONTROL[Decision plane]
    REVIEW[Human review state machine]
    REPORT[Reporting and naming]
    AUDIT[Immutable audit and replay]
    ADMIN[Versioned policy and model control]
  end
  subgraph SERVE[Serving plane]
    API[FastAPI domain APIs]
    BFF[Fastify BFF and OIDC]
    WEB[Next.js web application]
    SSE[SSE live event gateway]
  end
  subgraph DATA[Data plane]
    KAFKA[Kafka and Schema Registry]
    OBJ[S3 versioned object store and WORM]
    LAKE[Iceberg Parquet science lake]
    PG[(PostgreSQL)]
    CH[(ClickHouse)]
    REDIS[(Redis)]
  end
  EXT --> ADAPT --> RAW --> NORM
  MASTLC --> ADAPT
  ADAPT --> TRANSIT --> XMATCH
  EXOREG --> XMATCH
  RAW --> OBJ
  NORM --> KAFKA
  NORM --> DIFF --> ASSOC --> XMATCH --> SCORE --> TRIAGE
  DIFF --> OBJ
  ASSOC --> LAKE
  XMATCH --> OBJ
  XMATCH --> REDIS
  SCORE --> CH
  TRIAGE --> PG
  TRIAGE --> REVIEW --> REPORT
  REVIEW --> WEB
  ADMIN --> TRIAGE
  ADMIN --> SCORE
  API --> PG
  API --> CH
  BFF --> API
  WEB --> BFF
  KAFKA --> SSE --> BFF
  ADAPT -. audit .-> AUDIT
  DIFF -. audit .-> AUDIT
  XMATCH -. audit .-> AUDIT
  SCORE -. audit .-> AUDIT
  REVIEW -. audit .-> AUDIT
  REPORT -. audit .-> AUDIT
  AUDIT --> OBJ
  AUDIT --> PG
```

## 2.3 Data-flow diagram

```mermaid
flowchart TD
  A[Alert packet or exposure manifest] --> B[Persist payload and SHA-256 before acknowledgement]
  ML[MAST TESS Kepler K2 LC TPF DV] --> MP[Cloud-first retrieval in us-east-1 or cached MAST download]
  MP --> MT[Lightkurve normalization quality masks flattening and sector stitching]
  MT --> MB[BLS then TLS search and harmonic checks]
  MB --> MV[Odd even centroid pixel contamination and model vetting]
  MV --> MX[NASA Exoplanet Archive and TESS-EB rejection]
  MX --> N
  B --> C{Schema and completeness valid?}
  C -->|No| Q[Quarantine with reason and replay instructions]
  C -->|Yes| D[Canonical ICRS UTC TDB and photometric normalization]
  D --> E{Existing calibrated difference product?}
  E -->|Yes| F[Validate upstream provenance and use product]
  E -->|No| G[Select reference and perform registration PSF matching subtraction]
  G --> H[Propagate variance masks WCS and quality flags]
  F --> H
  H --> I[Point extended streak and negative-residual extraction]
  I --> J[Forced photometry and event-time object association]
  J --> K[Coverage-aware catalog and MPC queries]
  K --> L[Many-way Bayesian identity host and moving-object hypotheses]
  L --> M[Real or artifact anomaly morphology and light-curve models]
  M --> N[Calibrated policy decision and priority]
  N --> O{Known identity posterior at least 0.995?}
  O -->|Yes| P[AUTO_CLOSED_KNOWN with evidence retained]
  O -->|No| R{Evidence complete and reality gates pass?}
  R -->|No| S[INCOMPLETE_EVIDENCE or ARTIFACT_CLOSED]
  R -->|Yes| T{Human gate enabled?}
  T -->|Yes| U[PENDING_REVIEW]
  T -->|No| V[Policy-limited autonomous label and full audit]
  U --> W{Reviewer decision on current evidence hash}
  W -->|Reject| X[REJECTED with reason]
  W -->|Follow-up| Y[NEEDS_FOLLOWUP]
  W -->|Confirm| Z[CONFIRMED_UNIDENTIFIED]
  V --> Z
  Z --> AA[PI approval and report package]
  AA --> AB[Registry submission reconciliation and immutable export]
```

## 2.4 Deployment diagram

```mermaid
flowchart TB
  subgraph USERS[Trusted user networks]
    BROWSER[Astronomer and operator browsers]
  end
  subgraph EDGE[Edge and identity]
    INGRESS[TLS ingress WAF and rate limiter]
    IDP[OIDC identity provider and MFA]
  end
  subgraph K8S[Kubernetes production namespace set]
    WEBPODS[Next.js and Fastify BFF pods]
    APIPODS[FastAPI review catalog report pods]
    STREAM[Kafka Flink Schema Registry and KEDA]
    BATCH[Argo Spark image and inference workers]
    MASTWORK[Independent MAST Lightkurve BLS TLS workers]
    GPU[Isolated GPU node pool]
    OBS[OpenTelemetry Prometheus Grafana Loki]
  end
  subgraph STATE[Stateful services]
    PGHA[(PostgreSQL primary standby PITR)]
    CHHA[(ClickHouse replicated)]
    REDISHA[(Redis Sentinel or managed equivalent)]
    S3[(Versioned replicated S3 and WORM vault)]
    REG[MLflow LakeFS and model registry]
  end
  subgraph HPC[Optional on-prem HPC]
    KUBE[Kubernetes worker partition]
    SLURM[Slurm batch adapter and shared scratch]
    MIRROR[Internal container catalog model and ephemeris mirrors]
  end
  BROWSER --> INGRESS --> WEBPODS
  IDP --> WEBPODS
  WEBPODS --> APIPODS
  APIPODS --> PGHA
  APIPODS --> REDISHA
  APIPODS --> S3
  STREAM --> CHHA
  STREAM --> PGHA
  BATCH --> S3
  BATCH --> GPU
  BATCH --> REG
  MASTWORK --> S3
  MASTWORK --> STREAM
  KUBE --> STREAM
  SLURM --> S3
  MIRROR --> BATCH
  OBS --> PGHA
  OBS --> STREAM
  OBS --> WEBPODS
```

## 2.5 Sequence: alert ingestion to triage

```mermaid
sequenceDiagram
  autonumber
  participant S as Survey or broker
  participant A as DataSource adapter
  participant O as Immutable object store
  participant K as Kafka
  participant P as Science pipeline
  participant X as Cross-match service
  participant M as Model inference
  participant T as Triage service
  participant D as PostgreSQL and audit
  participant U as Web SSE gateway
  S->>A: Alert, schema version, native ID, event time
  A->>A: Validate size, schema, signature if supplied
  A->>O: Write raw payload and manifest with SHA-256
  O-->>A: Immutable version ID
  A->>K: Publish normalized.alert.v1 with idempotency key
  A-->>S: Acknowledge only after durable raw write and publish
  K->>P: Consume normalized alert, at least once
  P->>P: Deduplicate, difference or validate, extract, associate
  P->>O: Store cutouts, masks, variance, features, run manifest
  P->>X: Candidate evidence version and required catalog set
  X->>X: Resolve coverage, epoch, identity, host, MPC hypotheses
  X->>O: Persist query and response manifests
  X-->>P: Match posteriors and terminal coverage states
  P->>M: Versioned feature vector and cutout references
  M-->>P: Reality, anomaly, class, OOD, uncertainty, model hashes
  P->>T: Complete candidate assertion
  T->>D: Transaction: assertion, state, outbox, audit event
  D-->>T: Commit candidate version
  T->>K: Publish triage.state.changed.v1 through outbox relay
  K->>U: Authorized candidate update with event cursor
  U-->>S: Backpressure and lag metrics, not an upstream acknowledgement
```

## 2.6 Sequence: human gate to discovery report

```mermaid
sequenceDiagram
  autonumber
  participant R as Reviewer
  participant W as Web and BFF
  participant H as Review service
  participant D as PostgreSQL
  participant P as PI or admin
  participant N as Reporting and naming service
  participant X as External registry sandbox or production
  participant A as WORM audit store
  R->>W: Confirm unidentified with If-Match and idempotency key
  W->>H: Authenticated action and CSRF proof
  H->>D: Compare entity version, evidence hash, role, lease
  D-->>H: Commit CONFIRMED_UNIDENTIFIED or 409 conflict
  H->>A: Append reviewer, rationale, evidence and model versions
  H-->>W: New ETag and committed state
  W-->>R: Visible success toast, pending state on conflict
  R->>W: Edit report and request export preview
  W->>N: Generate JSON, VOEvent, PDF preview without submission
  N->>A: Store package manifest and content hashes
  P->>W: Sign off current package hash
  W->>N: PI approval with If-Match and idempotency key
  N->>D: Re-read confirmation, approval, evidence hash in one transaction
  N->>X: Submit exact approved payload with correlation ID
  alt Authoritative acknowledgement
    X-->>N: Registry report ID and designation if assigned
    N->>A: Store request, response, receipt and designation
    N-->>W: ACKNOWLEDGED
  else Timeout or ambiguous response
    X-->>N: No reliable acknowledgement
    N->>X: Reconcile by correlation or internal name before retry
    N-->>W: UNKNOWN, never blind duplicate submission
  end
```

## 2.7 Sequence: web UI review session

```mermaid
sequenceDiagram
  autonumber
  participant U as Reviewer browser
  participant B as Fastify BFF
  participant I as OIDC provider
  participant A as Domain API
  participant E as SSE gateway
  participant D as Data stores
  U->>B: OIDC authorization code, PKCE verifier, state, nonce
  B->>I: Server-side code exchange
  I-->>B: ID token and scoped access token
  B-->>U: Secure HttpOnly session cookie and CSRF token
  U->>B: GET /api/v1/review-queue?cursor=...
  B->>A: User JWT plus downscoped service identity
  A->>D: Authorized prioritized queue query
  D-->>A: Candidates, ETags, evidence completeness
  A-->>B: Cursor page and signed media references
  B-->>U: Queue page, cache private, no-store for reviewer data
  U->>B: Acquire review lease
  B->>A: Candidate version and idempotency key
  A-->>U: Lease expiry and heartbeat interval
  U->>E: Subscribe with Last-Event-ID
  E-->>U: Authorized updates, resync required if cursor expired
  U->>B: Review action, comment, or follow-up request
  B->>A: CSRF, role, entity version, evidence hash
  A-->>B: Committed decision or 409 stale evidence
  B-->>U: Toast, revised ETag, audit link, next queue item
```

## 2.8 Sequence: MAST/Lightkurve ingestion to transit candidate

```mermaid
sequenceDiagram
  autonumber
  participant O as Operator or scheduler
  participant M as MAST and public S3
  participant A as MAST DataSource adapter
  participant S as Immutable object store
  participant L as Lightkurve worker
  participant B as BLS and TLS workers
  participant V as Transit vetting service
  participant X as Exoplanet and EB cross-match
  participant T as Triage and audit
  O->>A: Search target, mission, cadence, author, sector or quarter
  A->>M: Observations.query_criteria or Lightkurve search_lightcurve
  M-->>A: CAOM observation and product table
  A->>A: get_product_list, filter LC, TPF and DV products
  alt AWS us-east-1 and public cloud product exists
    A->>M: enable_cloud_dataset and get_cloud_uris or cloud download
    M-->>S: Range-read or stream public S3 object with checksum
  else Cloud unavailable or outside AWS
    A->>M: download_products or download_file with bounded retries
    M-->>S: MAST product bytes, native URI and checksum
  end
  A-->>L: Immutable product version IDs and metadata
  L->>L: Read SAP_FLUX, PDCSAP_FLUX, TIMECORR and QUALITY
  L->>L: Quality mask, normalize, flatten, remove outliers, stitch sectors
  L->>B: Cleaned LightCurve plus preprocessing manifest
  B->>B: BLS period/duration grid, top peaks and harmonics
  B->>B: TLS physical transit shape on eligible residuals
  B-->>V: Period, epoch, depth, duration, SNR and model references
  V->>V: Odd/even, secondary, duration, V-shape and rolling-band tests
  V->>M: Retrieve TPF and estimate in/out-of-transit centroids
  M-->>V: Pixel series, aperture and moments/quadratic centroid series
  V->>X: TIC/KIC/EPIC position, period, epoch and uncertainty
  X->>X: Confirmed planets, TOI/KOI aliases and TESS-EB matches
  X-->>T: Vetting disposition, registry evidence and candidate assertion
  T-->>O: PENDING_REVIEW or auto-close, with visible audit link
```

The BLS/TLS worker pool uses its own Kafka topics, Kubernetes priority class, CPU/memory quotas, and object-store prefix. Backfill never shares the prompt-alert compute quota.

## 2.9 Candidate and reporting state machines

```mermaid
stateDiagram-v2
  [*] --> INGESTED
  INGESTED --> ENRICHING
  ENRICHING --> AUTO_CLOSED_KNOWN: known posterior at least 0.995
  ENRICHING --> ARTIFACT_CLOSED: artifact policy passed
  ENRICHING --> INCOMPLETE_EVIDENCE: query, coverage, or screening incomplete
  ENRICHING --> PENDING_REVIEW: eligible and human gate ON
  ENRICHING --> CONFIRMED_UNIDENTIFIED: eligible and approved autonomous policy
  INCOMPLETE_EVIDENCE --> ENRICHING: dependency recovered or new evidence
  INCOMPLETE_EVIDENCE --> EVIDENCE_STALE: Appendix B.1 stale caps reached (3 attempts or 24 h)
  EVIDENCE_STALE --> ENRICHING: re-enrichment mints a new assertion version (record never mutated in place)
  PENDING_REVIEW --> IN_REVIEW: active lease
  IN_REVIEW --> PENDING_REVIEW: lease expired
  IN_REVIEW --> NEEDS_REREVIEW: evidence hash changed or stale offline action
  NEEDS_REREVIEW --> IN_REVIEW: current evidence accepted
  IN_REVIEW --> REJECTED: reviewer rejects
  IN_REVIEW --> NEEDS_FOLLOWUP: reviewer requests data
  IN_REVIEW --> CONFIRMED_UNIDENTIFIED: reviewer confirms
  NEEDS_FOLLOWUP --> ENRICHING: follow-up evidence arrives
  CONFIRMED_UNIDENTIFIED --> REPORT_DRAFT
  REPORT_DRAFT --> APPROVED: PI signs package hash
  APPROVED --> SUBMITTING
  SUBMITTING --> ACKNOWLEDGED: authoritative receipt
  SUBMITTING --> FAILED: definitive failure
  SUBMITTING --> UNKNOWN: ambiguous response; reconcile first
  FAILED --> APPROVED: corrected package and renewed approval
  UNKNOWN --> ACKNOWLEDGED: receipt found
  UNKNOWN --> APPROVED: proven not submitted; retry approved
```

**State invariants.** `CONFIRMED_UNIDENTIFIED` shall require `evidence_complete=true`, current human approval when the gate is ON, `known_object_probability<0.10`, no Probable identity match, and artifact/Solar-system gates passed. `ACKNOWLEDGED` shall require an authoritative external receipt. Every transition shall be a database transaction with an outbox row and audit event; notification delivery may lag but cannot change the committed decision. `EVIDENCE_STALE` is terminal for automation: it shall not satisfy unidentified eligibility, known auto-close, or autonomous gate transitions; exit is only via the re-enrichment successor, which mints a new assertion version (deterministic uuid5 of candidate_id + version) and never mutates the stale record in place (Phase 1 Appendix B.1; implemented in services/triage/src/triage/stale.py).

Note: the gate-OFF autonomous transition from ENRICHING is spelled AUTO_CONFIRMED_UNIDENTIFIED in Phase 1 §2.2 and Appendix B.2. This diagram uses CONFIRMED_UNIDENTIFIED for both the gate-OFF autonomous path and the reviewer-confirmed path; the two are distinguished by whether human approval is present in the audit record.

# 3. Module-by-module specification

## 3.1 Pluggable DataSource contract

Each adapter is an OCI-deployed worker with no access to candidate decision logic. It emits raw manifests plus normalized envelopes; adapters never assign novelty or science classes.

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Any, AsyncIterator, Mapping, Protocol

@dataclass(frozen=True)
class SourceCapabilities:
    streaming: bool
    cone_search: bool
    bulk_download: bool
    epochs: bool
    images: bool
    spectra: bool
    catalogs: bool

@dataclass(frozen=True)
class FetchRequest:
    cursor: str | None
    time_start: datetime | None
    time_end: datetime | None
    region: Mapping[str, float] | None
    product_uris: tuple[str, ...]
    max_records: int

@dataclass(frozen=True)
class RawProduct:
    source_product_id: str
    media_type: str
    payload: bytes
    observed_at: datetime | None
    native_cursor: str | None
    request_context: Mapping[str, Any]

class DataSource(Protocol):
    name: str
    capabilities: SourceCapabilities
    async def discover(self, request: FetchRequest) -> AsyncIterator[Mapping[str, Any]]: ...
    async def fetch(self, descriptor: Mapping[str, Any]) -> AsyncIterator[RawProduct]: ...
    async def validate(self, product: RawProduct) -> Mapping[str, Any]: ...
    async def checkpoint(self) -> Mapping[str, Any]: ...
    async def restore(self, checkpoint: Mapping[str, Any]) -> None: ...
    async def health(self) -> Mapping[str, Any]: ...
```

**Required wrapper behavior.** The adapter framework shall enforce payload/decompression limits, schema validation, raw persistence before acknowledgement, deterministic `source_product_id`, idempotent checkpoints, metrics, trace context, secret redaction, and the common retry policy. Adding a survey requires a new adapter package, configuration schema, contract fixtures, and deployment entry; no changes to cross-match, scoring, or review code.

```yaml
source_id: roman_rapid
adapter: rapid_kafka_v0
enabled: false
mode: replay
connection_secret: vault://astra/roman-rapid
topics: [roman.rapid.alerts.v0]
schema_subject: roman.rapid.alert-value
consumer_group: astra-roman-v0
local_rate_budget:
  requests_per_second: null
  concurrent_downloads: 4
retry:
  max_attempts: 8
  base_delay_seconds: 1
  max_delay_seconds: 300
quarantine_topic: astra.ingest.quarantine.v1
```

## 3.2 Concrete source adapter matrix

MAST provides programmatic APIs and token support for authorized data.[8][9]

IRSA exposes IVOA TAP access.[31]

Rubin documents community brokers and RSP token-based TAP access.[5][6][7]

Gaia DR4 is available with TAP/ADQL and release-specific data models; `gaia_source.ref_epoch` is J2017.5 for DR4, while DR3 uses J2016.0, so the adapter shall read the epoch rather than infer it from the release name.[29][30]

**Quota notation.** “Local” values below are ASTRA safety budgets, not claimed provider limits. “Not verified” means no fixed public quota was established during this design pass. Every adapter shall honor `Retry-After`, provider terms, and negotiated lower limits.

| Source | Protocol, authentication, schema/products | Cadence and latency handling | Rate, failure, and retry specifics |
|---|---|---|---|
| Roman WFI L2/L4, MAST | HTTPS MAST API/ObsCore queries and signed or public downloads; MAST token for entitled products; FITS/ASDF images, catalogs/Parquet where supplied, WCS/PSF/calibration provenance. Support all imaging filters and retain grism/prism products as contextual spectra; RAPID imaging alerts do not replace spectroscopy ingestion.[1] | Archive-manifest poll every 15 min for prompt fields and 6 h otherwise. Measure latency from complete-input manifest, not first file. L4 release-driven. | Local 2 requests/s and 4 downloads/source; query rows spatially/temporally partitioned. 401/403 disables entitled-product job and alerts; partial multi-detector manifest waits, never processes as complete. |
| Roman RAPID | Kafka consumer with TLS/SASL or mission-issued mechanism, Avro plus Schema Registry. Current records include alert, diaSource, history, object, matches, and science/reference/difference FITS cutouts, but fields remain unstable.[2] | Continuous consumer; RAPID documents a goal of alerts within one hour of L2 receipt and monthly archive delivery.[3] Record upstream and ASTRA latency separately. | Access/quota must be negotiated; no public fixed consumer quota assumed. `mode=replay` until schema and endpoint contract tests pass. Unknown schema fingerprints go to quarantine, never coerced silently. |
| Roman SDC and IRSA | SDC HTTPS/cloud manifest adapter using mission-issued credentials; IRSA TAP/ObsTAP/SIA and product download. Native ASDF/FITS/VOTable/Parquet preserved; normalized metadata uses IVOA ObsCore fields. | SDC push/webhook if offered, otherwise 5 min manifest poll; IRSA 6 h discovery poll. Duplicate archives resolve by content hash and product version. | Local TAP 1 request/s, 2 concurrent; 429 uses `Retry-After`; checksum mismatch fetches to a new quarantine key and never overwrites valid pixels. |
| Rubin/LSST alerts | Broker adapters for ALeRCE, Fink, Lasair, ANTARES using each broker’s supported Kafka/Avro or REST contract and credentials; retain `diaSource`, `diaObject`, previous detections, forced photometry, cutouts, broker classifications. Rubin lists these among full-stream brokers.[5] | Continuous; per-broker `broker_timestamp` and `receive_timestamp`; replay through broker archive where supported. | Per-broker negotiated quotas and backoff; isolate consumer groups. Broker classification is evidence, not truth. Schema drift quarantines only the affected partition. |
| Rubin RSP | TAP/ADQL, ObsTAP, image services, and DataLink as offered; RSP security token outside the platform; VOTable/Parquet/FITS.[6][7] | Data-release and user-generated-product snapshots; nightly release-manifest poll, asynchronous TAP for large jobs. | Local 1 synchronous and 2 asynchronous queries; poll async jobs with 2–60 s backoff. A cancelled job retains its query and job ID for audit. |
| Gaia DR3/DR4 | `https://gea.esac.esa.int/tap-server/tap`, sync/async TAP/ADQL; anonymous public or registered archive identity; VOTable/CSV/Parquet. Tables configurable as `gaiadr3.gaia_source` and `gaiadr4.gaia_source`; include covariance, parallax, proper motion, photometry, flags.[29] | Static release snapshots with release manifest verification every 24 h; async batch cone/upload cross-match for backfills. | Local 1 query/s, 1 large async job; cache by release+ADQL+region. Bulk mirror preferred for production fan-out. Failed query is `QUERY_FAILED`, not no-match. |
| ZTF alerts | Kafka/Avro through the authorized ZTF distribution path or community broker; preserve ZTF packet schema, candidate, previous candidates, cutouts, and real/bogus fields. ZTF documents Kafka/Avro distribution and high nightly volume.[10] | Continuous; deduplicate by `candid` and publisher; archive replay for gaps. | Endpoint/access is deployment configuration, not hardcoded. Consumer lag alert at 60 s warning and 5 min critical, adjusted to observed survey operations. |
| ZTF IRSA light curves | IRSA TAP and release light-curve products/Parquet; object ID, HJD/MJD, filter, mag/magerr, flags, exposures and images. IRSA documents ZTF object/light-curve access.[11] | Release-driven nightly discovery; on-demand per-candidate history with a 15 min freshness cache. | Local 1 query/s; large history uses asynchronous/bulk path. Timeout preserves partial pages only under an explicit incomplete manifest. |
| 2MASS and AllWISE/NEOWISE | IRSA TAP/Gator and SIA; public release catalogs/images; 2MASS PSC and extended-source fields, AllWISE source and NEOWISE single-exposure products. IRSA exposes 2MASS and WISE/NEOWISE products and bulk options.[21][22] | Static catalog snapshots for identity; NEOWISE epochs by release. On-demand query plus local HATS mirror for high volume. | Local 1 query/s; `OUTSIDE_FOOTPRINT`, `BELOW_LOCAL_DEPTH`, and `NO_MATCH_WITHIN_COVERAGE` remain distinct. |
| Pan-STARRS1 | MAST CasJobs for catalog SQL and PS1 Image Cutout Service for FITS; MAST token where required. Preserve MeanObject/StackObject/Detection-style fields, `objID`, `raMean`, `decMean`, positional errors, grizy photometry and quality flags. PS1 documents CasJobs and cutout access.[12] | Static DR2 catalog snapshot; asynchronous CasJobs for backfill, cone query for online enrichment. | Local 1 interactive query/s, 1 CasJobs job; tile bulk jobs by HEALPix. Image-service failure does not invalidate a valid catalog response. |
| SDSS SAS/SkyServer | SkyServer REST cone/search/SQL, SIAP and authenticated `X-Auth-Token` where needed; SAS HTTPS FITS/spectra. DR-versioned `PhotoObj`/`SpecObj` fields and quality flags. DR19 documents these REST services.[23] | Static release snapshot; async CasJobs for bulk, REST for small cone queries. | Local 1 query/s; server row/time limits handled by spatial tiling, never by truncation. HTTP 400 fails query validation without retry. |
| DESI Legacy Imaging | NOIRLab Data Lab TAP/SCS/SIA, anonymous or account token as required; release-configured Tractor/catalog tables, bricks, blobs, model photometry, shapes, masks, FITS images.[14][15][32] | Release snapshots; async TAP for bulk; 6 h release-manifest discovery. | Local 1 query/s and 2 downloads; validate table names against TAP metadata per release. Empty result outside footprint is not a non-detection. |
| JWST and HST | MAST CAOM/ObsCore cone and product APIs, public or MAST token for restricted data; FITS images, ASDF where applicable, catalogs and spectra with proposal/instrument provenance.[8][9] | Archive poll every 6 h and per-candidate on-demand query; proprietary-release date retained. | Local 2 requests/s; partition large queries; 403 marks inaccessible evidence, never no-match. |
| NED | NED TAP/ADQL `objdir` and supported new APIs; XML VOTable; object type, redshift, morphology, diameters, aliases and references.[17] | Daily local snapshot/version check; online fallback for candidates lacking current snapshot coverage. | Published guidance: **at most 1 query/s, one automated query at a time**, and contact NED for long/high-volume work.[33] Production fan-out therefore uses an approved local mirror/cache. |
| SIMBAD | TAP/ADQL `basic`, `ident`, type/morphology/diameter tables; VOTable; configurable CDS and approved mirror endpoints. Current SIMBAD documentation lists available mirrors and their snapshot dates.[27] | Snapshot/version check every 6 h; mirror freshness is a required evidence field. | Local 1 query/s, single concurrency; no fixed public quota verified. Fail over only to configured mirrors, and mark `STALE_SNAPSHOT` when beyond policy age. |
| MPC and Solar-system ephemerides | Daily MPC orbit/catalog mirror; `mpc_orb` JSON and covariance through supported APIs such as `https://data.minorplanetcenter.net/api/get-orb`; local ASSIST/REBOUND propagation. The API is single-object and is not used per alert.[18] | Refresh daily and before each exposure batch; evaluate across full exposure at the observer/spacecraft location. Latency target <100 ms/candidate from local HEALPix/time cache. | No fixed public quota verified; bulk downloads use 1 request/s. Missing covariance or stale ephemeris yields `SCREENING_UNAVAILABLE` or expanded uncertainty, never automatic clearance. |

## 3.3 Common failure, retry, replay, and completeness rules

| Condition | Required behavior |
|---|---|
| 408, 425, 429, 500, 502, 503, 504, network reset | Retry with full jitter, delay `min(300, 2^(attempt-1))` seconds, at most 8 attempts; honor `Retry-After` even beyond cap |
| 400, 404, 413, 422 | Do not retry unchanged; quarantine descriptor with sanitized request/response and reason |
| 401, 403 | Stop affected credential scope, emit critical health event, retain checkpoint; do not rotate or guess secrets automatically |
| Kafka poison packet | Persist raw bytes, publish sanitized error to `astra.ingest.quarantine.v1`, commit only after quarantine succeeds |
| Duplicate delivery | Deduplicate on `source_id + source_product_id + payload_sha256`; repeated identical content is acknowledged without new science assertion |
| Same native ID, different bytes | Retain both, flag `SOURCE_MUTATION`, supersede only through a new version; alert operations |
| Out-of-order event | Process by event time with 24 h watermark; late data creates a new assertion. Watermark does not discard late evidence |
| Partial exposure | Wait for signed/authoritative complete manifest listing expected detector/product hashes; configurable 2 h wait then `INCOMPLETE_INPUT` |
| Provider unavailable | Circuit opens after 5 failures/60 s, half-open after 60 s; candidate state `QUERY_FAILED` or `SCREENING_UNAVAILABLE` |
| Replay | New `run_id`, identical input version IDs and configuration; never reuse mutable “latest” pointers |
| Backfill | Separate Kafka consumer group, Argo priority, database and network quotas; low-latency stream has reserved capacity |

## 3.4 Science and service modules

| Module | Responsibility and inputs | Outputs and interfaces | Key algorithms | Failure modes and containment |
|---|---|---|---|---|
| Ingestion adapters | Discover/fetch stream and archive products; inputs are provider packets, manifests, credentials, checkpoints | Raw immutable manifest, normalized alert, checkpoint, health metrics; `DataSource`, Kafka, S3 | Schema fingerprinting, checksum, idempotent cursor, at-least-once delivery | Drift, duplicates, gaps, poison payloads; quarantine and replay without blocking unrelated partitions |
| Normalization/preprocessing | Canonical semantics without discarding native data; inputs raw FITS/ASDF/Avro/VOTable | `Detection`, exposure metadata, WCS, time scale, bandpass, flux/magnitude, covariance, provenance | ICRS conversion; UTC/TDB/TCB fields explicit; AB/nJy conversion using versioned zeropoint; `science-minus-reference` sign; HEALPix indexing; quality flags | Unknown units/frames/epochs are fatal for that product; null proper motion is not zero; missing photometry is not an upper limit |
| Reference builder | Build/select deep same-band references; inputs quality-screened exposures, masks, calibration | Immutable reference, variance, coverage, PSF, epoch list, contamination flags | Robust sigma clipping, background/PSF homogenization, quality weighting, transient-outlier rejection, detector-edge masks | Transient-contaminated template produces negative residual; retain epoch list and flag, never hide negative detections |
| Registration and differencing | Align science/reference and measure residual flux; inputs L2 or upstream difference products | Difference, aligned variance/mask, kernel, WCS/PSF, quality metrics, cutouts | Distortion-aware WCS registration to Gaia; spatially varying kernel; SFFT default and ZOGY fallback after benchmark; single resampling where possible | Bad astrometry, PSF mismatch, correlated noise, saturation, persistence, ghosts; reject affected regions or lower quality, never treat nominal sigma as valid |
| Source extraction and photometry | Detect point, extended, streak, positive and negative sources; inputs science/reference/difference+variance+mask | Detections with PSF/aperture/Kron photometry, shapes, covariance, local depth, upper limits | Matched filtering, `photutils`/SEP segmentation, deblending, multi-scale detection, PSF fit, curve-of-growth correction, Hough trail candidate | Blends, host gradients, extended-source loss, centroid bias; retain alternative measurements and route low-quality fits to review |
| Detection/transient association | Link detections into versioned objects and moving tracklets; inputs detections and ephemeris predictions | `object_id`, candidate assertion, forced-photometry requests, merge/split provenance | Event-time HEALPix neighborhood, 3D covariance + motion model, global assignment/min-cost flow, union-find with versioned split/merge | Crowding, long gaps, moving objects, hot partitions; ambiguous links stay many-way, no coordinate-only identity |
| Catalog cross-match | Resolve identity, host/context, foreground/background, and moving-object hypotheses; inputs candidate, catalog snapshots, coverage/depth | `CatalogMatch[]`, coverage states, posterior known probability, query manifests | Likelihood ratio/Bayesian many-way model, epoch/covariance propagation, dependency groups, local depth and morphology | Outage, stale release, shallow coverage, duplicated evidence; result `INCOMPLETE_EVIDENCE`, never novelty boost |
| Artifact and anomaly scoring | Estimate `P(real)`, OOD/anomaly score and uncertainty; inputs cutouts, masks, detection features, light curves | Versioned scores, embedding reference, feature hash, conformal set | ConvNeXt ensemble, isolation forest, masked autoencoder, RealNVP, calibrated stacking | Distribution shift, corrupt tensor, GPU nondeterminism; abstain and preserve model/config hash; no “anomaly probability” conflation |
| Provisional classifier | Assign hierarchical, set-valued provisional classes | `UNKNOWN`, artifact subclass, variable/transient/host/mover classes, calibrated probabilities, abstention reason | Light-curve transformer plus image/metadata stacking, hierarchical softmax, conformal prediction | Low confidence or unsupported class returns `UNKNOWN`; ML never assigns official SN nomenclature |
| Triage/prioritization | Apply policy, close known/artifact cases, prioritize remaining work | State transition, priority 0–1, P0–P3 queue, explanation codes, exploration sample | Rules first, calibrated ranker second; urgency/follow-up utility; 5% stratified random exploration | Missing dependencies blocks eligible label; policy version pinned; no silent threshold default after config failure |
| Human review | Lease, compare, decide, comment, reclassify, request follow-up | Versioned review actions and legal state transitions | 5 min lease+heartbeat, ETag/CAS, idempotency keys, evidence hash, separation of duties | 100 racing mutations produce no lost update; stale/conflicting action becomes `NEEDS_REREVIEW` |
| Web application+BFF | Authenticated operator/reviewer experience and bounded API aggregation | Screens, SSE updates, signed media URLs, private caches, export previews | OIDC PKCE, TanStack Query, BFF response shaping, role-filtered SSE, IndexedDB read cache | Offline final actions disabled unless signed-bundle flow; SSE gap forces resync; no internal service exposed |
| Reporting/naming | Build and approve report, check internal/external collisions, export and reconcile | JSON/VOEvent/PDF, sign-off, registry report ID, official designation if returned | Canonical package hash, two-step approval, correlation ID, acknowledgement reconciliation | Timeout becomes `UNKNOWN`; no blind resubmission; no authoritative receipt means no submitted claim |
| Audit/replay | Record every science and human decision with immutable evidence | Audit event, hash chain, daily signed root, replay bundle | Canonical JSON, SHA-256, WORM, Merkle root signed by KMS, append-only corrections | Audit write failure aborts decision commit; replay tolerance and hardware/library differences declared |
| Orchestration | Schedule streaming/batch/reprocessing and resource isolation | Runs, savepoints, retries, resource quotas, SLO metrics | Argo DAG, Flink event time, KEDA lag scaling, priority classes, backfill quotas | Stuck DAG, rebalance, node loss; idempotent task retry and checkpoint/savepoint recovery |
| Feature/model serving | Version features/models and provide reproducible inference | Feast materialized features, signed model artifact, inference manifest | Offline/online parity checks, safetensors only, ensemble inference, shadow/canary | Feature skew or unsigned model blocks promotion; rollback changes serving pointer, never history |

**Phase 1 implementation status note (Phase 2 Option A revision).** The Phase 1 diffextract scaffold implements registration with a scipy-based shift plus a Gaussian difference kernel, and sigma-clipped reference building; SFFT and ZOGY, distortion-aware WCS registration to Gaia, and spatially varying kernels are the target algorithms named above and are deferred to the accuracy phase (source: services/diffextract/TODO.md). The scaffold's approximations are documented in the module's config and TODO, never presented as production registration.

## 3.5 Differencing and extraction acceptance details

1. **Reference eligibility:** same instrument/detector and compatible bandpass; astrometric/photometric quality passed; depth at least 1 mag deeper than the single-epoch science limit where available; masks and coverage retained. Reference epochs are listed so a transient in the template is detectable as provenance, not silently averaged away.
2. **Calibration:** retain native flux units, zeropoint, bandpass response version, extinction corrections if applied, and systematic astrometric floor. Resampled pixel covariance or an effective covariance approximation is stored.
3. **Measurement:** retain positive and negative residuals, science/reference/difference cutouts, mask, variance, WCS, local limiting flux, and quality flags. Non-detection, zero flux, masked pixel, and unavailable measurement are different states.
4. **Extended sources:** run segmentation and multi-scale matched filters in addition to PSF fitting. Store Kron/segmentation and forced-aperture measurements, host local background, nuclear offset, and host-light gradient. Host association uses host size and light distribution, not just nuclear separation.
5. **Moving sources:** measure rate, position angle, trail length and trailing loss. Compare ephemerides over the exposure interval, including observer location, light-time convention and covariance.
6. **Threshold provenance:** nominal S/N is a feature; production detection thresholds are derived from measured false-positive populations and injection–recovery tests per detector/filter/reference version.

## 3.6 Triage policy

Priority is a ranking value, **not** a discovery probability. Initial interpretable score:

`priority = clip(0.30*A + 0.20*C + 0.15*R + 0.15*U + 0.10*F + 0.10*E - penalties, 0, 1)`

- `A`: calibrated anomaly score; `C`: scientific class utility; `R`: rarity/novel-context score; `U`: time urgency; `F`: follow-up feasibility; `E`: evidence quality.
- Penalties include `P(real)` below 0.95, incomplete coverage, stale evidence, crowded-field ambiguity, and unavailable Solar-system screen.
- `P0 ≥0.85`, `P1 0.70–0.85`, `P2 0.50–0.70`, `P3 <0.50`; these are initial queue-service objectives, not science truths.
- Reserve 5% of review capacity for stratified random candidates and 1% for sampled auto-rejects. This measures false negatives and limits feedback loops.
- `P_known ≥0.995` auto-closes the **unidentified-identity search** as `AUTO_CLOSED_KNOWN`. A separate `known_but_anomalous` flag may route unusual known objects to science review without calling them unidentified.

## 3.7 Bayesian catalog cross-match rules

### Evidence states and hypotheses

Every required catalog shall return one of `MATCHED`, `NO_MATCH_WITHIN_COVERAGE`, `OUTSIDE_FOOTPRINT`, `MASKED_OR_SHALLOW`, `BELOW_LOCAL_DEPTH`, `STALE_SNAPSHOT`, `QUERY_FAILED`, or `NOT_QUERIED`. Store footprint/coverage manifest, local depth by band, release/snapshot, retrieval time, exact query, parameters, and response hash. An empty result outside coverage or below local depth is neutral or incomplete evidence, not a non-detection.

The hypothesis set shall include `NO_COUNTERPART`, `SAME_ASTROPHYSICAL_OBJECT`, `KNOWN_TRANSIENT`, `HOST_OR_RELATED_OBJECT`, `FOREGROUND_BACKGROUND`, `CHANCE_ALIGNMENT`, and `KNOWN_SOLAR_SYSTEM_OBJECT`. Host and transient identities are separate: matching a galaxy does not prove that a new transient at that position is known.

### Likelihood ratio and many-way posterior

The positional/magnitude likelihood ratio follows the source-identification formalism of Sutherland and Saunders rather than a nearest-source rule.[24] For candidate counterpart $j$:

$$LR_j = \frac{f(\mathbf r_j\mid H_j)\,q(m_j,\mathrm{color}_j,\mathrm{morphology}_j)}{n(m_j,\mathrm{color}_j,\mathrm{morphology}_j)}$$

For an elliptical Gaussian positional model with separation vector $\mathbf r$ and combined covariance $\Sigma=\Sigma_{det}+\Sigma_{cat}+\Sigma_{systematic}$:

$$f(\mathbf r)=\frac{\exp[-\tfrac12\mathbf r^T\Sigma^{-1}\mathbf r]}{2\pi|\Sigma|^{1/2}}$$

Here $q$ is the true-counterpart feature distribution and $n$ is the local background surface-density distribution, estimated by depth, magnitude, color, morphology, Galactic latitude, and local sky cell. For mutually exclusive hypotheses with priors $\pi_h$:

$$P(H_j\mid D)=\frac{\pi_jLR_j}{\pi_0+\sum_{k=1}^{N}\pi_kLR_k}$$

`NO_COUNTERPART` is hypothesis zero. Priors shall be learned and calibrated on held-out truth data by sky/depth/class, not set to a universal 0.5. Report sensitivity to reasonable prior shifts. Many-to-many associations and deblends retain the complete plausible match set; downstream features are marginalized over association probabilities.

### Search apertures

These are **retrieval apertures only**. Acceptance is determined by calibrated posterior, not by crossing a fixed radius. Values are conservative starting settings to be tuned per release and local astrometric quality.

| Catalog | Point-source default | Extended-source retrieval | Justification and special rules |
|---|---:|---|---|
| Gaia DR3/DR4 | 1.5 arcsec | $\min(5'', \max(1.5'',4\sigma+1.5R_{90}))$ | Tight astrometry; propagate to detection epoch with full covariance. Use release-specific `source_id` plus release name; IDs are not stable across releases.[30] |
| 2MASS PSC/XSC | 2.5 arcsec | $\min(30'', \max(2.5'',4\sigma+1.5R_{90}))$ | Allows lower-resolution IR centroid and extended-source geometry; use XSC size where available |
| AllWISE | 4.0 arcsec | $\min(45'', \max(4'',4\sigma+1.5R_{90}))$ | Larger W1/W2 PSF and source blending require wider retrieval and morphology/color evidence |
| SDSS | 2.0 arcsec | $\min(30'', \max(2'',4\sigma+1.5R_{90}))$ | Optical astrometry plus deblend/type/photo flags; use local coverage, not survey-wide assumption |
| DESI Legacy | 1.5 arcsec | $\min(30'', \max(1.5'',4\sigma+1.5R_{90}))$ | Deep optical positions and Tractor shapes; use brick/brickid and model type, masks, and local depth |
| Pan-STARRS1 | 1.5 arcsec | $\min(30'', \max(1.5'',4\sigma+1.5R_{90}))$ | High-resolution multi-epoch optical data; quality flags and mean/stack identity must remain distinct |
| SIMBAD | 5.0 arcsec | $\min(120'', \max(5'',4\sigma+2R_{90}))$ | Heterogeneous literature positions; use object type, aliases, morphology and angular size. Never count as independent confirmation of a catalog it aggregates |
| NED | 10.0 arcsec | $\min(180'', \max(10'',4\sigma+2R_{90}))$ | Extragalactic literature positions and large galaxies; use diameter/morphology and distinguish host/context from transient identity |
| MPC | $r=\operatorname{clip}(5\sqrt{\sigma_{ast}^2+\sigma_{eph,sky}^2}+\sigma_{rate}\Delta t,5'',300'')$ | Evaluate full trailed path, not only midpoint | Aperture scales with projected ephemeris uncertainty, astrometry, rate uncertainty and exposure interval. Add motion PA, magnitude and tracklet likelihood |

For extended sources, $\sigma$ is the combined positional uncertainty and $R_{90}$ is the measured or catalog 90%-light angular radius. If size is unavailable, use measured candidate size and expand the covariance rather than assuming a point source. Caps prevent galaxy-wide apertures from becoming identity evidence; large-host association is a separate model using normalized offset and host-light distribution.

### Gaia epoch propagation

For each record read `ref_epoch`, `pmra`, `pmdec`, parallax, radial velocity where available, and the full astrometric covariance. `pmra` is $\mu_{\alpha*}=\mu_\alpha\cos\delta$ and shall not receive a second cosine factor. For the tangent-plane approximation over $\Delta t$ Julian years:

$$\delta(t)=\delta_0+\mu_\delta\Delta t,\qquad \alpha(t)=\alpha_0+\frac{\mu_{\alpha*}\Delta t}{\cos\delta_0}$$

Propagate $\Sigma$ with the Jacobian $J$, $\Sigma_t=J\Sigma_0J^T+\Sigma_{systematic}$, including RA/Dec/proper-motion correlations. For long baselines, high proper motion, near-pole positions, or significant parallax, use 3D space-motion propagation including perspective acceleration and observer/parallax geometry rather than the tangent approximation. Missing proper motion remains null; use a class-specific motion model and expanded uncertainty. Preserve original and propagated coordinates, frame, epoch, time scale, and algorithm version.

### Confidence tiers and global combination

| Tier | Calibrated identity posterior | Action |
|---|---:|---|
| Confirmed | $P_{identity}\ge0.995$ | Eligible for automatic known closure after conflict and coverage checks |
| Probable | $0.90\le P_{identity}<0.995$ | Blocks “unidentified”; reviewer may resolve ambiguity |
| Ambiguous | $0.10\le P_{identity}<0.90$ | Retain all plausible counterparts; no unidentified label |
| No-match | $P_{identity}<0.10$ | Candidate counterpart rejected; other hypotheses and catalogs remain |

Catalogs derived from the same pixels or re-releases are not independent. Use dependency groups such as `{SDSS, DESI, PS1}`, `{2MASS, AllWISE}`, and Gaia releases. Within group $g$, calculate a joint counterpart hypothesis or a conservative group likelihood ratio $LR_g$; fit dependency weights $0\le w_g\le1$ on held-out truth data:

$$\operatorname{logit}P(K\mid D)=\operatorname{logit}\pi_K+\sum_g w_g\log LR_g$$

NED and SIMBAD are aggregators: they supply aliases, morphology, type, and literature links but contribute no additional independent likelihood when their underlying source catalog is already present. Duplicate counterparts are resolved before ML features are constructed. Outside-coverage absence has $LR=1$ (neutral); query failure blocks eligibility rather than being converted into evidence.

### Operational “unidentified” rule

A candidate is eligible for `CONFIRMED_UNIDENTIFIED` only when **all** conditions hold:

1. No `SAME_ASTROPHYSICAL_OBJECT` or `KNOWN_TRANSIENT` match reaches Probable in any required catalog, and global $P(K\mid D)<0.10$.
2. Every required catalog and Solar-system screen has a terminal, versioned result. `QUERY_FAILED`, `NOT_QUERIED`, and `SCREENING_UNAVAILABLE` block eligibility.
3. Coverage utility is at least 0.80 using pre-registered catalog information weights, and no decisive region is `MASKED_OR_SHALLOW` without an uncertainty penalty. Outside coverage remains neutral; if useful coverage is insufficient, use `INCOMPLETE_EVIDENCE`.
4. `P(real)\ge0.95`, no unmitigated artifact flag, and two independent exposures each have S/N ≥5 with combined S/N ≥10. A single-epoch candidate may be escalated for follow-up but cannot receive a final unidentified label under the default policy.
5. MPC/status is `SCREENED_CLEAR`; moving-object linkage and trail tests found no credible Solar-system explanation. `POSSIBLE_MOVING_OBJECT` routes to the secondary SSO workflow or contaminant review.
6. The human gate confirms the **current evidence hash**. If new pixels, catalog releases, models, or ephemerides change that hash, the prior approval becomes stale and re-review is mandatory.

## 3.8 MAST/Lightkurve exoplanet modules and source contracts

### Source and cloud-access matrix

| Source | Protocol, authentication, schema/products | Cadence, latency, cloud path | Rate/failure handling |
|---|---|---|---|
| MAST TESS, Kepler, K2 | `astroquery.mast.Observations` HTTPS API: `query_criteria`, `query_region`, `query_object`, `get_product_list`, `get_unique_product_list`, `download_products`, `download_file`; MAST token only for entitled data. CAOM metadata plus FITS LC/TPF/DV, SAP/PDCSAP flux, errors, `TIMECORR`, `QUALITY`, WCS and aperture metadata | Sector/quarter/campaign batch discovery every 6 h; target P95 BLS <10 min and TLS <30 min on declared benchmark volume. In AWS `us-east-1`, call `Observations.enable_cloud_dataset(provider='AWS')` and prefer public S3 URIs/range reads; otherwise cached MAST download. Astroquery documents cloud-first and fallback workflows.[39] | Local 2 API requests/s, 4 S3 streams, 2 MAST downloads; cache by product version+SHA-256. Cloud initialization/read failure falls back to MAST with `cloud_fallback_reason`; no silent zero-filled product |
| Lightkurve product access | `lk.search_lightcurve(target, mission, cadence, author, exptime, quarter, sector)` and `SearchResult.download()`; Lightkurve uses MAST/Astroquery. The official API documents these selectors and product metadata.[46] | Same product version as MAST adapter; direct Lightkurve downloads allowed for interactive/replay jobs, production uses shared cached product manifest | `SearchResult` ambiguity is explicit; never choose the first author/sector blindly. Pin Lightkurve/Astropy versions and quality-bitmask semantics |
| NASA Exoplanet Archive | TAP at `https://exoplanetarchive.ipac.caltech.edu/TAP/`, ADQL through PyVO or `astroquery.ipac.nexsci.nasa_exoplanet_archive.NasaExoplanetArchive`; public anonymous access. Use release-timestamped confirmed-planet (`ps`/`pscomppars`), TOI, KOI and alias queries as applicable.[40] | Snapshot freshness check every 6 h and immediate recheck before report approval; async TAP for bulk | Local 1 query/s; timeout is `QUERY_FAILED`, not a clear registry check. Store table name, query, retrieval time and response hash |
| TESS Eclipsing Binary Catalog | MAST TESS-EBs HLSP download and MAST CasJobs cross-match where supported; native TIC/position/ephemeris/light-curve fields preserved. MAST describes the catalog as positions, ephemerides and basic light-curve properties.[41] | Release/version snapshot; query at candidate time and before sign-off | Local 1 query/s; schema map is versioned. Missing release/date yields incomplete evidence |
| ExoFOP | Account-authenticated web/bulk-upload interfaces; flat tar/zip with pipe-delimited descriptor, valid data tag, naming and verify option.[42][44] | Manual approved follow-up or eligible community-candidate workflow only; production credentials isolated in reporting service | No fixed public quota verified; use one upload at a time. Cookie expiry pauses submission. Timeout → `UNKNOWN`; reconcile target/data-tag/file names before retry. Current community-candidate policy requires a qualifying publication, so ASTRA does not assume unrestricted candidate creation.[43] |

### Real retrieval and analysis calls

```python
import lightkurve as lk
import numpy as np
from astroquery.mast import Observations

obs = Observations.query_criteria(
    target_name="TIC 261136679",
    obs_collection="TESS",
    dataproduct_type="timeseries",
)
products = Observations.get_unique_product_list(obs)
products = Observations.filter_products(
    products,
    productType="SCIENCE",
    extension="fits",
)

# Required in the AWS us-east-1 production worker for public cloud products.
Observations.enable_cloud_dataset(provider="AWS")
cloud_uris = Observations.get_cloud_uris(products)
# Persist URI, product version and SHA-256 in the raw manifest.
# Outside us-east-1 or after a cloud failure:
# manifest = Observations.download_products(products, cloud_only=False)

search = lk.search_lightcurve(
    "TIC 261136679",
    mission="TESS",
    cadence="short",
    author="SPOC",
    sector=[1, 2],
)
lc_file = search[0].download()
sap = lc_file.SAP_FLUX
pdcsap = lc_file.PDCSAP_FLUX
timecorr = lc_file.hdu[1].data["TIMECORR"]
quality = lc_file.hdu[1].data["QUALITY"]

clean = (
    pdcsap.remove_nans()
    .normalize()
    .flatten(window_length=401)
    .remove_outliers(sigma=5.0)
)
period_grid = np.linspace(0.5, 30.0, 50000)
duration_grid = np.array([0.04, 0.08, 0.12, 0.20, 0.30])
bls = clean.to_periodogram(
    method="bls",
    period=period_grid,
    duration=duration_grid,
)
period_days = bls.period_at_max_power.to_value("day")
epoch_bjd = bls.transit_time_at_max_power.to_value("day")
duration_days = bls.duration_at_max_power.to_value("day")
depth = bls.depth_at_max_power
depth_snr = bls.depth_snr_at_max_power

# TLS runs on the residual after each accepted BLS signal is masked.
from transitleastsquares import transitleastsquares
tls_model = transitleastsquares(clean.time.value, clean.flux.value)
tls_result = tls_model.power()

# Pixel-level centroid series; ASTRA implements the in/out significance test.
tpf = lk.search_targetpixelfile(
    "TIC 261136679", mission="TESS", author="SPOC", sector=1
).download()
centroid_col, centroid_row = tpf.estimate_centroids(
    aperture_mask="pipeline", method="moments"
)
```

Lightkurve documents `to_periodogram(method='bls')` and BLS period/duration/depth/transit-time products.[47][48] `TessTargetPixelFile.estimate_centroids` supports moments and quadratic methods.[38] ASTRA shall not assume a universal Lightkurve `centroid_test` function: the vetting service computes in-transit, out-of-transit, and difference-image centroid distributions and their covariance using these centroid series.

### Transit-search and vetting module

| Contract | Specification |
|---|---|
| Responsibility | Convert versioned MAST LC/TPF/DV products into transit candidates and defensible vetting dispositions without consuming prompt-alert resources |
| Inputs | Target identifier/position, mission/author/cadence/sector/quarter, product versions, quality bitmask, flattening parameters, BLS/TLS grid, Gaia neighborhood, registry snapshots |
| Outputs | `TransitCandidate`, BLS/TLS periodograms, folded/model light curves, centroid/TPF plots, contamination table, registry matches, vetting disposition, replay manifest |
| Interfaces | `astra.mast.product.ready.v1`, `astra.transit.detected.v1`, `astra.transit.vetted.v1`; REST endpoints in §5.5; Argo DAG `mast-fetch → preprocess → bls → tls → vet → crossmatch → triage` |
| Failure containment | Missing PDCSAP falls back to SAP only with `photometry_source=SAP` and separate calibration; missing TPF yields `CENTROID_UNAVAILABLE`, not a pass. Flattening failure, too few valid points, or unversioned product stops the run |

### Algorithms and initial decision thresholds

1. **Preprocessing:** retain raw time, SAP/PDCSAP flux, flux error, `TIMECORR`, `QUALITY`, momentum-dump and scattered-light flags. Normalize per sector, flatten with a window at least 5× the maximum trial duration, remove outliers only outside candidate transit masks, and stitch sectors without hiding offsets. Preserve every transformation in a replayable Parquet product.
2. **BLS:** period grid from 0.5 days to `min(1000 d, baseline/2)` with at least three transits for automatic escalation; duration grid 0.04–0.30 d adapted to cadence. Compute robust signal detection efficiency using median/MAD over the periodogram. Initial gate: `SDE≥7.0`, `depth_snr≥8`, at least 3 transits, and no quality-flag concentration. Two-transit long-period candidates may enter review but cannot be auto-confirmed.
3. **TLS:** run on residuals after each accepted BLS signal is masked. Initial corroboration gate `TLS SDE≥7.1`; disagreement invokes harmonic and model comparison rather than selecting the more desirable answer. TLS uses a physical transit shape while BLS uses a box model.[45][47]
4. **Hard vetting:** odd/even depth significance `Z_oe=|δodd−δeven|/σΔ`; `Z_oe<3` passes, 3–5 requires review, >5 rejects as EB-like. Secondary-eclipse significance >5, clear V-shaped egress/ingress, or large depth-dependent color variation also triggers EB review/rejection.
5. **Centroids/pixels:** compare in/out-of-transit and difference-image photocenters using per-cadence covariance and systematic floors. `Z_centroid<3` passes, 3–5 is ambiguous, >5 indicates likely off-target/background EB unless a detailed pixel model explains it. Inspect pipeline/custom apertures, background, nearby Gaia sources and TPF motion; centroid pass alone is insufficient.
6. **Contamination:** query Gaia to at least 60 arcsec for TESS by default and compute flux-weighted neighbor contamination, background-EB feasibility and dilution-corrected depth. TIC identity search uses `r_identity=clip(4√(σ_TIC²+σ_catalog²),5'',30'')`; the 60 arcsec neighborhood is context, not an automatic identity match.
7. **Vetting classifier:** a calibrated model produces `PLANET_CANDIDATE`, `ECLIPSING_BINARY`, `BACKGROUND_EB`, `STELLAR_VARIABILITY`, or `INSTRUMENTAL`. Automatic escalation needs `P(PLANET_CANDIDATE)≥0.80` and all hard gates passed; human confirmation remains mandatory.
8. **Exoplanet unidentified rule:** no Confirmed/Probable identity match to a confirmed planet or known EB; TOI/KOI/community-candidate matches mark `REDISCOVERY` rather than a new discovery; registry aliases and period/epoch hypotheses are versioned. Required vetting score, detection significance, contamination and centroid gates must pass, and a reviewer must confirm the current evidence hash.

For registry likelihoods, multiply the sky likelihood by a **joint** period/epoch/alias likelihood, including 1:1, 1:2 and 2:1 period harmonics. Period agreement uses `|P−P_registry|≤max(5σ_P,10⁻⁴P_registry)` as the initial retrieval tolerance, not proof. Auto-close only at the same Confirmed threshold `P_identity≥0.995`; Probable matches block new-discovery status.

# 4. Data schemas

## 4.1 Identity, envelope, and representation rules

- IDs are UUIDs generated by ASTRA; native IDs remain strings with `source_id` namespace. `detection_id` is UUIDv5 over `source_id + source_product_id + native_detection_id + normalization_version` for deterministic deduplication.
- `candidate_id` is a UUID (version 7 or a pinned UUIDv5 derivation; the Phase 1 integration harness pins a UUIDv5 over namespace `NAMESPACE_OID` + `astra-integration:candidate:v1:` + detection_id). Section 4.7 enforces the uuid column type. Display or string identifiers (for example the web mocks' `candidate_1`) are aliases for presentation only and are never keys.
- Every event carries `event_id`, `event_type`, `schema_version`, `occurred_at`, `received_at`, `run_id`, `causation_id`, `trace_id`, `idempotency_key`, and `payload_sha256`.
- Coordinates are ICRS degrees; uncertainties are arcsec unless named otherwise; times retain time scale and MJD plus UTC ingestion timestamp; flux is nJy and magnitudes are AB. Unknown values are null, never zero.
- `science_minus_reference` is the only difference sign convention. Large pixels remain in object storage; Avro carries authorized references and hashes. Maximum decompressed Avro message is 2 MiB by default.
- Unknown enum values map to `UNKNOWN` and emit a schema-warning metric. Unit, frame, epoch, nullability, default, or enum-meaning changes require a new major schema and migration review even if wire-compatible.

## 4.2 Avro `astra.alert.normalized.v1.avsc`

```json
{
  "type": "record",
  "name": "NormalizedAlert",
  "namespace": "astra.alert.v1",
  "fields": [
    {"name": "schema_version", "type": "string"},
    {"name": "event_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "event_type", "type": "string", "default": "ALERT_NORMALIZED"},
    {"name": "occurred_at", "type": {"type": "long", "logicalType": "timestamp-millis"}},
    {"name": "received_at", "type": {"type": "long", "logicalType": "timestamp-millis"}},
    {"name": "run_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "causation_id", "type": ["null", "string"], "default": null},
    {"name": "trace_id", "type": "string"},
    {"name": "idempotency_key", "type": "string"},
    {"name": "payload_sha256", "type": "string"},
    {"name": "source_id", "type": "string"},
    {"name": "source_product_id", "type": "string"},
    {"name": "native_schema_id", "type": "string"},
    {"name": "native_cursor", "type": ["null", "string"], "default": null},
    {"name": "observation", "type": {
      "type": "record",
      "name": "Observation",
      "fields": [
        {"name": "survey", "type": "string"},
        {"name": "exposure_id", "type": "string"},
        {"name": "detector_id", "type": ["null", "string"], "default": null},
        {"name": "filter_id", "type": "string"},
        {"name": "bandpass_version", "type": "string"},
        {"name": "mjd_start", "type": "double"},
        {"name": "mjd_mid", "type": "double"},
        {"name": "mjd_end", "type": "double"},
        {"name": "time_scale", "type": {"type": "enum", "name": "TimeScale", "symbols": ["UTC", "TDB", "TCB", "UNKNOWN"]}},
        {"name": "observer_location", "type": "string"},
        {"name": "zeropoint_ab", "type": ["null", "double"], "default": null},
        {"name": "difference_sign", "type": "string", "default": "science_minus_reference"}
      ]
    }},
    {"name": "native_detection_id", "type": "string"},
    {"name": "triggering_detection_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "products", "type": {"type": "array", "items": {
      "type": "record",
      "name": "ProductRef",
      "fields": [
        {"name": "kind", "type": {"type": "enum", "name": "ProductKind", "symbols": ["SCIENCE", "REFERENCE", "DIFFERENCE", "MASK", "VARIANCE", "WCS", "PSF", "CUTOUT_SCIENCE", "CUTOUT_REFERENCE", "CUTOUT_DIFFERENCE", "SPECTRUM", "OTHER"]}},
        {"name": "uri", "type": "string"},
        {"name": "version_id", "type": "string"},
        {"name": "sha256", "type": "string"},
        {"name": "media_type", "type": "string"}
      ]
    }}},
    {"name": "provenance", "type": {
      "type": "record",
      "name": "Provenance",
      "fields": [
        {"name": "adapter_version", "type": "string"},
        {"name": "normalization_version", "type": "string"},
        {"name": "code_commit", "type": "string"},
        {"name": "container_digest", "type": "string"},
        {"name": "config_hash", "type": "string"},
        {"name": "raw_manifest_uri", "type": "string"}
      ]
    }},
    {"name": "native_attributes", "type": {"type": "map", "values": "string"}, "default": {}}
  ]
}
```

**Provenance field ownership (Phase 2 Option A revision).** `code_commit` and `container_digest` are set by the deployment pipeline (section 7.1 versioned supply chain); the Phase 1 scaffold has no deployment pipeline and emits documented zero placeholders (`"0"*40` and `"sha256:" + "0"*64`) rather than invented values (integration TODO gap-6). `raw_manifest_uri` is set by the ingestion adapter (section 3.1) at raw-product capture time.

## 4.3 Avro `astra.detection.v1.avsc`

```json
{
  "type": "record",
  "name": "Detection",
  "namespace": "astra.detection.v1",
  "fields": [
    {"name": "detection_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "event_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "object_id", "type": ["null", {"type": "string", "logicalType": "uuid"}], "default": null},
    {"name": "source_product_id", "type": "string"},
    {"name": "native_detection_id", "type": "string"},
    {"name": "ra_icrs_deg", "type": "double"},
    {"name": "dec_icrs_deg", "type": "double"},
    {"name": "healpix_nside64", "type": "long"},
    {"name": "epoch_mjd_tdb", "type": "double"},
    {"name": "position_covariance", "type": {
      "type": "record",
      "name": "PositionCovariance",
      "fields": [
        {"name": "cov_alpha_star_arcsec2", "type": "double"},
        {"name": "cov_alpha_delta_arcsec2", "type": "double"},
        {"name": "cov_delta_arcsec2", "type": "double"},
        {"name": "systematic_floor_arcsec", "type": "double"}
      ]
    }},
    {"name": "photometry", "type": {
      "type": "record",
      "name": "Photometry",
      "fields": [
        {"name": "method", "type": {"type": "enum", "name": "PhotometryMethod", "symbols": ["PSF", "APERTURE", "KRON", "SEGMENTATION", "TRAIL", "FORCED", "UNKNOWN"]}},
        {"name": "filter_id", "type": "string"},
        {"name": "flux_njy", "type": ["null", "double"], "default": null},
        {"name": "flux_error_njy", "type": ["null", "double"], "default": null},
        {"name": "mag_ab", "type": ["null", "double"], "default": null},
        {"name": "mag_error_ab", "type": ["null", "double"], "default": null},
        {"name": "snr", "type": ["null", "double"], "default": null},
        {"name": "is_upper_limit", "type": "boolean", "default": false},
        {"name": "limiting_flux_njy_5sigma", "type": ["null", "double"], "default": null},
        {"name": "measurement_status", "type": {"type": "enum", "name": "MeasurementStatus", "symbols": ["MEASURED", "NON_DETECTION", "MASKED", "UNAVAILABLE", "SATURATED", "UNKNOWN"]}}
      ]
    }},
    {"name": "shape", "type": {
      "type": "record",
      "name": "Shape",
      "fields": [
        {"name": "a_arcsec", "type": ["null", "double"], "default": null},
        {"name": "b_arcsec", "type": ["null", "double"], "default": null},
        {"name": "theta_deg", "type": ["null", "double"], "default": null},
        {"name": "kron_radius_arcsec", "type": ["null", "double"], "default": null},
        {"name": "r90_arcsec", "type": ["null", "double"], "default": null},
        {"name": "trail_length_arcsec", "type": ["null", "double"], "default": null}
      ]
    }},
    {"name": "quality_flags", "type": {"type": "array", "items": "string"}, "default": []},
    {"name": "features_uri", "type": "string"},
    {"name": "run_manifest_uri", "type": "string"},
    {"name": "input_sha256", "type": "string"}
  ]
}
```

## 4.4 Parquet detections and light curves

```text
message astra_detection_v1 {
  REQUIRED BINARY detection_id (STRING);
  REQUIRED BINARY source_id (STRING);
  REQUIRED BINARY source_product_id (STRING);
  OPTIONAL BINARY object_id (STRING);
  REQUIRED DOUBLE ra_icrs_deg;
  REQUIRED DOUBLE dec_icrs_deg;
  REQUIRED INT64 healpix_nside64;
  REQUIRED DOUBLE epoch_mjd_tdb;
  REQUIRED INT32 observation_date (DATE);
  REQUIRED BINARY survey (STRING);
  REQUIRED BINARY filter_id (STRING);
  REQUIRED BINARY bandpass_version (STRING);
  OPTIONAL DOUBLE flux_njy;
  OPTIONAL DOUBLE flux_error_njy;
  OPTIONAL DOUBLE mag_ab;
  OPTIONAL DOUBLE mag_error_ab;
  OPTIONAL DOUBLE snr;
  REQUIRED BOOLEAN is_upper_limit;
  OPTIONAL DOUBLE limiting_flux_njy_5sigma;
  REQUIRED BINARY measurement_status (STRING);
  REQUIRED DOUBLE cov_alpha_star_arcsec2;
  REQUIRED DOUBLE cov_alpha_delta_arcsec2;
  REQUIRED DOUBLE cov_delta_arcsec2;
  OPTIONAL DOUBLE a_arcsec;
  OPTIONAL DOUBLE b_arcsec;
  OPTIONAL DOUBLE theta_deg;
  OPTIONAL DOUBLE r90_arcsec;
  REQUIRED BINARY quality_flags_json (STRING);
  REQUIRED BINARY features_uri (STRING);
  REQUIRED BINARY run_manifest_uri (STRING);
  REQUIRED BINARY input_sha256 (STRING);
  REQUIRED INT64 ingested_at_ms (TIMESTAMP(MILLIS,true));
}
```

Iceberg table `science.detections` is partitioned by `observation_date`, `survey`, and `bucket(256, healpix_nside64)`. Table schema evolution is additive only within v1. A companion `science.forced_photometry` uses the same observation/photometry fields plus `object_id`, `requested_position`, and `anchor_detection_id`.

**Field ownership (Phase 2 Option A revision).** `ingested_at_ms` is owned by the normalization layer: the ingestion adapter sets it when a product is normalized; diffextract consumes it and never rewrites it (the Phase 1 diffextract extension block carries it as null because the scaffold chain starts at diffextract - source: services/diffextract/TODO.md). Artifact closure is a triage policy decision (section 3.6: `P(real)` below the artifact threshold routes to `ARTIFACT_CLOSED`); diffextract quality flags and `negative_residual` are inputs to that policy, never artifact decisions themselves.

## 4.5 Candidate record example

The following is a **synthetic field-level example**, not a real astronomical detection.

```json
{
  "schema_version": "astra.candidate.v1",
  "candidate_id": "019b20b2-7356-7f4c-9bd3-35c1d10c812f",
  "object_id": "019b20b2-70c4-7ac2-a91c-b8981d7f194e",
  "assertion_version": 3,
  "internal_designation": "ASTRA-2026-000001",
  "status": "PENDING_REVIEW",
  "position": {
    "ra_icrs_deg": 150.113245,
    "dec_icrs_deg": 2.214831,
    "covariance_arcsec2": [0.0025, 0.0002, 0.0021],
    "epoch_mjd_tdb": 61021.375,
    "healpix_nside64": 913457812
  },
  "detection_summary": {
    "survey": "ROMAN-SIM",
    "filters": ["F158", "F184"],
    "independent_exposures": 2,
    "snr_by_exposure": [7.8, 6.9],
    "combined_snr": 10.42,
    "negative_residual": false,
    "quality_flags": []
  },
  "crossmatch": {
    "maximum_identity_tier": "NO_MATCH",
    "known_object_probability": 0.031,
    "coverage_utility": 0.93,
    "required_queries_terminal": true,
    "solar_system_screen": "SCREENED_CLEAR",
    "catalog_results": [
      {
        "catalog": "Gaia",
        "release": "DR4",
        "status": "NO_MATCH_WITHIN_COVERAGE",
        "search_radius_arcsec": 1.5,
        "query_manifest_uri": "s3://astra-evidence/xmatch/019b20b2/gaia-dr4.json",
        "response_sha256": "4b4e34e69ce23f7e433cbf9a22eb6c5f57a3ddc6d13ab8e03a94a94c299d71f7"
      },
      {
        "catalog": "NED",
        "release": "2026-12-13-snapshot",
        "status": "MATCHED",
        "hypothesis": "HOST_OR_RELATED_OBJECT",
        "identity_tier": "NO_MATCH",
        "posterior": 0.018
      }
    ]
  },
  "scores": {
    "real_probability": 0.982,
    "anomaly_score": 0.91,
    "ood_score": 0.87,
    "priority": 0.88,
    "score_semantics_version": "triage-policy-2026.12.1"
  },
  "provisional_classification": {
    "label": "UNKNOWN",
    "conformal_set": ["SN_LIKE", "TDE_LIKE", "UNKNOWN"],
    "confidence": 0.61,
    "abstained": true,
    "model_uri": "models:/provisional-classifier/17"
  },
  "evidence": {
    "evidence_hash": "a7b98a8590a6f80f38a20f7c5321f4237c4d2a472d0a05ec98b87b826e95e183",
    "evidence_complete": true,
    "cutout_manifest_uri": "s3://astra-evidence/candidates/019b20b2/cutouts.json",
    "feature_uri": "s3://astra-features/candidates/019b20b2/v3.parquet",
    "replay_manifest_uri": "s3://astra-replay/candidates/019b20b2/v3.json"
  },
  "evidence_state": "COMPLETE",
  "evidence_retry_count": 0,
  "evidence_last_attempt_at": "2026-12-14T04:33:09.811Z",
  "evidence_stale_reason": null,
  "provenance": {
    "run_id": "019b20b3-0f4e-7a42-a6f1-8468c002c730",
    "code_commit": "97f8bbe2fa1977bcf731af1aad792d6b648b336a",
    "container_digest": "sha256:4e7060f4bda2d8b2e50a8ee4e89364323af234c984f2c1ce272a28c2ab31d3",
    "model_versions": {
      "real_bogus": "rb-convnext-12",
      "anomaly": "anomaly-stack-8",
      "ood": "ood-mse-5",
      "classifier": "lc-transformer-17"
    },
    "policy_version": "triage-policy-2026.12.1"
  },
  "review": {
    "entity_version": 3,
    "lease_expires_at": null,
    "last_action": null,
    "audit_cursor": "audit:0000000000048129"
  },
  "extension": {
    "queue_tier": "P2",
    "priority_inputs": {
      "class_utility": 0.5,
      "rarity": 0.5,
      "urgency": 0.5,
      "feasibility": 0.5,
      "evidence_quality": 0.5
    },
    "config_hash": "3f7c9e2a1b4d6f8a9c0e2b4d6f8a9c0e2b4d6f8a9c0e2b4d6f8a9c0e2b4d6f80",
    "feature_hash": "27b3e4ec5c480547ace42eec57e731b205eac3bd49efb9da2e755fa2366195c1",
    "model_versions": {
      "real_bogus": "rb-convnext-12",
      "anomaly": "anomaly-stack-8",
      "ood": "ood-mse-5"
    },
    "module_config_hashes": {
      "diffextract": "6fd6184f3685f4aa0e1b2c3d4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a",
      "anomaly": "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
      "crossmatch": "b2c3d4e5f6a70819203b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091",
      "triage": "c3d4e5f6a7b809203a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f9012",
      "integration": "d4e5f6a7b8c90a314b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f901234"
    },
    "anomaly_conformal_set": ["REAL"],
    "known_but_anomalous": false,
    "crowded_field_ambiguity": null,
    "priority_input_source": "config",
    "exploration_flag": false,
    "crossmatch_algorithm_version": "crossmatch-engine-0.1.0",
    "triage_transition_reason": "INELIGIBLE_COMPLETE_EVIDENCE"
  },
  "created_at": "2026-12-14T04:31:22.183Z",
  "updated_at": "2026-12-14T04:33:09.811Z"
}
```

**§4.5 revision notes (Phase 2 Option A, 2026-12-16).** The example above now shows the Phase 1-validated record layout. The following points are normative for the candidate record:

1. **Field homes.** The top-level Phase 1 §4.2 evidence-state fields (`evidence_state`, `evidence_retry_count`, `evidence_last_attempt_at`, `evidence_stale_reason`) and the `extension` block are part of the record. No field is renamed to fit the schema; module field names are carried verbatim.
2. **Extension contract (13 keys).** `queue_tier`, `priority_inputs`, `config_hash` are the Phase 1 core keys (required once triage has run). `feature_hash`, `model_versions`, `module_config_hashes`, `anomaly_conformal_set`, `known_but_anomalous`, `crowded_field_ambiguity`, `priority_input_source`, `exploration_flag`, `crossmatch_algorithm_version`, `triage_transition_reason` are module-carried extras (optional). The web BFF validates the three core keys strictly and the extras as a typed optional set (services/web/bff/src/schemas/candidate.ts). `module_config_hashes` values are 64-char lowercase hex (sha256 of each module's effective config, canonical JSON per Appendix B.3 rules); abbreviated in the example for readability.
3. **evidence_state single home.** The §4.2 top level is normative. The crossmatch block also carries `evidence_state` (the module emits it there); the duplication is deliberate and documented (same value, two consumers). The integration bridge emits both (integration TODO gap-3 resolved as documented duplication).
4. **Catalog row shape.** `catalog_results[]` rows are the normative per-catalog shape. `hypothesis`, `identity_tier`, `posterior` are optional and omitted when absent - never explicit null (the web zod `.optional()` rejects null; integration TODO gap-13). Query pointers (`search_radius_arcsec`, `query_manifest_uri`, `response_sha256`) are optional evidence pointers on the row.
5. **Survey vocabulary.** `"ROMAN-SIM"` is normative (the value the real diffextract module emits). The former example value `"ROMAN_SIMULATED"` (web mocks) is retired as a display alias (integration TODO gap-10).
6. **model_versions.** `provenance.model_versions` carries `{real_bogus, anomaly, ood, classifier}`; `ood` is optional at provenance level. The Phase 1 anomaly module emits the `{real_bogus, anomaly, ood}` triple, kept verbatim in `extension.model_versions`. `classifier` is the deferred placeholder `"provisional-classifier-deferred"` until the provisional classifier exists (integration TODO gap-5/gap-8).
7. **internal_designation source.** Allocated by the §9.2 naming tool (transactional sequence, unique constraint). The Phase 1 scaffold has no naming tool and uses a documented provisional derivation (`ASTRA-2026-` + 6 digits from sha256(detection_id)) - integration TODO gap-9 resolved as source-defined.
8. **Cutout product.** `evidence.cutout_manifest_uri` points to a manifest JSON listing the science/reference/difference cutout triplets for the assertion. The Phase 1 scaffold has no cutout product; the documented placeholder is `memory://astra-evidence/<candidate_id>/cutouts.json` (integration TODO gap-7 resolved as product-specified, implementation deferred to the evidence-persistence phase).
9. **Deployment placeholders.** `provenance.code_commit`/`container_digest` carry documented zero placeholders until the §7.1 deployment pipeline exists (see the §4.2 ownership note).

## 4.6 Discovery-report YAML example

```yaml
schema_version: astra.discovery-report.v1
report_id: 019b20c0-3c4a-7a55-93f1-c2ab61f7d443
status: DRAFT
candidate_id: 019b20b2-7356-7f4c-9bd3-35c1d10c812f
assertion_version: 3
evidence_hash: a7b98a8590a6f80f38a20f7c5321f4237c4d2a472d0a05ec98b87b826e95e183
package_sha256: null
identifiers:
  internal_designation: ASTRA-2026-000001
  registry_object_id: null
  official_designation: null
  report_correlation_id: astra-2026-000001-v3
report_type: DISCOVERY_CANDIDATE
discovery:
  first_detection_mjd_tdb: 61021.375
  observatory: Roman simulated validation product
  instrument: WFI
  observer_program: ASTRA science validation
  discovery_or_rediscovery: UNRESOLVED_PENDING_REGISTRY_CHECK
position:
  frame: ICRS
  ra_deg: 150.113245
  dec_deg: 2.214831
  uncertainty_ellipse_arcsec:
    major: 0.052
    minor: 0.045
    position_angle_deg: 18.0
photometry:
  - mjd_tdb: 61021.375
    filter: F158
    bandpass_version: roman-sim-1
    flux_njy: 812.4
    flux_error_njy: 104.2
    mag_ab: 23.615
    mag_error_ab: 0.139
    is_upper_limit: false
    exposure_id: SIM-WFI-0001
  - mjd_tdb: 60991.375
    filter: F158
    flux_njy: null
    limiting_flux_njy_5sigma: 410.0
    is_upper_limit: true
    measurement_status: NON_DETECTION
spectra: []
catalog_crossmatches:
  - catalog: Gaia
    release: DR4
    query_manifest_uri: s3://astra-evidence/xmatch/019b20b2/gaia-dr4.json
    identity_result: NO_MATCH_WITHIN_COVERAGE
  - catalog: NED
    release: 2026-12-13-snapshot
    hypothesis: HOST_OR_RELATED_OBJECT
    object_name: SIMULATED-HOST-001
    identity_result: NO_MATCH
machine_analysis:
  real_probability: 0.982
  anomaly_score: 0.91
  provisional_class: UNKNOWN
  model_versions:
    real_bogus: rb-convnext-12
    anomaly: anomaly-stack-8
    classifier: lc-transformer-17
recommended_followup:
  - Obtain an independent F158/F184 confirmation epoch
  - Request host-subtracted photometry and a low-resolution spectrum
  - Check registry again immediately before submission
provenance:
  replay_manifest_uri: s3://astra-replay/candidates/019b20b2/v3.json
  audit_root: daily-2026-12-14T04:45Z
sign_off:
  reviewer: null
  reviewer_signed_evidence_hash: null
  pi_approver: null
  pi_signed_package_sha256: null
exports:
  json_uri: null
  voevent_uri: null
  pdf_uri: null
registry_submission:
  state: NOT_SUBMITTED
  submitted_at: null
  acknowledged_at: null
  receipt_uri: null
```

## 4.7 Relational and analytical tables

```sql
CREATE TABLE candidates (
    candidate_id uuid PRIMARY KEY,
    object_id uuid NOT NULL,
    internal_designation text NOT NULL UNIQUE,
    current_version integer NOT NULL,
    current_evidence_hash char(64) NOT NULL,
    state text NOT NULL,
    ra_icrs_deg double precision NOT NULL,
    dec_icrs_deg double precision NOT NULL,
    healpix_nside64 bigint NOT NULL,
    known_object_probability double precision,
    anomaly_score double precision,
    priority double precision,
    evidence_complete boolean NOT NULL DEFAULT false,
    supersedes_candidate_id uuid REFERENCES candidates(candidate_id),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CHECK (ra_icrs_deg >= 0 AND ra_icrs_deg < 360),
    CHECK (dec_icrs_deg >= -90 AND dec_icrs_deg <= 90),
    CHECK (known_object_probability BETWEEN 0 AND 1),
    CHECK (anomaly_score BETWEEN 0 AND 1),
    CHECK (priority BETWEEN 0 AND 1)
);

CREATE TABLE candidate_assertions (
    assertion_id uuid PRIMARY KEY,
    candidate_id uuid NOT NULL REFERENCES candidates(candidate_id),
    version integer NOT NULL,
    evidence_hash char(64) NOT NULL,
    run_id uuid NOT NULL,
    detection_summary jsonb NOT NULL,
    scores jsonb NOT NULL,
    provisional_class jsonb NOT NULL,
    provenance jsonb NOT NULL,
    replay_manifest_uri text NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (candidate_id, version),
    UNIQUE (candidate_id, evidence_hash)
);

CREATE TABLE catalog_matches (
    match_id uuid PRIMARY KEY,
    assertion_id uuid NOT NULL REFERENCES candidate_assertions(assertion_id),
    catalog_name text NOT NULL,
    catalog_release text NOT NULL,
    catalog_object_id text,
    hypothesis text NOT NULL,
    coverage_status text NOT NULL,
    search_radius_arcsec double precision NOT NULL,
    separation_arcsec double precision,
    propagated_position jsonb,
    likelihood_ratio double precision,
    identity_posterior double precision,
    confidence_tier text NOT NULL,
    query_manifest_uri text NOT NULL,
    response_sha256 char(64) NOT NULL,
    details jsonb NOT NULL,
    CHECK (identity_posterior BETWEEN 0 AND 1)
);

CREATE TABLE triage_state (
    candidate_id uuid PRIMARY KEY REFERENCES candidates(candidate_id),
    entity_version integer NOT NULL,
    queue_tier text NOT NULL,
    priority double precision NOT NULL,
    lease_owner text,
    lease_expires_at timestamptz,
    lease_version integer NOT NULL DEFAULT 0,
    policy_version text NOT NULL,
    explanation_codes jsonb NOT NULL,
    updated_at timestamptz NOT NULL
);

CREATE TABLE review_actions (
    action_id uuid PRIMARY KEY,
    candidate_id uuid NOT NULL REFERENCES candidates(candidate_id),
    actor_subject text NOT NULL,
    actor_role text NOT NULL,
    action_type text NOT NULL,
    from_state text,
    to_state text NOT NULL,
    entity_version integer NOT NULL,
    evidence_hash char(64) NOT NULL,
    rationale text NOT NULL,
    idempotency_key text NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (actor_subject, idempotency_key)
);

CREATE TABLE reports (
    report_id uuid PRIMARY KEY,
    candidate_id uuid NOT NULL REFERENCES candidates(candidate_id),
    report_version integer NOT NULL,
    state text NOT NULL,
    evidence_hash char(64) NOT NULL,
    package_json jsonb NOT NULL,
    package_sha256 char(64),
    correlation_id text NOT NULL UNIQUE,
    registry_report_id text,
    official_designation text,
    receipt_uri text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (candidate_id, report_version)
);

CREATE TABLE report_signoffs (
    signoff_id uuid PRIMARY KEY,
    report_id uuid NOT NULL REFERENCES reports(report_id),
    signer_subject text NOT NULL,
    signer_role text NOT NULL,
    signed_package_sha256 char(64) NOT NULL,
    statement text NOT NULL,
    signed_at timestamptz NOT NULL
);

CREATE TABLE audit_log (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id uuid NOT NULL UNIQUE,
    occurred_at timestamptz NOT NULL,
    actor_subject text NOT NULL,
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id text NOT NULL,
    evidence_hash char(64),
    model_versions jsonb,
    config_hash char(64),
    payload_uri text NOT NULL,
    payload_sha256 char(64) NOT NULL,
    previous_event_hash char(64),
    event_hash char(64) NOT NULL UNIQUE,
    merkle_root_id text
);

CREATE TABLE outbox (
    event_id uuid PRIMARY KEY,
    topic text NOT NULL,
    partition_key text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    published_at timestamptz
);

CREATE FUNCTION reject_append_only_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'append-only table % cannot be updated or deleted', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_immutable
BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

CREATE TRIGGER review_actions_immutable
BEFORE UPDATE OR DELETE ON review_actions
FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
```

The event hash is `SHA256(previous_event_hash || canonical_event_payload)`, where `canonical_event_payload` is UTF-8 canonical JSON. A daily job builds a Merkle tree over event hashes and signs the root with a KMS-held key. Database permissions deny direct `UPDATE`/`DELETE`; corrections are new events with `supersedes_event_id` in the payload. Object Lock retention and legal holds are set by policy.

```sql
CREATE TABLE detection_analytics (
    detection_id UUID,
    object_id Nullable(UUID),
    source_id LowCardinality(String),
    observation_date Date,
    survey LowCardinality(String),
    filter_id LowCardinality(String),
    healpix_nside64 UInt64,
    epoch_mjd_tdb Float64,
    ra_icrs_deg Float64,
    dec_icrs_deg Float64,
    flux_njy Nullable(Float64),
    flux_error_njy Nullable(Float64),
    snr Nullable(Float32),
    measurement_status LowCardinality(String),
    features_uri String,
    run_manifest_uri String,
    input_sha256 FixedString(64),
    ingested_at DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY (toYYYYMM(observation_date), survey)
ORDER BY (survey, healpix_nside64, object_id, detection_id);
```

ClickHouse is rebuildable analytics storage, not the decision authority. Candidate/review transitions use PostgreSQL serializable transactions or `READ COMMITTED` plus explicit `SELECT ... FOR UPDATE` and compare-and-swap checks. Catalog evidence and replay manifests are addressed by immutable version IDs and hashes, not mutable URLs or ETags.

## 4.8 Exoplanet schemas and field examples

### Avro `astra.transit.candidate.v1.avsc`

```json
{
  "type": "record",
  "name": "TransitCandidate",
  "namespace": "astra.transit.v1",
  "fields": [
    {"name": "candidate_id", "type": {"type": "string", "logicalType": "uuid"}},
    {"name": "assertion_version", "type": "int"},
    {"name": "target_id", "type": "string"},
    {"name": "target_id_type", "type": {"type": "enum", "name": "TargetIdType", "symbols": ["TIC", "KIC", "EPIC", "COORDINATE", "OTHER"]}},
    {"name": "mission", "type": {"type": "enum", "name": "Mission", "symbols": ["TESS", "KEPLER", "K2"]}},
    {"name": "period_days", "type": "double"},
    {"name": "period_error_days", "type": ["null", "double"], "default": null},
    {"name": "epoch_bjd_tdb", "type": "double"},
    {"name": "epoch_error_days", "type": ["null", "double"], "default": null},
    {"name": "depth_ppm", "type": "double"},
    {"name": "depth_error_ppm", "type": ["null", "double"], "default": null},
    {"name": "duration_hours", "type": "double"},
    {"name": "duration_error_hours", "type": ["null", "double"], "default": null},
    {"name": "bls_depth_snr", "type": "double"},
    {"name": "bls_sde", "type": "double"},
    {"name": "tls_sde", "type": ["null", "double"], "default": null},
    {"name": "transit_count", "type": "int"},
    {"name": "secondary_eclipse_significance", "type": ["null", "double"], "default": null},
    {"name": "odd_even_depth_difference_ppm", "type": ["null", "double"], "default": null},
    {"name": "odd_even_significance", "type": ["null", "double"], "default": null},
    {"name": "centroid_shift_significance", "type": ["null", "double"], "default": null},
    {"name": "centroid_method", "type": "string"},
    {"name": "contamination_ratio", "type": ["null", "double"], "default": null},
    {"name": "vetting_disposition", "type": {"type": "enum", "name": "VettingDisposition", "symbols": ["PLANET_CANDIDATE", "ECLIPSING_BINARY", "BACKGROUND_EB", "STELLAR_VARIABILITY", "INSTRUMENTAL", "INCOMPLETE_EVIDENCE", "UNKNOWN"]}},
    {"name": "planet_candidate_probability", "type": ["null", "double"], "default": null},
    {"name": "registry_match_posterior", "type": ["null", "double"], "default": null},
    {"name": "model_version", "type": "string"},
    {"name": "product_manifest_uri", "type": "string"},
    {"name": "periodogram_uri", "type": "string"},
    {"name": "centroid_manifest_uri", "type": ["null", "string"], "default": null},
    {"name": "evidence_hash", "type": "string"},
    {"name": "replay_manifest_uri", "type": "string"}
  ]
}
```

### Synthetic transit-candidate JSON

```json
{
  "schema_version": "astra.transit-candidate.v1",
  "candidate_id": "019b2100-ea31-7a48-bb43-e726f03390c1",
  "assertion_version": 1,
  "target": {
    "target_id": "TIC 000000001",
    "tic_id": "000000001",
    "ra_icrs_deg": 84.29121,
    "dec_icrs_deg": -71.3132,
    "position_uncertainty_arcsec": 0.04,
    "mission": "TESS",
    "sectors": [1, 2],
    "author": "SPOC",
    "cadence_seconds": 120
  },
  "search": {
    "period_days": 3.141592,
    "period_error_days": 0.000014,
    "epoch_bjd_tdb": 2461012.1254,
    "epoch_error_days": 0.0012,
    "depth_ppm": 985.0,
    "depth_error_ppm": 71.0,
    "duration_hours": 2.84,
    "duration_error_hours": 0.11,
    "bls_depth_snr": 13.86,
    "bls_sde": 9.4,
    "tls_sde": 8.2,
    "transit_count": 7,
    "periodogram_uri": "s3://astra-exoplanet/candidates/019b2100/bls-tls.parquet",
    "folded_lightcurve_uri": "s3://astra-exoplanet/candidates/019b2100/folded.parquet"
  },
  "vetting": {
    "disposition": "PLANET_CANDIDATE",
    "planet_candidate_probability": 0.87,
    "odd_even_depth_difference_ppm": 32.0,
    "odd_even_significance": 0.44,
    "secondary_eclipse_significance": 1.1,
    "centroid_shift_significance": 1.6,
    "centroid_method": "moments_in_out_and_difference_image",
    "centroid_manifest_uri": "s3://astra-exoplanet/candidates/019b2100/centroids.json",
    "contamination_ratio": 0.081,
    "hard_gates_passed": true,
    "model_version": "transit-vetter-6"
  },
  "registry": {
    "confirmed_planet_match_posterior": 0.004,
    "tess_eb_match_posterior": 0.021,
    "toi_koi_match": null,
    "exoplanet_archive_query_manifest": "s3://astra-evidence/registries/019b2100/nexsci.json",
    "tess_eb_query_manifest": "s3://astra-evidence/registries/019b2100/tess-eb.json"
  },
  "evidence_hash": "d30c2dd5ea20f42d1fa0ca5b30e69a28de65b24f6a70220a0b47662b0af06bbfc2",
  "replay_manifest_uri": "s3://astra-replay/transits/019b2100/v1.json",
  "status": "PENDING_REVIEW"
}
```

### Parquet light-curve and transit tables

```text
message astra_lightcurve_point_v1 {
  REQUIRED BINARY target_id (STRING);
  REQUIRED BINARY mission (STRING);
  REQUIRED BINARY author (STRING);
  OPTIONAL INT32 sector;
  OPTIONAL INT32 quarter;
  OPTIONAL INT32 campaign;
  REQUIRED DOUBLE time_bjd_tdb;
  OPTIONAL DOUBLE timecorr;
  OPTIONAL DOUBLE sap_flux;
  OPTIONAL DOUBLE pdcsap_flux;
  OPTIONAL DOUBLE flux_error;
  REQUIRED INT32 quality;
  OPTIONAL DOUBLE centroid_col_pix;
  OPTIONAL DOUBLE centroid_row_pix;
  REQUIRED BINARY source_product_id (STRING);
  REQUIRED BINARY source_product_sha256 (STRING);
  REQUIRED BOOLEAN in_transit_mask;
  OPTIONAL DOUBLE transit_model_flux;
}

message astra_transit_search_v1 {
  REQUIRED BINARY candidate_id (STRING);
  REQUIRED INT32 assertion_version;
  REQUIRED BINARY target_id (STRING);
  REQUIRED DOUBLE period_days;
  OPTIONAL DOUBLE period_error_days;
  REQUIRED DOUBLE epoch_bjd_tdb;
  OPTIONAL DOUBLE epoch_error_days;
  REQUIRED DOUBLE depth_ppm;
  OPTIONAL DOUBLE depth_error_ppm;
  REQUIRED DOUBLE duration_hours;
  OPTIONAL DOUBLE duration_error_hours;
  REQUIRED DOUBLE bls_depth_snr;
  REQUIRED DOUBLE bls_sde;
  OPTIONAL DOUBLE tls_sde;
  REQUIRED INT32 transit_count;
  OPTIONAL DOUBLE odd_even_significance;
  OPTIONAL DOUBLE centroid_shift_significance;
  OPTIONAL DOUBLE contamination_ratio;
  REQUIRED BINARY vetting_disposition (STRING);
  OPTIONAL DOUBLE planet_candidate_probability;
  REQUIRED BINARY model_version (STRING);
  REQUIRED BINARY evidence_hash (STRING);
  REQUIRED BINARY replay_manifest_uri (STRING);
}
```

```sql
CREATE TABLE transit_candidates (
    assertion_id uuid PRIMARY KEY REFERENCES candidate_assertions(assertion_id),
    target_id text NOT NULL,
    mission text NOT NULL,
    period_days double precision NOT NULL,
    period_error_days double precision,
    epoch_bjd_tdb double precision NOT NULL,
    epoch_error_days double precision,
    depth_ppm double precision NOT NULL,
    depth_error_ppm double precision,
    duration_hours double precision NOT NULL,
    duration_error_hours double precision,
    bls_depth_snr double precision NOT NULL,
    bls_sde double precision NOT NULL,
    tls_sde double precision,
    transit_count integer NOT NULL,
    odd_even_significance double precision,
    centroid_shift_significance double precision,
    contamination_ratio double precision,
    vetting_disposition text NOT NULL,
    planet_candidate_probability double precision,
    registry_match_posterior double precision,
    product_manifest_uri text NOT NULL,
    periodogram_uri text NOT NULL,
    centroid_manifest_uri text,
    CHECK (period_days > 0),
    CHECK (depth_ppm > 0),
    CHECK (duration_hours > 0),
    CHECK (planet_candidate_probability BETWEEN 0 AND 1)
);
```

The discovery-report YAML gains a `transit_analysis` object with the same fields plus `phase_folded_lightcurve_uri`, `bls_periodogram_uri`, `tls_periodogram_uri`, `transit_model_uri`, `odd_even_plot_uri`, `centroid_shift_plot_uri`, `target_pixel_view_uri`, `gaia_contamination_table_uri`, `confirmed_planet_matches`, `tess_eb_matches`, and `vetting_disposition`. `identifiers` additionally permits `tic_id`, `kic_id`, `epic_id`, `toi`, `koi`, `exofop_target_id`, and `community_candidate_name`; official names remain registry-returned values.

# 5. API specifications

## 5.1 Transport, security, versioning, and consistency

- External clients reach only the Fastify BFF at `/api/v1`; domain FastAPI services are cluster-internal and independently validate user roles and mission/science-program scope.
- OIDC Authorization Code + PKCE is used for browser login; the BFF is a confidential client. Services receive short-lived JWTs with `sub`, `roles`, `groups`, `exp`, `iat`, `jti`, and `azp`. Reporting credentials never enter browser or BFF sessions.
- REST mutations require `Idempotency-Key` (UUID or 16–128 character opaque value). The key, actor, route, and canonical request hash form the uniqueness scope. Reuse with different content returns `409 IDEMPOTENCY_CONFLICT`.
- Entity mutations require `If-Match: "<entity_version>"` and the current `evidence_hash` where applicable. Successful responses return a new `ETag`. Stale versions return `409` with `current_version`, `current_evidence_hash`, and `current_state`; no last-write-wins behavior.
- Lists use opaque cursors containing the sort key, object ID, filter hash, and assertion epoch. `limit` defaults to 50, maximum 200. Stable default order is `priority DESC, candidate_id ASC`; cursor expiry is 15 min for live queues and 24 h for static searches.
- Errors use `application/problem+json` with `type`, `title`, `status`, `detail`, `instance`, `code`, and `trace_id`. 429 responses include `Retry-After` and rate-limit headers.
- v1 changes are backward compatible. Incompatible semantics require `/api/v2`; deprecation uses `Deprecation`, `Sunset`, and `Link` headers. Payload sizes are bounded and comments are plain text sanitized on render.

## 5.2 Web-consumed endpoint catalog

| Endpoint | Method and role | Contract and visible behavior |
|---|---|---|
| `/api/v1/dashboard/summary` | GET, all roles | Pipeline health, throughput, score histogram, open escalations, data-source staleness; cache private for 5 s |
| `/api/v1/candidates` | GET, all roles | Filter `q`, `sky_region`, `min_score`, `class`, `match_tier`, `from`, `to`, `survey`, `status`, `sort`, `after`, `limit`; P95 <1 s |
| `/api/v1/candidates/{candidateId}` | GET, all roles | Current candidate plus `ETag`, evidence completeness and provenance links |
| `/api/v1/candidates/{candidateId}/matches` | GET, all roles | Full match hypotheses and coverage states, not just nearest counterpart |
| `/api/v1/candidates/{candidateId}/lease` | POST/DELETE, reviewer | Acquire/heartbeat/release a 5 min lease; heartbeat every 60 s; DELETE requires lease version |
| `/api/v1/candidates/{candidateId}/review-actions` | POST, reviewer; PI for override | `CONFIRM_UNIDENTIFIED`, `REJECT`, `RECLASSIFY`, `REQUEST_FOLLOWUP`; rationale and current evidence required |
| `/api/v1/candidates/{candidateId}/comments` | POST, reviewer/operator/PI | Append-only plain-text comment; rendered with safe Markdown subset if enabled |
| `/api/v1/review-queue` | GET, reviewer/PI | Prioritized queue with lease states and resume cursor; supports `assigned_to=me` |
| `/api/v1/searches` | GET/POST, all roles | List/save named query, visibility `PRIVATE|TEAM`, filter schema and owner |
| `/api/v1/searches/{savedSearchId}/run` | GET, all roles | Execute saved query with immutable search definition version and cursor |
| `/api/v1/mast/search` | POST, all roles | Search MAST by target/region, mission, author, cadence, sector/quarter/campaign and product type; returns CAOM page and query manifest |
| `/api/v1/mast/light-curves/download` | POST, operator/reviewer | Idempotent 202 job for LC/TPF/DV product retrieval; cloud-first in `us-east-1`, cached MAST fallback; returns product manifest on completion |
| `/api/v1/transits/searches` | POST, operator/reviewer; GET, all roles | Start or list BLS/TLS jobs with explicit period/duration/preprocessing grid and resource budget |
| `/api/v1/transits/searches/{jobId}` | GET, all roles | Job state `QUEUED|RUNNING|SUCCEEDED|FAILED|CANCELLED`, progress, result reference and sanitized error |
| `/api/v1/transits/{candidateId}` | GET, all roles | Transit parameters, folded/model products, vetting, registry evidence and provenance |
| `/api/v1/transits/{candidateId}/vetting/centroid` | POST, operator/reviewer | Run moments/quadratic in-out/difference-image centroid vetting on a versioned TPF; 202 job |
| `/api/v1/transits/{candidateId}/registry-crossmatch` | POST, operator/reviewer | Refresh NASA Exoplanet Archive, TOI/KOI aliases and TESS-EB evidence; returns match posteriors and manifests |
| `/api/v1/reports` | GET, all roles; POST, reviewer | List or create draft from confirmed assertion; POST is idempotent per candidate/version |
| `/api/v1/reports/{reportId}` | GET, all roles; PATCH, reviewer owner | Preview/edit allowed fields; edit changes package hash and invalidates prior sign-off |
| `/api/v1/reports/{reportId}/sign-off` | POST, PI/admin | Sign exact package hash and evidence hash; reviewer confirmation re-checked |
| `/api/v1/reports/{reportId}/export` | POST, reviewer/PI | `JSON|VOEVENT|PDF`; returns immutable object reference and checksum, never blocks on browser PDF rendering |
| `/api/v1/reports/{reportId}/submit` | POST, PI/admin | External side effect; requires signed approved package and production reporting scope |
| `/api/v1/catalog/query` | POST, all roles | Bounded explorer query by allowlisted adapter; returns query manifest and coverage state; no arbitrary URLs |
| `/api/v1/naming/check` | POST, reviewer/PI | Internal uniqueness plus configured registry collision check; returns authoritative name only if registry assigns it |
| `/api/v1/audit-events` | GET, auditor/PI/read-only with audit scope | Filter entity, actor, action, time, model, hash; immutable payload links and verification status |
| `/api/v1/admin/config` | GET/PUT, PI/admin | Versioned thresholds, human-gate toggle, catalog set; PUT needs reason, expected revision and second approver for gate change |
| `/api/v1/admin/models` | GET/POST, PI/admin/model approver | Read or change registry serving pointers; historical assertions retain old model hash |
| `/api/v1/admin/data-sources` | GET/PATCH, operator/PI | Enable/disable adapter, local quotas, endpoint alias, replay window; secrets are write-only references |
| `/api/v1/admin/users` | GET/POST, PI/admin | Role/group mapping and revocation; backend re-authorizes on next request, active review leases revoked |
| `/api/v1/events` | GET, authorized roles | SSE with `Last-Event-ID`, event type filter and role-filtered payloads; expired cursor returns `resync_required` |

## 5.3 OpenAPI 3.1 contract

This is the authoritative REST baseline. `https://api.astra.example.org` is a documentation placeholder replaced by deployment configuration.

```yaml
openapi: 3.1.0
jsonSchemaDialect: https://json-schema.org/draft/2020-12/schema
info:
  title: ASTRA Domain API
  version: 1.0.0
  description: Candidate, review, reporting, catalog, audit, and administration contracts.
servers:
  - url: https://api.astra.example.org
security:
  - oidc: []
tags:
  - name: candidates
  - name: review
  - name: reports
  - name: admin
  - name: evidence
paths:
  /api/v1/dashboard/summary:
    get:
      operationId: getDashboardSummary
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates:
    get:
      operationId: listCandidates
      tags: [candidates]
      parameters:
        - {$ref: '#/components/parameters/Limit'}
        - {$ref: '#/components/parameters/After'}
        - {name: status, in: query, schema: {type: string}}
        - {name: survey, in: query, schema: {type: string}}
        - {name: match_tier, in: query, schema: {type: string, enum: [CONFIRMED, PROBABLE, AMBIGUOUS, NO_MATCH]}}
        - {name: min_score, in: query, schema: {type: number, minimum: 0, maximum: 1}}
        - {name: class, in: query, schema: {type: string}}
        - {name: sky_region, in: query, schema: {type: string, description: Versioned MOC or bounded circle/polygon expression}}
        - {name: from, in: query, schema: {type: string, format: date-time}}
        - {name: to, in: query, schema: {type: string, format: date-time}}
        - {name: sort, in: query, schema: {type: string, default: 'priority:desc,candidate_id:asc'}}
      responses:
        '200':
          description: Stable candidate page
          content:
            application/json:
              schema: {$ref: '#/components/schemas/CandidatePage'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates/{candidateId}:
    get:
      operationId: getCandidate
      tags: [candidates]
      parameters: [{$ref: '#/components/parameters/CandidateId'}]
      responses:
        '200':
          description: Current candidate and entity ETag
          headers:
            ETag: {schema: {type: string}, required: true}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Candidate'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates/{candidateId}/matches:
    get:
      operationId: listCandidateMatches
      tags: [evidence]
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/Limit'}, {$ref: '#/components/parameters/After'}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates/{candidateId}/lease:
    post:
      operationId: acquireCandidateLease
      tags: [review]
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    delete:
      operationId: releaseCandidateLease
      tags: [review]
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}]
      responses:
        '204': {description: Lease released}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates/{candidateId}/review-actions:
    post:
      operationId: createReviewAction
      tags: [review]
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/ReviewActionRequest'}
      responses:
        '201':
          description: Committed review action
          content:
            application/json:
              schema: {$ref: '#/components/schemas/ReviewActionResult'}
        '409':
          description: Stale evidence, entity conflict, or idempotency conflict
          content:
            application/problem+json:
              schema: {$ref: '#/components/schemas/Problem'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/candidates/{candidateId}/comments:
    post:
      operationId: addCandidateComment
      tags: [review]
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [body]
              properties:
                body: {type: string, minLength: 1, maxLength: 10000}
      responses:
        '201': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/review-queue:
    get:
      operationId: getReviewQueue
      tags: [review]
      parameters: [{$ref: '#/components/parameters/Limit'}, {$ref: '#/components/parameters/After'}, {name: assigned_to, in: query, schema: {type: string}}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/searches:
    get:
      operationId: listSavedSearches
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    post:
      operationId: createSavedSearch
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [name, filters, visibility]
              properties:
                name: {type: string, maxLength: 120}
                filters: {type: object, additionalProperties: true}
                visibility: {type: string, enum: [PRIVATE, TEAM]}
      responses:
        '201': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/searches/{savedSearchId}/run:
    get:
      operationId: runSavedSearch
      parameters:
        - {name: savedSearchId, in: path, required: true, schema: {type: string, format: uuid}}
        - {$ref: '#/components/parameters/Limit'}
        - {$ref: '#/components/parameters/After'}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/mast/search:
    post:
      operationId: searchMast
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [target, missions]
              properties:
                target: {type: string, description: Target name, TIC/KIC/EPIC ID, or ICRS coordinate}
                missions: {type: array, items: {type: string, enum: [TESS, KEPLER, K2]}, minItems: 1}
                cadence: {type: string}
                author: {type: string}
                exptime_seconds: {type: number, exclusiveMinimum: 0}
                sectors: {type: array, items: {type: integer, minimum: 1}}
                quarters: {type: array, items: {type: integer, minimum: 0}}
                campaigns: {type: array, items: {type: integer, minimum: 0}}
                product_types: {type: array, items: {type: string, enum: [LC, TPF, DV]}}
                limit: {type: integer, minimum: 1, maximum: 200, default: 50}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/mast/light-curves/download:
    post:
      operationId: downloadMastLightCurve
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [product_ids]
              properties:
                product_ids: {type: array, items: {type: string}, minItems: 1, maxItems: 100}
                cloud_preference: {type: string, enum: [AUTO, REQUIRED, MAST_ONLY], default: AUTO}
      responses:
        '202': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/transits/searches:
    get:
      operationId: listTransitSearches
      parameters: [{$ref: '#/components/parameters/Limit'}, {$ref: '#/components/parameters/After'}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    post:
      operationId: runTransitSearch
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [product_manifest_uri, method, period_min_days, period_max_days, duration_grid_days]
              properties:
                product_manifest_uri: {type: string, maxLength: 2048}
                method: {type: string, enum: [BLS, TLS, BOTH]}
                period_min_days: {type: number, exclusiveMinimum: 0}
                period_max_days: {type: number, exclusiveMinimum: 0}
                duration_grid_days: {type: array, items: {type: number, exclusiveMinimum: 0}, minItems: 1, maxItems: 20}
                flatten_window_cadences: {type: integer, minimum: 11, maximum: 10001}
                quality_bitmask: {type: string, default: default}
                photometry_source: {type: string, enum: [PDCSAP_FLUX, SAP_FLUX], default: PDCSAP_FLUX}
      responses:
        '202': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/transits/searches/{jobId}:
    get:
      operationId: getTransitSearchJob
      parameters:
        - {name: jobId, in: path, required: true, schema: {type: string, format: uuid}}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/transits/{candidateId}:
    get:
      operationId: getTransitCandidate
      parameters: [{$ref: '#/components/parameters/CandidateId'}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/transits/{candidateId}/vetting/centroid:
    post:
      operationId: runCentroidVetting
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [tpf_product_id, period_days, epoch_bjd_tdb, duration_hours, method]
              properties:
                tpf_product_id: {type: string}
                period_days: {type: number, exclusiveMinimum: 0}
                epoch_bjd_tdb: {type: number}
                duration_hours: {type: number, exclusiveMinimum: 0}
                method: {type: string, enum: [moments, quadratic]}
                aperture_mask: {type: string, enum: [pipeline, threshold, all, default], default: pipeline}
      responses:
        '202': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/transits/{candidateId}/registry-crossmatch:
    post:
      operationId: crossmatchExoplanetRegistries
      parameters: [{$ref: '#/components/parameters/CandidateId'}, {$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [period_days, epoch_bjd_tdb, tables]
              properties:
                period_days: {type: number, exclusiveMinimum: 0}
                epoch_bjd_tdb: {type: number}
                tables: {type: array, items: {type: string, enum: [CONFIRMED_PLANETS, TOI, KOI, TESS_EB]}, minItems: 1}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/reports:
    get:
      operationId: listReports
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/Limit'}, {$ref: '#/components/parameters/After'}, {name: status, in: query, schema: {type: string}}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    post:
      operationId: createReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [candidate_id, assertion_version, evidence_hash]
              properties:
                candidate_id: {type: string, format: uuid}
                assertion_version: {type: integer, minimum: 1}
                evidence_hash: {type: string, pattern: '^[0-9a-f]{64}$'}
      responses:
        '201': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/reports/{reportId}:
    get:
      operationId: getReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/ReportId'}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    patch:
      operationId: updateReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/ReportId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [fields, change_reason]
              properties:
                fields: {type: object, additionalProperties: true}
                change_reason: {type: string, minLength: 10, maxLength: 2000}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/reports/{reportId}/sign-off:
    post:
      operationId: signOffReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/ReportId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [package_sha256, evidence_hash, statement]
              properties:
                package_sha256: {type: string, pattern: '^[0-9a-f]{64}$'}
                evidence_hash: {type: string, pattern: '^[0-9a-f]{64}$'}
                statement: {type: string, minLength: 10, maxLength: 2000}
      responses:
        '201': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/reports/{reportId}/export:
    post:
      operationId: exportReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/ReportId'}, {$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [format]
              properties:
                format: {type: string, enum: [JSON, VOEVENT, PDF]}
      responses:
        '202': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/reports/{reportId}/submit:
    post:
      operationId: submitReport
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/ReportId'}, {$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [package_sha256, approval_statement]
              properties:
                package_sha256: {type: string, pattern: '^[0-9a-f]{64}$'}
                approval_statement: {type: string, minLength: 10}
      responses:
        '202': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/catalog/query:
    post:
      operationId: queryCatalogExplorer
      tags: [evidence]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [source_id, ra_icrs_deg, dec_icrs_deg, radius_arcsec]
              properties:
                source_id: {type: string, enum: [gaia, twomass, allwise, sdss, desi_legacy, ps1, simbad, ned]}
                ra_icrs_deg: {type: number, minimum: 0, exclusiveMaximum: 360}
                dec_icrs_deg: {type: number, minimum: -90, maximum: 90}
                radius_arcsec: {type: number, exclusiveMinimum: 0, maximum: 300}
                release: {type: string}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/naming/check:
    post:
      operationId: checkDesignation
      tags: [reports]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [candidate_id, internal_designation]
              properties:
                candidate_id: {type: string, format: uuid}
                internal_designation: {type: string, pattern: '^ASTRA-[0-9]{4}-[0-9]{6}$'}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/audit-events:
    get:
      operationId: searchAuditEvents
      tags: [evidence]
      parameters: [{$ref: '#/components/parameters/Limit'}, {$ref: '#/components/parameters/After'}, {name: entity_id, in: query, schema: {type: string}}, {name: actor, in: query, schema: {type: string}}, {name: action, in: query, schema: {type: string}}, {name: evidence_hash, in: query, schema: {type: string}}]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/admin/config:
    get:
      operationId: getAdminConfig
      tags: [admin]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    put:
      operationId: updateAdminConfig
      tags: [admin]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/ConfigUpdate'}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/admin/models:
    get:
      operationId: listModelPointers
      tags: [admin]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    post:
      operationId: promoteModelPointer
      tags: [admin]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/ModelPromotion'}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/admin/data-sources:
    get:
      operationId: listDataSources
      tags: [admin]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    patch:
      operationId: updateDataSources
      tags: [admin]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/IfMatch'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [source_id, changes, change_reason]
              properties:
                source_id: {type: string}
                changes: {type: object, additionalProperties: true}
                change_reason: {type: string, minLength: 10}
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/admin/users:
    get:
      operationId: listRoleGrants
      tags: [admin]
      responses:
        '200': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
    post:
      operationId: createRoleGrant
      tags: [admin]
      parameters: [{$ref: '#/components/parameters/IdempotencyKey'}, {$ref: '#/components/parameters/CsrfToken'}]
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [subject, role, change_reason]
              properties:
                subject: {type: string}
                role: {type: string, enum: [operator, reviewer, pi_admin, reader]}
                science_programs: {type: array, items: {type: string}}
                change_reason: {type: string, minLength: 10}
      responses:
        '201': {$ref: '#/components/responses/JsonSuccess'}
        default: {$ref: '#/components/responses/Problem'}
  /api/v1/events:
    get:
      operationId: streamAuthorizedEvents
      parameters:
        - {name: Last-Event-ID, in: header, schema: {type: string}}
        - {name: event_type, in: query, schema: {type: string}}
      responses:
        '200':
          description: Role-filtered SSE stream
          content:
            text/event-stream:
              schema: {type: string}
        default: {$ref: '#/components/responses/Problem'}
components:
  securitySchemes:
    oidc:
      type: openIdConnect
      openIdConnectUrl: https://identity.example.org/.well-known/openid-configuration
  parameters:
    CandidateId: {name: candidateId, in: path, required: true, schema: {type: string, format: uuid}}
    ReportId: {name: reportId, in: path, required: true, schema: {type: string, format: uuid}}
    Limit: {name: limit, in: query, schema: {type: integer, minimum: 1, maximum: 200, default: 50}}
    After: {name: after, in: query, schema: {type: string, maxLength: 2048}}
    IdempotencyKey: {name: Idempotency-Key, in: header, required: true, schema: {type: string, minLength: 16, maxLength: 128}}
    IfMatch: {name: If-Match, in: header, required: true, schema: {type: string}}
    CsrfToken: {name: X-CSRF-Token, in: header, required: true, schema: {type: string}}
  responses:
    JsonSuccess:
      description: Successful JSON response; operation-specific envelope contains data, meta, and optional page.next_cursor
      content:
        application/json:
          schema: {type: object, additionalProperties: true}
    Problem:
      description: Error response including 400, 401, 403, 404, 409, 413, 422, 429, 500, or 503 as appropriate
      content:
        application/problem+json:
          schema: {$ref: '#/components/schemas/Problem'}
  schemas:
    Problem:
      type: object
      required: [type, title, status, instance, code, trace_id]
      properties:
        type: {type: string, format: uri}
        title: {type: string}
        status: {type: integer}
        detail: {type: string}
        instance: {type: string}
        code: {type: string}
        trace_id: {type: string}
        current_version: {type: integer}
        current_evidence_hash: {type: string}
        current_state: {type: string}
    Candidate:
      type: object
      required: [candidate_id, object_id, assertion_version, status, evidence_hash, evidence_complete, review]
      properties:
        candidate_id: {type: string, format: uuid}
        object_id: {type: string, format: uuid}
        assertion_version: {type: integer}
        status: {type: string}
        evidence_hash: {type: string, pattern: '^[0-9a-f]{64}$'}
        evidence_complete: {type: boolean}
        review: {type: object, additionalProperties: true}
    CandidatePage:
      type: object
      required: [data, page]
      properties:
        data: {type: array, items: {$ref: '#/components/schemas/Candidate'}}
        page:
          type: object
          properties:
            next_cursor: {type: [string, 'null']}
            limit: {type: integer}
            filter_hash: {type: string}
    ReviewActionRequest:
      type: object
      required: [action, rationale, entity_version, evidence_hash]
      properties:
        action: {type: string, enum: [CONFIRM_UNIDENTIFIED, REJECT, RECLASSIFY, REQUEST_FOLLOWUP]}
        rationale: {type: string, minLength: 10, maxLength: 10000}
        entity_version: {type: integer, minimum: 1}
        evidence_hash: {type: string, pattern: '^[0-9a-f]{64}$'}
        provisional_class: {type: string}
        followup_request: {type: object, additionalProperties: true}
    ReviewActionResult:
      type: object
      required: [action_id, candidate_id, state, entity_version, evidence_hash, audit_event_id]
      properties:
        action_id: {type: string, format: uuid}
        candidate_id: {type: string, format: uuid}
        state: {type: string}
        entity_version: {type: integer}
        evidence_hash: {type: string}
        audit_event_id: {type: string, format: uuid}
    ConfigUpdate:
      type: object
      required: [expected_revision, change_reason, changes]
      properties:
        expected_revision: {type: integer, minimum: 1}
        change_reason: {type: string, minLength: 10}
        changes:
          type: object
          properties:
            human_gate_enabled: {type: boolean}
            known_auto_close_threshold: {type: number, minimum: 0.99, maximum: 1}
            unidentified_known_probability_max: {type: number, minimum: 0, maximum: 0.2}
            coverage_utility_min: {type: number, minimum: 0, maximum: 1}
            required_catalogs: {type: array, items: {type: string}}
    ModelPromotion:
      type: object
      required: [model_name, model_version, artifact_sha256, target_stage, change_reason]
      properties:
        model_name: {type: string}
        model_version: {type: string}
        artifact_sha256: {type: string, pattern: '^[0-9a-f]{64}$'}
        target_stage: {type: string, enum: [SHADOW, CANARY, APPROVED, RETIRED]}
        change_reason: {type: string, minLength: 10}
```

## 5.4 Asynchronous topics and schemas

All topics use Avro unless marked JSON, `content_type=application/avro`, Schema Registry subjects named `<topic>-value`, and the common envelope from §4.1. Partition keys preserve per-object ordering; different objects may process in parallel. Retention is an operational default, not the archival retention policy.

| Topic | Key and payload | Producer → consumers | Delivery, retention, and ordering |
|---|---|---|---|
| `astra.ingest.raw.v1` | `source_product_id` → `RawProductRef` | Adapters → normalizer/quarantine | At least once, 30 d hot; source order per native cursor |
| `astra.alert.normalized.v1` | `source_product_id` → `NormalizedAlert` | Normalizer → science consumers | At least once, 14 d hot; schema fingerprint required |
| `astra.exposure.ready.v1` | `exposure_id` → `ExposureManifest` | Manifest service → Argo/differencing | 30 d; published only when complete |
| `astra.detection.created.v1` | `object_id` → `Detection` | Extraction → association/lake | 14 d; per-object detection order |
| `astra.mast.product.ready.v1` | `target_id` → `MastProductManifest` | MAST adapter → Lightkurve/BLS/TLS | 30 d; independent MAST partitions and quotas |
| `astra.transit.detected.v1` | `candidate_id` → `TransitCandidate` | BLS/TLS → vetting | 30 d; period+epoch+evidence hash mandatory |
| `astra.transit.vetted.v1` | `candidate_id` → `TransitVettingResult` | Vetting → registry cross-match/triage | 30 d; hard-gate and model versions mandatory |
| `astra.transit.registry.completed.v1` | `candidate_id` → `ExoplanetRegistryResult` | Registry adapter → triage/audit | 90 d; includes archive and TESS-EB terminal states |
| `astra.candidate.asserted.v1` | `candidate_id` → `CandidateAssertion` | Association → cross-match/scoring | 30 d; new assertion per evidence hash |
| `astra.crossmatch.completed.v1` | `candidate_id` → `CrossMatchResult` | Cross-match → scoring/triage | 14 d; incomplete states included |
| `astra.anomaly.scored.v1` | `candidate_id` → `ModelScoreSet` | Inference → triage/feature store | 14 d; model hash mandatory |
| `astra.triage.state.changed.v1` | `candidate_id` → `TriageStateChange` | Outbox relay → BFF/SSE/audit | 7 d; database outbox preserves commit order per entity |
| `astra.review.decided.v1` | `candidate_id` → `ReviewDecision` | Review outbox → reporting/audit | 90 d; no SSE-only authority |
| `astra.followup.requested.v1` | `candidate_id` → `FollowUpRequest` | Review → observatory adapters | 30 d; idempotency key and approval scope |
| `astra.discovery.reported.v1` | `report_id` → `ReportReceipt` | Reporting → audit/web | Permanent report in WORM; 90 d topic |
| `astra.audit.event.v1` | `entity_id` → `AuditEvent` | Outbox relay → WORM/verification | 365 d hot; immutable archive permanent per policy |
| `astra.ingest.quarantine.v1` | `source_product_id` → sanitized `QuarantineRecord` | Any adapter → operator console | 90 d; raw payload separately access-controlled |
| `astra.pipeline.deadletter.v1` | original key → `DeadLetterContext` | Any consumer → operator console | 90 d; replay requires new run ID and approval |

SSE events are projections only. A browser reconnect uses `Last-Event-ID`; if the cursor has expired or role scope changed, the BFF returns a fresh snapshot plus `resync_required`. A missed SSE event never loses a review decision because PostgreSQL and the outbox are authoritative.

## 5.5 MAST and transit job semantics

Downloads, BLS/TLS, and centroid analysis return `202 Accepted` with `job_id`, `status`, `idempotency_key`, `submitted_evidence_hash`, `links.self`, and `links.events`. The job record persists the exact request, product versions, worker image, resource quota, and retry count. Clients poll at 2, 5, 10, then 30 seconds or consume the authorized SSE channel; they do not hold a request open for the full computation.

```json
{
  "job_id": "019b2200-a7b2-7a11-9f4e-c05b26d3c991",
  "job_type": "TRANSIT_SEARCH",
  "status": "QUEUED",
  "idempotency_key": "0acbbd6c-9b5c-4c8a-b70c-cedcb2f4ad31",
  "submitted_evidence_hash": "d30c2dd5ea20f42d1fa0ca5b30e69a28de65b24f6a70220a0b47662b0af06bbfc2",
  "links": {
    "self": "/api/v1/transits/searches/019b2200-a7b2-7a11-9f4e-c05b26d3c991",
    "events": "/api/v1/events?event_type=transit.job.changed"
  }
}
```

Completion persists products before setting `SUCCEEDED`. A worker crash retries from the last product checkpoint using the same idempotency key. A new parameter grid creates a new assertion; it never overwrites earlier BLS/TLS outputs.

# 6. Model choices and scientific learning design

## 6.1 Score semantics are separate

| Output | Meaning | Calibration and permitted use |
|---|---|---|
| `real_probability` | Probability that a detection is astrophysical rather than detector/subtraction artifact | Temperature-calibrated ConvNeXt ensemble on matched validation domain; artifact gate |
| `known_object_probability` | Posterior that an identity hypothesis is already known | Bayesian cross-match with isotonic calibration on held-out counterpart truth; known closure/unidentified rule |
| `anomaly_score` | Relative departure from the reference population in a declared survey/filter/domain | Empirical CDF normalization; ranking only, never a discovery probability |
| `ood_score` | Distance from model training support | Energy/Mahalanobis/flow diagnostics; abstention and drift monitoring |
| `class_probabilities` | Provisional hierarchical class distribution conditional on model support | Temperature scaling and conformal sets; reviewer aid only |
| `priority` | Expected review utility under current policy and capacity | Validated by recall at fixed review budget; queue ordering only |

## 6.2 Specific architectures

| Task | Architecture and input | Output and justification |
|---|---|---|
| Real/bogus and artifact morphology | **ConvNeXt-Tiny**, five-member deep ensemble; 128×128 cutouts with six channels: asinh science, reference, difference, variance, mask, and S/N. A 32-feature metadata MLP joins before the classifier head | Multi-task `real_probability`, artifact subclasses (cosmic ray, bad column/pixel, satellite trail, diffraction spike, ghost, persistence, detector edge, subtraction ringing, saturation, blend), and point/extended/streak morphology. CNN retains local detector signatures and trains efficiently |
| Extended/host morphology | Shared ConvNeXt backbone with a Feature Pyramid Network head; segmentation and Kron/ellipse measurements supplied as features | Nuclear/off-nuclear, hostless, low-surface-brightness and blend features. Classical measurements remain visible so a morphology embedding cannot override contrary evidence silently |
| Light-curve classification | **Astromer-style Transformer**, 4 encoder layers, `d_model=256`, 8 heads, learned band embedding, time/uncertainty encoding, missing-epoch mask, maximum 512 epochs with deterministic resampling | Hierarchical `SN-like`, `AGN-like`, `TDE-like`, `microlensing`, `variable-star`, `moving-object`, `extended-unknown`, `UNKNOWN`; irregular cadence and upper limits are native inputs |
| Classical anomaly baseline | **Isolation Forest**, 500 trees, 128 engineered features including colors, amplitude, slope, rise/fall ratios, variability, host offset, morphology, astrometric residuals and quality flags | Fast, inspectable baseline and fallback when learned models are unavailable; no image leakage |
| Learned light-curve anomaly | Masked Transformer autoencoder using the same encoder; reconstruct randomly masked flux/error/upper-limit tokens | Reconstruction NLL and 128-D embedding; detects unusual temporal behavior without requiring every rare class as a label |
| Embedding density anomaly | **RealNVP**, 8 affine coupling blocks with 4-layer 256-unit residual MLPs, on standardized embeddings | NLL and empirical percentile for open-set novelty; flows provide a trainable density estimate rather than a nearest-neighbor heuristic |
| Score stacking | Regularized logistic/gradient-boosted stacker using IF percentile, autoencoder NLL, flow NLL, OOD energy and quality features | A single ranking score with per-survey calibrator; stacker cannot override hard evidence-completeness or artifact rules |
| Cross-match | Bayesian many-way likelihood-ratio model from §3.7 | Calibrated identity/host/mover posteriors with explicit chance alignment and coverage; avoids “nearest equals known” |

## 6.3 Training data, labels, and splitting

1. **Image data:** Roman simulation and commissioning products, ZTF alert triplets, available Rubin simulations/data products, HST/JWST/PS1/DESI archival images, and ASTRA difference products. Preserve detector/filter/reference version domains.
2. **Injected truth:** inject point sources, Sérsic profiles, hostless and nuclear/off-nuclear transients, cosmic rays, satellite trails, moving/trailed objects, low-surface-brightness sources and subtraction artifacts into real science/reference pairs **before** differencing. Use an independent injection implementation for final validation.
3. **Light curves:** ZTF/Rubin/Gaia histories, public transient classifications, synthetic SN/AGN/TDE/microlensing/mover models, forced photometry and realistic cadence/season gaps. Keep upper limits and missing epochs as distinct tokens.
4. **Labels:** three-state `REAL`, `ARTIFACT`, `UNCERTAIN`; artifact subclass; morphology; hierarchical science class; counterpart hypothesis. `UNCERTAIN` is excluded from hard-class loss and used for review, not forced into `UNKNOWN` truth.
5. **Human labels:** dual independent astronomer labeling on a stratified set, adjudication for disagreement, labeler ID and guideline version retained. Model-assisted prelabels require measured reviewer agreement monitoring.
6. **Splits:** group by astrophysical object and nearby sky region, then split by time and survey. All epochs, augmentations, nearby cutouts, shared-reference products and near-duplicate simulations of one object remain in one partition. Keep one survey and selected rare classes entirely held out for open-set tests.
7. **Class imbalance:** report natural-prevalence evaluation separately from balanced training batches. Never report accuracy on an artificially balanced test set as operational performance.

## 6.4 Losses, optimization, and uncertainty

| Component | Loss and initial training policy |
|---|---|
| Real/artifact | Multi-task focal binary cross-entropy, $\gamma=2$, class weights estimated from effective counts; artifact subclass cross-entropy with 0.05 label smoothing; total loss weights `1.0 reality + 0.5 artifact + 0.25 morphology` |
| Light-curve classifier | Hierarchical cross-entropy with parent/child consistency penalty, 0.05 label smoothing; AdamW, cosine schedule, early stop on held-out PR-AUC |
| Masked autoencoder | Mask 40% of valid epochs; Huber loss on noise-normalized flux with $\delta=3$; separate mask for detection, upper limit and unavailable tokens |
| RealNVP | Standardized embedding negative log-likelihood with early stop on held-out NLL; clip extreme norm and flag as OOD rather than silently accepting |
| Calibration | Temperature scaling per model and broad survey domain; isotonic regression for known-object posterior when enough truth exists; otherwise Platt scaling with confidence intervals |

**Uncertainty:** five independently seeded ConvNeXt models; predictive mean and ensemble variance; temperature-scaled light-curve classifier; split-conformal 90% class sets by broad SNR/filter strata. Default abstention occurs when maximum class probability <0.60, conformal set contains >3 labels, `P(real)` ensemble standard deviation >0.10, or OOD exceeds the 99th percentile of validation. Abstention yields `UNKNOWN` plus an explanation, never a forced best guess.

## 6.5 Avoiding catalog bias and automation bias

- A source absent from a catalog is **unlabeled**, not a negative or anomaly truth label. Use positive-unlabeled evaluation and coverage-conditioned likelihoods.
- Separate catalog completeness from scientific novelty. Model local footprint/depth first; train anomaly models on detections after coverage filtering, not on raw “matched versus unmatched” labels.
- Include injected sources across the full magnitude/morphology/cadence domain, including known-looking and deliberately ordinary injections, so the model does not equate rarity with low flux.
- Hold out entire known classes and one survey for open-set tests. Test whether known-but-rare phenomena are rejected merely because training catalogs lacked them.
- Deduplicate catalog-derived features by provenance so SDSS/DESI/PS1 or NED/SIMBAD repetitions cannot dominate embeddings.
- Reserve random review and auto-reject audits. Estimate false negatives from sampled rejected candidates, not only from human-escalated labels.
- Report performance by SNR, magnitude, filter, detector, host brightness/offset, extendedness, crowding, Galactic latitude, reference version and data-quality slice. Underpowered slices are marked `INSUFFICIENT_EVIDENCE`.
- Reviewer UI shows score explanations and raw evidence before model suggestions by default; a configurable blind-review mode hides class suggestions for validation samples.

## 6.6 Model evaluation outputs

Every candidate model release shall publish: per-class confusion matrices at declared thresholds; false-positive and false-negative rates with 95% Wilson or bootstrap intervals; PR and ROC curves; recall at 1%, 5%, and 10% review capacity; precision/recall versus threshold; reliability diagrams, Brier score and expected calibration error; conformal coverage/set size; OOD detection curves; and sliced metrics. PR-AUC is primary for imbalanced ranking. ROC-AUC alone is not an acceptance metric.

## 6.7 Exoplanet vetting classifier

**Architecture.** Use a five-member `TransitFormer` ensemble: four 1D Transformer encoder layers, `d_model=128`, four attention heads, over 512 phase bins. Channels are normalized flux, flux uncertainty, BLS/TLS model, model residual, odd/even indicator, quality-mask fraction, and normalized centroid offset. A 48-feature MLP receives period, epoch, duration, depth/SNR, SDE, secondary eclipse, odd/even, centroid, rolling-band, contamination, stellar color/temperature/radius where reliable, cadence and sector statistics. The joint head outputs `PLANET_CANDIDATE`, `ECLIPSING_BINARY`, `BACKGROUND_EB`, `STELLAR_VARIABILITY`, and `INSTRUMENTAL`. Hard physical/registry rules remain outside the network and can reject a high-scoring candidate.

**Training data and labels.** Use Kepler/K2 confirmed planets and KOI dispositions, TESS confirmed planets and TOI/community dispositions, TESS-EB and other EB/background-EB examples, stellar-variable sets, instrumental false alarms, and injected transits in real light curves. Every example links to the exact product and disposition date. Split by target/system before splitting by sector, quarter, campaign, or time; all candidates for one system remain in one partition. Include a Kepler-to-TESS transfer test and leave-one-sector/campaign-out tests.

**Injections.** Inject limb-darkened transit models into real TESS/Kepler/K2 SAP and PDCSAP light curves before flattening, with periods 0.5–500 days, depths 50–50,000 ppm, durations 0.04–0.5 days, impact parameters 0–1.2, 1–20 visible transits, and realistic noise/cadence. Include single/double transit and contaminated/background-EB cases. Final recovery uses an independent injection implementation and known-planet recovery on a disjoint Kepler field.

**Loss and uncertainty.** Class-weighted focal cross-entropy (`γ=1.5`) plus auxiliary binary losses for odd/even, secondary, centroid and instrumental flags (`1.0 class + 0.25 each auxiliary`). Temperature-scale per mission/cadence, report five-member variance, and produce 90% split-conformal sets. `INCOMPLETE_EVIDENCE` is mandatory when TPF or a required registry is unavailable; it is not an instrumental class.

**Evaluation and bias control.** Publish the five-class confusion matrix, per-class FPR/FNR, PR curves, calibration, recall at fixed daily review capacity, and recovery efficiency by period/depth/duration/cadence/contamination. Known planets/EBs are not a complete truth set: unmatched signals remain unlabeled until adjudicated. Do not train “known catalog versus unmatched” as a planet classifier. Include ordinary variable stars, systematic false positives near momentum dumps, duplicate TOIs, and ordinary injected transits to prevent novelty bias.

# 7. MLOps, platform CI/CD, and observability

## 7.1 Versioned supply chain

| Concern | Required implementation |
|---|---|
| Science data versions | LakeFS commit IDs over raw products, references, features and injection manifests; Iceberg snapshots for tables; DVC for small curated label sets and notebooks |
| Experiment tracking | MLflow tracking server with run parameters, data commits, seeds, environment, metrics, confusion matrices, calibration plots and reviewer approval |
| Model registry | MLflow stages `DEV → SHADOW → CANARY → APPROVED → RETIRED`; ASTRA science approval is a separate signed record |
| Feature store | Feast with Parquet/Iceberg offline store and Redis online store; feature-view version is included in every score manifest |
| Artifact format | Safetensors/ONNX where supported; no arbitrary pickle. SHA-256, Sigstore signature, SBOM and model card required |
| Containers | OCI images with pinned base digest, lockfiles, non-root user, read-only root filesystem, SBOM and cosign signature |
| Configuration | Git-reviewed, versioned policy bundles; “latest” pointers are forbidden in replay manifests |
| Secrets | Vault or cloud KMS-backed secret store; short-lived workload identity; no secrets in images, feature stores, logs, or MLflow |

## 7.2 Training and promotion workflow

1. A training run references exact LakeFS/DVC commits, feature-view version, code commit, container digest, hardware and seeds.
2. CI checks schema, label leakage, object/time/sky split integrity, offline/online feature parity, injection coverage and reproducibility on a small golden dataset.
3. Independent evaluation produces the §6.6 bundle and compares against the current approved model on identical frozen tests.
4. `SHADOW` receives production features without influencing triage. Minimum 14 days and one representative observing/cadence cycle; compare scores, abstention, latency and sampled reviewer outcomes.
5. `CANARY` influences 5% of eligible candidates with automatic rollback. No autonomous external report is enabled by a canary alone.
6. Astronomer and ML approvers sign the same model/data/evaluation hashes before `APPROVED`.
7. Rollback moves the serving pointer to the prior approved signed bundle and emits an audit event. Historical scores remain attributed to their original model.

## 7.3 CI/CD pipelines

| Pipeline | Required checks and deployment |
|---|---|
| Python/science | Ruff, mypy, pytest, Avro/JSON contract tests, Astropy/photutils golden cases, numerical tolerance tests, dependency/SAST/container scans, SBOM/signing |
| API/services | OpenAPI validation, Prism/mock contract tests, PostgreSQL migration tests, concurrency/fault injection, authorization matrix, load tests |
| Frontend | TypeScript strict, ESLint, unit/component tests, Playwright E2E, axe-core, visual regression, bundle-budget check, dependency audit, preview deployment |
| Infrastructure | Terraform fmt/validate, Helm lint, kubeconform, OPA/Conftest, NetworkPolicy tests, restore drill manifest validation |
| Model | Data/schema/leakage checks, training smoke run, frozen evaluation, fairness/science slices, artifact signing, registry approval gate |
| Deployment | Argo CD progressive rollout, database expand/migrate/contract discipline, readiness checks, automatic rollback on SLO burn |

Frontend preview environments receive synthetic candidates only. Production secrets and live registry credentials are unavailable to CI preview deployments. Browser traces, Web Vitals, JS errors, API errors and release SHA are correlated through OpenTelemetry without recording sensitive comments or reviewer identities in public telemetry.

## 7.4 Monitoring and initial SLOs

All values are proposed operating gates to be recalibrated after the pilot.

| Service/SLI | Target and alert |
|---|---|
| Complete-input-to-triage freshness | P95 <5 min for alert products; P95 <15 min for full SCA differencing, excluding declared upstream archive delay |
| Candidate list API | P95 <1 s, P99 <2 s at agreed query set; error rate <0.1%/5 min |
| Review mutation API | P99 <500 ms excluding external registry; zero unauthorized transitions |
| SSE | 95% of committed state updates delivered <2 s; expired cursors force explicit resync |
| Ingestion | No acknowledged raw-product loss; lag warning 60 s/critical 5 min for streaming sources; DLQ >0 for 10 min pages operator |
| Audit | 100% decisions have complete manifests; chain verification daily; any mismatch is severity 1 |
| Catalog freshness | Per-source SLA; stale NED/SIMBAD/MPC snapshot blocks affected novelty decision |
| Model inference | P95 <250 ms metadata-only and <1.5 s batch cutout inference; OOM/abstention rates monitored separately |
| Recovery | Metadata RPO ≤5 min, service RTO ≤60 min; quarterly restore/failover evidence |
| Frontend | LCP <2.5 s P75, INP <200 ms P75, CLS <0.1; initial route JS ≤350 KiB gzip excluding lazy sky/chart workers |
| Accessibility | No critical/serious axe violations; manual keyboard/screen-reader review required for every release candidate |

Prometheus metrics include Kafka lag, adapter requests/retries by bounded labels, manifest wait time, image-processing failures, cross-match coverage states, model version/abstention/OOD, queue depth/age, lease conflicts, audit failures, export/report states, and object-store capacity. Grafana dashboards link to traces and runbooks. High-cardinality raw IDs stay in traces/logs, not metric labels.

## 7.5 Drift and cost controls

- **Input drift:** PSI warning >0.20 and critical >0.30 on predeclared features; embedding MMD/permutation test `p<0.01`; detector/filter/reference-specific monitors. These are initial triage thresholds, not universal statistical cutoffs.
- **Output drift:** score/OOD/abstention distributions and match-tier rates compared by survey and reference version. Sudden match-rate shifts may indicate catalog or WCS failure, not astrophysical change.
- **Delayed performance:** recalibrate only after enough adjudicated labels; freeze test sets and track reviewer disagreement separately.
- **Compute:** KEDA/HPA autoscaling, GPU scale-to-zero for batch inference, spot/preemptible nodes only for checkpointed stateless work, dedicated low-latency serving capacity.
- **Storage:** lifecycle raw/intermediate products by science policy; deduplicate by content hash; compress Parquet with Zstandard; keep WORM audit/report packages outside aggressive expiry.
- **Network:** local catalog mirrors, batch TAP jobs, response caching, image range reads and egress budgets. Backfills have explicit CPU/GPU/network/dollar quotas and cannot starve prompt processing.
- **Budget guardrails:** per-source and per-workflow cost allocation, daily anomaly budget alerts at 50/80/100%, and automatic pause of discretionary reprocessing at 100%.

## 7.6 MAST scale isolation

The initial exoplanet load-test profile is **100,000 target-sector jobs/day sustained** plus a **one-million-target backfill** with a separate queue and quota; these are proposed engineering benchmarks, not claimed MAST production rates. MAST workers use independent Kafka consumer groups, Argo priority classes, CPU/memory budgets, object-store prefixes, and concurrency limits. The acceptance test passes only if this workload does not degrade prompt-alert freshness or review API SLOs. Public S3 range reads are used in `us-east-1`; other deployments use content-addressed MAST download caches and exponential backoff.

# 8. Validation and testing

## 8.1 Test architecture

| Level | Required coverage and tooling |
|---|---|
| Unit | Pytest for WCS/time/photometry, epoch propagation, likelihood ratios, coverage logic, BLS/TLS parameter extraction, odd/even and centroid statistics, policy state transitions; property-based tests with Hypothesis |
| Golden science | Frozen Roman/ZTF image pairs, injected references, TESS/Kepler LC/TPF fixtures, known BLS/TLS signals, NaN/quality/upper-limit cases; numerical tolerances declared per architecture |
| Adapter contracts | Recorded sanitized MAST/IRSA/TAP/Kafka fixtures; schema fingerprint, retry, quota, checkpoint, cloud fallback, auth failure and partial-manifest tests. Live provider smoke tests run separately from CI |
| API/integration | Testcontainers for PostgreSQL/Kafka/Redis/ClickHouse/Schema Registry; OpenAPI/Avro compatibility, RBAC matrix, CSRF, idempotency, ETag, cursor stability and outbox ordering |
| End-to-end | Simulated Roman alert → review, MAST target → BLS/TLS → vetting → review, report → export, and fake-registry submission/reconciliation |
| Concurrency/fault | Duplicate/out-of-order events, broker rebalance, DB failover, worker kill, S3 timeout, catalog/MPC/Exoplanet Archive outage, reviewer lease race, stale offline bundle, ambiguous registry timeout |
| Performance | 10,000 alerts/s for 60 min, 1.5× modeled image peak for 24 h, 100,000 target-sector jobs/day plus one-million-target MAST backfill without alert-SLO degradation |
| Security | SAST/SCA/DAST, malicious FITS/ASDF/Avro/tar files, SSRF, XSS/CSRF, session theft, role escalation, model deserialization, upload traversal, audit tampering |
| UI/accessibility | Playwright Chromium/Firefox/WebKit, axe-core, keyboard-only and screen-reader manual scripts, responsive/dark-mode visual regression |

## 8.2 Injection–recovery design

### Imaging and transient matrix

| Axis | Required levels |
|---|---|
| Brightness | $\Delta m=-2,-1,0,+1,+2$ relative to local 5σ limit; S/N bins 3–5, 5–7, 7–10, 10–20, >20 |
| Morphology | Point, exponential, de Vaucouleurs, low surface brightness, blended, trailed, extended hostless |
| Host | None, faint, bright, crowded; nuclear offset 0, 0.5, 1, 2 $R_e$; strong host gradient |
| Cadence | Same-night/hourly, 1 d, 5 d, 30 d, seasonal gaps; one, two, and ≥3 independent detections |
| Instrument | Every Roman detector/filter, center/edge/gap, saturation/persistence/cosmic rays, reference epoch and template contamination variants |
| Astrometry/motion | Stationary, high proper motion, long epoch baseline, near-pole, MPC-known mover, uncataloged mover |
| Coverage | Full, outside footprint, masked, shallow, stale, duplicate releases, correlated catalog evidence |

Use a space-filling pairwise design for the broad matrix and at least 1,000 injections for each predeclared core acceptance cell. Report efficiency curves with 95% intervals rather than a single recall number. Final validation uses an independent injector and truth set not used for training or threshold tuning.

### Exoplanet matrix

- Periods 0.5, 1, 3, 10, 30, 100, 500 days; depths 50, 100, 250, 500, 1,000, 5,000, 50,000 ppm; durations 0.04, 0.08, 0.15, 0.30, 0.50 days.
- Impact parameters 0, 0.5, 0.9, 1.2; 1, 2, 3, 5, 10, 20 visible transits; short/long/fast cadence and realistic sector gaps.
- No neighbor, diluted target, background EB, on-target EB, stellar variability, momentum dumps, scattered light, missing TPF and multiple mission authors.
- Inject into real SAP and PDCSAP products before preprocessing. Recover known planets on a held-out Kepler field and known TESS systems without using their labels to tune thresholds.

## 8.3 Predeclared acceptance gates

These are proposed release gates, not measured achievements or external mission requirements.

| Area | Gate |
|---|---|
| Ingestion | 1.5× design peak for 24 h with zero acknowledged-input loss; duplicates produce zero duplicate committed effects per idempotency key |
| Coverage | 100% of scored candidates have terminal outcomes for every required catalog and Solar-system/registry screen; failures cannot increase novelty confidence |
| Point-source recovery | In clean declared S/N ≥10 domain, recall ≥0.95 and 95% lower bound ≥0.90; publish all other domain curves without hiding underperforming slices |
| Artifact model | At the selected real/bogus threshold, precision ≥0.98 and per-class metrics for every artifact class with ≥200 examples; smaller slices marked underpowered |
| Known closure | Zero false known closures in ≥30,000 independent truth cases; any error blocks autonomous closure pending root-cause review |
| Calibration | ECE ≤0.03 for identity and real probabilities; 90% conformal class coverage within its predeclared 95% interval |
| Transit recovery | In declared ≥3-transit, depth ≥500 ppm, 0.5–30 d domain, BLS recovery ≥0.90; publish period/depth/duration-specific TLS and vetting recovery |
| Transit vetting | Background-EB rejection precision ≥0.95 at candidate gate; five-class FNR ≤0.15 for each slice with ≥200 examples; missing TPF yields 0 automatic centroid passes |
| Registry safety | Zero new-discovery labels for Confirmed/Probable known planets or EBs; all TOI/KOI aliases marked rediscovery when matched |
| MAST isolation | Sustained MAST load/backfill causes no breach of prompt-alert or review API SLOs |
| Review concurrency | 100 competing mutations on one entity produce zero lost updates; 100% stale/offline decisions rejected or sent to re-review |
| Reproducibility | Complete replay for 100% externally reported candidates and ≥100 ordinary candidates; all meet declared bitwise/tolerance criteria |
| Reporting | Zero submissions without current approval; 100% have receipt or explicit `UNKNOWN`; timeout tests create zero blind duplicates |
| UI | Candidate list P95 <1 s and review mutation P99 <500 ms at design load; no silent action failure; spinner and success/error/info toast for every async action |
| Recovery | Demonstrated metadata RPO ≤5 min and service RTO ≤60 min while ingestion continues |

## 8.4 Catalog-completeness and stress tests

Test outside-footprint, shallow/masked, stale snapshot, duplicated releases, same underlying pixels in multiple catalogs, many-to-one matches, high proper motion, near-pole coordinates, extended hosts, transient-in-template, crowded deblends, stale or covariance-free ephemerides, and complete provider outages. Exoplanet tests additionally include archive table changes, alias changes, TOI versus confirmed-planet status transitions, TESS-EB period harmonics, TIC position errors, background EB within 60 arcsec, and ExoFOP duplicate filename/data-tag responses. Expected state is asserted for every case; none may silently become `NO_MATCH_WITHIN_COVERAGE`.

## 8.5 Science validation phase

1. **Pre-registration:** astronomers freeze science domains, truth sets, injection grids, thresholds, confusion matrices, acceptance gates and analysis code before unblinding.
2. **Simulation validation:** independent Roman injections and TESS/Kepler transit injections; compare against classical baseline and upstream products.
3. **Blind archive pilot:** dual astronomer review of hidden-label ZTF/Rubin archival candidates and a held-out Kepler/TESS target set. Measure reviewer agreement and model automation bias.
4. **Shadow operations:** at least 30 days plus a representative cadence cycle; no autonomous discovery reporting. Estimate false negatives from random rejects and measure real operational prevalence.
5. **Readiness review:** science lead, ML lead, SRE, security, and PI sign exact evaluation/model/data/config hashes. Failure in a hard gate returns to implementation; there is no schedule-based waiver.

## 8.6 UI E2E and accessibility scenarios

Playwright shall cover OIDC login/role denial; dashboard health; filters and saved searches; bulk actions; extragalactic cutout/light-curve provenance; MAST search and cloud-fallback banner; BLS/TLS job progress; folded transit/model/periodogram; odd/even/centroid/TPF views; keyboard queue; lease expiry; 409 stale evidence; comments; follow-up; offline read cache and signed-bundle conflict; report edit/export/sign-off; and fake ExoFOP/TNS timeout reconciliation. Every async button shows an internal spinner and emerald success, rose error, amber info, indigo loading, or orange warning feedback as appropriate.

WCAG 2.1 AA requires all A and AA criteria for the complete review process, not only automated scans.[34] Manual tests include NVDA+Firefox and VoiceOver+Safari, 200% zoom/reflow, high-contrast and dark observing themes, non-color status cues, chart data tables/sonification alternatives where required, FITS/TPF text summaries, visible focus, dialog focus return, and no keyboard trap. Single-key queue shortcuts are disabled while editing and can be remapped.

# 9. Reporting and naming workflow

## 9.1 Discovery-report package

| Package component | Required content |
|---|---|
| Identity | Internal candidate/object/report IDs, assertion/evidence/package hashes, internal designation, registry IDs and official designation if returned |
| Detection | Discovery versus follow-up time, observatory/instrument/program, exposure/product IDs, detection and combined S/N, quality flags |
| Astrometry | ICRS position, epoch/time scale, covariance ellipse, proper-motion/parallax treatment, observer location and motion/trail evidence |
| Photometry | Native and normalized flux/magnitude, errors, upper limits, filter/bandpass/zeropoint versions, light curve and forced photometry |
| Imaging | Science/reference/difference cutouts, variance/masks, WCS/PSF/kernel, morphology, host/local-background and artifact evidence |
| Exoplanet | Raw and cleaned light curves, phase-folded transit and model, BLS/TLS periodograms, period/epoch/depth/duration/SNR, odd/even and secondary tests, centroid-shift plot, TPF view, Gaia contamination, vetting disposition |
| Cross-match | Every catalog/registry release, query, coverage/depth state, hypothesis, posterior/tier, aliases and response hash; confirmed-planet and TESS-EB evidence where applicable |
| Models | Real/anomaly/OOD/class/vetting scores, uncertainty/conformal set, feature/model/data/config versions and abstention explanation |
| Review | Reviewer rationale, current evidence hash, lease/conflict history, PI sign-off, comments and re-review chain |
| Provenance | Raw/reference/product hashes, code/container, orchestration run, replay manifest and signed audit root |
| Recommendation | Specific follow-up instrument/band/cadence, urgency, expected discriminatory value and missing evidence |

## 9.2 Designation and collision rules

- Internal form: `ASTRA-YYYY-NNNNNN`, allocated transactionally with a database sequence and unique constraint. The width is a minimum, not a cap. `candidate_id` remains the permanent key even if an internal designation is retired.
- Exoplanet target identifiers remain separate: `tic_id`, `kic_id`, `epic_id`, TOI/KOI, ExoFOP target, and any community-candidate name. ASTRA does not invent a planet name or convert a model label into an official name.
- The naming tool checks internal uniqueness and configured TNS/NED/SIMBAD/NASA Exoplanet Archive/ExoFOP/MPC records using current evidence. Collisions return matches and posteriors; they are not silently overwritten.
- TNS is the official IAU mechanism for new astronomical transients and returns the AT designation; SN nomenclature follows authoritative classification, not the provisional ML label.[19] MPC processes apply to Solar-system reports.
- The NASA Exoplanet Archive is the read-side authority for confirmed-planet checks. ExoFOP is used for eligible follow-up/community submissions under account and publication policy; ASTRA does not assume the Archive accepts arbitrary automated new-name submissions.[40][43]

## 9.3 Human confirmation and sign-off

1. Reviewer inspects raw evidence, all hard-gate results and provenance, then confirms/rejects/reclassifies or requests follow-up with rationale.
2. `CONFIRMED_UNIDENTIFIED` records reviewer, role, time, entity version and evidence hash. For exoplanets, the disposition is `PLANET_CANDIDATE` until an authoritative registry or accepted scientific process supports stronger wording.
3. The report editor allows only allowlisted narrative/follow-up fields. Scientific measurements are regenerated from evidence, not hand-edited. Any edit creates a new package hash and invalidates earlier sign-off.
4. PI/admin signs the exact package and evidence hashes. Submission re-reads the current candidate, confirmation, package and approval in one transaction.
5. External adapter runs in sandbox by default. Production needs separate `reporting:production` scope and current registry policy/version.
6. Submission states are `DRAFT → APPROVED → SUBMITTING → ACKNOWLEDGED|FAILED|UNKNOWN`. Timeout goes to `UNKNOWN`; the adapter reconciles using correlation ID, internal designation, target/data-tag and filename before any retry.

## 9.4 Export and registry reconciliation

- **JSON:** schema-validated canonical UTF-8 JSON; includes all report fields and links to immutable products.
- **PDF:** server-side Playwright/Chromium rendering of the same package view, with accessible text, figures, tables, hashes and audit QR/link; PDF is a presentation, not the source of truth.
- **VOEvent 2.0:** `ivorn` uses a registered/configured IVOA authority, `role=test` until production approval, and standard `Who`, `What`, `WhereWhen`, `How`, `Why`, and `Citations` groups. VOEvent does not define transport or registry authorization.[20]
- **ExoFOP:** generate a flat tar/zip plus the required pipe-delimited descriptor, valid user data tag, proprietary-period field, unique filenames and package manifest. Run the documented verify option before upload. The reporting service stores sanitized request, per-file/per-line response and final acknowledgement.[42][43][44]
- **Reconciliation:** on timeout, query the target/data-tag/file inventory and registry object history. If the exact package is present, store its receipt and mark `ACKNOWLEDGED`; if proven absent, obtain fresh approval to retry; otherwise remain `UNKNOWN` and alert an operator.

# 10. Roadmap, dependencies, risks, and team roles

## 10.1 Phased delivery

| Phase | Duration and hard exit gate | Scope |
|---|---|---|
| 0. Foundations | Weeks 1–4; signed science/interface specification | Monorepo, OIDC/RBAC, Kafka/Avro, object store, PostgreSQL, audit/replay skeleton, synthetic UI fixtures, provider contract harness |
| 1. MVP | Weeks 5–16; replayed end-to-end demo passes unit/integration/E2E | Roman simulation + ZTF, Gaia/PS1/NED/SIMBAD/MPC, differencing/extraction, Bayesian match, classical anomaly, review UI, JSON/PDF export; MAST TESS/Kepler retrieval + BLS and basic vetting |
| 2. Pilot | Weeks 17–32; archive pilot meets data/model/UI gates | Rubin brokers/RSP, remaining archives, ML anomaly/classifier, TLS/TransitFormer, TPF centroid/contamination, Exoplanet Archive/TESS-EB, ExoFOP verify-only package, MLOps/shadow |
| 3. Science validation | Weeks 33–44; independent blind evaluation and recovery/security gates signed | Injection–recovery, catalog-completeness stress, load/chaos/restore, WCAG manual audit, reviewer-agreement analysis, frozen model/config candidates |
| 4. Production | Weeks 45–56; production readiness approval | High-availability deployment, on-prem mirrors, canary/shadow rollout, runbooks, support model, sandbox-to-production registry controls, continuous validation |

No phase starts production behavior until the previous phase’s evidence is accepted. RAPID production integration remains disabled until its endpoint, authentication, schema and quotas pass contract tests.[2]

## 10.2 Dependencies and critical path

- Approved science classes, follow-up priorities, registry policies, catalog-mirror budget and retention policy.
- Provider accounts/contracts for RAPID, Rubin brokers, MAST entitled products, NED high-volume access and ExoFOP production submission.
- OIDC/MFA, KMS/Vault, Kubernetes/cloud/on-prem quotas, GPU availability, time synchronization and network allowlists.
- Independent truth-bearing image/transit datasets and astronomer labeling capacity.
- Registered IVOA authority ID for VOEvent and approved external reporting identities.

## 10.3 Principal risks

| Risk | Impact | Mitigation/trigger |
|---|---|---|
| RAPID schema or volume changes | Rework and missed alerts | Versioned adapter/replay, high-volume stress, schema quarantine; no hardcoded unstable fields |
| Catalog absence misread as novelty | False discovery | Coverage utility, local depth, terminal states, human gate, random reject audits |
| Correlated catalog evidence | Overconfident known/unknown posterior | Provenance groups and joint hypotheses; calibration stress tests |
| Reference/host subtraction failure | False residuals or missed events | Injection slices, negative residuals, reference epoch provenance, reviewer cutouts |
| Transit systematic or background EB | False planet candidate | Hard vetting, TPF centroid/contamination, known-planet/EB rejection, independent injections |
| Provider throttling/outage | Incomplete evidence and backlog | Local mirrors/cache, strict quotas, circuit breakers, reprocessing isolation |
| Automation bias | Reviewer rubber-stamping | Blind samples, score explanations, random review, disagreement metrics |
| Registry timeout/duplicate | Irreversible duplicate public claim | Correlation IDs, verify option, `UNKNOWN` reconciliation, dual approval |
| Resource contention | Missed alert latency | Independent MAST queues/quotas, KEDA priorities, load tests, backfill pause |
| Credential/audit compromise | Fraudulent confirmation or altered evidence | MFA, separation of duties, WORM, signed roots, parser sandbox, restore drills |

## 10.4 Team roles

| Role | Allocation and ownership |
|---|---|
| Principal architect/technical lead | 1 FTE; interfaces, ADRs, scientific/system consistency |
| Image/detection engineers | 2 FTE; WCS, differencing, extraction, association, injections |
| Time-series/exoplanet engineer | 1 FTE; MAST, Lightkurve, BLS/TLS, centroid and vetting |
| ML/data scientists | 2 FTE; cross-match calibration, anomaly/class/transit models, MLOps |
| Platform/SRE engineers | 2 FTE; Kafka/Kubernetes/stateful HA, observability, cost and recovery |
| Web/API engineer | 1 FTE; FastAPI/BFF/Next.js, OIDC, accessibility and E2E |
| QA/security engineer | 1 FTE; contracts, concurrency, fault injection, supply chain and validation evidence |
| Astronomy science team | 3–5 named contributors; class/triage policy, labels, blind review, registry sign-off and science acceptance |

# 11. Web-based interface specification

## 11.1 Users, roles, and authorization

| User | OIDC role and scopes | Allowed actions |
|---|---|---|
| Operator | `operator`, `pipeline:read`, `pipeline:write`, `candidates:read` | Health, sources, retries/replay, MAST/BLS/TLS jobs, saved searches; cannot confirm discovery or approve external reports |
| Reviewer/Astronomer | `reviewer`, `candidates:read`, `review:write`, `reports:write` | Operator read functions plus leases, confirm/reject/reclassify/follow-up, comments, report drafts and exports |
| PI/Admin | `pi_admin`, `admin:write`, `review:override`, `reporting:approve`; production submission needs separate `reporting:production` | Thresholds, human-gate change with second approval, model/source/user management, PI sign-off and external submission |
| Read-only collaborator | `reader`, `candidates:read`, `reports:read`; optional `audit:read` | Search, view evidence/provenance and exports; no leases, mutations, admin or submission |

Authorization is enforced on every domain request using role plus science-program scope. Frontend route guards are usability only. Revocation removes active leases and SSE channels on the next authorization check.

## 11.2 Routes, components, and wireframes

| Route and principal components | Wireframe and behavior |
|---|---|
| `/dashboard`: `PipelineHealthCards`, `ThroughputChart`, `AnomalyHistogram`, `EscalationTable`, `ExoplanetQueueCard` | Top row freshness/DLQ/provider status; middle throughput and anomaly distribution; right open escalations; bottom Roman/Rubin and exoplanet queues. Every card links to its filtered cause view |
| `/candidates`: `CandidateFilterBar`, `CandidateTable`, `SavedSearchMenu`, `BulkActionBar` | Filter drawer above virtualized table; columns designation, sky, score, class, match tier, coverage, date, survey, kind, status. Saved searches and column presets left; bulk reject/follow-up only after role check and confirmation summary |
| `/candidates/[candidateId]`: `CutoutTriplet`, `LightCurveChart`, `CatalogMatchTable`, `ScoreExplanation`, `ProvenanceTimeline`, `ReviewActionBar` | Header identity/status/evidence freshness; left science/reference/difference with shared stretch/mask/WCS controls; right score and match tables; lower light curve/photometry/provenance; sticky review action bar |
| `/transits/[candidateId]`: `PhaseFoldedTransitChart`, `PeriodogramChart`, `OddEvenPanel`, `CentroidShiftPlot`, `TargetPixelViewer`, `RegistryMatchTable`, `VettingPanel` | Header TIC/KIC/EPIC, period, epoch, depth, duration, SNR and disposition; large folded transit+model; BLS/TLS tabs; odd/even and secondary panels; centroid and TPF below; registry/contamination and full provenance before actions |
| `/mast/search`: `MastSearchForm`, `MastProductTable`, `CloudAccessBadge`, `MastDownloadButton` | Target/mission/author/cadence/sector/quarter form; results with product checkboxes and LC/TPF/DV badges; cloud/S3/fallback status; download starts a visible job and toast |
| `/transits/searches/new`: `TransitSearchForm`, `PeriodDurationGridEditor`, `PreprocessingPanel`, `TransitJobProgress` | Product manifest first, photometry/quality/flattening second, BLS/TLS grid third, resource estimate and submit. Running job shows queued/running/result/failure with retry-safe idempotency |
| `/review`: `ReviewQueue`, `LeaseBanner`, `KeyboardShortcutHelp`, `OfflineStatusBanner` | Prioritized list left, current evidence center, decision panel right. `j/k` next/previous, `o` open, `f` follow-up, `r` reject, `c` confirm opens rationale dialog. Shortcuts are remappable and disabled in inputs |
| `/sky`: `AladinSkyViewer`, `FootprintLayerControl`, `CandidateOverlayPanel` | Aladin Lite with candidate markers, catalog counterparts, Roman/TESS footprints and uncertainty ellipses; clicking a marker opens the authorized detail route |
| `/reports`: `ReportList`, `ReportStatusFilter` | Sortable drafts/approved/submitting/acknowledged/unknown table with package hash and registry receipt state |
| `/reports/[reportId]`: `ReportEditor`, `ReportPreview`, `ExportMenu`, `SignOffPanel`, `SubmissionStatus` | Narrative/follow-up fields left, live read-only package preview right; JSON/VOEvent/PDF export; signed hash and approval history; irreversible submission requires typed confirmation |
| `/catalogs`: `CatalogExplorer`, `CoverageMap`, `MatchHypothesisGraph` | Allowlisted cone search, release/coverage/depth display, hypothesis graph and query/response manifests; failed/empty/outside states visibly distinct |
| `/audit`: `AuditSearchBar`, `AuditEventTable`, `HashChainVerifier` | Filter entity/actor/action/model/time/hash; expandable immutable payload and replay links; daily Merkle verification badge |
| `/admin`: `ThresholdForm`, `HumanGateToggle`, `ModelRegistryTable`, `DataSourceTable`, `UserRoleTable` | Tabbed config/models/sources/users. Every change has reason, current/new diff, expected revision, spinner and audit result; human-gate disable requires two PI approvals |
| `/admin/naming`: `DesignationTool`, `CollisionCheckTable` | Internal designation allocation, registry collision results, official returned identifiers and receipt links |

## 11.3 User-flow diagram

```mermaid
flowchart TD
  LOGIN[OIDC SSO and MFA] --> ROLE{Role and science scope}
  ROLE --> DASH[Dashboard and health]
  ROLE --> MAST[MAST search]
  DASH --> LIST[Candidate list and saved search]
  MAST --> PRODUCTS[Select LC TPF DV products]
  PRODUCTS --> DOWNLOAD[Cloud-first download or MAST fallback]
  DOWNLOAD --> GRID[Configure BLS TLS and preprocessing]
  GRID --> JOB[Transit job progress and result]
  JOB --> TRANSIT[Transit candidate detail]
  LIST --> DETAIL{Candidate kind}
  DETAIL --> EXTRA[Extragalactic detail]
  DETAIL --> TRANSIT
  EXTRA --> REVIEW[Review queue]
  TRANSIT --> REVIEW
  REVIEW --> DECIDE{Current evidence and role?}
  DECIDE -->|Reject or follow-up| STATE[Committed state and toast]
  DECIDE -->|Confirm| REPORT[Discovery report draft]
  DECIDE -->|Stale| REREVIEW[Show new evidence and re-review]
  REREVIEW --> REVIEW
  REPORT --> PREVIEW[JSON VOEvent PDF preview]
  PREVIEW --> SIGN[PI signs exact package hash]
  SIGN --> SUBMIT[Registry verify submit and reconcile]
  SUBMIT --> AUDIT[Immutable receipt and audit entry]
  STATE --> AUDIT
  DASH --> ADMIN[Admin config models sources users]
  ADMIN --> AUDIT
```

## 11.4 Frontend and BFF architecture

- **Framework:** Next.js App Router, React, strict TypeScript. Server Components are used for public/static shell only; candidate/reviewer data uses authorized client queries or server-side private rendering.
- **State:** TanStack Query for server state, optimistic updates only for comments; Zustand for stretch/filter/layout/ephemeral UI. Final decisions always wait for the committed server response.
- **Components:** MUI with a custom dark observing theme and accessible data grids; D3 for specialized uncertainty/coverage plots; Plotly for light curves, BLS/TLS periodograms and phase folds.
- **Large time series:** server downsamples using LTTB for display while preserving extrema and transit windows; users can download exact Parquet/FITS. Full-resolution transit windows are rendered separately so downsampling cannot erase a transit.
- **Sky/images:** Aladin Lite lazy-loaded in a client island; FITS/ASDF converted server-side using Astropy to calibrated PNG/WebP tiles with mask/variance overlays and shared stretch. Original FITS/TPF remains available through short-lived authorized URLs.
- **BFF:** Fastify TypeScript service handles OIDC code exchange, secure sessions, CSRF, response shaping, authorization-aware caching, signed media issuance, SSE resume, rate limiting and request tracing. It has no independent science authority.
- **Caching:** `private, no-store` for review/personalized/RSC responses; 5 s private dashboard cache; short-lived catalog cache keyed by user scope+release+query; IndexedDB only for explicitly downloaded offline bundles. Public/shared caches never contain reviewer identities or cutouts.
- **Live updates:** SSE with role-filtered events, heartbeat every 15 s, `Last-Event-ID`, and full snapshot resynchronization after cursor expiry. WebSocket is not required for the initial implementation.
- **PDF:** server-side Playwright/Chromium from the report preview route with synthetic-job queue and immutable output. Browser print CSS is provided but is not the authoritative export.

## 11.5 Non-functional requirements

| Area | Requirement |
|---|---|
| Responsive | Desktop-first review, functional at 360 px width and 200% zoom; no horizontal loss of actions; complex tables offer card/detail alternative |
| Accessibility | WCAG 2.1 AA for complete processes, semantic tables/charts, text data alternatives, focus management and non-color status indicators.[34] |
| Observing mode | Low-luminance dark theme, reduced red/blue glare option, no animation by default, respect `prefers-reduced-motion` |
| i18n | ICU message IDs, locale-neutral dates/numbers, UTF-8, translated narrative fields supported; ICRS units and scientific enums remain canonical |
| Performance | Candidate list P95 <1 s; detail metadata P95 <1.5 s excluding full FITS; initial route JS ≤350 KiB gzip, lazy sky/chart workers |
| Offline | Signed expiring bundles for up to 50 candidates with cutouts, TPF/transit products, matches, models and base versions; read/draft comments offline |
| Offline decisions | Allowed only through signed-bundle reconciliation with reviewer identity, base entity version, evidence hash and idempotency key. Stale/revoked/conflicting actions become `NEEDS_REREVIEW`; offline publication is impossible |
| Feedback | Every async action has button spinner and visible outcome toast/banner: emerald committed success, rose error, amber info, indigo loading, orange warning. No silent failure |
| Resilience | Lease heartbeat every 60 s, SSE reconnect, idempotent retry, visible stale-evidence warning, no optimistic discovery status |

## 11.6 Provenance in the UI

Every scientific value uses the shared `ProvenanceLink` component. It resolves `source_product_id`, immutable version/hash, native URI, catalog query and release, processing run, code/container, model/feature/config version, and audit cursor. Cutouts display epoch/filter/units/stretch/mask; period/depth/centroid values display product and algorithm; scores link to model card and evaluation; review decisions link to actor role, evidence hash and immutable action. A `Replay this assertion` action downloads the complete manifest without granting permission to alter it.

# 12. Security and data integrity

## 12.1 Identity, access, and web defenses

- OIDC SSO with MFA at the identity provider, Authorization Code+PKCE, `state`, `nonce`, exact redirect URIs and short token lifetimes. BFF sessions are `HttpOnly`, `Secure`, `SameSite=Lax`, rotated on login/privilege change and revoked server-side.
- Mutations use synchronizer CSRF tokens and Origin/Fetch-Site checks. CORS uses an exact allowlist, never wildcard credentials. Content Security Policy uses nonces, `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'`; comments are sanitized and rendered without raw HTML.
- RBAC plus science-program ABAC is enforced independently in every service. Human-gate actions require current reviewer status; PI sign-off and production submission use separate identities/scopes. Human-gate disable requires two PI/admin approvals and a signed audit event.
- Per-user/per-IP/per-token rate limits and expensive-query budgets protect BLS/TLS, catalog cones, cutouts and exports. All endpoints have bounded page sizes, execution time and payload size.
- No browser has network routes to Kafka, PostgreSQL, ClickHouse, Redis, MAST credentials, model registry, or reporting service. BFF uses downscoped workload identity.

## 12.2 Secrets, infrastructure, and supply chain

- Vault/KMS envelope encryption, short-lived OIDC workload credentials, quarterly rotation and immediate revocation runbooks. ExoFOP cookies and registry credentials exist only in the isolated reporting service, never in Git, CI previews, browser, logs or audit payloads.
- TLS externally and mTLS for sensitive service-to-service channels; Kubernetes NetworkPolicies default deny; separate namespaces/service accounts for ingestion, science, review and reporting.
- Signed OCI images, pinned digests, SBOM, dependency/license scans, non-root/read-only containers, seccomp, dropped capabilities and OPA admission policies. Model artifacts use safe serialization and signature verification.
- PostgreSQL HA/PITR, encrypted object-store versioning/replication, Kafka/schema-registry durability and quarterly restore tests. Backups are encrypted and restore while ingestion continues is tested.

## 12.3 Scientific data integrity and hostile-input handling

- Raw inputs and every derived product carry SHA-256 and immutable version IDs. Decisions commit only after audit persistence. WORM retention, append-only corrections, daily signed Merkle roots and isolated replay protect scientific history.
- FITS/ASDF/Avro/VOTable/tar/zip and model files are untrusted. Parse in sandboxed workers with CPU, memory, pixel, dimension, decompression-ratio, recursion and execution-time limits. Bulk ExoFOP packages use a single flat directory and reject links/traversal.
- Archive endpoints are admin-allowlisted; URL redirects and DNS are revalidated to prevent SSRF. Internal metadata networks are blocked. Catalog/model caches validate hash and signature before use.
- Credentials, private reviewer data and entitled products are redacted from immutable audit payloads; protected references remain for authorized replay.
- Incident classes: audit/hash mismatch, unauthorized report, or credential compromise is severity 1; reporting stops immediately, prompt ingestion is preserved where safe, and all recent actions are revalidated from signed evidence.

# 13. Assumptions and open questions

## 13.1 Explicit assumptions

1. The requested architecture is a design baseline; no science performance, provider SLA, production endpoint, or registry approval is claimed as already achieved.
2. RAPID production endpoint, credentials and frozen Avro schema are supplied before that adapter is enabled; replay/simulation is the initial mode.[2]
3. MAST public cloud products are readable without user AWS credentials in `us-east-1`; entitled products use MAST authorization. Cloud-unavailable products use cached MAST download.[39]
4. Lightkurve, Astropy, Astroquery, TLS and catalog schemas are pinned in lockfiles and upgraded only through contract tests.
5. Numeric thresholds, performance budgets, workload profiles and retention periods in this document are proposed starting values requiring science/operations calibration.
6. Local catalog/ephemeris mirrors are permitted and funded for high-volume production; online public services are not used as unbounded per-alert dependencies.
7. ASTRA has an OIDC provider, KMS/Vault, Kubernetes/cloud or on-prem capacity, reliable time synchronization and an approved IVOA authority ID before production.
8. TNS/MPC/ExoFOP submission is disabled by default and enabled only after account, policy, sandbox and dual-approval checks. Current ExoFOP community-candidate publication requirements are honored.[43]
9. Official designations come from authoritative registries; internal ASTRA identifiers have no IAU status.
10. Reviewers are authorized astronomers with enough time for blind samples, re-review and science validation.

## 13.2 Open questions requiring named decisions

| Owner | Decision needed |
|---|---|
| Roman liaison | Final RAPID Kafka endpoints, auth, topics, schema freeze, consumer quotas, retention and expected burst profiles |
| Survey leads | Exact Roman/HLS exposure volumes, L4 product availability, broker choices, reprocessing factor and latency budget |
| Science PI | Priority classes, required catalog set/weights, single-epoch exception policy, follow-up resources and acceptable false-negative budget |
| Exoplanet lead | Mission/authors/cadences in scope, BLS/TLS grids, vetting thresholds, known-planet recovery domain and ExoFOP workflow eligibility |
| Data engineering | Which catalogs receive HATS/Parquet mirrors, refresh cadence, coverage/depth sources and storage budget |
| Registry owners | Production TNS/MPC/ExoFOP credentials, submission/idempotency rules, acknowledgement lookup and policy-change contacts |
| Platform/SRE | Cloud versus on-prem allocation, GPU model, RPO/RTO, retention, disaster region and network egress budget |
| Security | OIDC groups, MFA policy, science-program scopes, audit retention, entitled-data rules and reporting separation of duties |
| ML/science board | Truth sets, independent injectors, acceptance slices, calibration population and autonomous-gate waiver criteria |
| Web/accessibility | Supported browsers/assistive technologies, offline bundle size, keyboard mapping and i18n languages |
| Product owner | Daily review capacity, queue SLOs, bulk-action policy, collaborator visibility and public-release embargo rules |
| Project sponsor | Budget, staffing, delivery dates, support hours and risk acceptance for fully autonomous mode |

---

**End of implementation baseline.**

## Sources

[1] https://roman-docs.stsci.edu/roman-instruments/the-wide-field-instrument/observing-with-the-wfi/wfi-quick-reference
[2] https://caltech-ipac-rapid.readthedocs.io/en/latest/prod/products.html
[3] https://caltech-ipac-rapid.readthedocs.io/en/latest/archive/archive.html
[5] https://rubinobservatory.org/for-scientists/data-products/alerts-and-brokers
[6] https://rsp.lsst.io/guides/auth/index.html
[7] https://rsp.lsst.io/guides/api/tap.html
[8] https://mast.stsci.edu/api/v0
[9] https://auth.mast.stsci.edu/info
[10] https://www.ztf.caltech.edu/ztf-alert-stream.html
[11] https://irsa.ipac.caltech.edu/Missions/ztf.html
[12] https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812239/How+to+retrieve+and+use+PS1+data
[14] https://datalab.noirlab.edu/data/legacy-surveys
[15] https://datalab.noirlab.edu/docs/manual/UsingAstroDataLab/DataAccessInterfaces/SimpleImageAccessSIA/SimpleImageAccessSIA.html
[17] https://ned.ipac.caltech.edu/Documents/Guides/Interface/TAP
[18] https://docs.minorplanetcenter.net/mpc-ops-docs/apis/get-orb
[19] https://www.wis-tns.org/content/tns-getting-started
[20] https://ivoa.net/documents/VOEvent
[21] https://irsa.ipac.caltech.edu/Missions/2mass.html
[22] https://irsa.ipac.caltech.edu/Missions/wise.html
[23] https://skyserver.sdss.org/dr19/Support/Api
[24] https://adsabs.harvard.edu/pdf/1992MNRAS.259..413S
[25] https://roman-docs.stsci.edu/roman-community-defined-surveys/high-latitude-time-domain-survey
[27] https://simbad.cds.unistra.fr
[29] https://gea.esac.esa.int/archive/documentation/GDR4
[30] https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html
[31] https://irsa.ipac.caltech.edu/docs/program_interface/TAP.html
[32] https://datalab.noirlab.edu/docs/manual/UsingAstroDataLab/DataAccessInterfaces/CatalogDataAccessTAPSCS/CatalogDataAccessTAPSCS.html?highlight=tap
[33] https://ned.ipac.caltech.edu/Documents/Guides/Interface/QueryAuto
[34] https://www.w3.org/TR/WCAG21
[38] https://lightkurve.github.io/lightkurve/reference/api/lightkurve.TessTargetPixelFile.html
[39] https://docs.astropy.org/projects/astroquery/en/stable/mast/mast_obsquery.html
[40] https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html
[41] https://archive.stsci.edu/hlsp/tess-ebs
[42] https://exofop.ipac.caltech.edu/tess/bulk_upload_files_inst.php
[43] https://exofop.ipac.caltech.edu/tess/help.php
[44] https://exofop.ipac.caltech.edu/tess/script_upload_help.php
[45] https://transitleastsquares.readthedocs.io/_/downloads/en/latest/pdf
[46] https://lightkurve.github.io/lightkurve/reference/api/lightkurve.search_lightcurve.html
[47] https://lightkurve.github.io/lightkurve/tutorials/3-science-examples/exoplanets-identifying-transiting-planet-signals.html
[48] https://lightkurve.github.io/lightkurve/reference/api/lightkurve.LightCurve.to_periodogram.html

---

## Appendix C — Phase 1 revision log

Phase 2 Option A (2026-12-16) applied the 14 revision themes consolidated in PHASE1_EXIT_REVIEW.md §4 (itself consolidated from 52 real gap items across the module TODOs). Dispositions: **applied** (section revised) or **deferred with reason**. No theme was silently dropped; no new normative requirement was introduced beyond the exit review and source TODOs.

| # | Theme | Disposition | Source |
|---|---|---|---|
| 1 | §4.5 field homes (priority_inputs, queue_tier, config_hash, conformal_set, ood model version, known_but_anomalous, crowded_field_ambiguity) | Applied - §4.5 example + revision notes 1-2 (extension contract normative; exact module field names) | integration gap-1/4/5; web TODO 1/2/9; anomaly TODO |
| 2 | §4.5 extension-block contract undefined | Applied - §4.5 revision note 2 (13-key contract); web zod schema extended to the full set (Step 2.2) | integration gap-11; web TODO |
| 3 | §4.1 candidate_id format (uuid vs string) | Applied - §4.1 new bullet (uuid normative; string ids are display aliases; §4.7 enforces the column type) | integration gap-2 |
| 4 | §4.5 catalog row shape (nested matches vs flattened; hypothesis nullability) | Applied - §4.5 revision note 4 (optional-and-omitted, never null; query pointers optional); zod already aligned | integration gap-13; web TODO |
| 5 | §4.5 survey value vocabulary (ROMAN-SIM vs ROMAN_SIMULATED) | Applied - §4.5 example updated to ROMAN-SIM + revision note 5 (real-module value wins) | integration gap-10 |
| 6 | §4.5 evidence_state placement (§4.2 top level vs crossmatch block) | Applied as documented duplication - §4.5 revision note 3 (§4.2 top level normative; crossmatch-block copy deliberate, same value) | integration gap-3; web TODO 4 |
| 7 | §4.3/§4.4 ownership (ingested_at_ms; raw manifest URI; artifact mapping) | Applied - §4.2 provenance-ownership note + §4.4 field-ownership note | diffextract TODO; ingest TODO items 3/4 |
| 8 | §3.4 SFFT/ZOGY + distortion-aware registration status | Applied as status note - §3.4 implementation-status note (target algorithms named; deferred to the accuracy phase) | diffextract TODO |
| 9 | §2.9 state machine lacks EVIDENCE_STALE | Applied - §2.9 diagram edges + state invariants (terminal for automation; re-enrichment successor). PHASE1_SPECIFICATION.md already consistent (its Appendix B.1 + triage table) - left untouched | architecture §2.9; triage stale.py; PHASE1_SPEC B.1 |
| 10 | §4.2 deployment placeholders (code_commit/container_digest) | Applied - §4.2 ownership note (documented zero placeholders until the §7.1 deployment pipeline) | integration gap-6; ingest TODO item 5 |
| 11 | Adapter → diffextract FITS bridge (gap-12) | Deferred with reason - specified in PHASE2_FITS_BRIDGE_SCOPE.md (this phase's deliverable; implementation is Phase 2 engineering, not this phase) | integration gap-12 |
| 12 | Phase 1 spec Appendix B dispositions | Applied - B.1 folded into §2.9 (theme 9); B.2 gate-OFF remains a named decision (§13.2 Security/ML rows); B.3 canonical-JSON rules already normative (Appendix B.3 rules); B.4 exoplanet per-transit S/N floor deferred with the classifier (gap-8); B.5 tier boundaries parent-fixed 0.10/0.90/0.995 (cross-referenced in the calibration checklist); B.6 weight caveat - the checklist is the sign-off instrument; B.7 401/403 operator paging folds into the OIDC work (Option C) | PHASE1_SPECIFICATION Appendix B |
| 13 | internal_designation source | Applied - §4.5 revision note 7 (§9.2 naming tool normative; Phase 1 provisional derivation documented) | integration gap-9; web TODO 15 |
| 14 | Cutout product (format/storage/manifest) | Applied as specification - §4.5 revision note 8 (manifest JSON of cutout triplets; implementation deferred to the evidence-persistence phase) | integration gap-7 |
