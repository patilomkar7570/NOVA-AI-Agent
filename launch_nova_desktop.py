"""
NOVA Complete Desktop Launcher
==============================
Main launcher for NOVA Desktop:
Invokes nova_orchestrator.py to perform automatic service discovery,
health checks, startup splash screen, desktop window creation, and
floating companion summoning.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from nova_orchestrator import main as orchestrator_main

if __name__ == "__main__":
    orchestrator_main()
