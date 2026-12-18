"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { controlApi } from "@/lib/controlApi";

/**
 * 第三卡（本次运行图 · 进度）里的 DATA 目录：DataVault 历史数据集倒序分页。
 *
 * 口径：
 *   - **根路径来自全局设置**：根目录取 `GET /api/lqcs/data/sessions` 返回的
 *     `root`（lqcs_gateway 读的就是服务端配置的 DataVault 根），前端不写死
 *     盘符 / `LQHL/test` 这类路径；全局设置改了，刷新即生效。
 *   - **session 可切换**：在根下枚举 user → sample → （日期 / 命名）分组，
 *     有 hdf5 数据集的分组做成下拉项（如 `LQHL/test/20251103_LD_SQ`）；
 *     默认选数据集最多的那个（就是最近在用的 session）。
 *   - **每页条数可选**：5 / 10 / 20 / 50，默认 10，选择存 localStorage
 *     `qmclaw-dv-page-size`（网页与 DSH 插件各自独立保存）。
 *   - 行按文件编号数字倒序（编号相同再按 mtime 倒序）；计数与下拉标注编号范围；
 *     点一行在上面的绘图区显示这次实验的图，口径顺序与工作台 experiment
 *     历史数据卡一致：厂商专用绘图（XEB → px.XEB，其余 qter.fitData）优先，
 *     离线索引拟合图次之，最后才是原始数据直读兜底。
 */

const PLOT_API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:3002").replace(
  /\/+$/,
  ""
);

/** 每页条数候选与默认值。 */
const PAGE_SIZES = [5, 10, 20, 50];
const DEFAULT_PAGE_SIZE = 10;
const PAGE_SIZE_KEY = "qmclaw-dv-page-size";

/** 枚举分组时的上限，避免一次打几十个请求拖慢第三卡。 */
const MAX_USERS = 4;
const MAX_SAMPLES = 4;
const MAX_GROUPS = 24;

export interface DataVaultPick {
  /** 图片地址（data URL 或 /plots/xxx.png）。 */
  src: string;
  /** 图注：数据集名 + 来源口径。 */
  caption: string;
  /** 数据集名。 */
  name: string;
}

interface Props {
  onPick: (pick: DataVaultPick) => void;
}

interface DirRow {
  id: string;
  name: string;
  /** 文件名前导数字（DataVault 数据集编号）。 */
  digits: string;
  /** 叶子目录名；8 位日期时可用于离线索引 dataset_id。 */
  date: string;
  /** 叶子目录完整路径（厂商拟合接口要）。 */
  path: string;
  mtime: number;
  size?: number;
  /** 实验类型（S21 / IQraw / T1 …）。 */
  exp: string;
  qubit: string;
}

interface SessionOpt {
  /** 相对根目录的路径，如 LQHL/test/20251103_LD_SQ。 */
  path: string;
  /** 该 session 下的数据集数量。 */
  count: number;
  /** 该 session 数据集的数字编号范围（下拉项标注用）。 */
  range: { min: string; max: string } | null;
}

type Ds = { id: string; name: string; size?: number; mtime?: number };

function digitsOf(name: string): string {
  const m = /^\s*(\d+)/.exec(name);
  return m ? m[1] : "";
}

/**
 * 一组数据集的数字编号范围（取 digits 数值的最小/最大，补零到同宽）。
 * digits 为空或非法（NaN）的项忽略；没有可用编号时返回 null。
 */
function digitsRange(digitsList: string[]): { min: string; max: string } | null {
  let lo = Infinity;
  let hi = -Infinity;
  let width = 0;
  for (const digits of digitsList) {
    if (!digits) continue;
    const n = Number(digits);
    if (!Number.isFinite(n)) continue;
    lo = Math.min(lo, n);
    hi = Math.max(hi, n);
    width = Math.max(width, digits.length);
  }
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
  return { min: String(lo).padStart(width, "0"), max: String(hi).padStart(width, "0") };
}

/** 从后端数据集列表取每项的前导数字编号。 */
function datasetDigits(datasets: Ds[]): string[] {
  return datasets.map((d) => digitsOf(d.name) || digitsOf(d.id));
}

/** "00001 - q2ld3%c IQraw.hdf5" → 比特 q2ld3%c、类型 IQraw。 */
function splitName(name: string): { qubit: string; exp: string } {
  const m = /^\s*\d+\s*-\s*(\S+)\s+(.*?)\.hdf5\s*$/i.exec(name);
  if (!m) return { qubit: "", exp: name.replace(/\.hdf5$/i, "") };
  return { qubit: m[1], exp: m[2] };
}

function fmtTime(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "—";
  const d = new Date(ms);
  return d.toLocaleString("zh-CN", { hour12: false });
}

/** 从 session 路径里取 8 位日期段（离线索引 dataset_id 需要）。 */
function dateOf(path: string): string {
  // session 目录常见形态：20251103 / 20251103_LD_SQ / CZ_20251103 —— 取前 8 位数字
  for (const seg of path.split("/").reverse()) {
    const m = /^(\d{8})/.exec(seg.trim());
    if (m) return m[1];
  }
  return "";
}

/** 数据集名归一化，用于比对离线索引返回的 dataset_name 是否就是点的那一个。 */
function normName(name: string): string {
  return name
    .replace(/\.hdf5$/i, "")
    .replace(/%c/gi, ":")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

interface RawColumn {
  name: string;
  values?: number[];
}

interface RawPayload {
  ok?: boolean;
  file?: string;
  columns?: RawColumn[];
  attrs?: Record<string, unknown>;
  error?: string;
}

const SVG_W = 900;
const SVG_H = 420;
const PAD_L = 70;
const PAD_R = 18;
const PAD_T = 46;
const PAD_B = 52;

function escXml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * 原始列 → SVG 折线图（data URL）。
 *
 * 归档 hdf5 的 `f0` 是独立变量，`f1..` 是依赖列（Amplitude / Phase / I / Q …）。
 * 多条依赖列各自归一化叠画在一张图上，图例标出原始范围，口径写「原始数据图」，
 * 不冒充拟合结果。
 */
function buildRawPlotSvg(payload: RawPayload, caption: string): string | null {
  const cols = (payload.columns ?? []).filter(
    (c): c is RawColumn & { values: number[] } => Array.isArray(c.values) && c.values.length > 1
  );
  if (cols.length < 2) return null;

  const xs = cols[0].values;
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const pw = SVG_W - PAD_L - PAD_R;
  const ph = SVG_H - PAD_T - PAD_B;
  const xSpan = xMax - xMin || 1;

  const colors = ["#2b6cb0", "#c05621", "#2f855a", "#6b46c1"];
  const series = cols.slice(1, 5).map((col, i) => {
    const label = String(payload.attrs?.[`Dependent${i}.label`] ?? col.name ?? `f${i + 1}`);
    const vals = col.values;
    const yMin = Math.min(...vals);
    const yMax = Math.max(...vals);
    const ySpan = yMax - yMin || 1;
    const pts = xs
      .map((xv, idx) => {
        const v = vals[idx];
        if (!Number.isFinite(xv) || !Number.isFinite(v)) return "";
        const px = PAD_L + ((xv - xMin) / xSpan) * pw;
        const py = PAD_T + (1 - (v - yMin) / ySpan) * ph;
        return `${px.toFixed(1)},${py.toFixed(1)}`;
      })
      .filter(Boolean)
      .join(" ");
    return { label, pts, color: colors[i % colors.length], yMin, yMax };
  });

  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map((t) => {
      const y = PAD_T + t * ph;
      return `<line x1="${PAD_L}" y1="${y.toFixed(1)}" x2="${(PAD_L + pw).toFixed(1)}" y2="${y.toFixed(
        1
      )}" stroke="#e2e8f0" stroke-width="1"/>`;
    })
    .join("");

  const legend = series
    .map((s, i) => {
      const y = PAD_T + 16 + i * 18;
      return (
        `<rect x="${SVG_W - PAD_R - 250}" y="${y - 9}" width="10" height="3" fill="${s.color}"/>` +
        `<text x="${SVG_W - PAD_R - 234}" y="${y - 3}" font-size="12" fill="#2d3748">${escXml(
          s.label
        )} · ${s.yMin.toPrecision(3)} … ${s.yMax.toPrecision(3)}</text>`
      );
    })
    .join("");

  const lines = series
    .map(
      (s) =>
        `<polyline points="${s.pts}" fill="none" stroke="${s.color}" stroke-width="1.4" stroke-linejoin="round"/>`
    )
    .join("");

  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${SVG_W}" height="${SVG_H}" viewBox="0 0 ${SVG_W} ${SVG_H}" role="img">` +
    `<rect width="${SVG_W}" height="${SVG_H}" fill="#ffffff"/>` +
    `<text x="${PAD_L}" y="24" font-size="14" font-weight="600" fill="#1a202c">${escXml(caption)}</text>` +
    grid +
    `<line x1="${PAD_L}" y1="${PAD_T}" x2="${PAD_L}" y2="${PAD_T + ph}" stroke="#a0aec0"/>` +
    `<line x1="${PAD_L}" y1="${PAD_T + ph}" x2="${PAD_L + pw}" y2="${PAD_T + ph}" stroke="#a0aec0"/>` +
    `<text x="${PAD_L}" y="${PAD_T - 8}" font-size="11" fill="#718096">x: ${xMin.toPrecision(
      4
    )} … ${xMax.toPrecision(4)}</text>` +
    lines +
    legend +
    `<text x="${PAD_L + pw / 2}" y="${SVG_H - 16}" font-size="12" text-anchor="middle" fill="#4a5568">独立变量（列 f0）</text>` +
    `</svg>`;

  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function readPageSize(): number {
  try {
    const raw = window.localStorage.getItem(PAGE_SIZE_KEY);
    const n = Number(raw);
    if (PAGE_SIZES.includes(n)) return n;
  } catch {
    /* localStorage 不可用 → 默认值 */
  }
  return DEFAULT_PAGE_SIZE;
}

export default function DataVaultDirectory({ onPick }: Props) {
  const [root, setRoot] = useState("");
  const [sessions, setSessions] = useState<SessionOpt[]>([]);
  const [session, setSession] = useState("");
  const [rows, setRows] = useState<DirRow[]>([]);
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");

  /** 单页条数：首帧读 localStorage，选择变更后写回。 */
  useEffect(() => {
    setPageSize(readPageSize());
  }, []);

  const changePageSize = useCallback((next: number) => {
    setPageSize(next);
    setPage(0);
    try {
      window.localStorage.setItem(PAGE_SIZE_KEY, String(next));
    } catch {
      /* 忽略写入失败 */
    }
  }, []);

  /** 读某个 session 的数据集，按编号数字倒序（同号再按 mtime 倒序）。 */
  const loadSession = useCallback(async (path: string) => {
    setBusy(true);
    setError("");
    try {
      const ds = await controlApi.lqcsDataDatasets(path);
      if (ds.error) {
        setError(`DataVault 目录「${path}」读取失败：${ds.error}`);
        setRows([]);
        return;
      }
      const date = dateOf(path);
      const list: DirRow[] = (ds.datasets ?? []).map((d: Ds) => {
        const { qubit, exp } = splitName(d.name);
        return {
          id: d.id,
          name: d.name,
          digits: digitsOf(d.name) || digitsOf(d.id),
          date,
          path,
          mtime: (d.mtime ?? 0) * 1000,
          size: d.size,
          exp,
          qubit,
        };
      });
      // 编号数字倒序为主、mtime 为副；无/非法 digits 的行排到末尾，避免 NaN 比较。
      const num = (s: string): number | null => {
        if (!s) return null;
        const n = Number(s);
        return Number.isFinite(n) ? n : null;
      };
      list.sort((a, b) => {
        const na = num(a.digits);
        const nb = num(b.digits);
        if (na !== null && nb !== null && na !== nb) return nb - na;
        if (na !== null && nb === null) return -1;
        if (na === null && nb !== null) return 1;
        // 都有/都无编号：以 mtime 倒序打破平局（mtime 异常时按 0 处理，仍不产生 NaN）。
        const ma = Number.isFinite(a.mtime) ? a.mtime : 0;
        const mb = Number.isFinite(b.mtime) ? b.mtime : 0;
        return mb - ma;
      });
      setRows(list);
      setPage(0);
    } catch (exc) {
      setError(`DataVault 目录读取失败：${exc instanceof Error ? exc.message : String(exc)}`);
      setRows([]);
    } finally {
      setBusy(false);
    }
  }, []);

  /**
   * 枚举全局 DataVault 根目录下的 session（user / sample / 分组），
   * 只保留真的有 hdf5 数据集的分组，默认选中数据集最多的那个。
   */
  const discover = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const rootRes = await controlApi.lqcsDataSessions();
      if (rootRes.error && !rootRes.users) {
        setError(
          `DataVault 根目录读取失败：${rootRes.error}${
            rootRes.available === false ? "（lqcs_gateway 不可用）" : ""
          }`
        );
        setRows([]);
        return;
      }
      // 全局设置里的 DataVault 根（服务端配置的实际路径），前端只展示不拼接
      setRoot(rootRes.root ?? "");

      const users = (rootRes.users ?? []).slice(0, MAX_USERS);
      const found: SessionOpt[] = [];

      for (const user of users) {
        let samples: string[] = [];
        try {
          const s = await controlApi.lqcsDataSessions(user);
          samples = (s.samples ?? []).slice(0, MAX_SAMPLES);
        } catch {
          continue;
        }
        for (const sample of samples) {
          const base = `${user}/${sample}`;
          let ds: { groups?: string[]; datasets?: Ds[] } = {};
          try {
            ds = await controlApi.lqcsDataDatasets(base);
          } catch {
            continue;
          }
          if ((ds.datasets?.length ?? 0) > 0) {
            found.push({
              path: base,
              count: ds.datasets!.length,
              range: digitsRange(datasetDigits(ds.datasets!)),
            });
          }
          const groups = (ds.groups ?? []).slice(0, MAX_GROUPS);
          for (const group of groups) {
            const p = `${base}/${group}`;
            try {
              const sub = await controlApi.lqcsDataDatasets(p);
              if ((sub.datasets?.length ?? 0) > 0) {
                found.push({
                  path: p,
                  count: sub.datasets!.length,
                  range: digitsRange(datasetDigits(sub.datasets!)),
                });
              }
            } catch {
              /* 跳过这个分组 */
            }
          }
        }
      }

      if (found.length === 0) {
        setSessions([]);
        setRows([]);
        setError("DataVault 历史数据不可用（lqcs_gateway :3013 未响应或没有数据集）");
        return;
      }

      // 数据集多的优先（通常是最近在用的 session）
      found.sort((a, b) => b.count - a.count);
      setSessions(found);
      const first = found[0].path;
      setSession(first);
      await loadSession(first);
    } catch (exc) {
      setError(`DataVault 目录读取失败：${exc instanceof Error ? exc.message : String(exc)}`);
    } finally {
      setBusy(false);
    }
  }, [loadSession]);

  useEffect(() => {
    void discover();
  }, [discover]);

  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const safePage = Math.min(page, pageCount - 1);
  const shown = useMemo(
    () => rows.slice(safePage * pageSize, safePage * pageSize + pageSize),
    [rows, safePage, pageSize]
  );
  // 当前 session 的数字编号范围，用于计数/下拉语义标注（无编号时不显示）。
  const range = useMemo(() => digitsRange(rows.map((r) => r.digits)), [rows]);

  /**
   * 点一条 → 出图。口径顺序与工作台 experiment 历史数据卡一致（先专用后兜底）：
   *   1. **厂商专用绘图**（`/api/analysis/plot/vendor/fitdata`）—— XEB 传
   *      px.XEB 命令，其余由 fitdata_runner 按数据集名选 qter.fitData。
   *   2. **离线索引拟合图**（`/api/analysis/plot/offline/v2`）—— 只在返回的
   *      `dataset_name` 与被点的数据集同名时才采纳；离线索引的编号空间与归档
   *      目录并不一致（实测 20251103_00001 在归档里是 `q2ld2 S21`、在索引里是
   *      `q1lu11 S21`），不同名就是别人的图，必须拒掉。
   *   3. **原始数据直读**（`/api/lqcs/data/dataset`）兜底 —— 前端把 hdf5 原始列
   *      画成折线，口径明确标「原始数据图」，不冒充拟合结果。
   */
  const pick = useCallback(
    async (row: DirRow) => {
      setPending(row.id);
      setError("");
      const datasetNum = Number(row.digits || 0);
      const sessionPath = ["", ...row.path.split("/").filter(Boolean)];
      try {
        // ① 厂商专用绘图 —— 与工作台 experiment 历史数据卡同口径：
        //    XEB 走 px.XEB，其余交给 fitdata_runner 按数据集名选 qter.fitData。
        //    返回的 dataset_name 必须与所点数据集同名，避免张冠李戴。
        if (row.digits && row.path) {
          try {
            const body: Record<string, unknown> = {
              dataset_num: datasetNum,
              session_path: sessionPath,
            };
            if (/xeb/i.test(row.exp)) {
              body.plot_command =
                `from lqms.data_process.xeb import process_xeb as px\n` +
                `px.XEB(data,[${datasetNum}],collect=True,do_plot=True)`;
            }
            const res = await fetch(`${PLOT_API_BASE}/api/analysis/plot/vendor/fitdata`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            });
            const js = (await res.json()) as {
              success?: boolean;
              image_url?: string;
              dataset_name?: string;
              source?: string;
              error?: string;
            };
            const same =
              !js.dataset_name || normName(js.dataset_name) === normName(row.name);
            if (js.success && js.image_url && same) {
              const label = /xeb/i.test(row.exp)
                ? "厂商 px.XEB 图"
                : js.source
                  ? `厂商 ${js.source} 图`
                  : "厂商拟合图";
              onPick({
                src: `${PLOT_API_BASE}${js.image_url}`,
                caption: `${label} · ${row.name}`,
                name: row.name,
              });
              return;
            }
          } catch {
            /* 落到离线索引 */
          }
        }

        // ② 离线索引拟合图 —— 必须同名才采纳（编号空间与归档不一致）
        if (row.date && row.digits) {
          try {
            const res = await fetch(`${PLOT_API_BASE}/api/analysis/plot/offline/v2`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ dataset_id: `${row.date}_${row.digits}` }),
            });
            const js = (await res.json()) as {
              success?: boolean;
              image?: string;
              image_url?: string;
              dataset_name?: string;
            };
            const same =
              !js.dataset_name || normName(js.dataset_name) === normName(row.name);
            if (js.success && same && (js.image || js.image_url)) {
              onPick({
                src: js.image || `${PLOT_API_BASE}${js.image_url}`,
                caption: `DataVault 离线拟合图 · ${row.name}`,
                name: row.name,
              });
              return;
            }
          } catch {
            /* 落到原始数据兜底 */
          }
        }

        // ③ 原始数据直读兜底 —— 保证出的就是点的那份数据，口径如实标注
        if (row.path && row.digits) {
          try {
            const url =
              `${PLOT_API_BASE}/api/lqcs/data/dataset?path=${encodeURIComponent(row.path)}` +
              `&id=${encodeURIComponent(row.digits)}&max_rows=1200`;
            const res = await fetch(url);
            const js = (await res.json()) as RawPayload;
            const svg = js && js.ok ? buildRawPlotSvg(js, row.name) : null;
            if (svg) {
              onPick({
                src: svg,
                caption: `DataVault 原始数据图 · ${row.name}`,
                name: row.name,
              });
              return;
            }
          } catch {
            /* 落到下面的报错 */
          }
        }
        setError(`「${row.name}」出图失败（厂商专用 / 离线索引 / 原始数据都不可用）`);
      } finally {
        setPending("");
      }
    },
    [onPick]
  );

  return (
    <div className="qm-dv-dir" data-dv-dir="true" data-dv-root={root}>
      <div className="qm-dv-dir-head">
        <span className="qm-kicker">DATA · DataVault 历史数据集</span>
        <span
          title="列表按数据集编号数字倒序排列；编号相同再按修改时间倒序。mtime 是文件元数据，不代表数据集生成先后。"
          style={{ fontSize: "var(--qm-fs-micro)", opacity: 0.75, whiteSpace: "nowrap" }}
        >
          按编号倒序 ↓
        </span>
        <span className="qm-mono-note" title={`${root}${root ? "\\" : ""}${session}`}>
          {root ? `${root}${root.endsWith("\\") || root.endsWith("/") ? "" : "\\"}` : ""}
          {session || "—"}
        </span>
        <button
          type="button"
          className="qm-btn qm-btn-sm"
          onClick={() => void discover()}
          disabled={busy}
        >
          {busy ? "读取中…" : "刷新"}
        </button>
      </div>

      {sessions.length > 0 ? (
        <div className="qm-dv-dir-head">
          <label className="qm-page-size">
            session
            <select
              className="qm-dv-dir-sel"
              value={session}
              aria-label="DataVault session"
              onChange={(e) => {
                const next = e.target.value;
                setSession(next);
                void loadSession(next);
              }}
              disabled={busy}
            >
              {sessions.map((s) => (
                <option key={s.path} value={s.path}>
                  {s.path}（{s.count} 条
                  {s.range ? ` · 编号 ${s.range.min}–${s.range.max}` : ""}）
                </option>
              ))}
            </select>
          </label>
        </div>
      ) : null}

      {error ? <div className="qm-hist-error">[DATA] {error}</div> : null}

      <div className="qm-dv-dir-list">
        {shown.map((row) => (
          <button
            key={row.id}
            type="button"
            className="qm-dv-dir-row"
            data-dv-dataset={row.id}
            onClick={() => void pick(row)}
            disabled={pending === row.id}
            title={`${row.name}\n点击在上面的绘图区显示这次实验的图`}
          >
            <span className="qm-dv-dir-name">{row.name}</span>
            <span className="qm-dv-dir-meta">
              {fmtTime(row.mtime)} · {row.exp || "—"}
              {row.qubit ? ` · ${row.qubit}` : ""}
              {pending === row.id ? " · 出图中…" : ""}
            </span>
          </button>
        ))}
        {shown.length === 0 && !busy && !error ? (
          <div className="qm-empty-inline">没有可展示的 DataVault 数据集</div>
        ) : null}
      </div>

      {rows.length > 0 ? (
        <div className="qm-job-pager">
          <button
            type="button"
            className="qm-btn qm-btn-sm"
            disabled={safePage === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
          >
            上一页
          </button>
          <span className="qm-job-pager-info" data-dv-pager="true">
            第 {safePage + 1}/{pageCount} 页 · 共 {rows.length} 条
            {range ? `（编号 ${range.min}–${range.max}）` : ""}
          </span>
          <button
            type="button"
            className="qm-btn qm-btn-sm"
            disabled={safePage >= pageCount - 1}
            onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
          >
            下一页
          </button>
          <label className="qm-page-size">
            每页
            <select
              value={pageSize}
              aria-label="每页条数"
              onChange={(e) => changePageSize(Number(e.target.value))}
            >
              {PAGE_SIZES.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </div>
      ) : null}
    </div>
  );
}
