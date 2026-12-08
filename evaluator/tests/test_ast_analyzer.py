from evaluator.ast_analyzer import analyze_imports, find_cycles, parse_module


def test_complexity_counts_decision_points():
    src = (
        "def f(a, b):\n"
        "    if a and b:\n"
        "        return 1\n"
        "    for i in a:\n"
        "        while i:\n"
        "            i -= 1\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError:\n"
        "        pass\n"
        "    return [x for x in b if x]\n"
    )
    info, _ = parse_module("m.py", src)
    # 1 + if + and + for + while + except + comprehension(for + if) = 8
    assert info.functions[0].complexity == 8


def test_nested_functions_measured_separately():
    src = "def outer():\n    def inner(x):\n        if x:\n            return 1\n    return inner\n"
    info, _ = parse_module("m.py", src)
    by_name = {f.qualname: f.complexity for f in info.functions}
    assert by_name == {"outer": 1, "outer.inner": 2}


def test_structure_typing_docstrings_and_classes():
    src = (
        '"""Module doc."""\n'
        "from dataclasses import dataclass\n\n"
        "@dataclass\nclass A:\n    x: int\n\n"
        "class B(A):\n"
        '    def m(self, y: int) -> int:\n        """Doc."""\n        return y\n'
        "    @property\n    def p(self):\n        return 1\n"
    )
    info, _ = parse_module("pkg/mod.py", src)
    assert info.has_docstring and info.module == "pkg.mod"
    classes = {c.name: c for c in info.classes}
    assert classes["A"].is_dataclass and classes["B"].bases == ["A"]
    assert classes["B"].properties == 1
    fn = {f.qualname: f for f in info.functions}
    assert fn["B.m"].annotated and fn["B.m"].has_docstring
    assert not fn["B.p"].annotated


def test_syntax_error_reported_not_raised():
    info, tree = parse_module("bad.py", "def broken(:\n  pass\n")
    assert tree is None and info.syntax_error and info.syntax_error_line == 1


def test_import_resolution_and_framework_detection():
    a, _ = parse_module(
        "pkg/a.py", "from . import b\nimport django\nimport os\nimport numpy as np\n"
    )
    b, _ = parse_module("pkg/b.py", "from pkg.a import x\nimport sqlite3\n")
    init, _ = parse_module("pkg/__init__.py", "")
    result = analyze_imports([a, b, init])
    assert result["graph"] == {"pkg.a": ["pkg.b"], "pkg.b": ["pkg.a"]}
    assert result["cycles"] == [["pkg.a", "pkg.b"]]
    assert result["external"] == ["django", "numpy"]
    assert "os" in result["stdlib"] and "sqlite3" in result["stdlib"]
    assert result["frameworks"]["web"] == ["django"]
    assert result["frameworks"]["database"] == ["sqlite3"]


def test_find_cycles_self_loop_and_dag():
    assert find_cycles({"a": {"b"}, "b": {"c"}, "c": set()}) == []
    assert find_cycles({"a": {"a"}}) == [["a"]]


def test_test_functions_detected_only_in_test_files():
    info, _ = parse_module(
        "tests/test_x.py", "def test_a():\n    assert 1\n\ndef helper():\n    pass\n"
    )
    tests = [f for f in info.functions if f.is_test]
    assert [f.qualname for f in tests] == ["test_a"] and tests[0].asserts == 1
    src_info, _ = parse_module("app.py", "def test_like():\n    pass\n")
    assert not src_info.functions[0].is_test
