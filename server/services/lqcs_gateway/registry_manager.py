# -*- coding: utf-8 -*-
"""registry 副本管理 —— LABRADREGISTRY 指向与副本恢复。

红线（AGENTS.md + 实验约定）:
  - live registry 永远只读：本模块任何写操作只允许落在副本上
  - 切换 = 改本服务感知的 LABRADREGISTRY 建议 + 生成需要人工执行的说明；
    不直接改用户环境变量（服务无权决定后续所有 LabRAD 连接走向）
  - restore = 从 live 只读拷贝键值到副本（覆盖副本，需独立闸门）

状态语义:
  current_env: 当前进程/系统里 LABRADREGISTRY 实际指向（"" = 用厂商 live 默认）
  建议: 栈启动（stack_manager.start_labrad_manager）永远用副本，
        故 current_env 只影响手动 ipython/厂商 GUI 场景
"""
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Dict


class RegistryManager:
    def __init__(self, gw: Dict[str, Any]):
        self.live = gw.get("registry_live") or ""
        self.sandbox = gw.get("registry_sandbox") or ""

    def status(self) -> Dict[str, Any]:
        def _info(p):
            if not p:
                return {"configured": False}
            path = Path(p)
            d = {"configured": True, "path": p, "exists": path.exists()}
            if path.exists():
                st = path.stat()
                d["size"] = st.st_size
                d["mtime"] = st.st_mtime
            return d

        out = {
            "live": _info(self.live),
            "sandbox": _info(self.sandbox),
            "env_LABRADREGISTRY": os.environ.get("LABRADREGISTRY", ""),
            "live_readonly_policy": "live registry 永远只读；写操作只落副本",
        }
        # 副本相对 live 的粗差异摘要（表级）
        if self.live and self.sandbox and Path(self.live).exists() and Path(self.sandbox).exists():
            try:
                out["diff_summary"] = self._table_diff()
            except Exception as e:  # noqa: BLE001
                out["diff_summary"] = {"error": f"{type(e).__name__}: {e}"}
        return out

    def _table_diff(self) -> Dict[str, Any]:
        def tables(p):
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                rows = con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                return {r[0] for r in rows}
            finally:
                con.close()

        t_live, t_sb = tables(self.live), tables(self.sandbox)
        return {
            "live_only_tables": sorted(t_live - t_sb),
            "sandbox_only_tables": sorted(t_sb - t_live),
            "common_tables": len(t_live & t_sb),
        }

    def switch(self, target: str) -> Dict[str, Any]:
        """target: 'sandbox' | 'live' | 'restore'。"""
        if target == "restore":
            return self.restore_to_sandbox()
        if target not in ("sandbox", "live"):
            raise ValueError("target 必须是 sandbox / live / restore")
        if target == "live" and not self.live:
            raise ValueError("registry_live 未配置")
        chosen = self.sandbox if target == "sandbox" else self.live
        if not chosen or not Path(chosen).exists():
            raise ValueError(f"{target} registry 不存在: {chosen}")
        # 本服务自身立即生效（新连接走新指向）；系统级环境变量由人改
        os.environ["LABRADREGISTRY"] = chosen
        return {
            "ok": True,
            "target": target,
            "now_pointing": chosen,
            "note": ("本服务进程内已切换；系统级切换请人工设置 "
                     "LABRADREGISTRY 环境变量后重启相关服务"),
        }

    def restore_to_sandbox(self) -> Dict[str, Any]:
        """从 live 只读拷贝 -> 覆盖副本。live 文件只被读，永不被写。"""
        if not self.live or not self.sandbox:
            raise ValueError("registry_live / registry_sandbox 均须配置")
        lp, sp = Path(self.live), Path(self.sandbox)
        if not lp.exists():
            raise ValueError(f"live registry 不存在: {lp}")
        sp.parent.mkdir(parents=True, exist_ok=True)
        # 先拷到临时文件再原子替换，避免拷贝中断留半个副本
        tmp = sp.with_suffix(".sqlite.tmp")
        shutil.copy2(lp, tmp)
        # 验证临时文件是合法 sqlite
        con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally:
            con.close()
        tmp.replace(sp)
        return {"ok": True, "restored_from": str(lp), "sandbox": str(sp)}
