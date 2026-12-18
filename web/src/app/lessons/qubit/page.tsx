import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "单比特调控交互讲义 · qmclaw",
  description:
    "单比特标定全流程交互讲义：从 S21 找腔、f10 与 π 幅度，到读出频率、误差与重复次数，再到 T1/T2 与 XEB 验收的离线教学演示。",
};

/**
 * 单比特调控讲义承载页（结构与 CZ 承载页 `lessons/cz/page.tsx` 一致）。
 *
 * 讲义本身是一份自包含的单页 HTML（CSS/JS 全内联、零 CDN、零后端调用），
 * 放在 `web/public/lessons/qubit-calibration.html`，这里只用一个 iframe 把它铺满视口，
 * 不做任何拆分或改写 —— 讲义是离线交互演示，不接本仓执行层。
 */
export default function QubitCalibrationLessonPage() {
  return (
    <div
      style={{
        height: "100vh",
        display: "flex",
        flexDirection: "column",
        background: "var(--qm-bg, #0f172a)",
      }}
    >
      <div
        style={{
          flex: "0 0 auto",
          display: "flex",
          alignItems: "center",
          gap: "0.75rem",
          padding: "0.4rem 0.9rem",
          borderBottom: "1px solid var(--qm-border, #334155)",
          background: "var(--qm-panel, #1e293b)",
          fontFamily:
            'system-ui, -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif',
          fontSize: "0.8rem",
        }}
      >
        <Link
          href="/lessons"
          style={{
            color: "var(--qm-text-dim, #94a3b8)",
            textDecoration: "none",
            whiteSpace: "nowrap",
          }}
        >
          ← 教程列表
        </Link>
        <Link
          href="/"
          style={{
            color: "var(--qm-accent, #38bdf8)",
            textDecoration: "none",
            whiteSpace: "nowrap",
          }}
        >
          ← 返回工作台
        </Link>
        <span
          style={{
            color: "var(--qm-text-mute, #64748b)",
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          单比特调控交互讲义（静态讲义，仅演示）
        </span>
      </div>
      <iframe
        src="/lessons/qubit-calibration.html"
        title="单比特调控交互讲义"
        data-testid="lesson-frame"
        style={{
          flex: "1 1 auto",
          width: "100%",
          minHeight: 0,
          border: 0,
          display: "block",
          background: "var(--qm-bg, #0f172a)",
        }}
      />
    </div>
  );
}
