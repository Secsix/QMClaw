'use client';

/**
 * ChipViewTab - 芯片视图（纯只读聚合）
 *
 * 拓扑来自 GET /api/quantum/qubit/chips（registry.sqlite 推导 +
 * chip_topology.json 人工校正覆盖）；态区分来自
 * GET /api/quantum/qubit/chips/state?window=...[&batch=...]（run-records /
 * workflow-runs 聚合，判级由后端 metrics.evaluate_contrast 给出）。
 *
 * 「本轮」= **标定批次 B′**：批次由 server/data/workflow-runs/*.json 实时派生
 * （分组键 = workflowName + session + startedAt 邻近 ≤30min，batch_id 取批次内
 * 最早 run 的 workflowId），不落盘、不写库、不建台账。window=today|24h|7d 保留，
 * 但降级为**辅助筛选**，不作为「本轮」的定义。
 *
 * 视觉编码（2026-12-12 用户拍板口径）：
 *   · 颜色 **只** 由判据 verdict 决定（good / weak_but_usable / unusable）；
 *   · 本轮 = 实线粗描边 + ● 本轮角标；
 *   · 批次外有历史 = 灰蓝虚线描边 + ○ 历史角标；
 *   · 从未测到 = 淡灰无描边；
 *   · 拓扑缺口 = 淡灰斜纹（占位格，不补点）；
 *   · 「无数据」（有运行记录但没取到 contrast）与「未测到」严格分开。
 *
 * 阈值与判据版本只来自 GET /api/quantum/criteria（lab_criteria.json 原结构），
 * **前端零硬编码门限**；接口未就绪时如实显示「阈值未提供 / 判据接口未就绪」。
 *
 * 本组件不连接设备、不写服务、不重算判级阈值、不硬编码比特坐标。
 * 坐标只用后端回带的真实 col/row：只铺「实际存在的坐标」，坐标断裂处插
 * 窄分隔列/行，空洞用虚线占位，不压缩邻居位置，保留物理对应关系。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  api,
  type ChipBatch,
  type ChipBatchQubit,
  type ChipCurrentQubit,
  type ChipHistoryQubit,
  type ChipNoDataQubit,
  type ChipManualEntry,
  type ChipStateResponse,
  type ChipStateWindow,
  type ChipTopologyResponse,
  type ChipQubit,
  type ChipInfo,
} from '@/lib/api';

type ColorLevel = 'good' | 'weak_but_usable' | 'unusable' | 'no_verdict';
type BatchMark = 'current' | 'history' | 'none';
type DataMark = 'measured' | 'nodata' | 'untested';
type AxisTrack = { kind: 'value'; value: number } | { kind: 'gap' };
/** 一条耦合边（已换算成网格容器内的像素坐标）。 */
type EdgeLine = { key: string; x1: number; y1: number; x2: number; y2: number };
/** 一片网格的边集合：像素尺寸 + 全部边。 */
type EdgeSet = { width: number; height: number; lines: EdgeLine[] };

const WINDOWS: Array<{ value: ChipStateWindow; label: string }> = [
  { value: 'today', label: '今天' },
  { value: '24h', label: '最近 24h' },
  { value: '7d', label: '最近 7 天' },
];

/** 颜色只映射 verdict（后端 evaluate_contrast 判给），前端不重算阈值。 */
const LEVEL_LABELS: Record<ColorLevel, string> = {
  good: 'good · 良好（绿）',
  weak_but_usable: 'weak_but_usable · 可用但弱（黄）',
  unusable: 'unusable · 不可用（红）',
  no_verdict: '无可用判级（灰）',
};

const LEVELS: ColorLevel[] = ['good', 'weak_but_usable', 'unusable', 'no_verdict'];

/** 详情面板「性质」区块的固定展示顺序（顺序本身不含任何门限数值）。 */
const PROPERTY_ORDER: Array<{ key: string; label: string }> = [
  { key: 'snr', label: 'SNR' },
  { key: 'separation', label: 'separation' },
  { key: 'sigma', label: 'sigma' },
  { key: 'p1_i', label: 'P1_I' },
  { key: 'p1_x', label: 'P1_X' },
  { key: 'shots', label: 'shots' },
];

/**
 * 详情面板「其它性质」的语义化展示行（只展示、不判级、缺数据显示「无数据」）。
 *
 * 键名保持后端 `other` 里的上游原样（后端不做别名归一，前端按别名表取第一个命中的键）。
 * 门保真度只认 xeb_gate_fidelity / gate_fidelity / cz_gate_fidelity / single_qubit_fidelity ——
 * 本仓裸 `fidelity` 是单发判别正确率，不是门保真度，故不在别名表里。
 */
const OTHER_PROPERTY_ROWS: Array<{ label: string; aliases: string[] }> = [
  { label: 'T1', aliases: ['T1_us', 't1_us'] },
  { label: 'T2', aliases: ['T2_us', 'T2star_us', 't2_star_us', 't2_echo_us'] },
  { label: 'XEB', aliases: ['xeb_p', 'p_xeb'] },
  {
    label: '门保真度',
    aliases: ['xeb_gate_fidelity', 'gate_fidelity', 'cz_gate_fidelity', 'single_qubit_fidelity'],
  },
];

function fmtContrast(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return Number(value).toFixed(4);
}

function fmtNum(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const n = Number(value);
  if (Number.isInteger(n)) return String(n);
  return n.toFixed(3);
}

function fmtTime(value: string | null | undefined): string {
  if (!value) return '—';
  return value.replace('T', ' ').replace('Z', ' UTC');
}

function isVerdict(value: unknown): value is 'good' | 'weak_but_usable' | 'unusable' {
  return value === 'good' || value === 'weak_but_usable' || value === 'unusable';
}

/** 只取实际存在的坐标，去重排序；相邻坐标差 > 1 时插入一个窄的「⋯」分隔轨。 */
function buildAxis(values: number[]): AxisTrack[] {
  const sorted = Array.from(new Set(values.filter(Number.isFinite))).sort((a, b) => a - b);
  const tracks: AxisTrack[] = [];
  sorted.forEach((v, i) => {
    if (i > 0 && v - sorted[i - 1] > 1) tracks.push({ kind: 'gap' });
    tracks.push({ kind: 'value', value: v });
  });
  return tracks;
}

function trackIndex(tracks: AxisTrack[], value: number): number {
  return tracks.findIndex((t) => t.kind === 'value' && t.value === value);
}

function axisTemplate(hasAxis: boolean, tracks: AxisTrack[]): string {
  const parts = tracks.map((t) => (t.kind === 'gap' ? 'var(--qm-chip-gap)' : 'var(--qm-chip-cell)'));
  return hasAxis ? ['var(--qm-chip-axis)', ...parts].join(' ') : parts.join(' ');
}

type CriteriaInfo = {
  ready: boolean;
  version: string | null;
  thresholds: { unusable?: number; weak_but_usable?: number; good?: number } | null;
  thresholdsText: string;
  /** 读出 SNR 单列判据阈值（v1.5.0 新增，只增不改 contrast）。 */
  snrThresholds: { unusable?: number; good?: number } | null;
  snrThresholdsText: string;
  source: string;
};

/** 判据只读接口的原始结构（lab_criteria.json 原样），前端只读不重算。 */
type CriteriaBody = {
  version?: string | number;
  metrics?: Record<string, { thresholds?: Record<string, number> }>;
};

function readCriteria(body: unknown): CriteriaInfo {
  const source = 'GET /api/quantum/criteria（server/config/lab_criteria.json）';
  const snrRaw = (body as CriteriaBody | null)?.metrics?.snr_readout?.thresholds;
  const snrThresholds =
    snrRaw && typeof snrRaw === 'object'
      ? {
          unusable: typeof snrRaw.unusable === 'number' ? snrRaw.unusable : undefined,
          good: typeof snrRaw.good === 'number' ? snrRaw.good : undefined,
        }
      : null;
  const snrParts: string[] = [];
  if (snrThresholds?.unusable !== undefined) snrParts.push(`unusable < ${snrThresholds.unusable}`);
  if (snrThresholds?.good !== undefined) snrParts.push(`good ≥ ${snrThresholds.good}`);
  if (!body || typeof body !== 'object') {
    return {
      ready: false,
      version: null,
      thresholds: null,
      thresholdsText: '阈值未提供 / 判据接口未就绪',
      snrThresholds,
      snrThresholdsText: snrParts.length > 0 ? snrParts.join(' · ') : 'SNR 阈值未提供 / 判据接口未就绪',
      source,
    };
  }
  const doc = body as CriteriaBody;
  const contrast = doc.metrics?.contrast?.thresholds;
  if (!contrast || typeof contrast !== 'object') {
    return {
      ready: false,
      version: typeof doc.version === 'string' || typeof doc.version === 'number' ? String(doc.version) : null,
      thresholds: null,
      thresholdsText: '阈值未提供 / 判据接口未就绪',
      snrThresholds,
      snrThresholdsText: snrParts.length > 0 ? snrParts.join(' · ') : 'SNR 阈值未提供 / 判据接口未就绪',
      source,
    };
  }
  const parts: string[] = [];
  if (typeof contrast.unusable === 'number') parts.push(`unusable < ${contrast.unusable}`);
  if (typeof contrast.weak_but_usable === 'number') parts.push(`weak_but_usable ≥ ${contrast.weak_but_usable}`);
  if (typeof contrast.good === 'number') parts.push(`good ≥ ${contrast.good}`);
  return {
    ready: parts.length > 0,
    version: typeof doc.version === 'string' || typeof doc.version === 'number' ? String(doc.version) : null,
    thresholds: contrast,
    thresholdsText: parts.length > 0 ? parts.join(' · ') : '阈值未提供 / 判据接口未就绪',
    snrThresholds,
    snrThresholdsText: snrParts.length > 0 ? snrParts.join(' · ') : 'SNR 阈值未提供 / 判据接口未就绪',
    source,
  };
}

export default function ChipViewTab() {
  const [windowPreset, setWindowPreset] = useState<ChipStateWindow>('today');
  /** 空串 = 本轮（后端取 startedAt 最大的批次）；否则指定某个历史批次。 */
  const [batchId, setBatchId] = useState<string>('');
  /** 纯显示过滤：默认两者都显示（互斥 toggle 已按口径取消）。 */
  const [showCurrent, setShowCurrent] = useState(true);
  const [showHistory, setShowHistory] = useState(true);
  const [topology, setTopology] = useState<ChipTopologyResponse | null>(null);
  const [state, setState] = useState<ChipStateResponse | null>(null);
  const [criteria, setCriteria] = useState<CriteriaInfo>(() =>
    readCriteria(null)
  );
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState<string | null>(null);
  /** 耦合边：默认弱化可见（细线 + 低不透明度），可一键隐藏。 */
  const [showEdges, setShowEdges] = useState(true);
  /** 每片网格容器 / 每个比特格的 DOM 引用（用于量测边的像素坐标）。 */
  const gridRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const cellRefs = useRef<Record<string, HTMLDivElement | null>>({});
  /** 已换算到网格容器内的耦合边坐标（族 → 边集合）。 */
  const [edgeLines, setEdgeLines] = useState<Record<string, EdgeSet>>({});
  /**
   * 人工标注台账（B1）：与实测真值**分层**存放，只写标签，不改判据 verdict。
   * 后端默认干跑，落盘需 confirm；前端做二次确认。
   */
  const [manual, setManual] = useState<Record<string, ChipManualEntry>>({});
  const [manualOptions, setManualOptions] = useState<string[]>(['正常', '存疑', '损坏', '待修', '停用']);
  const [manualDraft, setManualDraft] = useState<{ status: string; note: string }>({
    status: '',
    note: '',
  });
  const [manualBusy, setManualBusy] = useState(false);
  const [manualMsg, setManualMsg] = useState<string | null>(null);

  const loadTopology = useCallback(async () => {
    try {
      setTopology(await api.chipTopology());
    } catch (e) {
      setTopology({ ok: false, chips: [], reason: String(e) });
    }
  }, []);

  const loadState = useCallback(async (preset: ChipStateWindow, batch: string) => {
    try {
      setState(await api.chipState(preset, batch || undefined));
    } catch (e) {
      setState({ ok: false, reason: String(e) });
    }
  }, []);

  const loadCriteria = useCallback(async () => {
    try {
      const res = await api.quantumCriteria();
      setCriteria(readCriteria(res.ok ? res.body : null));
    } catch {
      setCriteria(readCriteria(null));
    }
  }, []);

  /** 读人工标注台账（只读；与判据结论分层，互不覆盖）。 */
  const loadManual = useCallback(async () => {
    try {
      const res = await api.chipManual();
      if (res.ok) {
        setManual(res.manual || {});
        if (res.status_options?.length) setManualOptions(res.status_options);
      }
    } catch {
      /* 台账不可用不阻塞只读视图 */
    }
  }, []);

  /**
   * 人工标注写入：**先干跑再确认落盘**。
   * 干跑返回后端算好的「将改什么」，再由人点确认才发 confirm=true 的请求。
   * 底色永远由判据 verdict 决定，人工标注不改判级。
   */
  const submitManual = useCallback(
    async (opts: { qubit: string; status?: string; note?: string; del?: boolean }) => {
      if (!opts.qubit) return;
      setManualBusy(true);
      setManualMsg(null);
      try {
        const dry = await api.chipManualWrite({
          qubit: opts.qubit,
          status: opts.status,
          note: opts.note,
          actor: 'web-ui',
          dryRun: true,
          confirm: false,
          delete: opts.del ?? false,
        });
        if (!dry.ok) {
          setManualMsg(`干跑失败：${dry.error || '未知错误'}`);
          return;
        }
        const actionText = dry.action === 'delete' ? '删除' : dry.action === 'create' ? '新增' : '修改';
        const before = dry.before?.status ? `原「${dry.before.status}」` : '无';
        const after = opts.del ? '删除' : `「${opts.status}」${opts.note ? ` · ${opts.note}` : ''}`;
        const confirmed =
          typeof window !== 'undefined' &&
          window.confirm(
            `人工标注${actionText} ${opts.qubit}\n${before} → ${after}\n\n` +
              '注意：人工标注只作标签，不改变判据 verdict 与底色。确认落盘？（落盘前会自动快照，可回滚）'
          );
        if (!confirmed) {
          setManualMsg('已取消（干跑结果未落盘）');
          return;
        }
        const done = await api.chipManualWrite({
          qubit: opts.qubit,
          status: opts.status,
          note: opts.note,
          actor: 'web-ui',
          dryRun: false,
          confirm: true,
          delete: opts.del ?? false,
        });
        if (!done.ok) {
          setManualMsg(`写入失败：${done.error || '未知错误'}`);
          return;
        }
        setManualMsg(`已落盘：${opts.qubit}（快照 ${done.snapshot_id || '—'}，审计 ${done.audit_id || '—'}）`);
        await loadManual();
      } catch (e) {
        setManualMsg(`写入异常：${String(e)}`);
      } finally {
        setManualBusy(false);
      }
    },
    [loadManual]
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setNetworkError(null);
    Promise.all([api.chipTopology(), api.chipState(windowPreset, batchId || undefined), api.quantumCriteria()])
      .then(([topo, st, crit]) => {
        if (cancelled) return;
        setTopology(topo);
        setState(st);
        setCriteria(readCriteria(crit.ok ? crit.body : null));
      })
      .catch((e) => {
        if (!cancelled) setNetworkError(String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [windowPreset, batchId]);

  useEffect(() => {
    loadManual();
  }, [loadManual]);

  /** 切换比特时把人工标注草稿同步成该比特已有值（编辑框初值）。 */
  useEffect(() => {
    if (!selected) {
      setManualDraft({ status: '', note: '' });
      setManualMsg(null);
      return;
    }
    const entry = manual[selected];
    setManualDraft({ status: entry?.status || '', note: entry?.note || '' });
    setManualMsg(null);
  }, [selected, manual]);

  const refresh = useCallback(() => {
    setLoading(true);
    setNetworkError(null);
    Promise.all([loadTopology(), loadState(windowPreset, batchId), loadCriteria()]).finally(() =>
      setLoading(false)
    );
  }, [loadTopology, loadState, loadCriteria, windowPreset, batchId]);

  /**
   * 量测耦合边的像素坐标。
   *
   * 边来自后端 chip.edges（拓扑真源 = chip_registry.load_topology()，前端不另造），
   * 这里只把每条边的两个端点（比特格的 DOM 中心）换算成网格容器内的像素坐标，
   * 交给 SVG 画线。**不新增、不删改任何边**，画出来的条数 = 后端给的条数。
   */
  const measureEdges = useCallback(() => {
    const next: Record<string, EdgeSet> = {};
    for (const chip of topology?.chips || []) {
      const grid = gridRefs.current[chip.family];
      if (!grid) continue;
      const gr = grid.getBoundingClientRect();
      const lines: EdgeLine[] = [];
      for (const edge of chip.edges || []) {
        const a = cellRefs.current[edge.a];
        const b = cellRefs.current[edge.b];
        if (!a || !b) continue;
        const ar = a.getBoundingClientRect();
        const br = b.getBoundingClientRect();
        lines.push({
          key: `${edge.a}->${edge.b}`,
          x1: ar.left + ar.width / 2 - gr.left,
          y1: ar.top + ar.height / 2 - gr.top,
          x2: br.left + br.width / 2 - gr.left,
          y2: br.top + br.height / 2 - gr.top,
        });
      }
      next[chip.family] = { width: gr.width, height: gr.height, lines };
    }
    setEdgeLines(next);
  }, [topology]);

  // 拓扑到位 / 状态刷新后重新量测（布局随窗口尺寸变化，故监听 resize）。
  useEffect(() => {
    if (!topology?.chips?.length) return;
    const raf = requestAnimationFrame(measureEdges);
    window.addEventListener('resize', measureEdges);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', measureEdges);
    };
  }, [topology, state, measureEdges]);

  /** 本轮（批次）内每个比特的实测值。 */
  const batchMap = useMemo(
    () => new Map((state?.batch_qubits || []).map((q) => [q.name, q] as const)),
    [state]
  );
  /** 全部历史实测值（含本轮批次的比特，用于详情「历史」区块）。 */
  const historyAllMap = useMemo(
    () => new Map((state?.history?.qubits || []).map((q) => [q.name, q] as const)),
    [state]
  );
  /** 批次外的历史实测值（历史层「○」只用这一份，不与本轮混为一谈）。 */
  const historyMap = useMemo(
    () =>
      new Map(
        (state?.history_outside?.qubits || [])
          .filter((q) => !batchMap.has(q.name))
          .map((q) => [q.name, q] as const)
      ),
    [state, batchMap]
  );
  /** 有运行记录但没有 contrast 的比特（「无数据」）。 */
  const noDataMap = useMemo(
    () => new Map((state?.no_data || []).map((q) => [q.name, q] as const)),
    [state]
  );

  const totalQubits = useMemo(
    () => (topology?.chips || []).reduce((n, chip) => n + (chip.qubits?.length || 0), 0),
    [topology]
  );

  const batch: ChipBatch | null = state?.batch ?? null;
  const measuredThisRound = state?.batch_measured_count ?? batchMap.size;

  /** 判级只消费后端 verdict 字段，绝不本地拿 contrast 重算阈值。 */
  const levelFor = useCallback(
    (name: string): ColorLevel => {
      const inBatch = batchMap.get(name);
      const inHistory = historyMap.get(name);
      const verdict = inBatch?.verdict ?? inHistory?.verdict;
      if (isVerdict(verdict)) return verdict;
      return 'no_verdict';
    },
    [batchMap, historyMap]
  );

  const batchMarkFor = useCallback(
    (name: string): BatchMark => {
      if (batchMap.has(name)) return 'current';
      if (historyMap.has(name)) return 'history';
      return 'none';
    },
    [batchMap, historyMap]
  );

  const dataMarkFor = useCallback(
    (name: string): DataMark => {
      if (batchMap.has(name) || historyMap.has(name)) return 'measured';
      if (noDataMap.has(name)) return 'nodata';
      return 'untested';
    },
    [batchMap, historyMap, noDataMap]
  );

  /** 显示过滤：只看本轮 / 只看历史（默认都显示，互斥 toggle 已取消）。 */
  const visibleFor = useCallback(
    (name: string): boolean => {
      const mark = batchMarkFor(name);
      if (mark === 'current') return showCurrent;
      if (mark === 'history') return showHistory;
      return true;
    },
    [batchMarkFor, showCurrent, showHistory]
  );

  const topoOk = topology?.ok === true;
  const stateOk = state?.ok === true;
  const topoReason = !topoOk ? topology?.reason || '拓扑不可用（后端未给出原因）' : null;
  const stateReason = !stateOk ? state?.reason || '态区分不可用（后端未给出原因）' : null;
  const warnings = [
    ...(topology?.warnings || []).map((w) => `拓扑：${w}`),
    ...(state?.warnings || []).map((w) => `态区分：${w}`),
  ];

  const batches: ChipBatch[] = state?.batches || [];
  const selectedBatch = batch;

  const detail = useMemo(() => {
    if (!selected) return null;
    const inBatch: ChipBatchQubit | undefined = batchMap.get(selected);
    const inHistoryOutside: ChipHistoryQubit | undefined = historyMap.get(selected);
    const inHistoryAll: ChipHistoryQubit | undefined = historyAllMap.get(selected);
    const noData: ChipNoDataQubit | undefined = noDataMap.get(selected);
    const current: ChipCurrentQubit | undefined = (state?.current?.qubits || []).find(
      (q) => q.name === selected
    );
    return { name: selected, inBatch, inHistoryOutside, inHistoryAll, noData, current };
  }, [selected, batchMap, historyMap, historyAllMap, noDataMap, state]);

  const renderQubit = (
    qubit: ChipQubit,
    family: string,
    colTrack: number,
    rowTrack: number,
    isolated: boolean
  ) => {
    const inBatch = batchMap.get(qubit.name);
    const inHistoryAll = historyAllMap.get(qubit.name);
    const noData = noDataMap.get(qubit.name);
    const level = levelFor(qubit.name);
    const mark = batchMarkFor(qubit.name);
    const dataMark = dataMarkFor(qubit.name);
    const samples = inHistoryAll?.samples ?? 0;
    const hidden = !visibleFor(qubit.name);
    return (
      <div
        key={qubit.name}
        ref={(el) => {
          cellRefs.current[qubit.name] = el;
        }}
        className="qm-chip-cell"
        data-level={level}
        data-batch={mark}
        data-data={dataMark}
        data-hidden={hidden ? 'true' : 'false'}
        data-selected={selected === qubit.name ? 'true' : 'false'}
        style={{ gridColumn: 2 + colTrack, gridRow: 2 + rowTrack }}
        tabIndex={0}
        role="button"
        aria-label={`${qubit.name} · ${family} · ${LEVEL_LABELS[level]}`}
        onClick={() => setSelected((prev) => (prev === qubit.name ? null : qubit.name))}
        title={`${qubit.name} · ${family}`}
      >
        <span className="qm-chip-cell-dot" aria-hidden="true" />
        <span className="qm-chip-cell-name">{qubit.name}</span>
        {mark === 'current' ? <span className="qm-chip-cell-badge" data-badge="current">●</span> : null}
        {mark === 'history' ? <span className="qm-chip-cell-badge" data-badge="history">○</span> : null}
        {dataMark === 'nodata' ? (
          <span className="qm-chip-cell-badge" data-badge="nodata" title="有运行记录但没取到 contrast">
            ∅
          </span>
        ) : null}
        {isolated ? <span className="qm-chip-cell-iso" title="未连接任何边（游离比特）">游离</span> : null}
        {manual[qubit.name] ? (
          <span
            className="qm-chip-cell-badge"
            data-badge="manual"
            title={`人工【标注】：${manual[qubit.name].status}`}
          >
            ✎
          </span>
        ) : null}
        <div className="qm-chip-tooltip" role="tooltip">
          <div className="qm-chip-tooltip-title">
            {qubit.name} · {family.toUpperCase()}
          </div>
          <div className="qm-chip-tooltip-row">
            <span>族 / 行列</span>
            <span>{family} · col {qubit.col} / row {qubit.row}</span>
          </div>
          {isolated ? (
            <div className="qm-chip-tooltip-row qm-chip-tooltip-iso">
              <span>连接状态</span>
              <span>游离 / 未连边</span>
            </div>
          ) : null}
          <div className="qm-chip-tooltip-row">
            <span>本轮 contrast</span>
            <span>
              {fmtContrast(inBatch?.contrast)}
              {inBatch?.verdict ? ` · ${inBatch.verdict}` : ''}
            </span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>本轮时间</span>
            <span>{fmtTime(inBatch?.at)}</span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>历史最新 contrast</span>
            <span>
              {fmtContrast(inHistoryAll?.latest_contrast)}
              {inHistoryAll?.verdict ? ` · ${inHistoryAll.verdict}` : ''}
            </span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>历史时间</span>
            <span>{fmtTime(inHistoryAll?.last_at)}</span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>样本数</span>
            <span>{samples}</span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>无数据记录</span>
            <span>{noData ? `${noData.records} 条（未取到 contrast）` : '—'}</span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>本轮归属</span>
            <span>
              {mark === 'current' ? '● 本轮批次' : mark === 'history' ? '○ 批次外历史' : '—'}
            </span>
          </div>
          <div className="qm-chip-tooltip-row">
            <span>当前显示档</span>
            <span>{LEVEL_LABELS[level]}</span>
          </div>
        </div>
      </div>
    );
  };

  const renderBoard = (chip: ChipInfo) => {
    const qubits = chip.qubits || [];
    if (qubits.length === 0) {
      return <div className="qm-chip-board-empty">该片暂无比特（缺口保留为空，不补点）</div>;
    }

    const colTracks = buildAxis(qubits.map((q) => q.col));
    const rowTracks = buildAxis(qubits.map((q) => q.row));
    const colValues = colTracks.flatMap((t) => (t.kind === 'value' ? [t.value] : []));
    const rowValues = rowTracks.flatMap((t) => (t.kind === 'value' ? [t.value] : []));
    const byPosition = new Map(qubits.map((q) => [`${q.col}:${q.row}`, q]));
    const connected = new Set<string>();
    (chip.edges || []).forEach((e) => {
      connected.add(e.a);
      connected.add(e.b);
    });

    const family = chip.family || 'unknown';
    const isUntested = stateOk && (state?.untested_families || []).includes(family);
    /** 本片的边集合（像素坐标由 measureEdges 量测得出，条数 = 后端给的条数）。 */
    const edgeSet = edgeLines[family] || { width: 0, height: 0, lines: [] };

    return (
      <>
        {isUntested ? (
          <div className="qm-chip-board-notice">本轮尚未测到该片比特 · 仅显示拓扑</div>
        ) : null}
        <div className="qm-chip-grid-wrap">
          {/* 耦合边：默认弱化可见（细线 + 低不透明度），可一键隐藏。 */}
          {showEdges && edgeSet.lines.length > 0 ? (
            <svg
              className="qm-chip-edges"
              width={edgeSet.width}
              height={edgeSet.height}
              viewBox={`0 0 ${edgeSet.width} ${edgeSet.height}`}
              aria-hidden="true"
              data-edge-count={edgeSet.lines.length}
            >
              {edgeSet.lines.map((line) => (
                <line
                  key={line.key}
                  className="qm-chip-edge"
                  x1={line.x1}
                  y1={line.y1}
                  x2={line.x2}
                  y2={line.y2}
                />
              ))}
            </svg>
          ) : null}
          <div
            className="qm-chip-grid"
            ref={(el) => {
              gridRefs.current[chip.family] = el;
            }}
            style={{
              gridTemplateColumns: axisTemplate(true, colTracks),
              gridTemplateRows: axisTemplate(true, rowTracks),
            }}
          >
            {/* 坐标标签 */}
          {colTracks.map((t, i) =>
            t.kind === 'value' ? (
              <span key={`c-${t.value}`} className="qm-chip-axis qm-chip-axis-col" style={{ gridColumn: 2 + i, gridRow: 1 }}>
                {t.value}
              </span>
            ) : (
              <span key={`cgap-${i}`} className="qm-chip-axis qm-chip-axis-gap" style={{ gridColumn: 2 + i, gridRow: 1 }}>
                ⋯
              </span>
            )
          )}
          {rowTracks.map((t, i) =>
            t.kind === 'value' ? (
              <span key={`r-${t.value}`} className="qm-chip-axis qm-chip-axis-row" style={{ gridColumn: 1, gridRow: 2 + i }}>
                {t.value}
              </span>
            ) : (
              <span key={`rgap-${i}`} className="qm-chip-axis qm-chip-axis-gap" style={{ gridColumn: 1, gridRow: 2 + i }}>
                ⋯
              </span>
            )
          )}

          {/* 坐标断裂分隔线 */}
          {colTracks.map((t, i) =>
            t.kind === 'gap' ? (
              <span key={`cdiv-${i}`} className="qm-chip-gapline qm-chip-gapline-v" style={{ gridColumn: 2 + i, gridRow: '2 / -1' }} aria-hidden="true" />
            ) : null
          )}
          {rowTracks.map((t, i) =>
            t.kind === 'gap' ? (
              <span key={`rdiv-${i}`} className="qm-chip-gapline qm-chip-gapline-h" style={{ gridColumn: '2 / -1', gridRow: 2 + i }} aria-hidden="true" />
            ) : null
          )}

          {/* 拓扑缺口：淡灰斜纹占位（不可点击，不补点，不压缩邻居） */}
          {colValues.flatMap((c) =>
            rowValues
              .filter((r) => !byPosition.has(`${c}:${r}`))
              .map((r) => (
                <span
                  key={`hole-${c}-${r}`}
                  className="qm-chip-hole"
                  style={{ gridColumn: 2 + trackIndex(colTracks, c), gridRow: 2 + trackIndex(rowTracks, r) }}
                  aria-hidden="true"
                />
              ))
          )}

          {/* 真实比特 */}
          {qubits.map((q) =>
            renderQubit(q, family, trackIndex(colTracks, q.col), trackIndex(rowTracks, q.row), !connected.has(q.name))
          )}
          </div>
        </div>
      </>
    );
  };

  const renderDetail = () => {
    if (!detail) {
      return (
        <div className="qm-chip-detail qm-chip-detail-empty">
          点击任一比特格查看详情（身份 / 态区分 / 性质 / 历史 / 证据回链）。
        </div>
      );
    }
    const { inBatch, inHistoryOutside, inHistoryAll, noData } = detail;
    const verdict = inBatch?.verdict ?? inHistoryOutside?.verdict ?? null;
    const contrast = inBatch?.contrast ?? inHistoryOutside?.latest_contrast ?? null;
    /**
     * 性质指标来源：本轮批次优先；本轮没测到该比特时回退到历史最近一次 run
     * （后端 `_summarize` / `aggregate_state` 会回带 properties / other）。
     * 两处都拿不到 → 显式说明「历史性质指标未保留」，不留空白。
     */
    const historyProperties = inHistoryOutside?.properties || inHistoryAll?.properties || null;
    const historyOther = inHistoryOutside?.other || inHistoryAll?.other || null;
    const properties = inBatch?.properties || historyProperties || {};
    const other = inBatch?.other || historyOther || {};
    const otherEntries = Object.entries(other);
    /** 性质指标的来源口径（决定显示「本轮」还是「历史」说明）。 */
    const hasHistoryEntry = Boolean(inHistoryOutside || inHistoryAll);
    const propertySource: 'batch' | 'history' | 'none' = inBatch
      ? 'batch'
      : hasHistoryEntry
        ? 'history'
        : 'none';
    /** 语义化的其它性质取值（T1 / T2 / XEB / 门保真度），缺数据显示「无数据」。 */
    const otherRows = OTHER_PROPERTY_ROWS.map((row) => {
      const hit = row.aliases.find((alias) => other[alias] !== undefined);
      return { label: row.label, value: hit === undefined ? null : other[hit], key: hit ?? null };
    });
    const thresholds = criteria.thresholds;
    /**
     * 读出 SNR 单列判级（v1.5.0 判据新增，只展示不参与 contrast 判级）：
     * 值与 verdict 都来自后端 `chip_registry._snr_verdict_of`（唯一真源
     * `metrics.evaluate_snr_readout`），前端不重算阈值。
     */
    const snrValue = inBatch?.snr ?? inHistoryOutside?.snr ?? null;
    const snrVerdict = inBatch?.snr_verdict ?? inHistoryOutside?.snr_verdict ?? null;
    /** 该比特的人工标注（与程序结论分层，不参与判级）。 */
    const manualEntry = manual[detail.name] || null;
    return (
      <div className="qm-chip-detail">
        <div className="qm-chip-detail-head">
          <span className="qm-chip-detail-title">{detail.name}</span>
          <button type="button" className="qm-chip-btn" onClick={() => setSelected(null)}>
            关闭
          </button>
        </div>

        {/* ① 身份 */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">身份</h4>
          <div className="qm-chip-detail-row">
            <span>比特</span>
            <span>{detail.name}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>族 / 坐标</span>
            <span>
              {detail.name.match(/^q(\d+)(ld|lu|rd|ru)(\d+)$/)
                ? `${detail.name.match(/^q(\d+)(ld|lu|rd|ru)(\d+)$/)![2]} · col ${detail.name.match(/^q(\d+)(ld|lu|rd|ru)(\d+)$/)![1]} / row ${detail.name.match(/^q(\d+)(ld|lu|rd|ru)(\d+)$/)![3]}`
                : '—'}
            </span>
          </div>
          <div className="qm-chip-detail-row">
            <span>本轮归属</span>
            <span>
              {inBatch
                ? `本轮批次（●）· ${selectedBatch?.batch_id || '—'}`
                : inHistoryOutside
                  ? '批次外历史（○）'
                  : noData
                    ? '无数据（有运行记录、未取到 contrast）'
                    : '从未测到'}
            </span>
          </div>
        </section>

        {/* ② 态区分（阈值 + 判据版本，全部来自判据接口） */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">态区分</h4>
          <div className="qm-chip-detail-row">
            <span>contrast</span>
            <span>{fmtContrast(contrast)}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>判级 verdict</span>
            <span>{verdict || '—'}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>读出 SNR</span>
            <span>{snrValue === null || snrValue === undefined ? '无数据' : fmtNum(snrValue)}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>SNR 判级</span>
            <span>{snrVerdict || (snrValue === null || snrValue === undefined ? '无数据' : '—')}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>SNR 阈值</span>
            <span>{criteria.snrThresholdsText}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>阈值</span>
            <span>{criteria.thresholdsText}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>判据版本</span>
            <span>{criteria.version ? `criteria_version ${criteria.version}` : '未提供'}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>阈值来源</span>
            <span>{criteria.source}</span>
          </div>
        </section>

        {/* ③ 性质指标 */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">性质指标</h4>
          {PROPERTY_ORDER.map((p) => (
            <div className="qm-chip-detail-row" key={p.key}>
              <span>{p.label}</span>
              <span>{fmtNum(properties[p.key])}</span>
            </div>
          ))}
          <div className="qm-chip-detail-note">
            {propertySource === 'batch'
              ? '性质指标只显示实测写出的值；本轮未测到该比特时无值（不做外推）。'
              : propertySource === 'history'
                ? '本轮未测到该比特；以上为该比特最近一次历史 run 实测写出的性质指标（后端回带），未测到的项留「—」（不做外推）。'
                : '历史性质指标未保留：该比特没有可回带的历史 run 性质指标。'}
          </div>
        </section>

        {/* ④ 其它性质（T1 / T2 / XEB / 门保真度：只展示，不判级） */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">其它性质</h4>
          {otherRows.map((row) => (
            <div className="qm-chip-detail-row" key={row.label}>
              <span>{row.label}</span>
              <span>{row.value === null ? '无数据' : fmtNum(row.value)}</span>
            </div>
          ))}
          <div className="qm-chip-detail-note">
            T1 / T2 / XEB / 门保真度只展示实测写出的值，不参与判级；没有该项实测记录时显示「无数据」。
          </div>
          {otherEntries.length === 0 ? (
            <div className="qm-chip-detail-note">
              {propertySource === 'batch'
                ? '本轮该比特没有其它数值指标。'
                : propertySource === 'history'
                  ? '该比特最近一次历史 run 没有其它数值指标。'
                  : '历史性质指标未保留：没有可回带的历史 run 其它指标。'}
            </div>
          ) : (
            otherEntries.map(([key, value]) => (
              <div className="qm-chip-detail-row" key={key}>
                <span>{key}</span>
                <span>{fmtNum(value)}</span>
              </div>
            ))
          )}
        </section>

        {/* ⑤ 历史 */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">历史</h4>
          <div className="qm-chip-detail-row">
            <span>历史最新 contrast</span>
            <span>
              {fmtContrast(inHistoryAll?.latest_contrast)}
              {inHistoryAll?.verdict ? ` · ${inHistoryAll.verdict}` : ''}
            </span>
          </div>
          <div className="qm-chip-detail-row">
            <span>历史时间</span>
            <span>{fmtTime(inHistoryAll?.last_at)}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>历史样本数</span>
            <span>{inHistoryAll?.samples ?? 0}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>批次外历史</span>
            <span>
              {inHistoryOutside
                ? `${fmtContrast(inHistoryOutside.latest_contrast)} · ${fmtTime(inHistoryOutside.last_at)}`
                : '—'}
            </span>
          </div>
          <div className="qm-chip-detail-row">
            <span>无数据记录</span>
            <span>{noData ? `${noData.records} 条（未取到 contrast）` : '—'}</span>
          </div>
        </section>

        {/* ⑥ 证据回链 */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">证据回链</h4>
          <div className="qm-chip-detail-row">
            <span>批次 batch_id</span>
            <span>{inBatch?.batch_id || '—'}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>workflowId</span>
            <span>{inBatch?.workflow_id || '—'}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>run id</span>
            <span>{inBatch?.run_id || '—'}</span>
          </div>
          <div className="qm-chip-detail-row">
            <span>task id</span>
            <span>{inBatch?.task_id || '—'}</span>
          </div>
          <div className="qm-chip-detail-note">
            证据来自 workflow-runs 实测 run（dryRun / 模拟来源已被后端剔除）；本页不建新数据源。
          </div>
        </section>

        {/* ⑦ 人工标注（B1）：左程序结论只读 / 右人工可编辑，两栏并列 */}
        <section className="qm-chip-detail-block">
          <h4 className="qm-chip-detail-h">人工标注</h4>
          <div className="qm-chip-manual-grid">
            {/* 左栏：程序结论（只读，底色与判级都以它为准） */}
            <div className="qm-chip-manual-col" data-col="program">
              <div className="qm-chip-manual-col-h">程序结论（只读）</div>
              <div className="qm-chip-detail-row">
                <span>判级 verdict</span>
                <span>{verdict || '—'}</span>
              </div>
              <div className="qm-chip-detail-row">
                <span>contrast</span>
                <span>{fmtContrast(contrast)}</span>
              </div>
              <div className="qm-chip-detail-row">
                <span>读出 SNR</span>
                <span>{snrValue === null || snrValue === undefined ? '无数据' : fmtNum(snrValue)}</span>
              </div>
              <div className="qm-chip-detail-row">
                <span>SNR 判级</span>
                <span>{snrVerdict || (snrValue === null || snrValue === undefined ? '无数据' : '—')}</span>
              </div>
              <div className="qm-chip-detail-note">
                程序结论来自判据（verdict 决定底色）；人工标注不参与判级、也不改写实测值。
              </div>
            </div>

            {/* 右栏：人工标注（可编辑；只写标签，不覆盖 run 真值） */}
            <div className="qm-chip-manual-col" data-col="manual">
              <div className="qm-chip-manual-col-h">人工标注（可编辑）</div>
              {manualEntry ? (
                <div className="qm-chip-detail-row">
                  <span>人工【标注】</span>
                  <span>
                    人工【标注】：{manualEntry.status}
                    {manualEntry.note ? ` · ${manualEntry.note}` : ''}
                  </span>
                </div>
              ) : (
                <div className="qm-chip-detail-note">该比特暂无人工标注。</div>
              )}
              <div className="qm-chip-manual-editor">
                <label className="qm-chip-manual-label" htmlFor="qm-manual-status">
                  标注取值
                </label>
                <select
                  id="qm-manual-status"
                  className="qm-chip-select"
                  value={manualDraft.status}
                  onChange={(e) => setManualDraft((v) => ({ ...v, status: e.target.value }))}
                >
                  <option value="">（未选择）</option>
                  {manualOptions.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
                <label className="qm-chip-manual-label" htmlFor="qm-manual-note">
                  备注
                </label>
                <textarea
                  id="qm-manual-note"
                  className="qm-chip-textarea"
                  rows={2}
                  value={manualDraft.note}
                  onChange={(e) => setManualDraft((v) => ({ ...v, note: e.target.value }))}
                  placeholder="例如：2026-12-12 传输线异常，待复核"
                />
                <div className="qm-chip-manual-actions">
                  <button
                    type="button"
                    className="qm-chip-btn"
                    disabled={manualBusy || !manualDraft.status}
                    onClick={() =>
                      submitManual({
                        qubit: detail.name,
                        status: manualDraft.status,
                        note: manualDraft.note,
                      })
                    }
                  >
                    {manualBusy ? '处理中…' : '保存人工标注（干跑 → 确认）'}
                  </button>
                  <button
                    type="button"
                    className="qm-chip-btn"
                    disabled={manualBusy || !manualEntry}
                    onClick={() => submitManual({ qubit: detail.name, del: true })}
                  >
                    删除人工标注
                  </button>
                </div>
              </div>
              {manualMsg ? <div className="qm-chip-detail-note">{manualMsg}</div> : null}
              <div className="qm-chip-detail-note">
                写入先干跑（只算「将改什么」），确认后才落盘；落盘前自动快照（可回滚），并留审计记录。
              </div>
            </div>
          </div>
        </section>
      </div>
    );
  };

  const noDataList = state?.no_data || [];

  /**
   * 导出「程序结论 + 人工标注」对照表 CSV。
   * 列名分开（verdict / manual_status），统计分两行（程序判级 / 人工标注）。
   */
  const exportManualCsv = useCallback(async () => {
    try {
      const res = await api.chipManualExport(windowPreset, batchId || undefined);
      if (!res.ok || !res.csv) {
        setManualMsg(`导出失败：${res.error || '未知错误'}`);
        return;
      }
      const blob = new Blob(['\ufeff' + res.csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `chip_manual_export_${windowPreset}.csv`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      const pv = res.stats?.program_verdict || {};
      const mv = res.stats?.manual_status || {};
      setManualMsg(
        `已导出 ${res.count ?? 0} 行。程序判级：${Object.entries(pv)
          .map(([k, v]) => `${k}=${v}`)
          .join(' / ') || '无'}；人工标注：${Object.entries(mv)
          .map(([k, v]) => `${k}=${v}`)
          .join(' / ') || '无'}`
      );
    } catch (e) {
      setManualMsg(`导出异常：${String(e)}`);
    }
  }, [windowPreset, batchId]);

  return (
    <div className="qm-chip-root">
      <div className="qm-chip-header">
        <div className="qm-chip-header-main">
          <span className="qm-chip-title">芯片视图</span>
          <span className="qm-chip-subtitle">四片网格拓扑 · 只读聚合</span>
          {topology?.source ? <span className="qm-chip-tag">拓扑源：{topology.source}</span> : null}
          <span className="qm-chip-tag">
            全片 {totalQubits} 比特，本轮测到 {measuredThisRound} 个
          </span>
        </div>
        <div className="qm-chip-actions">
          <button type="button" className="qm-chip-btn" onClick={exportManualCsv} disabled={loading}>
            导出对照表（CSV）
          </button>
          <button type="button" className="qm-chip-btn" onClick={refresh} disabled={loading}>
            {loading ? '加载中…' : '刷新'}
          </button>
        </div>
      </div>

      <div className="qm-chip-controls">
        <div className="qm-chip-control-group">
          <span className="qm-chip-control-label">时间窗（辅助筛选）</span>
          <div className="qm-chip-segmented">
            {WINDOWS.map((w) => (
              <button
                key={w.value}
                type="button"
                className="qm-chip-seg"
                data-active={windowPreset === w.value}
                onClick={() => setWindowPreset(w.value)}
              >
                {w.label}
              </button>
            ))}
          </div>
        </div>
        <div className="qm-chip-control-group">
          <span className="qm-chip-control-label">标定批次</span>
          <select
            className="qm-chip-select"
            value={batchId}
            onChange={(e) => setBatchId(e.target.value)}
            aria-label="选择标定批次"
          >
            <option value="">本轮（最新批次）</option>
            {batches
              .slice()
              .reverse()
              .map((b) => (
                <option key={b.batch_id} value={b.batch_id}>
                  {b.started_at_iso || b.batch_id} · {b.workflow_name || '—'} · {b.measured_qubits?.length || 0} 比特
                </option>
              ))}
          </select>
        </div>
        <div className="qm-chip-control-group">
          <span className="qm-chip-control-label">显示过滤</span>
          <div className="qm-chip-segmented">
            <button
              type="button"
              className="qm-chip-seg"
              data-active={showCurrent}
              aria-pressed={showCurrent}
              onClick={() => setShowCurrent((v) => !v)}
            >
              本轮
            </button>
            <button
              type="button"
              className="qm-chip-seg"
              data-active={showHistory}
              aria-pressed={showHistory}
              onClick={() => setShowHistory((v) => !v)}
            >
              历史
            </button>
            <button
              type="button"
              className="qm-chip-seg"
              data-active={showEdges}
              aria-pressed={showEdges}
              onClick={() => setShowEdges((v) => !v)}
              title="耦合边默认弱化可见（细线低不透明度）；点一下可隐藏"
            >
              耦合边
            </button>
          </div>
        </div>
        {stateOk && state?.window ? (
          <div className="qm-chip-window">
            实际时间窗：{fmtTime(state.window.since)} — {fmtTime(state.window.until)}
          </div>
        ) : null}
      </div>

      {/* 本轮批次信息 */}
      {stateOk && selectedBatch ? (
        <div className="qm-chip-batchbar">
          <span className="qm-chip-batchbar-item">
            本轮 batch_id：<b>{selectedBatch.batch_id}</b>
          </span>
          <span className="qm-chip-batchbar-item">
            批次时间：{fmtTime(selectedBatch.started_at_iso)} — {fmtTime(selectedBatch.ended_at_iso)}
          </span>
          <span className="qm-chip-batchbar-item">
            工作流：{selectedBatch.workflow_name || '—'} · session {selectedBatch.session || '—'}
          </span>
          <span className="qm-chip-batchbar-item">
            run 数 {selectedBatch.run_count ?? 0} · 测到比特 {selectedBatch.measured_qubits?.length || 0}
          </span>
          <span className="qm-chip-batchbar-item">批次来源：workflow-runs 实时派生（不落盘）</span>
        </div>
      ) : null}

      {/* 图例：颜色只映射 verdict；描边/角标映射本轮·历史；缺口另标 */}
      <div className="qm-chip-legend">
        {LEVELS.map((level) => (
          <span key={level} className="qm-chip-legend-item" data-level={level}>
            <span className="qm-chip-legend-swatch" aria-hidden="true" />
            {LEVEL_LABELS[level]}
          </span>
        ))}
        <span className="qm-chip-legend-item" data-mark="current">
          <span className="qm-chip-legend-swatch" data-mark="current" aria-hidden="true" />
          ● 本轮（实线粗描边）
        </span>
        <span className="qm-chip-legend-item" data-mark="history">
          <span className="qm-chip-legend-swatch" data-mark="history" aria-hidden="true" />
          ○ 批次外历史（灰蓝虚线）
        </span>
        <span className="qm-chip-legend-item" data-mark="untested">
          <span className="qm-chip-legend-swatch" data-mark="untested" aria-hidden="true" />
          从未测到（淡灰无描边）
        </span>
        <span className="qm-chip-legend-item" data-mark="nodata">
          <span className="qm-chip-legend-swatch" data-mark="nodata" aria-hidden="true" />
          ∅ 无数据（测过但未取到 contrast）
        </span>
        <span className="qm-chip-legend-item" data-mark="hole">
          <span className="qm-chip-legend-swatch" data-mark="hole" aria-hidden="true" />
          拓扑缺口（淡灰斜纹）
        </span>
        <span className="qm-chip-legend-source">
          判级来源：后端 metrics.evaluate_contrast（lab_criteria.json），前端只消费 verdict、不重算阈值
          {criteria.version ? ` · 判据版本 ${criteria.version}` : ''}
          {' · 阈值：'}
          {criteria.thresholdsText}
        </span>
      </div>

      {networkError ? <div className="qm-chip-error" role="alert">请求失败：{networkError}</div> : null}
      {topoReason ? <div className="qm-chip-error" role="alert">拓扑不可用：{topoReason}</div> : null}
      {stateReason ? <div className="qm-chip-error" role="alert">态区分不可用：{stateReason}</div> : null}
      {warnings.length > 0 ? (
        <div className="qm-chip-warnings">
          {warnings.map((w, i) => (
            <div key={i} className="qm-chip-warning">{w}</div>
          ))}
        </div>
      ) : null}

      {!loading && topoOk && totalQubits === 0 ? (
        <div className="qm-chip-empty">
          未发现任何比特拓扑（registry 为空或不可用）。请检查后端 /api/quantum/qubit/chips。
        </div>
      ) : null}

      <div className="qm-chip-boards">
        {(topology?.chips || []).map((chip) => (
          <section className="qm-chip-board" key={chip.family}>
            <div className="qm-chip-board-head">
              <span className="qm-chip-board-title">
                {chip.family ? `${chip.family.toUpperCase()}_SQ` : chip.label}
              </span>
              <span className="qm-chip-board-meta">
                {chip.cols}×{chip.rows} · {chip.qubits?.length || 0} 比特 · {chip.edges?.length || 0} 边（推导）
                {showEdges && (edgeLines[chip.family]?.lines.length || 0) > 0
                  ? ` · 已画 ${edgeLines[chip.family]?.lines.length || 0} 条`
                  : ''}
              </span>
            </div>
            {renderBoard(chip)}
          </section>
        ))}
      </div>

      {renderDetail()}

      <div className="qm-chip-footer">
        {stateOk && (state?.untested_families?.length || 0) > 0 ? (
          <div>本轮尚未测到的族：{state?.untested_families?.join(' / ')}（不是加载失败）</div>
        ) : null}
        {noDataList.length > 0 ? (
          <div>
            无数据比特（测过但未取到 contrast，与「未测到」不同）：
            {noDataList.map((q) => `${q.name}（${q.records} 条）`).join('、')}
          </div>
        ) : null}
        <div>全片 {totalQubits} 比特，本轮测到 {measuredThisRound} 个。</div>
      </div>
    </div>
  );
}
