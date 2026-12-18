# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
QmClaw microservice control helper.

Usage:
    python scripts/service_control.py status [name]
    python scripts/service_control.py start <name>
    python scripts/service_control.py stop <name>
    python scripts/service_control.py restart <name>

Reads server/config/services.json as the authoritative service registry.
Only services with a concrete ``script`` may be started/stopped here.
lqcs_gateway (external_python) and quantum are handled like ordinary
microservices, but their interpreter is the machine-local lqcs conda python
from server/config/system.local.json (``lqcs.gateway.lqcs_env_python``), never
sys.executable. quantum needs it because its LabRAD/session stack imports
``lqms``, which only exists in the lqcs conda env; starting quantum under the
main/Express interpreter produces ``No module named 'lqms'`` and a dead
session. Stopping/restarting lqcs_gateway only touches the :3013 gateway
control plane; it does NOT stop LabRAD/Ray or any running experiment.

Safety:
  * stop kills only a PID whose command line contains an explicit
    ``-m <module_path>`` derived from the service's configured ``script``
    (or the script's absolute path), preventing PID-reuse collateral damage.
    Short names such as ``services.quantum`` are never accepted alone.
  * for lqcs_gateway the PID's interpreter must additionally match the exact
    lqcs_env_python path from system.local.json (absolute path + basename
    check). Other interpreters under the lqcs env are NOT trusted. quantum's
    stop guard stays on the module-token check: a stale base-python quantum
    process (e.g. PID 30068) must still be stoppable so a web restart can
    replace it with the correctly-configured lqcs interpreter.
  * start detaches the child and redirects stdout/stderr to logs/<name>.log so
    it survives this helper's exit (no orphaned PIPE-holding processes).
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
LQCS_GATEWAY = 'lqcs_gateway'
LQCS_GATEWAY_MODULE = 'services.lqcs_gateway.server'

def load_config() -> Dict[str, Any]:
    pass

def lqcs_env_python() -> str:
    """Return the lqcs conda interpreter path from machine-local config.

    The path lives only in ``system.local.json`` (gitignored), never in tracked
    config or code. Missing/blank values raise a clear error instead of falling
    back to ``sys.executable`` -- starting the gateway/quantum under the main
    interpreter would fail to import the vendor stack (lqms / torch / ray).
    """
    pass

def service_map(cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    pass

def check_port(port: int) -> Tuple[bool, Optional[int]]:
    """Return (listening, pid) using netstat -ano (Windows)."""
    pass

def probe_health(name: str, svc: Dict[str, Any], timeout: float=2.0) -> bool:
    pass

def script_module_path(script: str) -> str:
    """Derive the ``python -m`` module path from a service's configured script.

    Same conversion as ``start_service`` uses when launching the child, e.g.
    ``services/quantum_service/server.py`` -> ``services.quantum_service.server``.
    """
    pass

def _tokenize_cmdline(cmdline: str) -> List[str]:
    """Best-effort shell-like tokenization of a Windows command line."""
    pass

def _interpreter_allowed(executable: str, name: Optional[str]=None) -> bool:
    """Only trust interpreters that this helper is allowed to kill.

    ``executable`` may be a bare name (``python``/``python.exe``) when launched
    via PATH; absolute paths must resolve under a known interpreter root.

    For lqcs_gateway the interpreter must be EXACTLY the lqcs conda python
    configured in system.local.json. Other python.exe under the lqcs env (or
    the main sys.executable) are deliberately not trusted -- this prevents
    killing an unrelated lqcs python process that merely shares the port PID.

    quantum deliberately stays on the ordinary branch: its stop guard checks
    the exact ``-m services.quantum_service.server`` token and accepts any
    python under a known root, including the base python that a pre-fix web
    restart used (PID 30068). Refusing that process would make the very
    restart that installs the fix impossible.
    """
    pass

def pid_matches_service(pid: int, name: str, script: Optional[str]=None) -> bool:
    """Verify the PID's command line really belongs to this service.

    ``script`` is the service's configured script path (from services.json).
    When omitted, it is looked up by ``name`` for backward compatibility.

    Safety: only an explicit ``-m <module_path>`` token (derived from the
    configured script) or a script absolute path counts as a match; a bare
    ``services.<name>`` substring is never enough, so diagnostic shells that
    merely mention the service name cannot be mistaken for the service.
    """
    pass

def service_status(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    pass

def start_service(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    pass

def stop_service(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    pass

def main() -> int:
    pass
