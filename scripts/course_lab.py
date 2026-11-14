"""Prepare or open the local CPU notebook environment for course experiments."""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import subprocess
import sys
import venv

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
import libroot

ENV = PROJECT / ".lab-env"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
TORCH = "2.9.1"
LAB = "4.4.9"
SMOKE = """import jupyterlab, torch
torch.manual_seed(7)
x = torch.tensor([[0.0], [1.0], [2.0]])
y = 2*x + 1
model = torch.nn.Sequential(torch.nn.Linear(1, 4), torch.nn.Tanh(), torch.nn.Linear(4, 1))
optimizer = torch.optim.Adam(model.parameters(), lr=0.03)
first = torch.nn.functional.mse_loss(model(x), y).item()
for _ in range(100):
    optimizer.zero_grad()
    loss = torch.nn.functional.mse_loss(model(x), y)
    loss.backward()
    optimizer.step()
last = torch.nn.functional.mse_loss(model(x), y).item()
assert last < first * 0.1, (first, last)
print(f"PyTorch {torch.__version__} / CPU / JupyterLab {jupyterlab.__version__} / loss {first:.5f} -> {last:.5f}")
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "check", "open"))
    args = parser.parse_args()
    if args.action == "setup":
        if not PYTHON.is_file():
            venv.EnvBuilder(with_pip=True).create(ENV)
        subprocess.run([str(PYTHON), "-m", "pip", "install", "--index-url",
                        "https://download.pytorch.org/whl/cpu", "torch==" + TORCH], check=True)
        subprocess.run([str(PYTHON), "-m", "pip", "install", "--index-url", "https://pypi.org/simple",
                        "jupyterlab==" + LAB, "numpy"], check=True)
    if not PYTHON.is_file():
        parser.exit(1, "请先运行 python scripts/course_lab.py setup 配置实验环境。\n")
    if args.action in ("setup", "check"):
        subprocess.run([str(PYTHON), "-c", SMOKE], check=True)
    else:
        workspace = Path(libroot.resolve(str(PROJECT))) / "课程包" / "实验"
        workspace.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(PYTHON), "-m", "jupyterlab", "--ip=127.0.0.1",
                        "--notebook-dir", str(workspace)], cwd=workspace, check=True)


if __name__ == "__main__":
    main()
