import subprocess
import sys

import review_agent
from review_agent.main import main


def test_package_imports() -> None:
    assert review_agent.__version__


def test_main_starts() -> None:
    assert main([]) == 0


def test_module_entry_point_runs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "review_agent", "--version"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert review_agent.__version__ in result.stdout
