"""End-to-end evaluation of one archive: extract → AST → security → tests → report."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from evaluator import ANALYZER_VERSION
from evaluator.ast_analyzer import (
    COMPLEXITY_HIGH,
    COMPLEXITY_WARN,
    GOD_MODULE_LOC,
    LONG_FUNCTION_LINES,
    MAX_PARAMS,
    ModuleInfo,
    analyze_imports,
    parse_module,
)
from evaluator.repository_loader import safe_extract
from evaluator.security_analyzer import analyze_security
from evaluator.test_runner import run_tests

REPORT_SCHEMA = "1.0"
VOLATILE_KEYS = {("tests", "duration_seconds"), ("tests", "output_tail")}
MAX_SOURCE_BYTES = 1024 * 1024
SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}


def _finding(rule_id, category, severity, path, line, description, evidence="", remediation=""):
    return {
        "rule_id": rule_id,
        "category": category,
        "severity": severity,
        "file_path": path,
        "line": line,
        "description": description,
        "evidence": evidence,
        "remediation": remediation,
    }


def architecture_findings(modules: list[ModuleInfo], imports: dict) -> list[dict]:
    findings: list[dict] = []
    for m in modules:
        if m.syntax_error:
            findings.append(
                _finding(
                    "TSK-A200",
                    "SYNTAX",
                    "HIGH",
                    m.path,
                    m.syntax_error_line,
                    f"Syntax error: {m.syntax_error}",
                    remediation="Fix the syntax error; the module cannot be imported.",
                )
            )
            continue
        if m.loc > GOD_MODULE_LOC:
            findings.append(
                _finding(
                    "TSK-A204",
                    "ARCHITECTURE",
                    "LOW",
                    m.path,
                    1,
                    f"Large module ({m.loc} LOC > {GOD_MODULE_LOC})",
                    remediation="Split the module by responsibility.",
                )
            )
        for line in m.bare_excepts:
            findings.append(
                _finding(
                    "TSK-A206",
                    "ARCHITECTURE",
                    "LOW",
                    m.path,
                    line,
                    "Bare 'except:' swallows all errors",
                    remediation="Catch specific exception types.",
                )
            )
        for f in m.functions:
            if f.complexity > COMPLEXITY_WARN:
                findings.append(
                    _finding(
                        "TSK-A201",
                        "COMPLEXITY",
                        "HIGH" if f.complexity > COMPLEXITY_HIGH else "MEDIUM",
                        m.path,
                        f.line,
                        f"Cyclomatic complexity {f.complexity} in {f.qualname}()",
                        evidence=f"complexity={f.complexity} threshold={COMPLEXITY_WARN}",
                        remediation="Extract helper functions or use lookup tables.",
                    )
                )
            if f.length > LONG_FUNCTION_LINES and not f.is_test:
                findings.append(
                    _finding(
                        "TSK-A202",
                        "ARCHITECTURE",
                        "LOW",
                        m.path,
                        f.line,
                        f"Long function {f.qualname}() ({f.length} lines)",
                        evidence=f"length={f.length} threshold={LONG_FUNCTION_LINES}",
                        remediation="Split into smaller, single-purpose functions.",
                    )
                )
            if f.params > MAX_PARAMS:
                findings.append(
                    _finding(
                        "TSK-A205",
                        "ARCHITECTURE",
                        "LOW",
                        m.path,
                        f.line,
                        f"Too many parameters in {f.qualname}() ({f.params})",
                        remediation="Group parameters into a dataclass or object.",
                    )
                )
            if f.is_test and f.asserts == 0:
                findings.append(
                    _finding(
                        "TSK-T303",
                        "TESTING",
                        "LOW",
                        m.path,
                        f.line,
                        f"Test {f.qualname}() has no assertion",
                        remediation="Assert on the behaviour under test.",
                    )
                )
    for cycle in imports["cycles"]:
        findings.append(
            _finding(
                "TSK-A203",
                "ARCHITECTURE",
                "MEDIUM",
                cycle[0].replace(".", "/") + ".py",
                0,
                "Import cycle between " + " -> ".join(cycle),
                remediation="Move shared code into a lower-level module or invert the dependency.",
            )
        )
    return findings


def compute_metrics(modules: list[ModuleInfo], imports: dict, tests: dict, flags: dict) -> dict:
    src = [m for m in modules if not m.is_test_file]
    parsed = [m for m in modules if not m.syntax_error]
    functions = [f for m in src for f in m.functions]
    classes = [c for m in src for c in m.classes]
    test_functions = [f for m in modules if m.is_test_file for f in m.functions if f.is_test]
    n_func = len(functions)
    methods = sum(c.methods for c in classes)
    packages = {str(Path(m.path).parent) for m in modules if m.path.endswith("__init__.py")}
    fw = imports["frameworks"]
    metrics = {
        "python_files": len(modules),
        "test_files": sum(m.is_test_file for m in modules),
        "loc": sum(m.loc for m in src),
        "test_loc": sum(m.loc for m in modules if m.is_test_file),
        "modules": len(src),
        "packages": len(packages),
        "classes": len(classes),
        "functions": n_func,
        "methods": methods,
        "classes_with_inheritance": sum(
            1 for c in classes if [b for b in c.bases if b not in {"object"}]
        ),
        "abstract_classes": sum(c.is_abstract for c in classes),
        "dataclasses": sum(c.is_dataclass for c in classes),
        "properties": sum(c.properties for c in classes),
        "orm_models": sum(c.is_orm_model for c in classes),
        "avg_complexity": round(sum(f.complexity for f in functions) / n_func, 3) if n_func else 0,
        "max_complexity": max((f.complexity for f in functions), default=0),
        "high_complexity_functions": sum(f.complexity > COMPLEXITY_WARN for f in functions),
        "avg_function_length": round(sum(f.length for f in functions) / n_func, 3) if n_func else 0,
        "long_functions": sum(f.length > LONG_FUNCTION_LINES for f in functions),
        "type_hint_ratio": round(sum(f.annotated for f in functions) / n_func, 3) if n_func else 0,
        "docstring_ratio": round(sum(f.has_docstring for f in functions) / n_func, 3)
        if n_func
        else 0,
        "syntax_errors": sum(bool(m.syntax_error) for m in modules),
        "syntax_valid_ratio": round(len(parsed) / len(modules), 3) if modules else 0,
        "internal_import_edges": imports["internal_edges"],
        "import_cycles": len(imports["cycles"]),
        "async_functions": sum(f.is_async for f in functions),
        "decorated_functions": sum(f.decorated for f in functions),
        "comprehensions": sum(m.comprehensions for m in src),
        "context_managers": sum(m.context_managers for m in src),
        "exception_handlers": sum(m.exception_handlers for m in src),
        "bare_excepts": sum(len(m.bare_excepts) for m in src),
        "test_functions": len(test_functions),
        "assert_statements": sum(f.asserts for f in test_functions),
        "tests_collected": tests["collected"],
        "tests_passed": tests["passed"],
        "tests_failed": tests["failed"] + tests["errors"],
        "external_dependencies": len(imports["external"]),
    }
    for category, names in fw.items():
        metrics[f"{category}_libs"] = len(names)
    metrics.update(flags)
    return metrics


def report_digest(report: dict) -> str:
    clone = json.loads(json.dumps(report))
    clone.pop("report_digest", None)
    for section, key in VOLATILE_KEYS:
        clone.get(section, {}).pop(key, None)
    canonical = json.dumps(clone, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def evaluate_archive(
    data: bytes,
    *,
    expected_sha256: str = "",
    run_test_suite: bool = True,
    test_timeout: float = 60,
    on_stage: Callable[[str], None] | None = None,
) -> dict:
    stage = on_stage or (lambda _s: None)
    workspace = Path(tempfile.mkdtemp(prefix="tsk-eval-"))
    try:
        stage("extracting")
        repo = safe_extract(data, workspace / "src", expected_sha256)
        stage("static_analysis")
        modules: list[ModuleInfo] = []
        trees = {}
        for rel in repo.python_files:
            raw = (repo.root / rel).read_bytes()[:MAX_SOURCE_BYTES]
            source = raw.decode("utf-8", errors="replace")
            info, tree = parse_module(rel, source)
            modules.append(info)
            if tree is not None:
                trees[rel] = (tree, source)
        imports = analyze_imports(modules)
        findings = architecture_findings(modules, imports)
        stage("security_analysis")
        for rel, (tree, source) in trees.items():
            findings.extend(analyze_security(rel, tree, source))
        stage("testing")
        has_tests = any(m.is_test_file and m.functions for m in modules)
        if run_test_suite:
            tests = run_tests(repo.root, workspace / "sandbox", has_tests, timeout=test_timeout)
        else:
            from evaluator.test_runner import empty_summary

            tests = empty_summary("SKIPPED", "test execution disabled by caller")
        if not has_tests:
            findings.append(
                _finding(
                    "TSK-T301",
                    "TESTING",
                    "MEDIUM",
                    ".",
                    0,
                    "No automated tests found",
                    remediation="Add pytest tests under tests/.",
                )
            )
        elif tests["status"] in {"FAILED", "ERROR", "TIMEOUT"}:
            findings.append(
                _finding(
                    "TSK-T302",
                    "TESTING",
                    "MEDIUM",
                    ".",
                    0,
                    f"Test suite did not pass ({tests['status']}: {tests['failed']} failed, "
                    f"{tests['errors']} errors)",
                    remediation="Fix failing tests before requesting a credential.",
                )
            )
        metrics = compute_metrics(modules, imports, tests, repo.devops_flags())
        metrics["tests_executed"] = int(tests["collected"] > 0)
        findings.sort(
            key=lambda f: (SEVERITY_ORDER[f["severity"]], f["file_path"], f["line"], f["rule_id"])
        )
        report = {
            "schema_version": REPORT_SCHEMA,
            "analyzer_version": ANALYZER_VERSION,
            "archive_sha256": repo.sha256,
            "files": {
                "total": len(repo.files),
                "python": len(repo.python_files),
                "manifest": [f for f in repo.files if not f.endswith(".py")][:200],
            },
            "metrics": metrics,
            "imports": imports,
            "modules": [m.to_summary() for m in modules],
            "findings": findings,
            "tests": tests,
        }
        report["report_digest"] = report_digest(report)
        stage("done")
        return report
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
