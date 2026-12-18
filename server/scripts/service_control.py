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

SERVER_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = SERVER_DIR / "config" / "services.json"
SYSTEM_LOCAL_PATH = SERVER_DIR / "config" / "system.local.json"
LOG_DIR = SERVER_DIR.parent / "logs"
LQCS_GATEWAY = "lqcs_gateway"
LQCS_GATEWAY_MODULE = "services.lqcs_gateway.server"
# quantum owns the LabRAD/session stack and imports ``lqms`` from the lqcs
# conda env; like the gateway it must never be launched under sys.executable.
LQCS_ENV_SERVICES = (LQCS_GATEWAY, "quantum")

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


def load_config() -> Dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def lqcs_env_python() -> str:
    """Return the lqcs conda interpreter path from machine-local config.

    The path lives only in ``system.local.json`` (gitignored), never in tracked
    config or code. Missing/blank values raise a clear error instead of falling
    back to ``sys.executable`` -- starting the gateway/quantum under the main
    interpreter would fail to import the vendor stack (lqms / torch / ray).
    """
    if not SYSTEM_LOCAL_PATH.exists():
        raise RuntimeError(
            f"lqcs interpreter config not found: {SYSTEM_LOCAL_PATH}; "
            "set lqcs.gateway.lqcs_env_python there"
        )
    try:
        with SYSTEM_LOCAL_PATH.open("r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception as exc:
        raise RuntimeError(f"cannot read {SYSTEM_LOCAL_PATH}: {exc}") from exc
    python = (cfg.get("lqcs") or {}).get("gateway", {}).get("lqcs_env_python")
    if not python or not isinstance(python, str):
        raise RuntimeError(
            "lqcs.gateway.lqcs_env_python missing in "
            f"{SYSTEM_LOCAL_PATH}; set it to the lqcs conda python.exe"
        )
    python = python.strip()
    if not os.path.isabs(python):
        raise RuntimeError(
            "lqcs.gateway.lqcs_env_python must be an absolute path in "
            f"{SYSTEM_LOCAL_PATH}; got: {python!r}"
        )
    if os.path.basename(python).lower() not in ("python.exe", "python", "python3", "python3.exe"):
        raise RuntimeError(
            "lqcs.gateway.lqcs_env_python must point to a python interpreter; "
            f"got: {python!r}"
        )
    return python


def service_map(cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return cfg.get("services", {})


def check_port(port: int) -> Tuple[bool, Optional[int]]:
    """Return (listening, pid) using netstat -ano (Windows)."""
    try:
        result = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        )
        for line in result.stdout.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                parts = line.split()
                if len(parts) >= 5 and parts[-1].isdigit():
                    return True, int(parts[-1])
        return False, None
    except Exception:
        return False, None


def probe_health(name: str, svc: Dict[str, Any], timeout: float = 2.0) -> bool:
    import urllib.request
    url = f"http://127.0.0.1:{svc['port']}{svc.get('health_path', '/health')}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 500   # 503 still means the process is up
    except Exception:
        return False


def script_module_path(script: str) -> str:
    """Derive the ``python -m`` module path from a service's configured script.

    Same conversion as ``start_service`` uses when launching the child, e.g.
    ``services/quantum_service/server.py`` -> ``services.quantum_service.server``.
    """
    return script.replace("/", ".").replace("\\", ".").replace(".py", "")


def _tokenize_cmdline(cmdline: str) -> List[str]:
    """Best-effort shell-like tokenization of a Windows command line."""
    try:
        return shlex.split(cmdline, posix=False)
    except ValueError:
        return cmdline.split()


def _interpreter_allowed(executable: str, name: Optional[str] = None) -> bool:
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
    if not executable:
        return False
    raw = executable.strip('"').strip("'")
    base = os.path.basename(raw).lower()
    if base not in ("python.exe", "python", "python3", "python3.exe"):
        return False

    if name == LQCS_GATEWAY:
        if not os.path.isabs(raw):
            return False  # gateway must use the configured absolute interpreter
        try:
            expected = Path(lqcs_env_python()).resolve()
        except Exception:
            return False
        actual = Path(raw).resolve()
        if os.name == "nt":
            return str(actual).lower() == str(expected).lower()
        return actual == expected

    if not os.path.isabs(raw):
        return True  # launched via PATH (e.g. PYTHON_BIN=python)

    resolved = Path(raw).resolve()
    roots: List[Path] = []
    try:
        cfg = load_config()
        for svc in service_map(cfg).values():
            # e.g. lqcs_env_python lives under system.local.json, not here;
            # service configs may carry an interpreter hint in future.
            for key in ("python_executable", "interpreter", "python"):
                val = svc.get(key)
                if val and os.path.isabs(val):
                    roots.append(Path(val).resolve().parent)
    except Exception:
        pass
    # Python's own sys.executable is the canonical configured interpreter for
    # ordinary services (start_service launches with sys.executable).
    roots.append(Path(sys.executable).resolve().parent)
    # A web restart may run this helper under the lqcs python while the stale
    # quantum process still uses the base python (or vice versa). Accept BOTH
    # interpreters here; the exact -m <module> token check in
    # pid_matches_service is what actually binds the PID to this service.
    try:
        roots.append(Path(lqcs_env_python()).resolve().parent)
    except Exception:
        pass
    # Repo-local virtual environments are also acceptable.
    repo_root = SERVER_DIR.parent
    roots.extend([repo_root / ".venv" / "Scripts", repo_root / "venv" / "Scripts"])
    for root in roots:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def pid_matches_service(pid: int, name: str, script: Optional[str] = None) -> bool:
    """Verify the PID's command line really belongs to this service.

    ``script`` is the service's configured script path (from services.json).
    When omitted, it is looked up by ``name`` for backward compatibility.

    Safety: only an explicit ``-m <module_path>`` token (derived from the
    configured script) or a script absolute path counts as a match; a bare
    ``services.<name>`` substring is never enough, so diagnostic shells that
    merely mention the service name cannot be mistaken for the service.
    """
    load_cfg = load_config()
    services = service_map(load_cfg)
    if script is None:
        script = services.get(name, {}).get("script")
    if not script:
        return False
    module_path = script_module_path(script)
    if name == LQCS_GATEWAY:
        # Fixed, explicit module token; do not rely on a config-derived guess.
        module_path = LQCS_GATEWAY_MODULE
    script_abs = str((SERVER_DIR / script).resolve())

    if sys.platform != "win32":
        try:
            out = subprocess.run(
                ["ps", "-p", str(pid), "-o", "command="],
                capture_output=True, text=True,
            ).stdout
        except Exception:
            return False
        cmdline = out
    else:
        try:
            ps = (
                "Get-CimInstance Win32_Process -Filter \"ProcessId=%d\" "
                "| Select-Object -ExpandProperty CommandLine" % pid
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            cmdline = result.stdout or ""
        except Exception:
            return False

    tokens = _tokenize_cmdline(cmdline)
    if not tokens:
        return False
    executable = tokens[0].strip('"').strip("'")

    # Windows may report the executable with quotes; normalize for the check.
    # For lqcs_gateway this is an EXACT interpreter match (see docstring).
    if not _interpreter_allowed(executable, name):
        return False

    # Primary match: explicit ``-m <module_path>``. Scanning all tokens means
    # an ``-X utf8`` (or any other) prefix before ``-m`` does not break the
    # match. For lqcs_gateway this is the ONLY accepted match.
    for i, token in enumerate(tokens):
        if token in ("-m", "/m") and i + 1 < len(tokens):
            if tokens[i + 1].strip('"').strip("'") == module_path:
                return True

    if name == LQCS_GATEWAY:
        # Never fall back to a bare script path or port-only match here: the
        # gateway kill requires the explicit -m module token above.
        return False

    # Secondary match: script invoked by absolute path (rare, but legitimate).
    # Require an interpreter prefix and the full script path token.
    script_norm = script_abs.lower().replace("/", "\\")
    for token in tokens[1:]:
        if token.strip('"').lower().replace("/", "\\") == script_norm:
            return True

    return False


def service_status(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    listening, pid = check_port(svc["port"])
    healthy = probe_health(name, svc) if listening else False
    state = "running" if healthy else ("unhealthy" if listening else "stopped")
    return {
        "name": name,
        "port": svc["port"],
        "state": state,
        "reachable": healthy,
        "pid": pid,
        "external_python": bool(svc.get("external_python")),
    }


def start_service(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    script = svc.get("script")
    if not script:
        return {"ok": False, "name": name, "error": "service has no script entry"}
    script_full = SERVER_DIR / script
    if not script_full.exists():
        return {"ok": False, "name": name, "error": f"script not found: {script_full}"}

    # Resolve the interpreter BEFORE touching the port: a missing machine-local
    # lqcs python config must fail clearly, never silently fall back to the
    # main interpreter (which cannot import lqms / the vendor stack).
    if name in LQCS_ENV_SERVICES:
        try:
            interpreter = lqcs_env_python()
        except Exception as exc:
            return {"ok": False, "name": name, "error": str(exc)}
        if not Path(interpreter).exists():
            return {"ok": False, "name": name, "error": f"lqcs interpreter not found: {interpreter}"}
        module_path = LQCS_GATEWAY_MODULE if name == LQCS_GATEWAY else script_module_path(script)
    elif svc.get("external_python"):
        # Other external_python services (if ever added) still require manual
        # start; only lqcs_gateway is handled by the unified control path.
        return {"ok": False, "name": name, "error": "external_python service must be started manually"}
    else:
        interpreter = sys.executable
        module_path = script_module_path(script)

    listening, pid = check_port(svc["port"])
    if listening:
        return {"ok": False, "name": name, "error": f"port {svc['port']} already in use (pid {pid})", "pid": pid}

    env = os.environ.copy()
    env["PORT"] = str(svc["port"])
    env.setdefault("MPLBACKEND", "Agg")
    env["PYTHONIOENCODING"] = "utf-8"

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{name}.log"
    log_fh = log_path.open("a", encoding="utf-8", buffering=1)
    flags = 0
    if sys.platform == "win32":
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        flags |= 0x00000008  # DETACHED_PROCESS

    # -X utf8 matches the existing start-lqcs-gateway.ps1 launcher and keeps
    # command lines consistent; pid_matches_service scans tokens, so the -m
    # module check still matches with this prefix. Only the gateway gets it.
    cmd = [interpreter]
    if name == LQCS_GATEWAY:
        cmd.append("-X")
        cmd.append("utf8")
    cmd.extend(["-m", module_path])
    proc = subprocess.Popen(
        cmd,
        cwd=str(SERVER_DIR),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    log_fh.close()
    # Give it a moment to bind; report both pid and early liveness.
    time.sleep(1.2)
    alive = proc.poll() is None
    reachable = probe_health(name, svc, timeout=2.0)
    return {
        "ok": alive or reachable,
        "name": name,
        "pid": proc.pid,
        "reachable": reachable,
        "log": str(log_path),
        "error": None if (alive or reachable) else "process exited immediately; check log",
    }


def stop_service(name: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    listening, pid = check_port(svc["port"])
    if not listening or pid is None:
        return {"ok": True, "name": name, "note": "port not listening; nothing to stop"}
    script = svc.get("script")
    module_path = script_module_path(script) if script else f"services.{name}.server (legacy)"
    if not pid_matches_service(pid, name, script):
        # Structured diagnostic for a refused kill: never kill unconditionally.
        cmdline = "(unavailable)"
        try:
            if sys.platform == "win32":
                ps = (
                    "Get-CimInstance Win32_Process -Filter \"ProcessId=%d\" "
                    "| Select-Object -ExpandProperty CommandLine" % pid
                )
                cr = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True, text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                cmdline = (cr.stdout or "").strip()
            else:
                cr = subprocess.run(
                    ["ps", "-p", str(pid), "-o", "command="],
                    capture_output=True, text=True,
                )
                cmdline = (cr.stdout or "").strip()
        except Exception:
            pass
        return {
            "ok": False,
            "name": name,
            "pid": pid,
            "cmdline": cmdline,
            "expected_module": module_path,
            "error": "PID command line does not match this service; refusing to kill",
        }
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.kill(pid, 15)
    except Exception as exc:
        return {"ok": False, "name": name, "pid": pid, "error": str(exc)}
    # Wait for the port to release.
    for _ in range(20):
        time.sleep(0.2)
        listening, _ = check_port(svc["port"])
        if not listening:
            break
    return {"ok": not listening, "name": name, "pid": pid, "error": None if not listening else "port still in use after kill"}


def main() -> int:
    parser = argparse.ArgumentParser(description="QmClaw microservice control")
    parser.add_argument("action", choices=["status", "start", "stop", "restart"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()

    cfg = load_config()
    services = service_map(cfg)

    if args.action == "status":
        if args.name:
            if args.name not in services:
                print(json.dumps({"error": f"unknown service: {args.name}"}, ensure_ascii=False))
                return 2
            result = service_status(args.name, services[args.name])
        else:
            result = {"services": {n: service_status(n, s) for n, s in services.items()}}
        print(json.dumps(result, ensure_ascii=False))
        return 0

    if not args.name:
        print(json.dumps({"error": "service name required"}, ensure_ascii=False))
        return 2
    if args.name not in services:
        print(json.dumps({"error": f"unknown service: {args.name}"}, ensure_ascii=False))
        return 2

    svc = services[args.name]
    if args.action == "start":
        result = start_service(args.name, svc)
    elif args.action == "stop":
        result = stop_service(args.name, svc)
    else:  # restart
        result = stop_service(args.name, svc)
        if result.get("ok"):
            time.sleep(0.5)
            result = start_service(args.name, svc)
            result["restarted"] = True
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
