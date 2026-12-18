"""The bubble's plain C++ (bubble/layout.h, touch.h, geometry.h), built for the laptop and run."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMPILER = shutil.which("g++")


@pytest.mark.skipif(COMPILER is None, reason="no g++ here")
@pytest.mark.parametrize("name", ["bubble_layout_test", "bubble_touch_test", "bubble_geometry_test"])
def test_the_bubbles_plain_cpp(tmp_path, name):
    program = tmp_path / name
    subprocess.run(
        [COMPILER, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "bubble"),
         str(ROOT / "tests" / f"{name}.cpp"), "-o", str(program)],
        check=True,
    )
    result = subprocess.run([program], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
