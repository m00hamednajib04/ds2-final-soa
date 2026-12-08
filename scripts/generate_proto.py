"""Generate (or --check) the Python gRPC stubs for protos/evaluation.proto."""

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parent.parent
PROTO_DIR = ROOT / "protos"
OUT_DIR = ROOT / "evaluator" / "generated"
FILES = ["evaluation_pb2.py", "evaluation_pb2.pyi", "evaluation_pb2_grpc.py"]


def generate(out: Path) -> None:
    import grpc_tools

    include = Path(grpc_tools.__file__).parent / "_proto"
    rc = protoc.main(
        [
            "protoc",
            f"-I{PROTO_DIR}",
            f"-I{include}",
            f"--python_out={out}",
            f"--pyi_out={out}",
            f"--grpc_python_out={out}",
            str(PROTO_DIR / "evaluation.proto"),
        ]
    )
    if rc != 0:
        raise SystemExit(f"protoc failed with {rc}")
    grpc_file = out / "evaluation_pb2_grpc.py"
    text = grpc_file.read_text(encoding="utf-8")
    text = re.sub(r"^import evaluation_pb2 as", "from . import evaluation_pb2 as", text, flags=re.M)
    grpc_file.write_text(text, encoding="utf-8", newline="\n")
    for name in FILES:
        path = out / name
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if committed stubs are stale")
    args = parser.parse_args()
    if not args.check:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        generate(OUT_DIR)
        (OUT_DIR / "__init__.py").write_text('"""Generated gRPC stubs."""\n', encoding="utf-8")
        print(f"generated {', '.join(FILES)} in {OUT_DIR.relative_to(ROOT)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        generate(Path(tmp))
        stale = [
            n
            for n in FILES
            if not (OUT_DIR / n).exists()
            or (OUT_DIR / n).read_text(encoding="utf-8") != (Path(tmp) / n).read_text("utf-8")
        ]
    if stale:
        print(f"stale generated files: {stale}; run scripts/generate_proto.py", file=sys.stderr)
        return 1
    print("generated gRPC stubs are up to date")
    return 0


if __name__ == "__main__":
    shutil.which("python")
    raise SystemExit(main())
