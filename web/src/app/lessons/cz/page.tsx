import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "CZ 门交互实验课 · qmclaw",
  description:
    "CZ 门交互实验课单页讲义：从两比特耦合、条件相位到 CZ 门校准的交互式教学演示。",
};

/**
 * CZ 门交互讲义承载页。
 *
 * 讲义本身是一份自包含的单页 HTML（CSS/JS 全内联），原样放在
 * `web/public/lessons/cz-workshop.html`，这里只用一个 iframe 把它铺满视口，
 * 不做任何拆分或改写 —— 讲义里的 `sq.` / `acz.` 代码块仅是教学演示，
 * 不接本仓执行层。
 */
export default function CzWorkshopLessonPage() {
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
          CZ 门交互实验课（静态讲义，仅演示）
        </span>
      </div>
      <iframe
        src="/lessons/cz-workshop.html"
        title="CZ 门交互实验课"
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
