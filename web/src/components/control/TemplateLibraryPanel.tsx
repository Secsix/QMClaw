"use client";

/**
 * 测控控制台 · Tier2 模板库管理与审核（B4）。
 *
 * 数据契约：
 *   - 统一目录（序列 + 单步合一，只读）：GET /api/quantum/qubit/templates/catalog
 *   - 运行期单步模板实例：GET  /api/quantum/qubit/templates
 *   - 写端点（后端早已实现，此处不再置灰假装"未提供"）：
 *       POST /api/quantum/qubit/templates/enable
 *       POST /api/quantum/qubit/templates/update_scope
 *       POST /api/quantum/qubit/templates/delete
 *       POST /api/quantum/qubit/templates/{write,outcome,refresh,retire,reset}
 *   - 证据/提醒账本：GET /api/quantum/tier3/evidence
 *                    POST /api/quantum/tier3/suggestions/mark
 *   - 判据阈值（只读，透传 lab_criteria.json）：GET /api/quantum/criteria
 *
 * 硬规矩：
 *   1. 原始信息常驻可见 —— 分区卡片之外另有"原始记录"折叠区，JSON 不丢。
 *   2. 图上/卡片上的每个数字都要有后端出处 —— 判据阈值只来自 /api/quantum/criteria，
 *      接口不可用时显示"阈值未提供 / 判据接口未就绪"，**绝不回退成前端写死的数字**。
 *   3. 缺数据画"无数据"，不伪造。
 *
 * 粒度说明：目录里的 sequence 条目是 workflow 的 .qwf 例程（整条实验序列），
 * step 条目是状态机单步动作模板（边 + 动作 + 参数）；两者粒度不同，界面上标 kind。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  asNum,
  asRec,
  asStr,
  buildEntries,
  chipOf,
  edgeOf as logicEdgeOf,
  failureCountOf,
  filterEntries,
  filterOptions,
  fmtEpoch,
  fmtJson,
  fmtRate,
  fnsOf as logicFnsOf,
  lastSuccessOf as logicLastSuccessOf,
  priorRateOf,
  qubitsOf as logicQubitsOf,
  relatedCriteria,
  scopeOf as logicScopeOf,
  shortTime,
  statusOf as logicStatusOf,
  successCountOf,
  successRateOf as logicSuccessRateOf,
  usesOf as logicUsesOf,
  type CatalogItem,
  type Rec,
  type TemplateV2,
} from "./templateLibraryLogic";

/** 列表排序键。 */
type SortKey = "rate" | "uses" | "recent" | "name";

interface EvidenceEntry {
  id?: string;
  fingerprint?: string;
  fn?: string;
  edge?: string;
  chip?: string;
  qubit?: string;
  scope?: string;
  source?: string;
  run_id?: string;
  success?: boolean | null;
  status?: string;
  created_at?: string;
  note?: string;
}

interface Suggestion {
  id: string;
  kind: string;
  fingerprint?: string;
  status?: string;
  reason?: string;
  evidence?: Rec;
  scene?: Rec;
  action_required?: string;
  created_at?: string;
}

interface EvidenceData {
  ok?: boolean;
  entries?: EvidenceEntry[];
  count?: number;
  aggregates?: Rec;
  suggestions?: Suggestion[];
  thresholds?: Rec;
  path?: string;
  error?: string;
}

interface TemplatesData {
  success?: boolean;
  count?: number;
  templates?: TemplateV2[];
  stats?: Rec;
  store?: Rec;
  error?: string;
}

interface CatalogData {
  success?: boolean;
  ok?: boolean;
  total?: number;
  count?: number;
  limit?: number;
  offset?: number;
  items?: CatalogItem[];
  filters?: Rec;
  error?: string;
}

interface CriteriaState {
  ok: boolean;
  status: number;
  body: Rec | null;
  error?: string;
}

/** 序列模板（.qwf）的正文与 IR，来自 GET /api/workflows/:id。 */
interface SeqDetail {
  id: string;
  ok: boolean;
  text?: string;
  ir?: Rec;
  error?: string;
}

interface ConfirmState {
  kind:
    | "retire"
    | "reset"
    | "adopt"
    | "ignore"
    | "ack"
    | "demote"
    | "enable"
    | "disable"
    | "delete";
  id: string;
  title: string;
  detail: string;
  /** 采纳时用于调用 templates/write 的证据载荷。 */
  adopt?: { edge: string; fn: string; run_id?: string; scope?: string; note: string };
  /** enable / disable / delete 时用的模板指纹（delete 需要 expect_fingerprint）。 */
  fingerprint?: string;
}

export default function TemplateLibraryPanel() {
  const [catalogData, setCatalogData] = useState<CatalogData | null>(null);
  const [templatesData, setTemplatesData] = useState<TemplatesData | null>(null);
  const [evidenceData, setEvidenceData] = useState<EvidenceData | null>(null);
  const [criteria, setCriteria] = useState<CriteriaState | null>(null);
  const [seqDetails, setSeqDetails] = useState<Record<string, SeqDetail>>({});
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [selectedKey, setSelectedKey] = useState("");
  const [filterQubit, setFilterQubit] = useState("all");
  const [filterScope, setFilterScope] = useState("all");
  const [filterFn, setFilterFn] = useState("all");
  const [filterEdge, setFilterEdge] = useState("all");
  const [filterStatus, setFilterStatus] = useState("all");
  const [minRate, setMinRate] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("rate");
  const [confirm, setConfirm] = useState<ConfirmState | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [editChip, setEditChip] = useState("");
  const [editQubits, setEditQubits] = useState("");
  const [editScope, setEditScope] = useState("");
  const [editParams, setEditParams] = useState("");
  const [editMsg, setEditMsg] = useState("");
  const seqFetched = useRef<Record<string, boolean>>({});

  const load = useCallback(async () => {
    setLoadError("");
    const [c, t, e, cr] = await Promise.allSettled([
      api.tier2TemplateCatalog({ limit: 200 }) as Promise<CatalogData>,
      api.tier2Templates() as Promise<TemplatesData>,
      api.tier3Evidence() as Promise<EvidenceData>,
      api.quantumCriteria() as Promise<CriteriaState>,
    ]);
    const errors: string[] = [];
    if (c.status === "fulfilled") {
      setCatalogData(c.value);
      if (c.value?.error) errors.push(`模板目录：${asStr(c.value.error)}`);
    } else {
      setCatalogData(null);
      errors.push(`模板目录读取失败：${asStr(c.reason)}`);
    }
    if (t.status === "fulfilled") {
      setTemplatesData(t.value);
      if (t.value?.error) errors.push(`运行期模板：${asStr(t.value.error)}`);
    } else {
      setTemplatesData(null);
      errors.push(`运行期模板读取失败：${asStr(t.reason)}`);
    }
    if (e.status === "fulfilled") {
      setEvidenceData(e.value);
      if (e.value?.error) errors.push(`证据账本：${asStr(e.value.error)}`);
    } else {
      setEvidenceData(null);
      errors.push(`证据账本读取失败：${asStr(e.reason)}`);
    }
    if (cr.status === "fulfilled") {
      const v = cr.value;
      setCriteria({
        ok: Boolean(v?.ok),
        status: asNum(v?.status) ?? 0,
        body: asRec(v?.body),
        error: v?.ok ? undefined : `HTTP ${asNum(v?.status) ?? 0}`,
      });
      if (!v?.ok) errors.push(`判据接口未就绪（HTTP ${asNum(v?.status) ?? 0}）`);
    } else {
      setCriteria({ ok: false, status: 0, body: null, error: asStr(cr.reason) });
      errors.push(`判据接口读取失败：${asStr(cr.reason)}`);
    }
    setLoadError(errors.join("；"));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  /* ── 目录条目 → 统一条目模型 ───────────────────────────────────────── */
  const entries = useMemo(
    () => buildEntries(catalogData?.items ?? [], templatesData?.templates ?? []),
    [catalogData, templatesData]
  );

  /* ── 序列模板正文（.qwf 原文 + IR 步骤）：首次见到时按需拉取 ───────── */
  useEffect(() => {
    const pending = entries.filter(
      (e) => e.kind === "sequence" && !seqFetched.current[e.item.id ?? ""] && !seqDetails[e.item.id ?? ""]
    );
    if (pending.length === 0) return;
    let cancelled = false;
    (async () => {
      const fetched = await Promise.allSettled(
        pending.map(async (e) => {
          const id = asStr(e.item.id);
          seqFetched.current[id] = true;
          const res = asRec(await api.getWorkflow(id));
          return { id, ok: Boolean(res.ok), text: asStr(res.text) || undefined, ir: asRec(res.ir), error: asStr(res.error) || undefined };
        })
      );
      if (cancelled) return;
      const next: Record<string, SeqDetail> = {};
      fetched.forEach((f, i) => {
        if (f.status === "fulfilled") next[pending[i].item.id ?? ""] = f.value;
        else next[pending[i].item.id ?? ""] = { id: pending[i].item.id ?? "", ok: false, error: asStr(f.reason) };
      });
      setSeqDetails((prev) => ({ ...prev, ...next }));
    })();
    return () => {
      cancelled = true;
    };
  }, [entries, seqDetails]);

  /* ── 条目派生字段（纯逻辑在 templateLibraryLogic.ts，可单测） ─────── */
  const seqPipeline = useCallback(
    (id: string): Rec[] => {
      const ir = asRec(seqDetails[id]?.ir);
      const p = ir.pipeline;
      return Array.isArray(p) ? p.map(asRec) : [];
    },
    [seqDetails]
  );

  /* ── 筛选选项 ─────────────────────────────────────────────────────── */
  const opts = useMemo(
    () => filterOptions(entries, (id) => seqPipeline(id)),
    [entries, seqPipeline]
  );
  const fnOptions = opts.fn;
  const edgeOptions = opts.edge;
  const statusOptions = opts.status;
  const qubitOptions = useMemo(() => {
    const set = new Set<string>(opts.qubit);
    (evidenceData?.entries ?? []).forEach((e) => {
      if (e.qubit) set.add(e.qubit);
    });
    return Array.from(set).sort();
  }, [opts.qubit, evidenceData]);
  const scopeOptions = useMemo(() => {
    const set = new Set<string>(opts.scope);
    (evidenceData?.entries ?? []).forEach((e) => {
      if (e.scope) set.add(e.scope);
    });
    return Array.from(set).sort();
  }, [opts.scope, evidenceData]);

  const filtered = useMemo(() => {
    const threshold = minRate.trim() === "" ? null : Number(minRate);
    return filterEntries(
      entries,
      {
        fn: filterFn,
        edge: filterEdge,
        status: filterStatus,
        qubit: filterQubit,
        scope: filterScope,
        minRate: threshold !== null && Number.isFinite(threshold) ? threshold : null,
        sortBy,
      },
      (id) => seqPipeline(id)
    );
  }, [entries, filterFn, filterEdge, filterStatus, filterQubit, filterScope, minRate, sortBy, seqPipeline]);

  const selected = useMemo(
    () => entries.find((e) => e.key === selectedKey) ?? filtered[0] ?? null,
    [entries, selectedKey, filtered]
  );

  const suggestions = evidenceData?.suggestions ?? [];
  const entriesEvidence = evidenceData?.entries ?? [];

  const selectedFns = useMemo(
    () =>
      selected
        ? logicFnsOf(
            selected,
            selected.kind === "sequence" ? seqPipeline(asStr(selected.item.id)) : []
          )
        : [],
    [selected, seqPipeline]
  );

  /* ── 判据关联：只从 /api/quantum/criteria 的响应里取 ──────────────── */
  const relatedMetrics = useMemo(
    () => relatedCriteria(criteria?.ok ? criteria.body : null, selectedFns),
    [criteria, selectedFns]
  );

  const relatedEntries = useMemo(() => {
    if (!selected) return [];
    const fns = selectedFns;
    const edge = logicEdgeOf(selected);
    if (!fns.length) return [];
    return entriesEvidence
      .filter(
        (e) =>
          fns.some((fn) => asStr(e.fn) === fn || asStr(e.fn) === fn.replace(/^sq\./, "")) &&
          (edge ? asStr(e.edge) === edge : true)
      )
      .sort((a, b) => asStr(b.created_at).localeCompare(asStr(a.created_at)))
      .slice(0, 8);
  }, [entriesEvidence, selected, selectedFns]);

  const run = useCallback(async (label: string, fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(label);
    setNotice("");
    try {
      const res = asRec(await fn());
      if (res.error) setNotice(`操作失败：${asStr(res.error)}`);
      else setNotice(`${label}已完成${res.success === false ? "（后端返回 success=false）" : ""}。`);
      if (after) after();
      await load();
    } catch (err) {
      setNotice(`${label}失败：${String(err)}`);
    } finally {
      setBusy("");
      setConfirm(null);
    }
  }, [load]);

  const latestSuccessFor = useCallback(
    (fingerprint: string) =>
      entriesEvidence
        .filter((e) => e.fingerprint === fingerprint && e.success === true)
        .sort((a, b) => asStr(b.created_at).localeCompare(asStr(a.created_at)))[0] ?? null,
    [entriesEvidence]
  );

  const doAdopt = useCallback(
    (c: ConfirmState) => {
      const p = c.adopt;
      if (!p) return;
      void run("采纳建议入库", () =>
        api.tier2TemplateWrite({
          edge: p.edge,
          fn: p.fn,
          success: true,
          scope: p.scope,
          source: "tier3-adopt",
          run_id: p.run_id,
          note: p.note,
        })
      );
    },
    [run]
  );

  const doConfirm = useCallback(() => {
    if (!confirm) return;
    const c = confirm;
    if (c.kind === "adopt") return doAdopt(c);
    if (c.kind === "retire")
      return void run("退役模板", () => api.tier2TemplateRetire({ template_id: c.id, reason: "控制台人工退役" }));
    if (c.kind === "reset") return void run("清空运行期模板", () => api.tier2TemplateReset());
    if (c.kind === "ignore" || c.kind === "ack")
      return void run(c.kind === "ignore" ? "忽略提醒" : "确认提醒", () =>
        api.tier3SuggestionMark(c.id, c.kind === "ignore" ? "ignored" : "acknowledged")
      );
    if (c.kind === "enable")
      return void run("启用模板", () =>
        api.tier2TemplateEnable({ template_id: c.id, fingerprint: c.fingerprint, enabled: true })
      );
    if (c.kind === "disable")
      return void run("停用模板", () =>
        api.tier2TemplateEnable({ template_id: c.id, fingerprint: c.fingerprint, enabled: false })
      );
    if (c.kind === "delete")
      return void run("硬删除模板", () =>
        api.tier2TemplateDelete({
          template_id: c.id,
          expect_fingerprint: c.fingerprint,
          confirm: true,
        })
      );
    if (c.kind === "demote") {
      const tpl = (templatesData?.templates ?? []).find((t) => t.id === c.id);
      if (!tpl) {
        setNotice("未找到对应模板，未执行退役。");
        setConfirm(null);
        return;
      }
      return void run("按建议退役模板", () => api.tier2TemplateRetire({ template_id: tpl.id, reason: "Tier3 建议淘汰，人工采纳" }));
    }
  }, [confirm, doAdopt, run, templatesData]);

  /* ── 适用范围 / 参数默认值编辑（接 update_scope） ─────────────────── */
  useEffect(() => {
    if (!selected || selected.kind !== "step") {
      setEditOpen(false);
      return;
    }
    const a = asRec(selected.item.applicability);
    setEditChip(asStr(a.chip) || "");
    setEditQubits(Array.isArray(a.qubits) ? a.qubits.map(asStr).join(",") : "");
    setEditScope(asStr(a.scope ?? selected.item.scope) || "");
    setEditParams(fmtJson(selected.item.param_defaults ?? {}));
    setEditMsg("");
  }, [selected]);

  const submitScope = useCallback(async () => {
    if (!selected || selected.kind !== "step") return;
    let paramDefaults: Rec;
    try {
      const parsed = JSON.parse(editParams || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("参数默认值必须是 JSON 对象");
      paramDefaults = parsed as Rec;
    } catch (err) {
      setEditMsg(`参数默认值不是合法 JSON 对象：${String(err)}`);
      return;
    }
    setBusy("保存适用范围");
    setEditMsg("");
    try {
      const res = asRec(
        await api.tier2TemplateUpdateScope({
          template_id: asStr(selected.item.id),
          fingerprint: asStr(selected.item.fingerprint) || undefined,
          changes: {
            applicability: {
              chip: editChip.trim() || null,
              qubits: editQubits
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
              scope: editScope.trim() || null,
            },
            param_defaults: paramDefaults,
          },
        })
      );
      if (res.success === false || res.error) {
        setEditMsg(
          `保存失败：${asStr(res.error || res.message)}${
            res.allowed ? `（允许字段：${Array.isArray(res.allowed) ? res.allowed.join("、") : asStr(res.allowed)}）` : ""
          }`
        );
      } else {
        setEditMsg("保存完成。");
        await load();
      }
    } catch (err) {
      setEditMsg(`保存失败：${String(err)}`);
    } finally {
      setBusy("");
    }
  }, [selected, editChip, editQubits, editScope, editParams, load]);

  const sel = selected;
  const selItem = sel?.item;
  const selRt = sel?.rt ?? null;
  const selIsStep = sel?.kind === "step";
  const selFingerprint = asStr(selItem?.fingerprint);
  const selStatus = sel ? logicStatusOf(sel) : "";
  const selPipeline = sel?.kind === "sequence" ? seqPipeline(asStr(selItem?.id)) : [];

  return (
    <div className="qm-tpl-root" data-testid="qm-template-library">
      <div className="qm-tpl-head">
        <div>
          <strong>Tier2 模板库 · 管理与审核</strong>
          <div className="qm-tpl-hint">
            目录来自后端统一目录接口 <code>GET /api/quantum/qubit/templates/catalog</code>：
            <b>序列模板</b>是 workflow 的 .qwf 例程（整条实验序列），
            <b>单步模板</b>是状态机单步动作（边 + 动作 + 参数）。
            workflow 页「收纳为模板」沉淀的也是整条序列，与这里的单步模板粒度不同，互不替代。
          </div>
        </div>
        <span className="qm-tpl-actions">
          <button type="button" className="qm-btn" disabled={busy !== ""} onClick={() => void load()} title="重新读取模板目录、运行期模板、证据账本与判据">
            ↻ 刷新
          </button>
          <button
            type="button"
            className="qm-btn"
            disabled={busy !== ""}
            onClick={() => void run("刷新晋退状态", () => api.tier2TemplateRefresh({}))}
            title="按 effect_stats 重新计算 promoted / degraded"
          >
            刷新晋退
          </button>
        </span>
      </div>

      {loadError ? <div className="qm-tpl-error">读取异常：{loadError}（未使用占位数据）</div> : null}
      {notice ? <div className="qm-tpl-notice">{notice}</div> : null}

      {confirm ? (
        <div className="qm-tpl-confirm" role="alertdialog" aria-label={confirm.title}>
          <strong>{confirm.title}</strong>
          <pre className="qm-tpl-confirm-detail">{confirm.detail}</pre>
          <div className="qm-tpl-confirm-acts">
            <button type="button" className="qm-btn" disabled={busy !== ""} onClick={() => setConfirm(null)}>
              取消
            </button>
            <button type="button" className="qm-btn qm-tpl-danger" disabled={busy !== ""} onClick={doConfirm}>
              确认{busy ? "…" : ""}
            </button>
          </div>
        </div>
      ) : null}

      {/* ── 审核区：B3 建议入库 / 建议淘汰 ─────────────────────────────── */}
      <section className="qm-tpl-section">
        <header className="qm-tpl-section-h">
          <span className="qm-kicker">审核区 · 建议入库 / 建议淘汰</span>
          <span className="qm-tpl-muted">
            {suggestions.length} 条提醒 · 只提示不自动入库（阈值：{fmtJson(evidenceData?.thresholds)}）
          </span>
        </header>
        {suggestions.length === 0 ? (
          <div className="qm-tpl-empty">暂无提醒。证据账本按连续成功/失败阈值生成提醒，不自动改模板库。</div>
        ) : (
          <div className="qm-tpl-suggestions">
            {suggestions.map((s) => {
              const kind = asStr(s.kind);
              const fp = asStr(s.fingerprint);
              const ev = asRec(s.evidence);
              const sc = asRec(s.scene);
              const succ = latestSuccessFor(fp);
              const isPending = asStr(s.status) === "pending";
              return (
                <article key={s.id} className="qm-tpl-suggestion" data-kind={kind}>
                  <div className="qm-tpl-sug-head">
                    <span className="qm-tpl-tag">{kind === "promote" ? "建议入库" : kind === "demote" ? "建议淘汰" : kind}</span>
                    <span className="qm-tpl-muted">
                      {asStr(sc.fn) || "—"} · {asStr(sc.edge) || "—"} · {asStr(sc.qubit) || asStr(sc.chip) || "不限"}
                    </span>
                    <span className="qm-tpl-muted">{asStr(s.status) || "pending"}</span>
                  </div>
                  <div className="qm-tpl-muted">
                    指纹 {fp || "—"} · {asStr(s.reason)} · 证据：使用 {asStr(ev.uses)} / 成功 {asStr(ev.successes)} / 失败 {asStr(ev.failures)} / 成功率 {fmtRate(asNum(ev.success_rate))} / 连成功 {asStr(ev.consecutive_success)} / 连失败 {asStr(ev.consecutive_failure)}
                  </div>
                  <div className="qm-tpl-sug-acts">
                    {kind === "promote" && isPending ? (
                      <button
                        type="button"
                        className="qm-btn"
                        disabled={busy !== "" || !succ}
                        title={succ ? "按最近成功证据记一条样例触发入库" : "该指纹无成功证据，不伪造"}
                        onClick={() =>
                          setConfirm({
                            kind: "adopt",
                            id: s.id,
                            title: "采纳建议入库（经现有 write 端点记一条成功样例）",
                            detail: [
                              `提醒：${s.id} · ${asStr(s.reason)}`,
                              `证据摘要：使用 ${asStr(ev.uses)} / 成功 ${asStr(ev.successes)} / 成功率 ${fmtRate(asNum(ev.success_rate))} / 连成功 ${asStr(ev.consecutive_success)}`,
                              `采纳依据：最近成功证据 ${succ?.id ?? "—"}（run ${succ?.run_id ?? "未提供"}，时间 ${shortTime(succ?.created_at)}）`,
                              `将调用 POST /api/quantum/qubit/templates/write：edge=${asStr(succ?.edge)} fn=${asStr(succ?.fn)} success=true source=tier3-adopt`,
                              "注意：这里只按已有成功证据触发入库，不复制未验证的 LLM 模板原文。",
                            ].join("\n"),
                            adopt: {
                              edge: asStr(succ?.edge),
                              fn: asStr(succ?.fn),
                              run_id: succ?.run_id ? asStr(succ.run_id) : undefined,
                              scope: asStr(sc.scope) || undefined,
                              note: `tier3 建议采纳 ${s.id}（指纹 ${fp}）`,
                            },
                          })
                        }
                      >
                        采纳入库
                      </button>
                    ) : null}
                    {kind === "demote" && isPending ? (
                      <button
                        type="button"
                        className="qm-btn"
                        disabled={busy !== ""}
                        title="按场景匹配模板后退役"
                        onClick={() => {
                          const scene = {
                            fn: asStr(sc.fn),
                            edge: asStr(sc.edge),
                            scope: asStr(sc.scope) || "不限",
                            qubit: asStr(sc.qubit),
                          };
                          const hit = (templatesData?.templates ?? []).filter((t) => {
                            const fn = asStr(t.action?.fn ?? t.fn);
                            return (
                              fn === scene.fn &&
                              asStr(t.edge) === scene.edge &&
                              (scene.scope === "不限" || asStr(t.scope) === scene.scope) &&
                              (!scene.qubit || (asRec(t.applicability).qubits as string[] | undefined)?.includes(scene.qubit))
                            );
                          });
                          if (!hit.length) {
                            setNotice("按场景未匹配到模板，未执行退役。");
                            return;
                          }
                          setConfirm({
                            kind: "demote",
                            id: hit[0].id,
                            title: "按建议退役模板",
                            detail: [
                              `提醒：${s.id} · ${asStr(s.reason)}`,
                              `证据摘要：使用 ${asStr(ev.uses)} / 失败 ${asStr(ev.failures)} / 连失败 ${asStr(ev.consecutive_failure)} / 成功率 {fmtRate(asNum(ev.success_rate))}`,
                              `匹配模板：${hit.map((t) => t.id).join("、")}（前端按 fn+edge+范围匹配，非后端指纹关联）`,
                              `将退役其中首个：${hit[0].id}；其余请逐条在下方模板列表操作。`,
                            ].join("\n"),
                          });
                        }}
                      >
                        按建议退役
                      </button>
                    ) : null}
                    {isPending ? (
                      <>
                        <button
                          type="button"
                          className="qm-btn"
                          disabled={busy !== ""}
                          onClick={() =>
                            setConfirm({
                              kind: "ack",
                              id: s.id,
                              title: "标记提醒为已确认",
                              detail: `提醒 ${s.id}（${asStr(s.reason)}）标记为 acknowledged。该操作只改提醒状态，不写模板库。`,
                            })
                          }
                        >
                          已确认
                        </button>
                        <button
                          type="button"
                          className="qm-btn"
                          disabled={busy !== ""}
                          onClick={() =>
                            setConfirm({
                              kind: "ignore",
                              id: s.id,
                              title: "忽略提醒",
                              detail: `提醒 ${s.id}（${asStr(s.reason)}）标记为 ignored。该操作只改提醒状态，不写模板库。`,
                            })
                          }
                        >
                          忽略
                        </button>
                      </>
                    ) : null}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* ── 模板库列表 + 筛选排序 ─────────────────────────────────────── */}
      <section className="qm-tpl-section">
        <header className="qm-tpl-section-h">
          <span className="qm-kicker">模板库列表</span>
          <span className="qm-tpl-muted">
            目录共 {catalogData?.total ?? entries.length} 条 · 当前显示 {filtered.length} 条
          </span>
        </header>
        <div className="qm-tpl-filters">
          <label>
            fn
            <select value={filterFn} onChange={(e) => setFilterFn(e.target.value)} data-testid="qm-tpl-filter-fn">
              <option value="all">全部</option>
              {fnOptions.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </label>
          <label>
            edge
            <select value={filterEdge} onChange={(e) => setFilterEdge(e.target.value)} data-testid="qm-tpl-filter-edge">
              <option value="all">全部</option>
              {edgeOptions.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label>
            状态
            <select value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} data-testid="qm-tpl-filter-status">
              <option value="all">全部</option>
              {statusOptions.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label>
            比特
            <select value={filterQubit} onChange={(e) => setFilterQubit(e.target.value)}>
              <option value="all">全部</option>
              {qubitOptions.map((q) => (
                <option key={q} value={q}>
                  {q}
                </option>
              ))}
            </select>
          </label>
          <label>
            scope
            <select value={filterScope} onChange={(e) => setFilterScope(e.target.value)}>
              <option value="all">全部</option>
              {scopeOptions.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label>
            成功率 ≥
            <input
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={minRate}
              placeholder="0–1 之间的数值"
              onChange={(e) => setMinRate(e.target.value)}
            />
          </label>
          <label>
            排序
            <select value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)}>
              <option value="rate">成功率 ↓</option>
              <option value="uses">使用次数 ↓</option>
              <option value="recent">最近成功 ↓</option>
              <option value="name">名称 ↑</option>
            </select>
          </label>
        </div>
        {filtered.length === 0 ? (
          <div className="qm-tpl-empty" data-testid="qm-tpl-empty">
            无数据：当前筛选没有命中任何模板条目。
            <br />
            本机出厂 templates=[]，运行期库只有实际跑出来的模板；序列条目来自 .qwf 例程目录。
            不在前端伪造任何条目。
          </div>
        ) : (
          <div className="qm-tpl-table" role="table">
            <div className="qm-tpl-tr qm-tpl-th" role="row">
              <span role="columnheader">名称 / id / kind</span>
              <span role="columnheader">fn · edge · chip · qubit · scope</span>
              <span role="columnheader">参数默认值</span>
              <span role="columnheader">成功率</span>
              <span role="columnheader">使用次数</span>
              <span role="columnheader">最近成功</span>
              <span role="columnheader">状态</span>
            </div>
            {filtered.map((e) => {
              const fns = logicFnsOf(e, e.kind === "sequence" ? seqPipeline(asStr(e.item.id)) : []);
              const qs = logicQubitsOf(e);
              return (
                <div
                  key={e.key}
                  role="row"
                  className="qm-tpl-tr"
                  data-active={sel?.key === e.key ? "true" : undefined}
                  data-kind={e.kind}
                  onClick={() => setSelectedKey(e.key)}
                  title="点击查看模板详情与使用证据"
                >
                  <span role="cell" className="qm-tpl-id">
                    {e.item.name || e.item.id}
                    <small>
                      {e.item.id} · {e.kind === "sequence" ? "序列" : "单步"}
                    </small>
                  </span>
                  <span role="cell" className="qm-tpl-scene">
                    {fns.length ? fns.join("、") : "—"} · {logicEdgeOf(e) || "—"} · {chipOf(e) || "不限"} ·{" "}
                    {qs.length ? qs.join("/") : "不限"} · {logicScopeOf(e) || "不限"}
                  </span>
                  <span role="cell" className="qm-tpl-json">
                    {e.kind === "sequence" ? fmtJson(e.item.params) : fmtJson(e.item.param_defaults ?? e.item.action?.params ?? e.item.params)}
                  </span>
                  <span role="cell">{e.kind === "sequence" ? "—" : fmtRate(logicSuccessRateOf(e))}</span>
                  <span role="cell">{e.kind === "sequence" ? "—" : logicUsesOf(e)}</span>
                  <span role="cell">{e.kind === "sequence" ? "—" : shortTime(logicLastSuccessOf(e))}</span>
                  <span role="cell">{logicStatusOf(e)}</span>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* ── 模板详情 · 分区卡片 ───────────────────────────────────────── */}
      <section className="qm-tpl-section">
        <header className="qm-tpl-section-h">
          <span className="qm-kicker">模板详情 · {sel ? asStr(selItem?.id) : "未选中"}</span>
          <span className="qm-tpl-muted">
            {sel ? (selIsStep ? "单步模板" : "序列模板（.qwf）") : ""} · schema v{asStr(selRt?.schema_version ?? selItem?.schema_version) || "—"} · 来源{" "}
            {asStr(selRt?.source ?? selItem?.source) || "—"}
          </span>
        </header>
        {!sel || !selItem ? (
          <div className="qm-tpl-empty">列表为空，暂无可展示的模板详情。</div>
        ) : (
          <div className="qm-tpl-detail">
            {/* 卡片 1 · 基本信息 */}
            <div className="qm-tpl-card">
              <div className="qm-tpl-card-h">基本信息</div>
              <div className="qm-tpl-kv">
                <span>id</span>
                <span>{asStr(selItem.id) || "—"}</span>
                <span>名称</span>
                <span>{asStr(selItem.name) || "—"}</span>
                <span>kind</span>
                <span>{selIsStep ? "step（状态机单步动作）" : "sequence（.qwf 实验序列）"}</span>
                <span>指纹</span>
                <span>{selFingerprint || "—"}</span>
                <span>状态</span>
                <span>{selStatus || "—"}</span>
                <span>来源</span>
                <span>{asStr(selRt?.source ?? selItem.source) || "—"}</span>
                <span>更新时间</span>
                <span>{fmtEpoch(selItem.updated_at)}</span>
                <span>路径</span>
                <span>{asStr(selItem.path) || "—"}</span>
                {selIsStep ? (
                  <>
                    <span>edge</span>
                    <span>{asStr(selItem.edge) || "—"}</span>
                    <span>scope</span>
                    <span>{logicScopeOf(sel) || "—"}</span>
                    <span>chip</span>
                    <span>{chipOf(sel) || "不限"}</span>
                    <span>qubits</span>
                    <span>{logicQubitsOf(sel).join("/") || "不限"}</span>
                  </>
                ) : (
                  <>
                    <span>描述</span>
                    <span>{asStr(selItem.description) || "—"}</span>
                    <span>标签</span>
                    <span>{Array.isArray(selItem.tags) && selItem.tags.length ? selItem.tags.join("、") : "—"}</span>
                    <span>节点数</span>
                    <span>{asStr(asRec(selItem.stats).node_count) || "—"}</span>
                  </>
                )}
              </div>
            </div>

            {/* 卡片 2 · 参数 */}
            <div className="qm-tpl-card">
              <div className="qm-tpl-card-h">参数</div>
              {selIsStep ? (
                <>
                  <div className="qm-tpl-muted">参数默认值</div>
                  <pre className="qm-tpl-pre">{fmtJson(selItem.param_defaults ?? selItem.action?.params ?? selItem.params)}</pre>
                  <div className="qm-tpl-muted">参数区间</div>
                  <pre className="qm-tpl-pre">{fmtJson(selItem.param_ranges)}</pre>
                  <div className="qm-tpl-muted">前置条件</div>
                  <pre className="qm-tpl-pre">{fmtJson(selItem.preconditions)}</pre>
                </>
              ) : (
                <>
                  <div className="qm-tpl-muted">序列参数（catalog 摘要）</div>
                  <pre className="qm-tpl-pre">{fmtJson(selItem.params)}</pre>
                  <div className="qm-tpl-muted">涉及 fn（取自 .qwf IR 的 pipeline）</div>
                  <div className="qm-tpl-mono">{selectedFns.length ? selectedFns.join("、") : "无数据"}</div>
                </>
              )}
            </div>

            {/* 卡片 3 · 判据阈值（只来自 GET /api/quantum/criteria） */}
            <div className="qm-tpl-card" data-testid="qm-tpl-criteria-card">
              <div className="qm-tpl-card-h">判据</div>
              {!relatedMetrics.available ? (
                <div className="qm-tpl-empty" data-testid="qm-tpl-criteria-none">
                  阈值未提供 / 判据接口未就绪（GET /api/quantum/criteria {criteria?.error ? `返回 ${criteria.error}` : "不可用"}）。
                  <br />
                  前端不写死任何阈值数字；接口恢复后点「↻ 刷新」即可显示。
                </div>
              ) : (
                <>
                  <div className="qm-tpl-muted">
                    来源：GET /api/quantum/criteria
                    {relatedMetrics.version ? `，version ${relatedMetrics.version}` : ""}
                    {relatedMetrics.updated ? `，updated ${relatedMetrics.updated}` : ""}
                  </div>
                  {relatedMetrics.list.length === 0 ? (
                    <div className="qm-tpl-empty">
                      无数据：判据文件里没有与 {selectedFns.length ? selectedFns.join("、") : "该条目"} 关联的指标条目（按指标正文中提及的 fn 名匹配）。
                    </div>
                  ) : (
                    <div className="qm-tpl-metrics">
                      {relatedMetrics.list.map((m) => {
                        const thresholds = asRec(m.metric.thresholds);
                        const semantics = asRec(m.metric.threshold_semantics);
                        const unit = asStr(m.metric.unit);
                        return (
                          <div key={m.key} className="qm-tpl-metric" data-metric={m.key}>
                            <div className="qm-tpl-metric-h">
                              <strong>{asStr(m.metric.display_name) || m.key}</strong>
                              <span className="qm-tpl-muted">
                                指标键 {m.key}
                                {unit ? ` · 单位 ${unit}` : ""}
                              </span>
                            </div>
                            <div className="qm-tpl-muted">算法 / 定义：{asStr(m.metric.algorithm) || "—"}</div>
                            <div className="qm-tpl-kv">
                              {Object.keys(thresholds).length === 0 ? (
                                <>
                                  <span>阈值</span>
                                  <span>无数据（该指标未定义 thresholds）</span>
                                </>
                              ) : (
                                Object.keys(thresholds).map((k) => (
                                  <span key={k} style={{ display: "contents" }}>
                                    <span>{k}</span>
                                    <span>
                                      {asStr(thresholds[k])}
                                      {semantics[k] ? `（${asStr(semantics[k])}）` : ""}
                                    </span>
                                  </span>
                                ))
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {relatedMetrics.gates ? (
                    <>
                      <div className="qm-tpl-muted">标定门限（calibration_gates.thresholds，同一响应）</div>
                      <pre className="qm-tpl-pre">{fmtJson(relatedMetrics.gates)}</pre>
                    </>
                  ) : null}
                </>
              )}
            </div>

            {/* 卡片 4 · 序列步骤（.qwf） */}
            {sel.kind === "sequence" ? (
              <div className="qm-tpl-card" data-testid="qm-tpl-steps-card">
                <div className="qm-tpl-card-h">序列步骤</div>
                {seqDetails[asStr(selItem.id)]?.ok === false ? (
                  <div className="qm-tpl-empty">序列正文读取失败：{asStr(seqDetails[asStr(selItem.id)]?.error) || "未知原因"}（不伪造步骤）。</div>
                ) : selPipeline.length === 0 ? (
                  <div className="qm-tpl-empty">
                    {seqDetails[asStr(selItem.id)] ? "该 .qwf 没有可解析的 pipeline 步骤。" : "正在读取 .qwf 正文…"}
                  </div>
                ) : (
                  <div className="qm-tpl-steps">
                    {selPipeline.map((s, i) => (
                      <div key={i} className="qm-tpl-step">
                        <span className="qm-tpl-step-n">{i + 1}</span>
                        <span className="qm-tpl-step-op">{asStr(s.op) || "—"}</span>
                        <span className="qm-tpl-step-body">
                          {asStr(s.as) ? `as ${asStr(s.as)}` : ""}
                          {asStr(s.fn) ? ` · fn ${asStr(s.fn)}` : ""}
                          {asStr(s.mode) ? ` · mode ${asStr(s.mode)}` : ""}
                          {asStr(s.dataset) ? ` · dataset ${asStr(s.dataset)}` : ""}
                          {asStr(s.kind) ? ` · kind ${asStr(s.kind)}` : ""}
                          {asStr(s.threshold) ? ` · threshold ${asStr(s.threshold)}` : ""}
                          {asStr(s.note) ? ` · ${asStr(s.note)}` : ""}
                          {asStr(s.template) ? ` · ${asStr(s.template)}` : ""}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
                <details className="qm-tpl-raw">
                  <summary>.qwf 原文</summary>
                  <pre className="qm-tpl-pre qm-tpl-pre--tall">{seqDetails[asStr(selItem.id)]?.text || "无数据（正文未取到）"}</pre>
                </details>
              </div>
            ) : null}

            {/* 卡片 5 · 效果统计与使用证据 */}
            <div className="qm-tpl-card">
              <div className="qm-tpl-card-h">效果统计与使用证据</div>
              <div className="qm-tpl-mono">
                {selIsStep ? (
                  <>
                    成功率 {fmtRate(logicSuccessRateOf(sel))}（先验 {fmtRate(priorRateOf(sel))}） · 成功{" "}
                    {successCountOf(sel)} · 失败 {failureCountOf(sel)} · 最近成功{" "}
                    {shortTime(logicLastSuccessOf(sel))}
                  </>
                ) : (
                  <>序列模板没有运行期成功率/使用次数统计（这些字段只对单步模板成立）。</>
                )}
              </div>
              <div className="qm-tpl-muted">最近使用证据（前端按 fn+edge 匹配，非后端指纹关联）</div>
              {relatedEntries.length === 0 ? (
                <div className="qm-tpl-empty">该场景暂无证据记录（不伪造）。</div>
              ) : (
                <div className="qm-tpl-evidence">
                  {relatedEntries.map((e, i) => (
                    <div key={e.id ?? i} className="qm-tpl-ev-row">
                      <span>{shortTime(e.created_at)}</span>
                      <span>{e.success === true ? "成功" : e.success === false ? "失败" : asStr(e.status) || "未知"}</span>
                      <span>{asStr(e.run_id) || "—"}</span>
                      <span>{asStr(e.note) || asStr(e.source) || "—"}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* 卡片 6 · 原始记录（折叠，信息不丢） */}
            <div className="qm-tpl-card">
              <div className="qm-tpl-card-h">原始记录</div>
              <details className="qm-tpl-raw">
                <summary>展开完整 JSON（catalog 条目{selRt ? " + 运行期实例" : ""}）</summary>
                <pre className="qm-tpl-pre qm-tpl-pre--tall" data-testid="qm-tpl-raw-json">
                  {fmtJson(selRt ? { catalog: selItem, runtime: selRt } : selItem)}
                </pre>
              </details>
            </div>

            {/* 管理操作 */}
            <div className="qm-tpl-manage">
              <span className="qm-kicker">管理操作</span>
              {selIsStep ? (
                <div className="qm-tpl-actions">
                  <button
                    type="button"
                    className="qm-btn"
                    disabled={busy !== ""}
                    data-testid="qm-tpl-btn-enable"
                    onClick={() =>
                      setConfirm({
                        kind: "enable",
                        id: asStr(selItem.id),
                        fingerprint: selFingerprint || undefined,
                        title: "启用 / 重新启用模板（二次确认）",
                        detail: [
                          `模板：${asStr(selItem.id)}（${selectedFns.join("、") || "—"} / ${asStr(selItem.edge) || "—"}）`,
                          `当前状态：${selStatus}`,
                          "将调用 POST /api/quantum/qubit/templates/enable（enabled=true）。",
                          "幂等操作：已是 normal 时后端返回 changed=false，不会重复写入。",
                        ].join("\n"),
                      })
                    }
                  >
                    启用
                  </button>
                  <button
                    type="button"
                    className="qm-btn"
                    disabled={busy !== ""}
                    data-testid="qm-tpl-btn-disable"
                    onClick={() =>
                      setConfirm({
                        kind: "disable",
                        id: asStr(selItem.id),
                        fingerprint: selFingerprint || undefined,
                        title: "停用模板（二次确认）",
                        detail: [
                          `模板：${asStr(selItem.id)}（${selectedFns.join("、") || "—"} / ${asStr(selItem.edge) || "—"}）`,
                          `当前状态：${selStatus}`,
                          "将调用 POST /api/quantum/qubit/templates/enable（enabled=false），后端把状态置为 retired。",
                          "停用后可用「启用」恢复。",
                        ].join("\n"),
                      })
                    }
                  >
                    停用
                  </button>
                  <button
                    type="button"
                    className="qm-btn"
                    disabled={busy !== ""}
                    data-testid="qm-tpl-btn-retire"
                    onClick={() =>
                      setConfirm({
                        kind: "retire",
                        id: asStr(selItem.id),
                        title: "退役模板（二次确认）",
                        detail: [
                          `模板：${asStr(selItem.id)}（${selectedFns.join("、") || "—"} / ${asStr(selItem.edge) || "—"}）`,
                          "将调用 POST /api/quantum/qubit/templates/retire，状态改为 retired，检索不再命中。",
                        ].join("\n"),
                      })
                    }
                  >
                    退役
                  </button>
                  <button
                    type="button"
                    className="qm-btn"
                    disabled={busy !== ""}
                    data-testid="qm-tpl-btn-edit"
                    onClick={() => setEditOpen((v) => !v)}
                  >
                    编辑适用范围 / 默认值
                  </button>
                  <button
                    type="button"
                    className="qm-btn qm-tpl-danger"
                    disabled={busy !== ""}
                    data-testid="qm-tpl-btn-delete"
                    onClick={() =>
                      setConfirm({
                        kind: "delete",
                        id: asStr(selItem.id),
                        fingerprint: selFingerprint || undefined,
                        title: "硬删除运行期模板实例（二次确认）",
                        detail: [
                          `模板：${asStr(selItem.id)}（${selectedFns.join("、") || "—"} / ${asStr(selItem.edge) || "—"}）`,
                          `将调用 POST /api/quantum/qubit/templates/delete，confirm=true，expect_fingerprint=${selFingerprint || "—"}。`,
                          "只删除运行期实例（server/data/state_ledger/templates.json），出厂 config/state_machine.json 不受影响。",
                          "后端会写审计（template_admin_audit.json）；指纹不匹配则拒绝删除。",
                          "此操作不可撤销。",
                        ].join("\n"),
                      })
                    }
                  >
                    硬删除
                  </button>
                  <button
                    type="button"
                    className="qm-btn"
                    disabled={busy !== ""}
                    onClick={() =>
                      setConfirm({
                        kind: "reset",
                        id: "",
                        title: "清空运行期模板实例（二次确认）",
                        detail: [
                          "将调用 POST /api/quantum/qubit/templates/reset。",
                          "只清运行期 data/state_ledger/templates.json；config/state_machine.json 的出厂模板不受影响。",
                          "此操作不可在界面撤销，请确认已备份。",
                        ].join("\n"),
                      })
                    }
                  >
                    清空运行期实例
                  </button>
                </div>
              ) : (
                <div className="qm-tpl-empty">
                  序列模板（.qwf）不落在运行期模板库里，因此没有启用/停用/编辑/删除这些写端点；
                  请在 workflow 页打开对应 .qwf 例程。
                </div>
              )}
              {editOpen && selIsStep ? (
                <div className="qm-tpl-edit" data-testid="qm-tpl-edit">
                  <div className="qm-tpl-edit-row">
                    <label>
                      chip
                      <input value={editChip} onChange={(e) => setEditChip(e.target.value)} placeholder="留空 = 不限" />
                    </label>
                    <label>
                      qubits（逗号分隔）
                      <input value={editQubits} onChange={(e) => setEditQubits(e.target.value)} placeholder="如 q2ld3" />
                    </label>
                    <label>
                      scope
                      <input value={editScope} onChange={(e) => setEditScope(e.target.value)} placeholder="如 qubit" />
                    </label>
                  </div>
                  <label className="qm-tpl-edit-json">
                    参数默认值（JSON 对象）
                    <textarea value={editParams} onChange={(e) => setEditParams(e.target.value)} rows={3} />
                  </label>
                  <div className="qm-tpl-actions">
                    <button type="button" className="qm-btn" disabled={busy !== ""} onClick={() => void submitScope()}>
                      保存（update_scope）
                    </button>
                    <button type="button" className="qm-btn" disabled={busy !== ""} onClick={() => setEditOpen(false)}>
                      取消
                    </button>
                  </div>
                  {editMsg ? <div className="qm-tpl-muted">{editMsg}</div> : null}
                </div>
              ) : null}
              <div className="qm-tpl-hint">
                已接入的后端端点：templates/catalog（只读目录）、templates/enable、templates/update_scope、templates/delete、templates/write、
                outcome、refresh、retire、reset、tier3/evidence、tier3/suggestions/mark、criteria（只读判据）。
                写操作一律先弹二次确认，确认后才发请求。
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
