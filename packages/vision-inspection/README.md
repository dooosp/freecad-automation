# Manufacturing Vision Studio

Local-first industrial visual-inspection workbench that binds deterministic
image anomaly evidence to a part, CAD revision, engineering feature, and an
explicit human disposition.

> **Synthetic demo only.** This project is not validated for production,
> safety, metrology, or shop-floor release decisions.

## Why this project is different

Most anomaly demos stop at a heatmap. Manufacturing Vision Studio preserves the
full evidence chain:

```text
image → anomaly mask → engineering feature → CAD revision
      → human disposition → verified evidence bundle
```

The checked-in journey uses deterministic synthetic fixtures and runs entirely
on the local machine. No account, credential, private dataset, or cloud service
is required.

![Manufacturing Vision Studio inspection workbench](docs/screenshots/workbench-en.png)

## Bounded v0.1 journey

1. Create or open an inspection case for a declared part and CAD revision.
2. Import a normal reference and one or more inspection images.
3. Run the versioned registration and image-difference baseline.
4. Review the image score, binary anomaly mask, and feature mapping.
5. Record `accept`, `reject`, `needs_review`, or `model_error`.
6. Export a deterministic ZIP evidence package.
7. Re-import and independently verify every identity and SHA-256 binding.

Part and revision identity are declared engineering inputs. The software never
guesses them from image appearance, and a model result never releases a
physical part.

## Source history

The initial subtree import preserves the full history of upstream commit
`9a1280b553673a08262295ab5e3480c4080c59ce`. The original `v0.1.0` release
corresponds to commit `cf7b9ac37d0533f656068199d3275410cf8cc2f8`.
Its published ZIP is the compatibility fixture in `docs/releases/v0.1.0/`.

## Local setup

Run the following commands inside `packages/vision-inspection/`. The package keeps its own dependency locks and stores demo data in its local `data/` directory.

Prerequisites:

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer with npm

Install locked Python and web dependencies plus the Chromium test runtime:

```bash
make setup
```

Start both local services with one command:

```bash
make demo
```

Then open `http://127.0.0.1:4173`. Press `Ctrl-C` once to stop both services.

For separate development terminals, run the services directly:

Run the API:

```bash
uv run uvicorn manufacturing_vision_studio.api:create_app \
  --factory --host 127.0.0.1 --port 8000
```

In a second terminal, run the web application:

```bash
npm --prefix web run dev
```

When the local registry is empty, the UI offers an explicit button to create a
deterministic seeded case; page load never performs an automatic mutation.
English and Korean are available from the header.

The workbench lets you select each inspection image, inspect its bound analysis
and review history, and compare reference and inspection images with synchronized
zoom, pan, and mask opacity. Unavailable images or masks show an explicit failure
and retry control. Use **Refresh case** after a revision conflict and review the
latest evidence before submitting again; writes are never retried automatically.

After exporting, **Download verified ZIP** saves the exact verified bytes, with
the full SHA-256 and snapshot identity shown alongside. **Verify local ZIP** checks
an existing archive independently without importing or modifying a case. An
export remains a snapshot of its displayed case revision.

## M2 BODY V2 screw comparison

Use this optional camera-specific comparison on a standalone inspection case.
From the FreeCAD repository root, set `BODY` to the external folder containing
`Train` and `Test`, then run the following after `npm run setup:studio`.

```sh
npm run vision:m2:prepare -- "$BODY"
npm run vision:m2:verify -- "$BODY"
npm run serve
```

Open **Image inspection → New case → M2 screw comparison**. Import a native
1024 × 1280 BMP or select a matching uploaded inspection. Compare votes and
download a review note with an explicit assessment and reason. The note stays
separate from the baseline analysis, CAD feature maps, and verified ZIP.

The [M2 source](https://github.com/dooosp/manufacturing-vision-studio/tree/212fb28571e372ce5595ce7dfbb4132c1d99dd46)
provides the v2.6 and v2.7 algorithms and the [paired workload calculation](docs/evaluation/results/review-risk.mjs).
These photographs have image-level labels. Test errors informed development.
[Reproduction and limitations (Korean)](../../docs/vision-inspection.ko.md#m2-body)

## Validation

```bash
uv run ruff check .
uv run mypy src
uv run pytest
npm --prefix web run check
npm --prefix web run test:e2e
make validate
```

The browser suite starts isolated API and web servers and stores its temporary
registry beneath `tmp/`. Release evidence is generated from the same bounded
synthetic journey; optional public datasets are never a test prerequisite.

### E1 authoritative synthetic evaluation

E1 adds independent generator-owned masks, six defect classes at three
severities, nine supported nuisance classes, two revisions, three views, and
24 fail-closed trust-boundary scenarios. `mini` is an exact 48-case subset;
`full` contains exactly 480 cases. Generated corpora remain under ignored local
storage and are never committed.

```bash
make evaluate-e1-mini
make evaluate-e1-full
make verify-e1-results
```

Each profile publishes an immutable canonical manifest, calibration evidence,
threshold lock, result, repeatability manifests, bounded gallery, and inventory
beneath `data/e1-evaluation/<profile>/`. Use a fresh `E1_OUTPUT_ROOT` for another
run rather than overwriting evidence. The Evaluation tab and its read-only API
display only already-published artifacts; they cannot start an evaluation.
The error explorer supports category and feature filters, loading additional
retained examples, and enlarged evidence images. Matching positive-case rows can
open their retained gallery evidence. These examples are a bounded selection,
not a complete inventory of every evaluation failure.

The frozen protocol is `mvs-e1` `1.3.0`, canonical SHA-256
`140887fb9e9980c8f7854d2d9f8b0a927aee4994fb74ee2535aa109f19fa7d99`.
The threshold remains the single preregistered `0.0025` candidate and test
inference is impossible until calibration persists a passing lock. See the
[normative protocol](docs/evaluation/e1-protocol-v1.md). E1 is synthetic
portfolio evidence, not real inspection accuracy or release authority.

### Measured v0.1 synthetic result

The checked-in golden evaluation contains exactly two synthetic inspection
images: one declared nominal and one declared defective. Both preregistered
classifications passed (`TP=1`, `TN=1`, `FP=0`, `FN=0`), and two executions
produced the same deterministic result hash at zero tolerance. This is a **2/2
synthetic regression result**, not a production accuracy claim. Pixel-level IoU
and Dice were not evaluated in this release.

The reviewed case exports 15 payload artifacts plus its manifest and checksum.
The checked-in evidence bundle has SHA-256
`1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7`.
Release artifacts are version-bound: reproduce that exact archive from the
immutable `v0.1.0` tag, not from a later `main`. Current CI locks the published
SHA and requires the original bundle to remain verifiable, importable, and
exportable as the serialization implementation evolves.

- [Schema-valid synthetic evaluation](docs/evaluation/results/v0.1.0-synthetic.json)
- [Verified evidence bundle](docs/releases/v0.1.0/evidence-bundle.zip)
- [Bundle manifest](docs/releases/v0.1.0/bundle-manifest.json)
- [Korean export/verification browser evidence](docs/screenshots/evidence-verified-ko.png)
- [Automated Chromium verification evidence](docs/screenshots/e2e-verified-evidence.png)

## Architecture

```mermaid
flowchart LR
    UI["React / TypeScript workbench"] --> API["Local FastAPI boundary"]
    API --> Registry["SQLite case registry"]
    API --> Core["Deterministic vision core"]
    Core --> Blobs["Content-addressed local artifacts"]
    Registry --> Evidence["Schema-bound evidence exporter"]
    Blobs --> Evidence
    Evidence --> Verify["Fail-closed verifier / re-import"]
    Schemas["Versioned JSON Schemas"] --> Registry
    Schemas --> Evidence
    Human["Explicit human disposition"] --> Registry
```

Core trust boundaries:

- Strict Draft 2020-12 schemas use closed objects and version `1.0.0`.
- Every evidence mutation carries the current case revision in `If-Match`.
- PNG/JPEG input is bounded to 25 MiB, 8192 px per edge, 40 MP, and 64
  inspection images per case.
- Symlinks, non-regular files, unsafe paths, unknown versions, dimensional
  mismatch, incomplete evidence, and hash mismatch fail closed.
- Canonical JSON uses the documented `mvs-canonical-json/v1` profile; the
  project does not make a false RFC 8785/JCS claim.
- Evidence archives are bounded to 64 MiB compressed, 128 MiB uncompressed,
  25 MiB per member, 100 payload entries, and a 100:1 compression ratio.

See [system architecture](docs/architecture/system-architecture.md) and the
[integrity contract](docs/architecture/integrity-and-input-safety.md) for the exact
boundary and hashing rules.

## Data and licensing

The distributable demo is generated from project-owned synthetic recipes. An
optional adapter can inspect a user-supplied local MVTec AD copy, but the data
is not downloaded, committed, redistributed, or required. MVTec AD is governed
by CC BY-NC-SA 4.0 and is treated as a separate non-commercial benchmark.

Read [third-party data policy](THIRD_PARTY_DATA.md) before using an external
dataset.

## Readiness language

- `DEMO_READY` means the bounded local synthetic workflow, evaluation, tests,
  evidence round trip, and browser checks pass.
- `FIELD_READY` would require representative real site data, process ownership,
  measurement-system studies, operational controls, and accountable approval.

`DEMO_READY` never implies `FIELD_READY`. The release packet records exactly
one evidence-based decision instead of hiding missing validation behind a
generic “production ready” claim.

## Project documents

- [Mission and milestones](PROJECT.md)
- [Product specification](docs/product/product-spec.md)
- [Acceptance criteria](docs/product/readiness-and-acceptance.md)
- [Evaluation plan](docs/evaluation/evaluation-plan.md)
- [Architecture index](docs/architecture/README.md)
- [Security and accessibility review](docs/reviews/SECURITY_ACCESSIBILITY_CHECKLIST.md)
- [Skeptical review](docs/reviews/SKEPTICAL_REVIEW.md)
- [v0.1.0 DEMO_READY release packet](docs/releases/v0.1.0/DEMO_READY.md)

## License

Project code is available under the [MIT License](LICENSE). Dataset licenses
remain separate and must be honored independently.
