# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""Idempotently wire QMClaw's repository skills into the Hermes agent runtime.

Why this script exists
----------------------
Two different readers look for skills, and they read *different* directories:

* the Web/HTTP side (``services/hermes_service/skills.py``) reads
  ``<server>/data/skills`` — which historically was a **hand-made directory
  junction** to ``<repo>/skills``.  ``data/`` is in ``.gitignore``, so a fresh
  clone on another machine has no junction at all and the page comes back empty.
* the Hermes agent side (``skills_list`` in ``tools/skills_tool.py`` and the
  system-prompt skill index in ``agent/prompt_builder.py``) reads
  ``$HERMES_HOME/skills``.  With ``HERMES_HOME=<server>/data/hermes`` that is
  ``data/hermes/skills`` — an empty directory — so the agent silently lists no
  skills at all even though the repo ships seven.

Hermes already has a first-class mechanism for pointing at skills that live
outside ``HERMES_HOME``: ``skills.external_dirs`` in ``config.yaml``, consumed by
``agent/skill_utils.py::get_external_skills_dirs()`` (supports ``~``/``${VAR}``
expansion, keeps only directories that exist, skips the local skills dir, and
caches by config mtime+size).  Skills reached that way are **read-only** to the
agent (``tools/skill_manager_guards.py``), so the tracked repository stays clean
while the agent can read and run them.

So this script does the two things that used to be done by hand and therefore
broke on every new machine:

1. add ``<repo>/skills`` to ``skills.external_dirs`` in ``$HERMES_HOME/config.yaml``
   (merged, never replacing other keys; no write when nothing changes), and
2. make ``<server>/data/skills`` a junction to ``<repo>/skills``.

Both steps are idempotent and safe to run at every service start.  Fixing this
here — instead of patching ``vendor/hermes-agent/**`` or
``services/hermes_service/**`` — keeps the upstream vendored tree byte-identical
and uses only mechanisms upstream already supports.

Exit status
-----------
0  : everything is wired (including "junction could not be created" — the caller
     is a start script and must not refuse to boot over a cosmetic link), or the
     link step warned and skipped a non-empty real directory.
!= 0: a *config* failure (missing repo skills dir, unreadable/invalid YAML, a
     structurally unusable config, or a failed atomic write).  Nothing is
     overwritten in those cases.

Deleting or rewriting ``config.yaml`` drops YAML comments: the file is loaded with
``yaml.safe_load`` and written back with ``safe_dump``.  The file is only written
when a change is actually needed.
"""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
import yaml
_TAG_MOUNT_POINT = 2684354563
_TAG_SYMLINK = 2684354572
EXIT_OK = 0
EXIT_CONFIG_ERROR = 1
EXIT_BAD_LAYOUT = 2

def log(msg: str) -> None:
    pass

def warn(msg: str) -> None:
    pass

def _norm(path: 'os.PathLike[str] | str') -> str:
    """Case- and separator-insensitive comparison key for Windows paths."""
    pass

def _is_link_like(path: Path) -> bool:
    """True for a directory junction or a symlink (even a dangling one)."""
    pass

def _link_target(path: Path) -> str:
    """Best-effort resolved target of a junction/symlink, for logging only."""
    pass

def resolve_hermes_home() -> tuple[Path, str]:
    """``(hermes_home, source)``: process env, then <server>/.env, then default."""
    pass

def _as_path(raw: str) -> Path:
    pass

def ensure_external_dir(config_path: Path) -> int:
    """Merge ``<repo>/skills`` into ``skills.external_dirs``; atomic write."""
    pass

def ensure_data_skills_junction(link: Path=DATA_SKILLS, target: Path=REPO_SKILLS) -> None:
    """Make ``<server>/data/skills`` a junction to ``<repo>/skills`` (never fatal).

    ``link``/``target`` default to the real paths and exist as parameters so the
    behaviour below can be exercised directly.
    """
    pass

def main() -> int:
    pass
