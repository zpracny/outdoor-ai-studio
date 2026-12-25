"""Entry point: python run_studio.py <command> ... (works from any working directory)."""
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
