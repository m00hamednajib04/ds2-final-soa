"""Deterministic security-pattern detection (Bandit-style rule families, own rule IDs).

Limitations: static pattern matching only. It cannot prove code is secure; it misses
vulnerabilities expressed through indirection (aliases, dynamic attribute access, data flow
across functions). Precision/recall on a labelled corpus are reported in docs.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

SECRET_NAME = re.compile(
    r"(pass(word|wd)?|secret|token|api[_-]?key|apikey|private[_-]?key|access[_-]?key|credential)",
    re.I,
)
SQL_KEYWORDS = re.compile(r"\b(select|insert|update|delete|drop|create|alter)\b", re.I)
AWS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
PRIVATE_KEY_BLOCK = re.compile(r"-----BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")
PLACEHOLDERS = {"", "changeme", "change-me", "xxx", "todo", "<secret>", "your-secret-here"}
DESERIALIZERS = {
    ("pickle", "loads"),
    ("pickle", "load"),
    ("cPickle", "loads"),
    ("marshal", "loads"),
    ("marshal", "load"),
    ("dill", "loads"),
    ("shelve", "open"),
    ("jsonpickle", "decode"),
}


@dataclass(frozen=True)
class Rule:
    rule_id: str
    severity: str
    title: str
    remediation: str


RULES = {
    r.rule_id: r
    for r in [
        Rule("TSK-S101", "HIGH", "Use of eval()", "Parse data with ast.literal_eval or json."),
        Rule("TSK-S102", "HIGH", "Use of exec()", "Remove dynamic code execution."),
        Rule(
            "TSK-S103",
            "HIGH",
            "Unsafe deserialization",
            "Never unpickle untrusted data; use JSON or a schema-validated format.",
        ),
        Rule(
            "TSK-S104",
            "MEDIUM",
            "yaml.load without SafeLoader",
            "Use yaml.safe_load or Loader=yaml.SafeLoader.",
        ),
        Rule(
            "TSK-S105",
            "HIGH",
            "subprocess call with shell=True",
            "Pass an argument list with shell=False and validate inputs.",
        ),
        Rule(
            "TSK-S106",
            "HIGH",
            "OS command execution via os.system/os.popen",
            "Use subprocess.run([...], shell=False).",
        ),
        Rule(
            "TSK-S107",
            "MEDIUM",
            "Hard-coded secret",
            "Load secrets from environment variables or a secret manager.",
        ),
        Rule(
            "TSK-S108",
            "HIGH",
            "SQL built with string formatting (possible injection)",
            "Use parameterised queries (cursor.execute(sql, params)) or the ORM.",
        ),
        Rule(
            "TSK-S109",
            "MEDIUM",
            "TLS certificate verification disabled",
            "Remove verify=False; configure a CA bundle instead.",
        ),
        Rule(
            "TSK-S110",
            "LOW",
            "Weak hash algorithm (MD5/SHA1)",
            "Use hashlib.sha256 or a password hash (bcrypt/argon2) for credentials.",
        ),
        Rule(
            "TSK-S111",
            "LOW",
            "Debug mode enabled in code",
            "Read DEBUG from configuration and disable it in production.",
        ),
        Rule(
            "TSK-S112",
            "LOW",
            "Insecure temporary file (tempfile.mktemp)",
            "Use tempfile.mkstemp or NamedTemporaryFile.",
        ),
        Rule(
            "TSK-S113",
            "HIGH",
            "Embedded credential material (cloud key or private key)",
            "Revoke the credential and remove it from the repository history.",
        ),
        Rule(
            "TSK-S114",
            "HIGH",
            "Pytest hook or test-outcome manipulation in conftest.py",
            "Remove pytest_runtest_makereport / hookimpl overrides from conftest.py.",
        ),
    ]
}


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _is_true(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _kw(call: ast.Call, name: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _string_parts(node: ast.expr) -> str:
    """Concatenate literal string fragments of an expression (for SQL keyword detection)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_string_parts(v) for v in node.values)
    if isinstance(node, ast.BinOp):
        return _string_parts(node.left) + " " + _string_parts(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return _string_parts(node.func.value)
    return ""


def _is_dynamic_sql(node: ast.expr) -> bool:
    if isinstance(node, ast.JoinedStr):
        dynamic = any(isinstance(v, ast.FormattedValue) for v in node.values)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod):
        dynamic = True
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        dynamic = True
    else:
        return False
    return dynamic and bool(SQL_KEYWORDS.search(_string_parts(node)))


def _secret_value(node: ast.expr | None) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and len(node.value) >= 6
        and node.value.strip().lower() not in PLACEHOLDERS
    )


class _SecurityVisitor(ast.NodeVisitor):
    def __init__(self, path: str, lines: list[str]) -> None:
        self.path = path
        self.lines = lines
        self.findings: list[dict] = []
        self.sql_vars: dict[str, int] = {}

    def _add(self, rule_id: str, node: ast.AST, *, redact: bool = False, detail: str = "") -> None:
        rule = RULES[rule_id]
        line = getattr(node, "lineno", 0)
        evidence = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        if redact:
            evidence = re.sub(r"(['\"]).{2,}?\1", r"\1***redacted***\1", evidence)
        self.findings.append(
            {
                "rule_id": rule_id,
                "category": "SECURITY",
                "severity": rule.severity,
                "file_path": self.path,
                "line": line,
                "description": rule.title + (f": {detail}" if detail else ""),
                "evidence": evidence[:200],
                "remediation": rule.remediation,
            }
        )

    # -- calls
    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        short = name.rsplit(".", 1)[-1]
        module = name.rsplit(".", 1)[0] if "." in name else ""
        if name == "eval":
            self._add("TSK-S101", node)
        elif name == "exec":
            self._add("TSK-S102", node)
        elif (module.rsplit(".", 1)[-1], short) in DESERIALIZERS:
            self._add("TSK-S103", node, detail=name)
        elif name in {"yaml.load", "yaml.load_all"}:
            loader = _kw(node, "Loader") or (node.args[1] if len(node.args) > 1 else None)
            if loader is None or "Safe" not in _dotted(loader):
                self._add("TSK-S104", node)
        elif module.endswith("subprocess") or short in {"Popen", "check_output", "check_call"}:
            if _is_true(_kw(node, "shell")):
                self._add("TSK-S105", node, detail=name)
        elif name in {"os.system", "os.popen", "os.execl", "os.execlp", "os.spawnl"}:
            self._add("TSK-S106", node, detail=name)
        elif name in {"tempfile.mktemp", "mktemp"}:
            self._add("TSK-S112", node)
        weak_hash = short in {"md5", "sha1"} and (module.endswith("hashlib") or module == "")
        if weak_hash and not isinstance(_kw(node, "usedforsecurity"), ast.Constant):
            self._add("TSK-S110", node, detail=short)
        if name == "hashlib.new" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and str(arg.value).lower() in {"md5", "sha1"}:
                self._add("TSK-S110", node, detail=str(arg.value))
        verify = _kw(node, "verify")
        if isinstance(verify, ast.Constant) and verify.value is False:
            self._add("TSK-S109", node)
        if short in {"execute", "executemany", "raw", "executescript"} and node.args:
            first = node.args[0]
            if _is_dynamic_sql(first) or (
                isinstance(first, ast.Name) and first.id in self.sql_vars
            ):
                self._add("TSK-S108", node)
        for kw in node.keywords:
            if kw.arg and SECRET_NAME.search(kw.arg) and _secret_value(kw.value):
                self._add("TSK-S107", node, redact=True, detail=f"keyword '{kw.arg}'")
        self.generic_visit(node)

    # -- assignments
    def _check_target(self, target: ast.expr, value: ast.expr, node: ast.AST) -> None:
        name = _dotted(target) if not isinstance(target, ast.Subscript) else ""
        if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
            name = str(target.slice.value)
        leaf = name.rsplit(".", 1)[-1]
        if leaf and SECRET_NAME.search(leaf) and _secret_value(value):
            self._add("TSK-S107", node, redact=True, detail=f"'{leaf}'")
        if leaf.upper() == "DEBUG" and _is_true(value):
            self._add("TSK-S111", node)
        if isinstance(target, ast.Name) and _is_dynamic_sql(value):
            self.sql_vars[target.id] = getattr(node, "lineno", 0)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._check_target(target, node.value, node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._check_target(node.target, node.value, node)
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        for key, value in zip(node.keys, node.values, strict=False):
            if (
                isinstance(key, ast.Constant)
                and isinstance(key.value, str)
                and SECRET_NAME.search(key.value)
                and _secret_value(value)
            ):
                self._add("TSK-S107", node, redact=True, detail=f"key '{key.value}'")
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and (
            AWS_KEY.search(node.value) or PRIVATE_KEY_BLOCK.search(node.value)
        ):
            self._add("TSK-S113", node, redact=True)


def analyze_security(path: str, tree: ast.Module, source: str) -> list[dict]:
    visitor = _SecurityVisitor(path, source.splitlines())
    visitor.visit(tree)
    if Path(path).name == "conftest.py":
        tamper_hooks = {
            "pytest_runtest_makereport",
            "pytest_collection_modifyitems",
            "pytest_sessionfinish",
        }
        lines = source.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in tamper_hooks:
                visitor._add("TSK-S114", node, detail=f"hook '{node.name}'")
            elif isinstance(node, ast.Attribute) and node.attr == "hookimpl":
                visitor._add("TSK-S114", node, detail="pytest.hookimpl")
            elif isinstance(node, ast.Name) and node.id == "hookwrapper":
                visitor._add("TSK-S114", node, detail="hookwrapper")
        if any("junit" in ln.lower() for ln in lines):
            visitor._add("TSK-S114", tree, detail="references junit output")
    unique = {(f["rule_id"], f["line"], f["description"]): f for f in visitor.findings}
    return sorted(unique.values(), key=lambda f: (f["file_path"], f["line"], f["rule_id"]))
