"""bubble/layout.h, the bubble's word wrap, built for the laptop and run."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMPILER = shutil.which("g++")


@pytest.mark.skipif(COMPILER is None, reason="no g++ here")
def test_the_bubble_layout(tmp_path):
    program = tmp_path / "bubble_layout_test"
    subprocess.run(
        [COMPILER, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "bubble"),
         str(ROOT / "tests" / "bubble_layout_test.cpp"), "-o", str(program)],
        check=True,
    )
    result = subprocess.run([program], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
