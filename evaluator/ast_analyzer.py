"""Python AST architecture analysis: structure, imports, complexity, documentation, tests."""

from __future__ import annotations

import ast
import sys
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath

COMPLEXITY_WARN = 10
COMPLEXITY_HIGH = 20
LONG_FUNCTION_LINES = 50
GOD_MODULE_LOC = 500
MAX_PARAMS = 6

FRAMEWORK_CATEGORIES: dict[str, set[str]] = {
    "web": {"django", "flask", "fastapi", "starlette", "aiohttp", "tornado", "bottle", "sanic"},
    "api": {
        "rest_framework",
        "strawberry",
        "graphene",
        "grpc",
        "pydantic",
        "ninja",
        "marshmallow",
        "connexion",
    },
    "database": {
        "sqlalchemy",
        "psycopg2",
        "psycopg",
        "pymongo",
        "sqlite3",
        "peewee",
        "asyncpg",
        "redis",
        "alembic",
        "mysql",
        "pymysql",
        "tortoise",
    },
    "testing": {"pytest", "unittest", "hypothesis", "factory", "faker"},
    "ml": {"sklearn", "torch", "tensorflow", "keras", "xgboost", "lightgbm", "transformers"},
    "llm": {"langchain", "langgraph", "openai", "anthropic", "llama_index", "mcp", "groq"},
    "data": {"pandas", "numpy", "scipy", "polars", "matplotlib", "seaborn", "plotly"},
    "security": {"hashlib", "hmac", "secrets", "cryptography", "bcrypt", "passlib", "jwt"},
}
ORM_BASES = {"Model", "Base", "DeclarativeBase", "SQLModel", "Document"}


@dataclass
class FunctionInfo:
    qualname: str
    line: int
    length: int
    complexity: int
    params: int
    annotated: bool
    has_docstring: bool
    is_async: bool
    decorated: bool
    is_test: bool
    asserts: int


@dataclass
class ClassInfo:
    name: str
    line: int
    bases: list[str]
    methods: int
    is_abstract: bool
    is_dataclass: bool
    properties: int
    is_orm_model: bool


@dataclass
class ModuleInfo:
    path: str
    module: str
    loc: int = 0
    syntax_error: str = ""
    syntax_error_line: int = 0
    has_docstring: bool = False
    is_test_file: bool = False
    classes: list[ClassInfo] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    imports: list[tuple[str, int]] = field(default_factory=list)  # (module, relative level)
    comprehensions: int = 0
    context_managers: int = 0
    exception_handlers: int = 0
    bare_excepts: list[int] = field(default_factory=list)

    def to_summary(self) -> dict:
        return {
            "path": self.path,
            "loc": self.loc,
            "classes": len(self.classes),
            "functions": len(self.functions),
            "max_complexity": max((f.complexity for f in self.functions), default=0),
            "syntax_error": bool(self.syntax_error),
        }


def module_name(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if parts and parts[0] == "src":
        parts = parts[1:]
    return ".".join(parts)


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    return (
        p.name.startswith("test_")
        or p.name.endswith("_test.py")
        or p.name == "conftest.py"
        or "tests" in p.parts
        or "test" in p.parts
    )


def count_loc(source: str) -> int:
    return sum(
        1 for line in source.splitlines() if line.strip() and not line.lstrip().startswith("#")
    )


class _ComplexityVisitor(ast.NodeVisitor):
    """McCabe-style cyclomatic complexity of one function body (nested defs excluded)."""

    def __init__(self) -> None:
        self.complexity = 1

    def visit_FunctionDef(self, node):  # nested functions are measured separately
        return

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        return

    def _branch(self, node):
        self.complexity += 1
        self.generic_visit(node)

    visit_If = visit_For = visit_AsyncFor = visit_While = visit_IfExp = _branch
    visit_ExceptHandler = _branch

    def visit_BoolOp(self, node):
        self.complexity += len(node.values) - 1
        self.generic_visit(node)

    def visit_comprehension(self, node):
        self.complexity += 1 + len(node.ifs)
        self.generic_visit(node)

    def visit_match_case(self, node):
        self.complexity += 1
        self.generic_visit(node)


def function_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    visitor = _ComplexityVisitor()
    for stmt in node.body:
        visitor.visit(stmt)
    return visitor.complexity


def _name_of(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _name_of(node.value)
    if isinstance(node, ast.Call):
        return _name_of(node.func)
    return ""


class _ModuleVisitor(ast.NodeVisitor):
    def __init__(self, info: ModuleInfo) -> None:
        self.info = info
        self.scope: list[str] = []

    def visit_Import(self, node):
        for alias in node.names:
            self.info.imports.append((alias.name, 0))

    def visit_ImportFrom(self, node):
        base = node.module or ""
        if node.level and not base:
            for alias in node.names:
                self.info.imports.append((alias.name, node.level))
        else:
            self.info.imports.append((base, node.level))

    def visit_ClassDef(self, node):
        bases = [_name_of(b) for b in node.bases]
        decorators = [_name_of(d) for d in node.decorator_list]
        body_funcs = [n for n in node.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
        is_abstract = "ABC" in bases or any(
            "abstractmethod" in [_name_of(d) for d in f.decorator_list] for f in body_funcs
        )
        properties = sum(
            1
            for f in body_funcs
            if {"property", "cached_property"} & {_name_of(d) for d in f.decorator_list}
        )
        self.info.classes.append(
            ClassInfo(
                name=".".join([*self.scope, node.name]),
                line=node.lineno,
                bases=[b for b in bases if b],
                methods=len(body_funcs),
                is_abstract=is_abstract,
                is_dataclass="dataclass" in decorators,
                properties=properties,
                is_orm_model=bool(ORM_BASES & set(bases)),
            )
        )
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def _function(self, node, is_async: bool):
        args = node.args
        all_args = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        if args.vararg:
            all_args.append(args.vararg)
        if args.kwarg:
            all_args.append(args.kwarg)
        real_args = [a for a in all_args if a.arg not in {"self", "cls"}]
        annotated = node.returns is not None or any(a.annotation is not None for a in real_args)
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        is_test = self.info.is_test_file and node.name.startswith("test")
        asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(node))
        if is_test and not asserts:
            asserts = sum(
                1
                for n in ast.walk(node)
                if isinstance(n, ast.Attribute)
                and n.attr in {"raises", "assertEqual", "assertTrue"}
                or isinstance(n, ast.Attribute)
                and n.attr.startswith("assert")
            )
        self.info.functions.append(
            FunctionInfo(
                qualname=".".join([*self.scope, node.name]),
                line=node.lineno,
                length=end - node.lineno + 1,
                complexity=function_complexity(node),
                params=len(real_args),
                annotated=annotated,
                has_docstring=ast.get_docstring(node) is not None,
                is_async=is_async,
                decorated=bool(node.decorator_list),
                is_test=is_test,
                asserts=asserts,
            )
        )
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        self._function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node):
        self._function(node, is_async=True)

    def _comprehension(self, node):
        self.info.comprehensions += 1
        self.generic_visit(node)

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = _comprehension

    def visit_With(self, node):
        self.info.context_managers += 1
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def visit_ExceptHandler(self, node):
        self.info.exception_handlers += 1
        if node.type is None:
            self.info.bare_excepts.append(node.lineno)
        self.generic_visit(node)


def parse_module(path: str, source: str) -> tuple[ModuleInfo, ast.Module | None]:
    info = ModuleInfo(path=path, module=module_name(path), is_test_file=is_test_path(path))
    info.loc = count_loc(source)
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError) as exc:
        info.syntax_error = str(getattr(exc, "msg", exc))
        info.syntax_error_line = getattr(exc, "lineno", 0) or 0
        return info, None
    info.has_docstring = ast.get_docstring(tree) is not None
    _ModuleVisitor(info).visit(tree)
    return info, tree


# ---------------------------------------------------------------- import graph


def resolve_import(importer: ModuleInfo, target: str, level: int, internal: set[str]) -> str | None:
    """Return the internal module an import refers to, or None if external."""
    if level:
        package = importer.module.split(".")
        if not importer.path.endswith("__init__.py"):
            package = package[:-1]
        package = package[: len(package) - (level - 1)] if level > 1 else package
        candidate = ".".join([*package, target]) if target else ".".join(package)
    else:
        candidate = target
    parts = candidate.split(".")
    for i in range(len(parts), 0, -1):
        name = ".".join(parts[:i])
        if name in internal:
            return name
    return None


def find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan's strongly connected components; returns components with a cycle."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    result: list[list[str]] = []
    counter = [0]
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10_000))

    def strong(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.get(v, ())):
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in graph.get(v, ()):
                result.append(sorted(comp))

    for node in sorted(graph):
        if node not in index:
            strong(node)
    return sorted(result)


def analyze_imports(modules: list[ModuleInfo]) -> dict:
    internal = {m.module for m in modules if m.module}
    top_internal = {name.split(".")[0] for name in internal}
    stdlib = set(sys.stdlib_module_names)
    graph: dict[str, set[str]] = {m.module: set() for m in modules if m.module}
    external: set[str] = set()
    used_stdlib: set[str] = set()
    for mod in modules:
        for target, level in mod.imports:
            resolved = resolve_import(mod, target, level, internal)
            if resolved:
                if resolved != mod.module:
                    graph.setdefault(mod.module, set()).add(resolved)
                continue
            if level:
                continue
            top = target.split(".")[0]
            if not top or top in top_internal:
                continue
            (used_stdlib if top in stdlib else external).add(top)
    cycles = find_cycles(graph)
    frameworks = {
        cat: sorted(names & (external | used_stdlib)) for cat, names in FRAMEWORK_CATEGORIES.items()
    }
    return {
        "internal_edges": sum(len(v) for v in graph.values()),
        "graph": {k: sorted(v) for k, v in sorted(graph.items()) if v},
        "cycles": cycles,
        "external": sorted(external),
        "stdlib": sorted(used_stdlib),
        "frameworks": frameworks,
    }


def function_records(modules: list[ModuleInfo]) -> list[dict]:
    return [{"file": m.path, **asdict(f)} for m in modules for f in m.functions if not f.is_test]
