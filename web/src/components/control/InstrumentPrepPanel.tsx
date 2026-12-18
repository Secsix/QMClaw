"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/**
 * 仪器层准备与核查 → 只读设备清单（测控站浮层右栏，全只读）。
 *
 * 数据来源复用现有仪器层只读核查接口，不新造后端端点：
 *   - /api/lqcs/stack：components 的 device_manager / ray_head 组件级 alive
 *     状态；可选 devices_detail / boards 数组（t7 增量，逐板卡 IP/型号/状态）。
 *   - /api/lqcs/uwave/channels：Uwave Server 的 list_devices + get_states；
 *     可选 devices_detail（t7 增量，{name, ip, model, status}）。
 * 逐板卡 IP/型号/状态优先取后端可选字段；后端未返回时如实写「未提供 / 只读
 * 未暴露」，绝不伪造。微波源（射频源）与板卡并列进同一张清单。
 *
 * 红线：纯只读展示，不带任何开关 / 复位 / 设频 / 设功率 / 栈启停按钮，不改真机状态。
 */

type StackComponent = { name: string; alive: boolean; reason?: string };
/** 后端 t7 可选逐板卡字段：未返回时前端一律显示「未提供」，不推测。 */
type DeviceDetail = {
  name?: string;
  ip?: string;
  model?: string;
  status?: string;
};
type StackInfo = {
  components?: StackComponent[];
  devices_detail?: unknown;
  boards?: unknown;
  error?: string;
};

type UwaveInfo = {
  ok?: boolean;
  available?: boolean;
  devices?: unknown;
  devices_detail?: unknown;
  states?: unknown;
  error?: string;
};

type ChannelState = {
  ch?: string;
  freq?: number | null;
  power?: number | null;
  output?: boolean | null;
  outputRaw?: string;
};

type DeviceGroup = { name: string; channels: ChannelState[] };

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function pick(obj: Record<string, unknown>, keys: string[]): unknown {
  for (const k of keys) {
    if (obj[k] !== undefined && obj[k] !== null) return obj[k];
  }
  return null;
}

function asNumber(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim()) {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function asBool(v: unknown): { value: boolean | null; raw?: string } {
  if (typeof v === "boolean") return { value: v };
  if (typeof v === "number") return { value: v !== 0 };
  if (typeof v === "string") {
    const s = v.trim().toLowerCase();
    if (s === "on" || s === "true" || s === "1" || s === "open") return { value: true };
    if (s === "off" || s === "false" || s === "0" || s === "closed") return { value: false };
    return { value: null, raw: v };
  }
  return { value: null };
}

function channelFrom(v: unknown, chFallback?: string | number): ChannelState | null {
  const r = asRecord(v);
  if (!r) return null;
  const ch = pick(r, ["ch", "channel", "Ch"]) ?? chFallback;
  const out = asBool(pick(r, ["output", "on", "state", "Output"]));
  return {
    ch: ch == null ? undefined : String(ch),
    freq: asNumber(pick(r, ["freq_hz", "Hz", "freq", "frequency"])),
    power: asNumber(pick(r, ["power_dbm", "dBm", "power"])),
    output: out.value,
    outputRaw: out.raw,
  };
}

/** 把 gateway 尽力转成的 states 结构归一成「设备 → 通道列表」。 */
function normalizeUwave(info: UwaveInfo): DeviceGroup[] {
  const devices = Array.isArray(info.devices)
    ? info.devices.filter((d): d is string => typeof d === "string")
    : [];
  const states = info.states;
  const groups = new Map<string, ChannelState[]>();
  const add = (dev: string, ch: ChannelState | null) => {
    if (!ch) return;
    if (!groups.has(dev)) groups.set(dev, []);
    groups.get(dev)!.push(ch);
  };

  if (Array.isArray(states)) {
    // 通道对象可能自带 device 字段；否则按 devices 顺序归组。
    states.forEach((item, i) => {
      const r = asRecord(item);
      const dev = r ? String(pick(r, ["device", "dev", "name"]) ?? "") : "";
      add(dev || devices[Math.min(i, devices.length - 1)] || `ch${i + 1}`, channelFrom(item, i + 1));
    });
  } else {
    const sr = asRecord(states);
    if (sr) {
      const visit = (key: string, value: unknown) => {
        if (Array.isArray(value)) {
          value.forEach((item, i) => add(key, channelFrom(item, i + 1)));
          return;
        }
        const r = asRecord(value);
        if (!r) {
          add(key, channelFrom(value));
          return;
        }
        // device → { "1": {...}, "2": {...} } 或 device → 单通道对象
        const nested = Object.entries(r).filter(([k]) => /^\d+$/.test(k));
        if (nested.length > 0) {
          nested.forEach(([k, v]) => add(key, channelFrom(v, k)));
        } else {
          add(key, channelFrom(r));
        }
      };
      for (const d of devices) visit(d, sr[d]);
      for (const [k, v] of Object.entries(sr)) {
        if (!devices.includes(k)) visit(k, v);
      }
    }
  }

  // 保持 devices 顺序，多余的键追加在后。
  const ordered = [...devices, ...Array.from(groups.keys()).filter((k) => !devices.includes(k))];
  return ordered
    .map((name) => ({ name, channels: groups.get(name) ?? [] }))
    .filter((g) => g.channels.length > 0 || devices.includes(g.name));
}

function fmtFreq(hz?: number | null): string {
  if (hz == null) return "—";
  // freq_hz 字段语义是 Hz；≥1MHz 才换算 GHz，避免把已是 GHz 的值再除 1e9。
  return Math.abs(hz) >= 1e6 ? `${(hz / 1e9).toFixed(6)} GHz` : `${hz} Hz(原始)`;
}

function fmtPower(dbm?: number | null): string {
  return dbm == null ? "—" : `${dbm} dBm`;
}

function fmtOutput(ch: ChannelState): string {
  if (ch.output === true) return "on";
  if (ch.output === false) return "off";
  return ch.outputRaw ?? "—";
}

const UNKNOWN = "未提供（只读未暴露）";

/** 把后端可选字段数组归一成 DeviceDetail；不是数组/空值则返回空。 */
function normalizeDetails(v: unknown): DeviceDetail[] {
  if (!Array.isArray(v)) return [];
  return v.flatMap((item) => {
    const r = asRecord(item);
    if (!r) return [];
    const name = pick(r, ["name", "model", "device", "label"]);
    return [{
      name: name == null ? undefined : String(name),
      ip: (() => { const x = pick(r, ["ip", "IP", "addr", "address"]); return x == null ? undefined : String(x); })(),
      model: (() => { const x = pick(r, ["model", "cls_name", "brand", "type"]); return x == null ? undefined : String(x); })(),
      status: (() => { const x = pick(r, ["status", "alive", "state"]); return x == null ? undefined : String(x); })(),
    }];
  });
}

/** 一行设备清单：名称 / IP / 设备名称·型号 / 状态，缺失字段如实标注。 */
type InventoryRow = { kind: "board" | "uwave"; name: string; ip: string; model: string; status: string; note?: string };

function buildInventory(stack: StackInfo | null, uwave: UwaveInfo | null, groups: DeviceGroup[]): InventoryRow[] {
  const rows: InventoryRow[] = [];
  const boardDetails = normalizeDetails(stack?.devices_detail ?? stack?.boards);
  // 后端给了逐板卡详情就逐条列；否则退回到组件级板卡通信状态（明确非逐板卡）。
  if (boardDetails.length > 0) {
    for (const d of boardDetails) {
      rows.push({
        kind: "board",
        name: d.name || UNKNOWN,
        ip: d.ip || UNKNOWN,
        model: d.model || UNKNOWN,
        status: d.status || UNKNOWN,
      });
    }
  } else {
    const comps = stack?.components ?? [];
    for (const c of comps.filter((x) => /device|dac|adc|board|ray/i.test(x.name))) {
      rows.push({
        kind: "board",
        name: c.name,
        ip: UNKNOWN,
        model: UNKNOWN,
        status: c.alive ? "在线（组件级）" : `未就绪${c.reason ? ` · ${c.reason}` : ""}`,
        note: "组件级状态，非逐板卡；后端未暴露 IP/型号",
      });
    }
  }

  const uwaveDetails = normalizeDetails(uwave?.devices_detail);
  const byName = new Map(uwaveDetails.map((d) => [d.name ?? "", d]));
  for (const g of groups) {
    const d = byName.get(g.name) ?? byName.get(g.name.replace(/^\./, ""));
    const ch = g.channels[0];
    const statusText = d?.status
      ? d.status
      : uwave?.error
        ? `降级 · ${uwave.error}`
        : uwave?.available === false
          ? "不可用"
          : ch
            ? `读取成功 · ${g.channels.length} 通道 · ch1 ${fmtFreq(ch.freq)} / ${fmtPower(ch.power)} / ${fmtOutput(ch)}`
            : "未返回通道状态";
    rows.push({
      kind: "uwave",
      name: d?.name || g.name.replace(/^\./, ""),
      ip: d?.ip || UNKNOWN,
      model: d?.model || "STX 射频源（微波源）",
      status: statusText,
      note: d ? undefined : "IP / 型号后端未暴露；频率功率来自只读通道状态",
    });
  }
  return rows;
}

type CheckSummary = {
  at: string;
  online: number;
  offline: number;
  total: number;
  uwave: string;
  ok: boolean;
};

export default function InstrumentPrepPanel() {
  const [stack, setStack] = useState<StackInfo | null>(null);
  const [uwave, setUwave] = useState<UwaveInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<CheckSummary | null>(null);
  const busyRef = useRef(false);

  const load = useCallback(async (manual = false) => {
    if (busyRef.current) return; // 防重复点击：同一时刻只跑一次检测
    busyRef.current = true;
    setBusy(true);
    const [s, u] = await Promise.all([
      api.lqcsStack().then(
        (r) => r as StackInfo,
        () => ({ error: "lqcs_gateway 未连接（:3013）" } as StackInfo),
      ),
      api.lqcsUwaveChannels().then(
        (r) => r as UwaveInfo,
        () => ({ error: "Uwave 通道读取失败" } as UwaveInfo),
      ),
    ]);
    setStack(s);
    setUwave(u);
    if (manual) {
      const comps = s.components ?? [];
      const online = comps.filter((c) => c.alive).length;
      const offline = comps.length - online;
      const uwaveOk = !u.error && u.available !== false;
      const deviceCount = Array.isArray(u.devices) ? u.devices.length : 0;
      setSummary({
        at: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        online,
        offline,
        total: comps.length,
        uwave: uwaveOk ? `读取成功 · ${deviceCount} 台设备` : `降级 · ${u.error ?? "不可用"}`,
        ok: uwaveOk && offline === 0 && !s.error,
      });
    }
    setBusy(false);
    busyRef.current = false;
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 20000);
    return () => clearInterval(timer);
  }, [load]);

  const groups = normalizeUwave(uwave ?? {});
  const inventory = buildInventory(stack, uwave, groups);
  const loading = !stack && !uwave;
  const stackError = stack?.error;

  return (
    <div className="qm-ip-root" data-testid="qm-instrument-prep">
      <div className="qm-ip-head">
        <span className="qm-mono-note">只读设备清单 · 不设频 / 不改参数 / 不复位</span>
        <button
          type="button"
          className="qm-btn qm-btn-sm qm-ip-detect-btn"
          data-testid="qm-ip-detect-btn"
          disabled={busy}
          onClick={() => void load(true)}
          title="重新读取现有只读核查接口；不写任何真机参数"
        >
          {busy ? "读取中…" : "刷新清单"}
        </button>
      </div>

      {summary ? (
        <div className="qm-ip-summary" data-testid="qm-ip-summary" data-ok={summary.ok ? "true" : "false"}>
          <span className="qm-ip-summary-time">{summary.at}</span>
          <span>
            板卡组件 {summary.online}/{summary.total} 在线{summary.offline > 0 ? ` · ${summary.offline} 离线` : ""}
          </span>
          <span>射频源 {summary.uwave}</span>
        </div>
      ) : null}

      {stackError ? <div className="qm-ip-degraded">需要测控栈在线：{stackError}</div> : null}
      {loading ? <div className="qm-ip-note">加载中…</div> : null}

      {/* 只读设备清单：逐条列出 IP / 状态 / 设备名称·型号；微波源并列其中 */}
      <section className="qm-ip-sub" data-testid="qm-ip-inventory">
        <div className="qm-ip-sub-h">
          <span className="qm-kicker">设备清单 · 板卡 / LO 微波源</span>
          <span className="qm-mono-note">{inventory.length} 条 · 只读</span>
        </div>
        {inventory.length > 0 ? (
          <div className="qm-ip-inv-table" role="table" aria-label="仪器层只读设备清单">
            <div className="qm-ip-inv-head" role="row">
              <span role="columnheader">设备名称</span>
              <span role="columnheader">IP</span>
              <span role="columnheader">设备名称 / 型号</span>
              <span role="columnheader">状态</span>
            </div>
            {inventory.map((row, i) => (
              <div
                className="qm-ip-inv-row"
                data-kind={row.kind}
                role="row"
                key={`${row.kind}:${row.name}:${i}`}
                title={row.note}
              >
                <span role="cell">{row.name}</span>
                <span role="cell">{row.ip}</span>
                <span role="cell">{row.model}</span>
                <span role="cell">{row.status}</span>
              </div>
            ))}
          </div>
        ) : !loading && !stackError ? (
          <div className="qm-ip-note">只读接口未返回板卡 / 射频源设备，清单为空。</div>
        ) : null}
        <div className="qm-ip-note">
          IP / 型号取自现有只读核查接口的可选字段；后端未暴露时如实标注「{UNKNOWN}」，不生成模拟数据。
          LO 微波源即上文 STX 射频源，与板卡同列。本清单不含任何开关 / 复位操作。
        </div>
      </section>
    </div>
  );
}
