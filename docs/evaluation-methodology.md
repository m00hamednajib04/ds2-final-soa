# Evaluation methodology

What is measured, how it becomes a competency level, how it is compared with job profiles, and how
the quality of the analysers themselves is measured. Everything here is deterministic except the
optional LLM wording of defense questions, which never feeds back into scores.

## 1. Evaluation pipeline (evaluator container)

1. **Safe extraction** (`evaluator/repository_loader.py`): ZIP ≤ 10 MiB, ≤ 2000 members,
   ≤ 50 MiB uncompressed, ≤ 5 MiB per file, compression ratio ≤ 100 (zip-bomb guard), no absolute
   paths, no `..`, no symlinks, SHA-256 must match the value sent over gRPC. Vendored directories
   (`.git`, `venv`, `node_modules`, `__pycache__`, …) are skipped.
2. **AST analysis** (`evaluator/ast_analyzer.py`, Python `ast` only, code is never imported):
   syntax validity per module, classes/methods/inheritance, functions and parameters, cyclomatic
   complexity, function length, type-hint and docstring coverage, idioms (comprehensions, context
   managers, decorators), imports resolved to internal modules or third-party frameworks, internal
   import cycles (Tarjan SCC), test functions and assertions.
3. **Security analysis** (`evaluator/security_analyzer.py`): rules TSK-S101…S113 (§3).
4. **Tests** (`evaluator/test_runner.py` + `sandbox.py`): `pytest` with JUnit XML inside the
   resource-limited sandbox (see [security.md](security.md)); result `PASSED`, `FAILED`, `ERROR`,
   `NO_TESTS`, `TIMEOUT` or `SKIPPED` with counts.
5. **Report** (`evaluator/pipeline.py`): metrics, findings sorted by severity, test summary,
   frameworks, modules. `report_digest` = SHA-256 of the canonical JSON excluding volatile fields
   (test duration and output tail). Same archive + same analyzer version ⇒ same digest
   (`test_reports_are_distinguishable_and_reproducible`).

### Cyclomatic complexity

McCabe-style per function (`_ComplexityVisitor`): start at 1, +1 for each `if`/`elif`, `for`,
`async for`, `while`, conditional expression and `except` handler, + (operands − 1) for each
`and`/`or` chain, +1 per comprehension loop plus +1 per comprehension `if`, +1 per `match` case.
Nested functions are measured separately. Thresholds: warning > 10 (MEDIUM), high > 20 (HIGH).

### Architecture and testing rules

| Rule | Severity | Condition |
|------|----------|-----------|
| TSK-A200 | HIGH | Syntax error in a module |
| TSK-A201 | MEDIUM / HIGH | Cyclomatic complexity > 10 / > 20 |
| TSK-A202 | LOW | Function longer than 50 lines |
| TSK-A203 | MEDIUM | Internal import cycle |
| TSK-A204 | LOW | Module larger than 500 LOC |
| TSK-A205 | LOW | More than 6 parameters |
| TSK-A206 | LOW | Bare `except:` |
| TSK-T301 | MEDIUM | No automated tests found |
| TSK-T302 | MEDIUM | Test suite did not pass |
| TSK-T303 | LOW | Test function without assertion |

## 2. Findings format

Every finding has `rule_id`, `category` (SYNTAX, COMPLEXITY, ARCHITECTURE, SECURITY, TESTING),
`severity` (HIGH, MEDIUM, LOW, INFO), `file_path`, `line`, `description`, `evidence` (secret values
are redacted) and `remediation`. They are persisted as `ArchitectureFinding` rows.

## 3. Security rules (deterministic, Bandit-family equivalents)

| Rule | Severity | Pattern |
|------|----------|---------|
| TSK-S101 | HIGH | `eval()` |
| TSK-S102 | HIGH | `exec()` |
| TSK-S103 | HIGH | Unsafe deserialization (`pickle`/`cPickle`/`marshal`/`dill` load(s), `shelve.open`, `jsonpickle.decode`) |
| TSK-S104 | MEDIUM | `yaml.load` without SafeLoader |
| TSK-S105 | HIGH | `subprocess` with `shell=True` |
| TSK-S106 | HIGH | `os.system` / `os.popen` |
| TSK-S107 | MEDIUM | Hard-coded secret (assignment, keyword argument or dict key with a secret-like name) |
| TSK-S108 | HIGH | SQL built with f-string / `%` / `+` / `.format` passed to `execute` |
| TSK-S109 | MEDIUM | `verify=False` (TLS verification disabled) |
| TSK-S110 | LOW | MD5 / SHA1 |
| TSK-S111 | LOW | `debug=True` / `DEBUG = True` |
| TSK-S112 | LOW | `tempfile.mktemp` |
| TSK-S113 | HIGH | Embedded cloud key or private-key material |

**A static scanner never proves that code is secure.** Aliased imports, indirect calls
(`getattr(os, "system")`) and SQL built in helper functions are known false negatives; they are in
the labelled corpus on purpose and are counted in the metrics below.

## 4. Competency scoring (`skills/competency_engine.py`)

For each competency *c* with signals *i* (defined in `data/competencies.json`, weights sum to 1):

```
score(c) = 100 × Σ_i weight_i × normalised_i          ∈ [0, 100]
normalised_i = ratio:   clamp(value, 0, 1)
               cap:     min(value / cap, 1)
               boolean: 1 if value > 0 else 0
               inverse: (1 at value ≤ good, 0 at value ≥ bad, linear between) × evidence_factor
evidence_factor = min(loc / 200, 1)
level(c) = highest band with score ≥ min_score   (0:0, 1:10, 2:30, 3:50, 4:70, 5:85)
```

* The evidence factor stops "no problems found in 5 lines of code" from scoring as mastery.
* An empty repository scores 0 everywhere (`test_empty_repository_scores_zero`).
* Each `CompetencyAssessment.explanation` stores every signal's metric, raw value, mode,
  normalised value, weight and contribution; contributions sum to the score
  (`test_score_is_sum_of_explained_contributions`). The dashboard shows this table under
  "Why these scores?".
* Derived metrics include `security_risk_per_kloc` = Σ severity weight (HIGH 5, MEDIUM 2, LOW 0.5)
  / max(kLOC, 0.1), `tests_passed_ratio`, `inheritance_ratio`, `idiom_density`, etc.

Signals measure the **presence of practices in one repository**, not a person's mastery; the oral
defense exists to check authorship and understanding.

## 5. Job-market alignment and skill gaps (`skills/job_market.py`)

For a profile with requirements *(competency, required_level, weight)*:

```
alignment = 100 × Σ weight × min(demonstrated_level / required_level, 1) / Σ weight
gap       = required_level − demonstrated_level          (only when > 0)
severity  = CRITICAL if gap ≥ 3, MAJOR if gap = 2, MINOR if gap = 1
priority  = weight × gap / 5
```

Each gap carries a textual explanation naming the two weakest signals and the competency's
improvement actions. The learning plan aggregates gaps per competency across profiles (sum of
priorities, highest target level) and is ordered by total priority. Profiles and their weights are
**synthetic, representative estimates** (see [competency-taxonomy.md](competency-taxonomy.md)), not
labour-market statistics.

## 6. Anomaly detection (`skills/anomaly.py`)

Purpose: flag evaluation profiles that look unusual (bulk-generated code, hollow tests that game
the test signal, minified code, pathological complexity) for **human review**; never to change a
score automatically.

* Features (10): `loc`, `functions`, `avg_complexity`, `max_complexity`, `test_ratio`,
  `tests_passed_ratio`, `security_risk_per_kloc`, `type_hint_ratio`, `docstring_ratio`,
  `avg_function_length` (log-scaled where heavy-tailed).
* Model: `IsolationForest(n_estimators=200, contamination=0.1, random_state=7)` **OR** any feature
  with |z| > 4 against the training distribution.
* Data: `data/evaluation_fixtures/anomaly_dataset.json`, 440 **synthetic labelled** samples
  (seed 42), generated by `scripts/generate_anomaly_dataset.py`; 308 train / 132 held-out test
  (10 anomalies in test).
* Hyper-parameters chosen on a validation split carved from the training set only.

Held-out test results (`reports/ml_metrics.json`, `make ml-metrics`):

| Model | Precision | Recall | F1 |
|-------|-----------|--------|----|
| IsolationForest | 0.5556 | 1.0 | 0.7143 |
| z-score baseline (\|z\| > 4) | 0.8333 | 0.5 | 0.625 |
| Production rule (IF OR z) | 0.5556 | 1.0 | 0.7143 |

The production rule favours recall (every synthetic anomaly is caught) at the price of 8 false
positives among 122 normal test samples — acceptable for a review flag, not for automatic action.

## 7. Security analyser quality

Labelled corpus `data/evaluation_fixtures/security_corpus.json`: 38 snippets (positives, negatives,
known hard cases). Scored per (snippet, rule) pair by `evaluator/metrics.py`:

| TP | FP | FN | Precision | Recall | F1 |
|----|----|----|-----------|--------|----|
| 22 | 1 | 3 | 0.9565 | 0.88 | 0.9167 |

Misses: aliased `pickle` import, `getattr(os, "system")`, SQL built in a helper function; false
positive: an identifier named like a token. These are documented limitations, not bugs to hide.

## 8. Eligibility for a credential

`W3CVerifiableCredentialMinterSkill` requires all of: no syntax errors, no HIGH security finding,
tests `PASSED` with ≥ 1 collected test, and ≥ 3 competencies at level ≥ 2. Eligibility is necessary
but not sufficient: a REVIEWER must approve after the oral defense.
