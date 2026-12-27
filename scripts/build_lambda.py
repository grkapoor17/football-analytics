"""Build the Lambda deployment zip: footdata + its dependencies, for Linux arm64.

    python scripts/build_lambda.py          # -> dist/footdata-lambda.zip

- Dependencies are downloaded as Linux (manylinux aarch64) wheels, never built on
  this Mac, so nothing macOS-specific ends up in the zip.
- boto3 is left out: the Lambda runtime already includes it.
- The zip is reproducible (sorted entries, fixed timestamps), so its hash only
  changes when code or dependencies change, and Terraform only redeploys then.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "dist" / "lambda-build"
OUT = ROOT / "dist" / "footdata-lambda.zip"
PYTHON_VERSION = "3.13"
DEPENDENCIES = ["requests==2.32.*"]
FIXED_TIME = (2020, 1, 1, 0, 0, 0)


def main() -> int:
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    subprocess.run(
        [
            sys.executable, "-m", "pip", "install", "--quiet",
            "--target", str(BUILD),
            "--platform", "manylinux2014_aarch64",
            "--implementation", "cp",
            "--python-version", PYTHON_VERSION,
            "--only-binary=:all:",
            *DEPENDENCIES,
        ],
        check=True,
    )
    shutil.copytree(ROOT / "footdata", BUILD / "footdata", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in BUILD.rglob("*") if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"))
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(str(path.relative_to(BUILD)), date_time=FIXED_TIME)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    print(f"{OUT.relative_to(ROOT)}: {len(files)} files, {OUT.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
