# Architecture — shared admission core

`slopgate` is the **package** adapter of a shared supply-chain admission core.
A future **model-hub** gate is a second adapter on the same core. This document
records what is shared, what is not, and why — so the abstraction stays honest
instead of growing into a god-pipeline.

## What's shared (`slopgate/core/`)

These are proven, stable, and genuinely source-agnostic. They were extracted
only after the package gate worked and its tests were green — never before.

- **`core/identity.py`** — name-distance / typosquat detection (Damerau-
  Levenshtein + normalized collision). Corpus-agnostic: the caller passes the
  popular-name set. Identical logic whether you're impersonating `requests` or
  `meta-llama/Llama-3`.
- **`core/finding.py`** — the `Subject` + `Finding` model, level escalation,
  and the `exit_code` contract (`0` clean, `1` on any BLOCK).
- **`core/report.py`** — table / JSON / SARIF renderers over `Finding`. Tool
  name, rule id, and description are parameters, so a second adapter emits under
  its own identity.

## What's NOT shared (and won't be)

Two things stay inside each adapter, on purpose:

1. **Intake.** A package manifest fans out to *N named dependencies*. A model
   reference is *one artifact* (`repo_id` + `revision`) pushed through many
   checks. These produce `Subject`s by completely different means; a single
   generic intake would be an abstraction over a difference that's real.
2. **Decision logic (`evaluate`).** A package's verdict comes from existence +
   age + maturity + name-distance. A model's verdict comes from format policy +
   pickle/byte scan + `trust_remote_code` detection + verified publisher. A
   shared "decide" step would collapse to a config-driven rule engine — the
   premature abstraction we are explicitly refusing until the model gate exists
   in code and the real seams are visible.

The shared parts are the *primitives* and the *output*. Orchestration and
judgment are the adapter's job.

## The package adapter (this repo)

```
slopgate/
  core/            # shared: identity, finding, report
  corpus.py        # package-name corpus  (adapter data)
  manifests.py     # intake: requirements/pyproject/package.json/go.mod -> Dep
  registry.py      # provenance: PyPI / npm / Go proxy -> RegistryInfo
  similarity.py    # binds core.identity to the package corpus
  score.py         # decision: Dep + RegistryInfo + SimilarityHit -> Finding
  cli.py           # orchestration + CI glue
```

## Where the model-hub adapter attaches

When the model gate is built (its threat model and spec already exist), it adds
a sibling package that **reuses `core/` unchanged** and supplies its own:

| Concern | Package adapter | Model adapter (to build) |
| --- | --- | --- |
| Intake | `manifests.py` (→ `Dep`) | hub resolve `repo_id@revision` (→ artifact) |
| Provenance | `registry.py` | HF hub client: format tags, loader code, publisher |
| Identity corpus | `corpus.py` (pkg names) | model-repo names |
| Name-distance | `core.identity.nearest` | **same** (`tail_separator="/"`) |
| Decision | `score.py` (`evaluate`) | model `evaluate`: format policy, pickle/`trust_remote_code`, scan orchestration |
| Output | `core.report` | **same**, with its own `tool`/`rule_id` |

The shared cells are the spine; the differing cells are why the spine stops
where it does.

## Rule for future changes

Promote something into `core/` **only after a second adapter actually needs it
and the first one has shipped using it.** Two real call sites, then extract —
not one call site and a spec.
