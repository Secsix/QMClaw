"use client";

import { useState, useEffect, useCallback, useRef, type CSSProperties } from "react";
import { api, JobResult } from "../lib/api";
import { controlApi } from "../lib/controlApi";

// ── Types ─────────────────────────────────────────────────────────────────────

interface Dataset {
  id: string;
  name: string;
  path: string;
  qubit?: string;
  experiment_type?: string;
  date?: string;
  file_size?: number;
}

interface SessionConfig {
  user: string;
  path: string[];
}

// Offline mode state type
interface OfflineModeState {
  enabled: boolean;
  qubits: string[];
  selectedQubit: string;
  selectedExpType: string;
  selectedDate: string;
}

// ── StatusDot ─────────────────────────────────────────────────────────────────

function StatusDot({ status }: { status: string }) {
  const colors: Record<string, string> = {
    pending: "#94a3b8",
    running: "#38bdf8",
    completed: "#22c55e",
    failed: "#f87171",
    cancelled: "#f59e0b",
  };
  return (
    <span style={{
      display: "inline-block",
      width: "6px",
      height: "6px",
      borderRadius: "50%",
      background: colors[status] || "#94a3b8",
      marginRight: "0.4rem",
      flexShrink: 0,
    }} />
  );
}

// ── RunningJobs Component ─────────────────────────────────────────────────────

function RunningJobsCard({ refreshTrigger }: { refreshTrigger: number }) {
  const [jobs, setJobs] = useState<JobResult[]>([]);

  const fetchJobs = useCallback(async () => {
    try {
      const list = await api.listJobs() as JobResult[];
      // Only show pending/running jobs
      setJobs(list.filter(j => j.status === "pending" || j.status === "running"));
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    fetchJobs();
  }, [fetchJobs, refreshTrigger]);

  // Poll while there are running jobs
  useEffect(() => {
    if (jobs.length === 0) return;
    const interval = setInterval(fetchJobs, 1000);
    return () => clearInterval(interval);
  }, [jobs.length, fetchJobs]);

  const handleCancel = async (jobId: string) => {
    try {
      await api.cancelJob(jobId);
      setJobs(prev => prev.filter(j => j.id !== jobId));
    } catch (e) {
      console.error("Cancel failed:", e);
    }
  };

  const getElapsed = (submittedAt: number): string => {
    const ms = Date.now() - submittedAt;
    if (ms < 1000) return "<1s";
    if (ms < 60000) return `${Math.floor(ms / 1000)}s`;
    return `${Math.floor(ms / 60000)}m ${Math.floor((ms % 60000) / 1000)}s`;
  };

  return (
    <div style={{
      border: "1px solid #1e293b",
      borderRadius: "0.5rem",
      background: "#0a0f1a",
      overflow: "hidden",
    }}>
      <div style={{
        padding: "0.4rem 0.75rem",
        fontSize: "0.65rem",
        fontWeight: 600,
        color: "#475569",
        letterSpacing: "0.1em",
        borderBottom: "1px solid #1e293b",
        background: "#0f172a",
      }}>
        ⚡ RUNNING JOBS ({jobs.length})
      </div>

      <div style={{ maxHeight: "100px", overflow: "auto" }}>
        {jobs.length === 0 ? (
          <div style={{
            padding: "0.5rem",
            color: "#334569",
            fontSize: "0.7rem",
            textAlign: "center",
          }}>
            No running jobs
          </div>
        ) : (
          jobs.map(job => (
            <div key={job.id} style={{
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
              padding: "0.25rem 0.5rem",
              borderBottom: "1px solid #1e293b",
              fontSize: "0.7rem",
            }}>
              <StatusDot status={job.status} />
              <span style={{
                fontFamily: "monospace",
                color: "#94a3b8",
                flex: 1,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}>
                {job.qubit || "?"}-{job.experiment || "?"}
              </span>
              <span style={{ color: "#64748b", fontSize: "0.6rem" }}>
                {getElapsed(job.submittedAt)}
              </span>
              {/* Progress bar */}
              <div style={{
                width: "40px",
                height: "2px",
                background: "#1e293b",
                borderRadius: "1px",
                overflow: "hidden",
                flexShrink: 0,
              }}>
                <div style={{
                  height: "100%",
                  width: job.status === "pending" ? "30%" : "70%",
                  background: "#38bdf8",
                  animation: job.status === "running" ? "pulse 1.5s ease-in-out infinite" : "none",
                }} />
              </div>
              <button
                onClick={() => handleCancel(job.id)}
                title="Cancel job"
                style={{
                  padding: "0.1rem 0.25rem",
                  fontSize: "0.55rem",
                  borderRadius: "0.2rem",
                  border: "1px solid #f87171",
                  background: "transparent",
                  color: "#f87171",
                  cursor: "pointer",
                  flexShrink: 0,
                }}
              >
                ✕
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

// ── DataVaultList Component ───────────────────────────────────────────────────

/** 数据源：归档扫描（默认，无 LabRAD 依赖）或在线会话（LabRAD 活体）。 */
type DvSource = "archive" | "online";
const DV_SOURCE_KEY = "qmclaw-jobs-dv-source";

interface ArchiveSession {
  path: string;
  label: string;
  count: number;
}

/** 数据集名前导数字（编号倒序用）；无编号时返回 -1。 */
const datasetNumber = (name: string): number => {
  const m = /^\s*(\d+)/.exec(name || "");
  return m ? Number(m[1]) : -1;
};

const DV_SELECT_STYLE: CSSProperties = {
  width: "100%",
  padding: "0.2rem 0.3rem",
  background: "#1e293b",
  border: "1px solid #334155",
  borderRadius: "0.2rem",
  color: "#e2e8f0",
  fontSize: "0.65rem",
  fontFamily: "monospace",
  boxSizing: "border-box",
  marginBottom: "0.25rem",
};

function DataVaultCard({ refreshTrigger }: { refreshTrigger: number }) {
  const [sessionConfig, setSessionConfig] = useState<SessionConfig | null>(null);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [labradAvailable, setLabradAvailable] = useState(true);
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const [selectedDs, setSelectedDs] = useState<Dataset | null>(null);
  const [plottingDsId, setPlottingDsId] = useState<string | null>(null);
  const PAGE_SIZE = 20;

  // ── 双数据源：默认归档扫描，在线会话保留供 LabRAD 恢复后切换 ──────────────
  const [source, setSource] = useState<DvSource>(() => {
    if (typeof window === "undefined") return "archive";
    return window.localStorage.getItem(DV_SOURCE_KEY) === "online" ? "online" : "archive";
  });
  const [archiveUsers, setArchiveUsers] = useState<string[]>([]);
  const [archiveSamples, setArchiveSamples] = useState<string[]>([]);
  const [archiveSessions, setArchiveSessions] = useState<ArchiveSession[]>([]);
  const [archiveUser, setArchiveUser] = useState("");
  const [archiveSample, setArchiveSample] = useState("");
  const [archiveSessionPath, setArchiveSessionPath] = useState("");
  const [archiveLoading, setArchiveLoading] = useState(false);
  const [onlineSessionsError, setOnlineSessionsError] = useState("");
  const [onlineLoading, setOnlineLoading] = useState(false);
  const [onlineSource, setOnlineSource] = useState("");

  useEffect(() => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(DV_SOURCE_KEY, source);
    }
  }, [source]);

  const sourceRef = useRef(source);
  sourceRef.current = source;

  // Offline mode state
  const [offlineMode, setOfflineMode] = useState(false);
  const [offlineQubits, setOfflineQubits] = useState<string[]>([]);
  const [offlineSelectedQubit, setOfflineSelectedQubit] = useState<string>("");
  const [offlineDatasets, setOfflineDatasets] = useState<Dataset[]>([]);
  const [offlineLoading, setOfflineLoading] = useState(false);

  // Load session config from quantum service
  useEffect(() => {
    const loadConfig = async () => {
      try {
        const res = await api.listQubits() as { sessionPath?: string[]; error?: string; source?: string };
        if (res.sessionPath && res.sessionPath.length > 0) {
          const sp = res.sessionPath;
          const user = sp.length > 1 ? sp[1] : 'demo';
          const path = sp.slice(2);
          setSessionConfig({ user, path });
        }
      } catch (e) {
        console.error('[DataVaultCard] Failed to load config:', e);
      }
    };
    loadConfig();
  }, []);

  // Check offline mode status and load offline qubits
  useEffect(() => {
    const checkOfflineStatus = async () => {
      try {
        const modeRes = await api.quantumMode() as { mode?: string; offline_available?: boolean };
        const isOffline = modeRes.mode === "offline" || (modeRes.mode === "auto" && !modeRes.offline_available);
        console.log('[DataVault] Mode check:', { modeRes, isOffline });
        setOfflineMode(isOffline);

        // Always try to load qubits - the service will return offline data if in offline mode
        const qubitsRes = await api.listQubits() as { qubits?: Array<{ name: string }>; source?: string; error?: string };
        console.log('[DataVault] Qubits loaded:', { source: qubitsRes.source, count: qubitsRes.qubits?.length });

        // If we're in offline mode OR the service returned offline data
        if (isOffline || qubitsRes.source === "offline") {
          if (qubitsRes.qubits && qubitsRes.qubits.length > 0) {
            setOfflineQubits(qubitsRes.qubits.map(q => q.name));
            if (!offlineSelectedQubit) {
              setOfflineSelectedQubit(qubitsRes.qubits[0].name);
            }
          }
        }
      } catch (e) {
        console.error('[DataVaultCard] Failed to check offline status:', e);
      }
    };
    checkOfflineStatus();
  }, []);

  // Load offline datasets when qubit changes
  useEffect(() => {
    if (offlineMode && offlineSelectedQubit) {
      loadOfflineDatasets();
    }
  }, [offlineMode, offlineSelectedQubit]);

  const loadOfflineDatasets = async () => {
    setOfflineLoading(true);
    try {
      const res = await api.listOfflineDatasets({ qubit: offlineSelectedQubit }) as { datasets: Dataset[]; error?: string };
      if (res.datasets) {
        setOfflineDatasets(res.datasets);
        setPage(1);
      }
    } catch (e: any) {
      console.error('[DataVaultCard] Failed to load offline datasets:', e);
    } finally {
      setOfflineLoading(false);
    }
  };

  // ── 归档扫描源（默认）：user → sample → group 枚举，无 LabRAD 依赖 ──────────

  /** 枚举某 user/sample 下真正含 hdf5 的 session（group 层最多扫 24 个，避免请求风暴）。 */
  const discoverArchiveSessions = async (user: string, sample: string): Promise<ArchiveSession[]> => {
    const base = `${user}/${sample}`;
    const first = await controlApi.lqcsDataDatasets(base);
    if (first.error) throw new Error(first.error);
    const found: ArchiveSession[] = [];
    if (first.datasets && first.datasets.length > 0) {
      found.push({ path: base, label: "（根目录）", count: first.datasets.length });
    }
    for (const group of (first.groups || []).slice(0, 24)) {
      const path = `${base}/${group}`;
      try {
        const res = await controlApi.lqcsDataDatasets(path);
        if (res.ok !== false && res.datasets && res.datasets.length > 0) {
          found.push({ path, label: group, count: res.datasets.length });
        }
      } catch { /* 单个 group 失败不影响其它分组 */ }
    }
    return found.sort((a, b) => b.count - a.count);
  };

  /** 加载归档 session 的数据集；给每行补 path=session 相对路径，出图才能解析 session_path。 */
  const loadArchiveDatasets = async (sessionPath: string) => {
    setArchiveLoading(true);
    setError("");
    try {
      const res = await controlApi.lqcsDataDatasets(sessionPath);
      if (res.error || res.ok === false) {
        setDatasets([]);
        setError(res.error || "归档数据集不可用");
        return;
      }
      const rows: Dataset[] = (res.datasets || []).map((d, i) => ({
        id: d.id || `${sessionPath}/${d.name}/${i}`,
        name: d.name,
        path: sessionPath,
        file_size: d.size,
        date: d.mtime ? new Date(d.mtime * 1000).toLocaleString() : undefined,
      }));
      rows.sort((a, b) => datasetNumber(b.name) - datasetNumber(a.name));
      if (sourceRef.current !== "archive") return; // 加载期间用户切到了在线源，丢弃旧结果
      setDatasets(rows);
      setPage(1);
    } catch (e: any) {
      setDatasets([]);
      setError(e?.message || "归档数据集请求失败");
    } finally {
      setArchiveLoading(false);
    }
  };

  /** 初次进入归档源：枚举用户 → sample → session，选中数据集最多的会话。 */
  const discoverArchive = async () => {
    setArchiveLoading(true);
    setError("");
    try {
      const root = await controlApi.lqcsDataSessions();
      if (root.error || root.ok === false) throw new Error(root.error || "历史数据根不可达");
      const users = root.users || [];
      // 优先历史测控数据根 LQHL（有真实扫描数据），其余用户仍列入下拉可选。
      const ordered = users.slice().sort((a, b) => (a === "LQHL" ? -1 : b === "LQHL" ? 1 : 0));
      setArchiveUsers(users);
      for (const user of ordered.slice(0, 4)) {
        try {
          const sr = await controlApi.lqcsDataSessions(user);
          const samples = sr.samples || [];
          if (!samples.length) continue;
          for (const sample of samples.slice(0, 4)) {
            const sessions = await discoverArchiveSessions(user, sample);
            if (sessions.length > 0) {
              setArchiveUser(user);
              setArchiveSamples(samples);
              setArchiveSample(sample);
              setArchiveSessions(sessions);
              setArchiveSessionPath(sessions[0].path);
              await loadArchiveDatasets(sessions[0].path);
              return;
            }
          }
        } catch { /* 换下一个 user 试 */ }
      }
      setArchiveSessions([]);
      setArchiveSessionPath("");
      setDatasets([]);
      setError("归档数据源下未找到含数据集的会话");
    } catch (e: any) {
      setDatasets([]);
      setError(e?.message || "归档数据源请求失败");
    } finally {
      setArchiveLoading(false);
    }
  };

  /** 在线会话源：如实显示 sessions 接口 error 信封 + 尽力加载 datasets。 */
  const loadOnlineData = async () => {
    setOnlineLoading(true);
    setError("");
    setOnlineSessionsError("");
    try {
      const sessionsRes = await api.listSessions() as {
        sessions?: unknown[]; current?: unknown; error?: string; fallback_message?: string;
      };
      if (sessionsRes.error) {
        const reason = `${sessionsRes.error}${sessionsRes.fallback_message ? `（${sessionsRes.fallback_message}）` : ""}`;
        setOnlineSessionsError(reason);
        setError(reason);
      }
      const qRes = await api.listQubits() as { sessionPath?: string[]; error?: string; source?: string };
      if (qRes.sessionPath && qRes.sessionPath.length > 0) {
        const sp = qRes.sessionPath;
        setSessionConfig({ user: sp.length > 1 ? sp[1] : "demo", path: sp.slice(2) });
      }
      const path = sessionConfig
        ? `/${sessionConfig.user}/${sessionConfig.path.join("/")}`
        : "/";
      const dRes = await api.listDatasets(path) as { datasets?: Dataset[]; error?: string; source?: string };
      if (sourceRef.current !== "online") return; // 加载期间用户切回了归档，丢弃旧结果
      setOnlineSource(dRes.source || "");
      if (dRes.error) {
        setError((prev) => prev ? `${prev}；datasets: ${dRes.error}` : `datasets: ${dRes.error}`);
        setDatasets([]);
      } else {
        setDatasets((dRes.datasets || []).slice().reverse());
      }
      setPage(1);
    } catch (e: any) {
      setError(e?.message || "在线会话数据源请求失败");
      setDatasets([]);
    } finally {
      setOnlineLoading(false);
    }
  };

  // 源切换 / 手动刷新时重新加载（离线索引分支保持独立，不走这里）。
  useEffect(() => {
    if (offlineMode) return;
    setDatasets([]);
    setError("");
    setPage(1);
    setSelectedDs(null);
    if (source === "archive") {
      // 始终重新枚举：归档会话会变，且不枚举时 archiveSessionPath 可能为空。
      void discoverArchive();
    } else {
      void loadOnlineData();
    }
    // 只在显式切换源或刷新时触发；user/sample/session 下拉各自触发加载。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, refreshTrigger]);

  // 归档 user/sample 下拉变化：枚举该用户的 samples / 该 sample 的 sessions。
  const initialSamplesRef = useRef(false);
  useEffect(() => {
    if (offlineMode || source !== "archive" || !archiveUser) return;
    if (!initialSamplesRef.current) {
      initialSamplesRef.current = true;
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const sr = await controlApi.lqcsDataSessions(archiveUser);
        if (cancelled) return;
        const samples = sr.samples || [];
        setArchiveSamples(samples);
        if (samples.length > 0 && !samples.includes(archiveSample)) {
          setArchiveSample(samples[0]);
        }
      } catch { /* 保留现有选项 */ }
    })();
    return () => { cancelled = true; };
  }, [archiveUser, offlineMode, source]);

  const initialDiscoveryRef = useRef(false);
  useEffect(() => {
    if (offlineMode || source !== "archive" || !archiveUser || !archiveSample) return;
    // discoverArchive() 已做过同样的枚举，切源后不要再扫一遍 24 个 group。
    if (!initialDiscoveryRef.current) {
      initialDiscoveryRef.current = true;
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const sessions = await discoverArchiveSessions(archiveUser, archiveSample);
        if (cancelled) return;
        setArchiveSessions(sessions);
        if (sessions.length > 0) setArchiveSessionPath(sessions[0].path);
      } catch { /* 保留现有选项 */ }
    })();
    return () => { cancelled = true; };
  }, [archiveUser, archiveSample, offlineMode, source]);

  /** 出图失败统一往页面日志区报（以前只 console.error，用户点了像没反应）。 */
  const reportPlotError = (ds: Dataset, message: string) => {
    console.error("[DataVaultCard] Plot error:", message);
    window.dispatchEvent(
      new CustomEvent("dataset:plot-error", {
        detail: { dataset_id: ds.id, message },
      })
    );
  };

  /**
   * 数据集名归一化（校验「出的图是不是被点的那份数据」）：
   * 去 .hdf5、`%c` 与 `: ` 统一、压空白、小写。
   *
   * 为什么必须校验：离线索引的编号空间和归档目录的编号空间不是同一个
   * （同一序号在两处可能指向不同比特 / 不同实验的数据），只按「日期_数字」
   * 出图会拿到别人的数据 —— 图能出来但是错的。
   */
  const normalizeDatasetName = (name?: string) =>
    String(name || "")
      .toLowerCase()
      .replace(/\.hdf5$/, "")
      .replace(/%c/g, ":")
      .replace(/\s+/g, " ")
      .trim();

  /** 后端返回的 dataset_name 与被点的数据集名是否同一份（严格同名，不做序号容错）。 */
  const sameDataset = (picked?: string, returned?: string) => {
    const b = normalizeDatasetName(returned);
    return Boolean(b) && b === normalizeDatasetName(picked);
  };

  /**
   * 在线数据集直接出图（离线数据集走 handlePlotOfflineDataset）。
   *
   * 用户要求「历史测控任务里每一条点一下就能看这次实验的图」，
   * 所以两种来源都收成一个 📈 按钮：拿到图后走同一条事件通道
   * （dataset:plot-offline）交给实验页显示 —— 不重复请求、不跳页。
   *
   * 在线出图**不走 /api/analysis/plot/experiments**：那条路在 analysis_service
   * 进程内跑厂商拟合，_find_qmclaw_root() 只认「祖先目录里有 measure_scripts」，
   * 本机厂商栈在仓外（由 MEASURE_SCRIPTS 环境变量或 config/system.json 给出）→ RuntimeError → 网关 502。
   * 改走 /api/analysis/plot/vendor/fitdata：用 lqcs 解释器子进程跑 fitdata_runner.py，
   * 不依赖路径探测，照样是 qter.fitData 口径（拟合不可用时后端给原始数据图）。
   */
  const handlePlotOnlineDataset = async (ds: Dataset) => {
    setPlottingDsId(ds.id);
    try {
      // ds.path 形如 "<group>/<session>/00067 - <qubit>: <experiment>"（末段是数据集名），
      // 厂商桥要的是会话目录（路径的 group/session 部分）与数据集序号。
      const numMatch = /^\s*(\d+)/.exec(ds.name || "");
      if (!numMatch) {
        reportPlotError(ds, `无法从数据集名解析序号："${ds.name}"（期望 "00063 - <qubit>: <experiment>" 这种）`);
        return;
      }
      let dirPath = ds.path || "";
      if (ds.name && dirPath.endsWith(ds.name)) {
        dirPath = dirPath.slice(0, dirPath.length - ds.name.length);
      }
      const segments = dirPath.split("/").map((s) => s.trim()).filter(Boolean);
      if (segments.length === 0) {
        reportPlotError(ds, `无法从路径解析会话目录："${ds.path}"`);
        return;
      }
      const res = (await api.plotVendorFitdata({
        dataset_num: Number(numMatch[1]),
        session_path: ["", ...segments],
      })) as {
        success?: boolean;
        image?: string;
        error?: string;
        dataset_name?: string;
        fit_metrics?: Record<string, unknown>;
      };
      if (res?.success && res.image) {
        // 厂商桥按「会话目录 + 序号」取文件，正常应与被点数据同名；不同名说明取错了，不显示别人的图
        if (res.dataset_name && !sameDataset(ds.name, res.dataset_name)) {
          reportPlotError(ds, `出图取到的是另一份数据集（${res.dataset_name}），不是被点的 ${ds.name}`);
          return;
        }
        window.dispatchEvent(
          new CustomEvent("dataset:plot-offline", {
            detail: { dataset_id: ds.id, image: res.image },
          })
        );
        const fitter = (res.fit_metrics as Record<string, unknown> | undefined)?.fitter_error;
        if (fitter) {
          // 拟合不可用只出原始数据图：如实说，不冒充拟合结果
          console.warn("[DataVaultCard] fitter unavailable:", fitter);
        }
      } else {
        reportPlotError(ds, String(res?.error || "厂商出图接口没有返回图像"));
      }
    } catch (e: any) {
      reportPlotError(ds, e?.message || String(e));
    } finally {
      setPlottingDsId(null);
    }
  };

  /** 两种来源统一入口：离线用 v2（qter.fitData 口径），在线用厂商 fitdata 子进程桥（vendor/fitdata）。 */
  const handlePlotDataset = async (ds: Dataset) => {
    if (offlineMode) return handlePlotOfflineDataset(ds);
    // 归档源与在线源都走厂商 fitdata 子进程桥：按 ds.path（会话相对路径）+ 序号取原始数据。
    return handlePlotOnlineDataset(ds);
  };

  const handlePlotOfflineDataset = async (ds: Dataset) => {
    setPlottingDsId(ds.id);
    try {
      // Use the new v2 API that supports qter.fitData() style commands
      const res = await api.plotOfflineDatasetV2({
        dataset_id: ds.id,
        command: "qter.fitData(do_plot=True)"
      }) as {
        success: boolean;
        image?: string;
        plotUrl?: string;
        error?: string;
        dataset_name?: string;
        qubit?: string;
        experiment_type?: string;
      };

      if (res.success) {
        // 离线索引编号空间 ≠ 归档目录编号空间：必须校验返回的 dataset_name 与被点数据同名，
        // 否则会把别人的图显示成这次实验的结果（离线索引与归档序号错位时就会撞上）。
        if (res.dataset_name && !sameDataset(ds.name, res.dataset_name)) {
          reportPlotError(
            ds,
            `离线索引返回的是另一份数据集（${res.dataset_name}），不是被点的 ${ds.name}`
          );
          return;
        }
        // Dispatch event to Experiments page with Base64 image
        if (res.image) {
          window.dispatchEvent(new CustomEvent("dataset:plot-offline", {
            detail: { dataset_id: ds.id, image: res.image }
          }));
        } else {
          reportPlotError(ds, "离线出图接口 success 但没有返回图像");
        }
      } else if (res.error) {
        reportPlotError(ds, res.error);
      }
    } catch (e: any) {
      reportPlotError(ds, e?.message || String(e));
    } finally {
      setPlottingDsId(null);
      // Don't clear selectedDs - user may want to use it for variant generation
    }
  };

  // Check LabRAD availability via quantum service health
  const checkLabradAvailable = async (): Promise<boolean> => {
    try {
      const res = await api.listQubits() as { error?: string };
      return !res.error;
    } catch { /* ignore */ }
    return false;
  };

  const loadDatasets = useCallback(async () => {
    if (!sessionConfig) return;

    const available = await checkLabradAvailable();
    setLabradAvailable(available);

    if (!available) {
      setLoading(false);
      setError("LabRAD 服务器未连接");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const path = "/" + sessionConfig.user + "/" + sessionConfig.path.join("/");
      const res = await api.listDatasets(path) as { datasets: Dataset[] };
      setDatasets(res.datasets.reverse());
      setPage(1);
    } catch (e: any) {
      if (e.message?.includes("data_vault") || e.message?.includes("NoneType")) {
        setLabradAvailable(false);
        setError("LabRAD 服务器未连接");
      } else {
        setError(e.message || "Failed to load datasets");
      }
    } finally {
      setLoading(false);
    }
  }, [sessionConfig]);

  // 原在线会话的 sessionConfig 驱动加载已并入 loadOnlineData（双源切换时显式触发），
  // 不再用 labradAvailable 门禁静默吞掉数据集请求。loadDatasets 保留供手动刷新调用。

  // Filter datasets (use offline datasets when in offline mode)
  const displayDatasets = offlineMode ? offlineDatasets : datasets;
  const filteredDatasets = filter
    ? displayDatasets.filter(ds => ds.name.toLowerCase().includes(filter.toLowerCase()))
    : displayDatasets;

  // Paginate
  const totalPages = Math.ceil(filteredDatasets.length / PAGE_SIZE);
  const paginatedDatasets = filteredDatasets.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const sessionPath = sessionConfig
    ? `${sessionConfig.user}/${sessionConfig.path.join("/")}`
    : "...";

  const isLoading = offlineMode ? offlineLoading : (source === "archive" ? archiveLoading : onlineLoading);

  const refresh = () => {
    if (offlineMode) return loadOfflineDatasets();
    if (source === "archive") return archiveSessionPath ? loadArchiveDatasets(archiveSessionPath) : discoverArchive();
    return loadOnlineData();
  };

  return (
    <div data-dv-source={source} style={{
      border: "1px solid #1e293b",
      borderRadius: "0.5rem",
      background: "#0a0f1a",
      overflow: "hidden",
      display: "flex",
      flexDirection: "column",
    }}>
      {/* Header */}
      <div style={{
        padding: "0.4rem 0.75rem",
        fontSize: "0.65rem",
        fontWeight: 600,
        color: "#475569",
        letterSpacing: "0.1em",
        borderBottom: "1px solid #1e293b",
        background: "#0f172a",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
      }}>
        <span style={{ color: offlineMode ? "#f59e0b" : "#475569" }}>
          📂 DATAVAULT {offlineMode && "📦OFFLINE"}
        </span>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
          {/* 数据源切换：归档扫描（默认） / 在线会话（LabRAD 活体） */}
          <button
            data-testid="qm-dv-source-archive"
            onClick={() => setSource("archive")}
            style={{
              padding: "0.1rem 0.35rem", background: source === "archive" ? "#1d4ed8" : "#1e293b",
              border: "1px solid #334155", borderRadius: "0.2rem",
              color: source === "archive" ? "#fff" : "#94a3b8",
              cursor: "pointer", fontSize: "0.6rem", fontWeight: 600,
            }}
            title="归档扫描（无需 LabRAD，推荐）"
          >归档</button>
          <button
            data-testid="qm-dv-source-online"
            onClick={() => setSource("online")}
            style={{
              padding: "0.1rem 0.35rem", background: source === "online" ? "#1d4ed8" : "#1e293b",
              border: "1px solid #334155", borderRadius: "0.2rem",
              color: source === "online" ? "#fff" : "#94a3b8",
              cursor: "pointer", fontSize: "0.6rem", fontWeight: 600,
            }}
            title="在线会话（LabRAD 活体，恢复后可选）"
          >在线会话</button>
          {offlineMode && selectedDs && (
            <button
              onClick={() => {
                // Dispatch event to open variant generator in parent
                window.dispatchEvent(new CustomEvent("dataset:open-variant-generator", {
                  detail: {
                    dataset_id: selectedDs.id,
                    name: selectedDs.name,
                    qubit: selectedDs.qubit,
                    experiment_type: selectedDs.experiment_type,
                  }
                }));
              }}
              style={{
                padding: "0.1rem 0.4rem",
                background: "#6366f1",
                border: "none",
                borderRadius: "0.2rem",
                color: "#fff",
                cursor: "pointer",
                fontSize: "0.6rem",
                fontWeight: 600,
              }}
              title="Generate variant"
            >
              🔬
            </button>
          )}
          <span
            onClick={refresh}
            style={{ color: "#38bdf8", cursor: "pointer", fontWeight: 400 }}
            title="Refresh"
          >↻</span>
        </div>
      </div>

      {/* Offline mode qubit selector */}
      {offlineMode && (
        <div style={{ padding: "0.3rem 0.5rem", borderBottom: "1px solid #1e293b" }}>
          <select
            value={offlineSelectedQubit}
            onChange={(e) => setOfflineSelectedQubit(e.target.value)}
            style={{
              width: "100%",
              padding: "0.2rem 0.3rem",
              background: "#1e293b",
              border: "1px solid #334155",
              borderRadius: "0.2rem",
              color: "#e2e8f0",
              fontSize: "0.65rem",
              fontFamily: "monospace",
              boxSizing: "border-box",
            }}
          >
            {offlineQubits.map(q => (
              <option key={q} value={q}>{q}</option>
            ))}
          </select>
        </div>
      )}

      {/* Archive source: user → sample → session selectors */}
      {!offlineMode && source === "archive" && (
        <div style={{ padding: "0.3rem 0.5rem 0", borderBottom: "1px solid #1e293b" }}>
          <select
            data-testid="qm-dv-user"
            value={archiveUser}
            onChange={(e) => setArchiveUser(e.target.value)}
            style={DV_SELECT_STYLE}
            title="数据根用户"
          >
            <option value="">— 用户 —</option>
            {archiveUsers.map((u) => (<option key={u} value={u}>{u}</option>))}
          </select>
          <select
            data-testid="qm-dv-sample"
            value={archiveSample}
            onChange={(e) => setArchiveSample(e.target.value)}
            style={DV_SELECT_STYLE}
            title="sample"
          >
            <option value="">— sample —</option>
            {archiveSamples.map((s) => (<option key={s} value={s}>{s}</option>))}
          </select>
          <select
            data-testid="qm-dv-session"
            value={archiveSessionPath}
            onChange={(e) => setArchiveSessionPath(e.target.value)}
            style={{ ...DV_SELECT_STYLE, marginBottom: "0.3rem" }}
            title="session / group"
          >
            <option value="">— session —</option>
            {archiveSessions.map((s) => (
              <option key={s.path} value={s.path}>{s.label} ({s.count})</option>
            ))}
          </select>
        </div>
      )}

      {/* Session path (online session mode only; archive shows selected path below selectors) */}
      {!offlineMode && (
        <div style={{
          padding: "0.2rem 0.75rem",
          borderBottom: "1px solid #1e293b",
          fontSize: "0.6rem",
          color: "#64748b",
          fontFamily: "monospace",
          background: "#0f172a",
        }}>
          📍 {source === "archive" ? (archiveSessionPath || sessionPath) : sessionPath}
          <span data-dv-count style={{ marginLeft: "0.5rem", color: "#38bdf8" }}>
            {displayDatasets.length} 条{!offlineMode && source === "online" && onlineSource && ` · ${onlineSource}`}
          </span>
          {!offlineMode && source === "online" && (
            <button
              data-testid="qm-dv-back-archive"
              onClick={() => setSource("archive")}
              style={{
                float: "right", padding: "0 0.35rem", background: "#1e293b",
                border: "1px solid #334155", borderRadius: "0.2rem",
                color: "#93c5fd", cursor: "pointer", fontSize: "0.6rem",
              }}
              title="回到归档数据源"
            >← 回到归档</button>
          )}
        </div>
      )}

      {/* Filter input */}
      <div style={{
        padding: "0.3rem 0.5rem",
        borderBottom: "1px solid #1e293b",
      }}>
        <input
          type="text"
          value={filter}
          onChange={(e) => { setFilter(e.target.value); setPage(1); }}
          placeholder="🔍 Filter..."
          style={{
            width: "100%",
            padding: "0.2rem 0.3rem",
            background: "#1e293b",
            border: "1px solid #334155",
            borderRadius: "0.2rem",
            color: "#e2e8f0",
            fontSize: "0.65rem",
            fontFamily: "monospace",
            boxSizing: "border-box",
          }}
        />
      </div>

      {/* Error message — 在线源如实展示 sessions/datasets 的 error 信封 */}
      {error && (
        <div data-dv-error style={{
          margin: "0.3rem",
          padding: "0.3rem",
          background: !labradAvailable ? "#422006" : "#451a1a",
          border: `1px solid ${!labradAvailable ? "#f59e0b" : "#ef4444"}`,
          borderRadius: "0.2rem",
          fontSize: "0.6rem",
          color: labradAvailable ? "#f87171" : "#fbbf24",
          textAlign: "center",
        }}>
          {!labradAvailable ? "⚠️ 请先启动测控服务" : error}
          {source === "online" && (onlineSessionsError || labradAvailable === false) && (
            <button
              data-testid="qm-dv-back-archive"
              onClick={() => setSource("archive")}
              style={{
                display: "block", margin: "0.35rem auto 0", padding: "0.15rem 0.5rem",
                background: "#1d4ed8", border: "none", borderRadius: "0.2rem",
                color: "#fff", cursor: "pointer", fontSize: "0.6rem",
              }}
            >← 回到归档</button>
          )}
        </div>
      )}

      {/* Dataset list */}
      <div style={{ flex: 1, overflow: "auto", minHeight: "80px" }}>
        {isLoading && (
          <div style={{ padding: "0.5rem", color: "#334569", fontSize: "0.7rem", textAlign: "center" }}>
            Loading...
          </div>
        )}
        {!isLoading && !error && paginatedDatasets.map((ds) => (
          <div
            key={ds.id}
            data-dv-row
            data-dv-path={ds.path || ""}
            onClick={() => {
              // In offline mode: select/deselect (like online mode)
              // User can then click 🔬 button to open variant generator
              setSelectedDs(selectedDs?.id === ds.id ? null : ds);
            }}
            style={{
              padding: "0.25rem 0.75rem",
              borderBottom: "1px solid #1e293b",
              cursor: "pointer",
              background: selectedDs?.id === ds.id ? "#1e3a5f" : "transparent",
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
            }}
          >
            {offlineMode && (
              <span style={{
                fontSize: "0.5rem",
                color: plottingDsId === ds.id ? "#38bdf8" : "#64748b",
                width: "12px",
              }}>
                {plottingDsId === ds.id ? "⏳" : "📊"}
              </span>
            )}
            <div style={{
              fontFamily: "monospace",
              fontSize: "0.65rem",
              color: selectedDs?.id === ds.id ? "#38bdf8" : "#94a3b8",
              flex: 1,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}>
              {ds.name}
            </div>
            {source === "archive" && !offlineMode && (
              <span style={{ fontSize: "0.5rem", color: "#64748b", whiteSpace: "nowrap" }}>
                {ds.file_size ? `${(ds.file_size / 1024).toFixed(0)}K` : ""}
                {ds.date ? ` · ${ds.date}` : ""}
              </span>
            )}
            {offlineMode && ds.qubit && (
              <span style={{
                fontSize: "0.55rem",
                color: "#64748b",
                background: "#1e293b",
                padding: "0.1rem 0.3rem",
                borderRadius: "0.2rem",
              }}>
                {ds.qubit}
              </span>
            )}
            {/* 出图按钮：在线/离线两种来源都可用，点一下就显示这次实验的图 */}
            <button
              onClick={(e) => {
                e.stopPropagation();
                void handlePlotDataset(ds);
              }}
              disabled={plottingDsId === ds.id}
              style={{
                background: "transparent",
                border: "1px solid #334155",
                borderRadius: "0.2rem",
                color: plottingDsId === ds.id ? "#334155" : "#94a3b8",
                cursor: plottingDsId === ds.id ? "not-allowed" : "pointer",
                padding: "0.1rem 0.3rem",
                fontSize: "0.6rem",
              }}
              title="显示这次实验的图"
            >
              {plottingDsId === ds.id ? "⏳" : "📈"}
            </button>
          </div>
        ))}
        {!isLoading && !error && filteredDatasets.length === 0 && (
          <div style={{ padding: "0.5rem", color: "#334569", fontSize: "0.7rem", textAlign: "center" }}>
            {offlineMode ? "No offline datasets" : "No datasets found"}
          </div>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div style={{
          padding: "0.25rem 0.5rem",
          borderTop: "1px solid #1e293b",
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          gap: "0.15rem",
          background: "#0f172a",
        }}>
          <button
            onClick={() => setPage(p => Math.max(1, p - 1))}
            disabled={page === 1}
            style={{
              padding: "0.1rem 0.3rem",
              borderRadius: "0.15rem",
              border: "1px solid #334155",
              background: page === 1 ? "#1e293b" : "#0f172a",
              color: page === 1 ? "#475569" : "#94a3b8",
              cursor: page === 1 ? "not-allowed" : "pointer",
              fontSize: "0.6rem",
            }}
          >
            ‹
          </button>
          <span style={{ fontSize: "0.6rem", color: "#64748b", padding: "0 0.25rem" }}>
            {page}/{totalPages}
          </span>
          <button
            onClick={() => setPage(p => Math.min(totalPages, p + 1))}
            disabled={page === totalPages}
            style={{
              padding: "0.1rem 0.3rem",
              borderRadius: "0.15rem",
              border: "1px solid #334155",
              background: page === totalPages ? "#1e293b" : "#0f172a",
              color: page === totalPages ? "#475569" : "#94a3b8",
              cursor: page === totalPages ? "not-allowed" : "pointer",
              fontSize: "0.6rem",
            }}
          >
            ›
          </button>
        </div>
      )}
    </div>
  );
}

// ── QubitCard Component ───────────────────────────────────────────────────────

interface QubitCardProps {
  selectedQubit: string;
  onSelectQubit: (q: string) => void;
  qubits: string[];
  onLoadQubits: () => void;
}

function QubitCard({ selectedQubit, onSelectQubit, qubits, onLoadQubits }: QubitCardProps) {
  const [filter, setFilter] = useState("");
  const filteredQubits = qubits.filter(q => q.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div style={{
      border: "1px solid #1e293b",
      borderRadius: "0.5rem",
      background: "#0a0f1a",
      overflow: "hidden",
    }}>
      <div style={{
        padding: "0.4rem 0.75rem",
        fontSize: "0.65rem",
        fontWeight: 600,
        color: "#475569",
        letterSpacing: "0.1em",
        borderBottom: "1px solid #1e293b",
        background: "#0f172a",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
      }}>
        <span>🔧 QUBIT</span>
        <button
          onClick={onLoadQubits}
          style={{
            padding: "0.1rem 0.25rem",
            background: "transparent",
            border: "1px solid #334155",
            borderRadius: "0.2rem",
            color: "#64748b",
            cursor: "pointer",
            fontSize: "0.55rem",
          }}
        >
          ↻
        </button>
      </div>

      {/* Selected qubit display */}
      <div style={{
        padding: "0.25rem 0.5rem",
        borderBottom: "1px solid #1e293b",
        background: selectedQubit ? "#1e3a5f" : "#1e293b",
        border: "1px solid",
        borderColor: selectedQubit ? "#38bdf8" : "#334155",
        borderRadius: "0.25rem",
        margin: "0.4rem",
        fontFamily: "monospace",
        fontSize: "0.7rem",
        color: selectedQubit ? "#38bdf8" : "#64748b",
        textAlign: "center",
      }}>
        {selectedQubit || "Select qubit"}
      </div>

      {/* Filter input */}
      <div style={{ padding: "0.3rem 0.5rem", borderBottom: "1px solid #1e293b" }}>
        <input
          type="text"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="🔍 Search..."
          style={{
            width: "100%",
            padding: "0.2rem 0.3rem",
            background: "#1e293b",
            border: "1px solid #334155",
            borderRadius: "0.2rem",
            color: "#e2e8f0",
            fontSize: "0.65rem",
            fontFamily: "monospace",
            boxSizing: "border-box",
          }}
        />
      </div>

      {/* Qubit list */}
      <div style={{ maxHeight: "100px", overflow: "auto" }}>
        {filteredQubits.length === 0 && filter && (
          <div style={{ padding: "0.25rem", color: "#475569", fontSize: "0.65rem", textAlign: "center" }}>
            No match
          </div>
        )}
        {filteredQubits.map((q) => (
          <div
            key={q}
            onClick={() => onSelectQubit(q)}
            style={{
              padding: "0.2rem 0.5rem",
              borderBottom: "1px solid #1e293b",
              cursor: "pointer",
              background: selectedQubit === q ? "#1e3a5f" : "transparent",
            }}
          >
            <span style={{
              fontFamily: "monospace",
              fontSize: "0.65rem",
              color: selectedQubit === q ? "#38bdf8" : "#94a3b8",
            }}>
              {q}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── JobsPanel Main Component ──────────────────────────────────────────────────

interface JobsPanelProps {
  selectedQubit: string;
  onSelectQubit: (q: string) => void;
  qubits: string[];
  onLoadQubits: () => void;
}

export default function JobsPanel({ selectedQubit, onSelectQubit, qubits, onLoadQubits }: JobsPanelProps) {
  const [refreshTrigger, setRefreshTrigger] = useState(0);

  const handleRefresh = () => {
    setRefreshTrigger(t => t + 1);
  };

  return (
    <div style={{
      display: "flex",
      flexDirection: "column",
      gap: "0.5rem",
      flex: 1,
      minHeight: 0,
      overflow: "auto",
    }}>
      {/* Running Jobs Card */}
      <RunningJobsCard refreshTrigger={refreshTrigger} />

      {/* DataVault Card */}
      <DataVaultCard refreshTrigger={refreshTrigger} />

      {/* Qubit Card */}
      <QubitCard
        selectedQubit={selectedQubit}
        onSelectQubit={onSelectQubit}
        qubits={qubits}
        onLoadQubits={onLoadQubits}
      />
    </div>
  );
}
