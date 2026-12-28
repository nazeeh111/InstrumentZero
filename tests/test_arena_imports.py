"""Exercise the narrow diagnostic path without loading the unrelated signal stack."""

import subprocess
import sys
from pathlib import Path


def test_spring_replay_needs_only_numerical_primitives():
    root = Path(__file__).parents[1]
    code = """import sys
from instrumentzero.cli import main
assert main(['arena', 'verify', 'examples/arena/closed-trial.json']) == 0
assert 'instrumentzero.edge.simulation' not in sys.modules
assert 'instrumentzero.acoustic' not in sys.modules
assert 'instrumentzero.calibrated' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=root, check=True, capture_output=True, text=True)
    assert "98.527452" in result.stdout
