# Competency taxonomy and job-market dataset

Generated from `data/competencies.json` (v1.0.0) and `data/job_profiles.json` (v1.0.0, taxonomy v1.0.0). Both files are versioned; every evaluation run stores the versions it used (`EvaluationRun.taxonomy_version`, `dataset_version`).

> Representative taxonomy for demonstration; areas inspired by ESCO and the European e-Competence Framework (e-CF). Not an official classification.
>
> Synthetic, representative job profiles for Tunisia (TN) and the European Union (EU). They do NOT represent measured labour-market statistics. ISCO-08 unit-group codes are given for orientation only.

## Level bands

| Level | Minimum score |
|---|---|
| 0 | 0 |
| 1 | 10 |
| 2 | 30 |
| 3 | 50 |
| 4 | 70 |
| 5 | 85 |

## Competencies and their evidence signals

Signal modes: `ratio` value in [0,1]; `cap` min(value/cap, 1); `boolean` 1 if value > 0; `inverse` 1 at ≤ good, 0 at ≥ bad, linear between, multiplied by the evidence factor min(loc/200, 1). Weights of each competency sum to 1.

### PY_CORE — Python programming (PROGRAMMING)

Writes syntactically valid, idiomatic, documented and typed Python.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| syntax_valid | `syntax_valid_ratio` | ratio | — | 0.25 |
| code_volume | `loc` | cap | cap=800 | 0.15 |
| decomposition | `functions_per_module` | cap | cap=4 | 0.15 |
| idioms | `idiom_density` | cap | cap=0.5 | 0.15 |
| type_hints | `type_hint_ratio` | ratio | — | 0.15 |
| docstrings | `docstring_ratio` | ratio | — | 0.15 |

Improvement actions (used in gap recommendations and the learning plan):

- Add type hints to public functions and run a type checker.
- Document modules and public functions with docstrings.
- Use comprehensions, context managers and decorators where they simplify code.

### OOP — Object-oriented programming (PROGRAMMING)

Models the domain with classes, inheritance/composition and encapsulation.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| class_usage | `classes` | cap | cap=6 | 0.35 |
| inheritance | `inheritance_ratio` | cap | cap=0.3 | 0.2 |
| cohesive_classes | `methods_per_class` | cap | cap=3 | 0.25 |
| oop_features | `oop_features` | cap | cap=3 | 0.2 |

Improvement actions (used in gap recommendations and the learning plan):

- Model core domain concepts as classes with clear responsibilities.
- Use dataclasses, properties and abstract base classes for explicit contracts.

### SW_ARCH — Software architecture (ENGINEERING)

Organises code into cohesive packages with acyclic dependencies and small functions.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| modularity | `modules` | cap | cap=8 | 0.2 |
| packaging | `packages` | cap | cap=2 | 0.15 |
| internal_dependencies | `internal_import_edges` | cap | cap=6 | 0.15 |
| acyclic_imports | `import_cycles` | inverse | good=0, bad=3 | 0.15 |
| low_complexity | `avg_complexity` | inverse | good=3, bad=12 | 0.2 |
| small_functions | `long_function_ratio` | inverse | good=0, bad=0.3 | 0.15 |

Improvement actions (used in gap recommendations and the learning plan):

- Split large modules into packages with single responsibilities.
- Break circular imports by introducing interfaces or moving shared code.
- Refactor functions above complexity 10 or 50 lines.

### API_DEV — API development (ENGINEERING)

Builds web or RPC APIs with a framework and validated contracts.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| web_framework | `web_frameworks` | cap | cap=1 | 0.4 |
| api_tooling | `api_frameworks` | cap | cap=2 | 0.35 |
| async_io | `async_functions` | cap | cap=3 | 0.25 |

Improvement actions (used in gap recommendations and the learning plan):

- Expose functionality through a REST/GraphQL/gRPC API with a framework.
- Validate request payloads with schemas (serializers, pydantic, protobuf).

### DB_ENG — Database engineering (DATA)

Persists data with an ORM or driver using safe, parameterised queries.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| database_usage | `database_libs` | cap | cap=1 | 0.5 |
| orm_models | `orm_models` | cap | cap=3 | 0.25 |
| safe_queries | `sql_injection_findings` | inverse | good=0, bad=2 | 0.25 |

Improvement actions (used in gap recommendations and the learning plan):

- Use an ORM or a driver with parameterised queries.
- Never build SQL with string formatting; use placeholders.

### TESTING — Software testing (QUALITY)

Writes automated tests that run and pass.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| test_presence | `test_functions` | cap | cap=10 | 0.3 |
| assertions | `assert_statements` | cap | cap=20 | 0.15 |
| tests_executed | `tests_executed` | boolean | — | 0.15 |
| tests_passing | `tests_passed_ratio` | ratio | — | 0.4 |

Improvement actions (used in gap recommendations and the learning plan):

- Add pytest unit tests for each public function.
- Keep the test suite green; fix or remove failing tests.

### SECURITY — Secure coding (SECURITY)

Avoids dangerous patterns and handles secrets and errors safely.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| finding_density | `security_risk_per_kloc` | inverse | good=0, bad=10 | 0.6 |
| high_severity | `high_security_findings` | inverse | good=0, bad=2 | 0.25 |
| security_libraries | `security_libs` | cap | cap=1 | 0.15 |

Improvement actions (used in gap recommendations and the learning plan):

- Remove eval/exec, pickle on untrusted data and shell=True subprocess calls.
- Load secrets from the environment, never from source code.
- Use parameterised SQL and yaml.safe_load.

### DEVOPS — DevOps and delivery (OPERATIONS)

Makes software reproducible to build, run and deliver.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| dependency_manifest | `has_dependency_manifest` | boolean | — | 0.3 |
| containerisation | `has_dockerfile` | boolean | — | 0.25 |
| continuous_integration | `has_ci` | boolean | — | 0.3 |
| automation | `has_task_runner` | boolean | — | 0.15 |

Improvement actions (used in gap recommendations and the learning plan):

- Declare dependencies in pyproject.toml or requirements.txt.
- Add a Dockerfile and a CI workflow that runs the tests.

### AI_ENG — AI engineering (AI)

Builds machine-learning or LLM-based components.

| Signal | Metric | Mode | Parameters | Weight |
|---|---|---|---|---|
| ml_libraries | `ml_libs` | cap | cap=1 | 0.45 |
| llm_libraries | `llm_libs` | cap | cap=1 | 0.3 |
| data_tooling | `data_libs` | cap | cap=2 | 0.25 |

Improvement actions (used in gap recommendations and the learning plan):

- Build and evaluate a model with scikit-learn or PyTorch.
- Report evaluation metrics (precision, recall, F1) for ML components.

## Job profiles

| Code | Title | Market | Category | ISCO-08 group | Requirements (competency: level × weight) |
|---|---|---|---|---|---|
| TN-JR-PY-BACKEND | Junior Python Backend Developer | TN | BACKEND | 2512 | PY_CORE: 3 × 0.25; OOP: 2 × 0.1; API_DEV: 3 × 0.2; DB_ENG: 2 × 0.15; TESTING: 2 × 0.15; SECURITY: 2 × 0.1; DEVOPS: 1 × 0.05 |
| TN-DJANGO-DEV | Django Web Developer | TN | WEB | 2513 | PY_CORE: 3 × 0.2; OOP: 3 × 0.15; API_DEV: 3 × 0.2; DB_ENG: 3 × 0.15; TESTING: 2 × 0.1; SECURITY: 2 × 0.1; SW_ARCH: 2 × 0.1 |
| TN-DATA-ML-JR | Junior Data / ML Engineer | TN | AI | 2511 | PY_CORE: 3 × 0.3; AI_ENG: 3 × 0.35; DB_ENG: 2 × 0.15; TESTING: 1 × 0.1; SW_ARCH: 1 × 0.1 |
| TN-QA-AUTOMATION | QA Automation Engineer (Python) | TN | QUALITY | 2519 | PY_CORE: 2 × 0.25; TESTING: 4 × 0.45; DEVOPS: 2 × 0.2; SECURITY: 1 × 0.1 |
| EU-BACKEND-SE | Backend Software Engineer | EU | BACKEND | 2512 | PY_CORE: 4 × 0.2; OOP: 3 × 0.1; SW_ARCH: 3 × 0.15; API_DEV: 4 × 0.15; DB_ENG: 3 × 0.1; TESTING: 3 × 0.1; SECURITY: 3 × 0.1; DEVOPS: 3 × 0.1 |
| EU-ML-ENGINEER | Machine Learning Engineer | EU | AI | 2511 | PY_CORE: 4 × 0.2; AI_ENG: 4 × 0.35; SW_ARCH: 3 × 0.1; TESTING: 3 × 0.1; DEVOPS: 3 × 0.15; DB_ENG: 2 × 0.1 |
| EU-DEVSECOPS | DevSecOps Engineer (Python) | EU | SECURITY | 2529 | PY_CORE: 3 × 0.15; SECURITY: 4 × 0.35; DEVOPS: 4 × 0.3; TESTING: 3 × 0.1; SW_ARCH: 2 × 0.1 |
| EU-GRAD-SWE | Graduate Software Engineer | EU | GENERAL | 2512 | PY_CORE: 3 × 0.25; OOP: 3 × 0.2; SW_ARCH: 2 × 0.15; TESTING: 2 × 0.2; SECURITY: 2 × 0.1; DEVOPS: 1 × 0.1 |

Every profile carries `source_note`: *Synthetic representative profile; levels and weights are expert estimates, not labour-market statistics.*

