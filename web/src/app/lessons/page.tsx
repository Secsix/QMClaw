import type { Metadata } from "next";
import Link from "next/link";
import styles from "./lessons.module.css";

export const metadata: Metadata = {
  title: "教程 · qmclaw",
  description:
    "QMClaw 测控与标定的交互讲义索引：单比特调控交互讲义、CZ 门交互实验课等离线交互演示，纯前端教学，不接执行层。",
};

type LessonStatus = "open" | "coming";

interface LessonEntry {
  /** URL 段，同时是 key：/lessons/<slug> */
  slug: string;
  title: string;
  /** 一句话简介 */
  blurb: string;
  /** 涉及主题标签 */
  tags: string[];
  /** 承载页路由；status="coming" 时留空 */
  href?: string;
  /** open：可进入；coming：占位，尚未收编 */
  status: LessonStatus;
}

/**
 * 讲义清单：**加新讲义只需往这个数组里加一项**。
 *
 * 顺序即展示顺序。status 为 "coming" 的条目渲染成不可点占位卡片，
 * 等讲义 HTML 真的挂进 `web/public/lessons/` 并建好承载页后再改成 "open"。
 */
const LESSONS: LessonEntry[] = [
  {
    slug: "cz",
    title: "CZ 门交互实验课",
    blurb:
      "从两比特耦合、条件相位到 CZ echo，再到 XEB / 联合 Ramsey 的验收路径，逐步演示 CZ 门怎么调出来。",
    tags: ["双比特", "CZ 门", "布居交换", "CZ echo", "XEB 验收"],
    href: "/lessons/cz",
    status: "open",
  },
  {
    slug: "qubit",
    title: "单比特调控交互讲义",
    blurb:
      "一个比特怎么算「读得清、翻得动」：S21 找腔、f10 取突变点、π 幅度取峰值，再到读出频率、重复 m 次、两通道同步、T1/T2 与 XEB 验收，14 章一路走到收工检查单。",
    tags: [
      "单比特",
      "S21 找腔",
      "f10",
      "π 幅度",
      "读出对比度",
      "T1 / T2",
      "XEB 验收",
    ],
    href: "/lessons/qubit",
    status: "open",
  },
];

export default function LessonsIndexPage() {
  return (
    <div className={styles.page}>
      <div className={styles.topbar}>
        <Link href="/" className={styles.backLink}>
          ← 返回工作台
        </Link>
        <span className={styles.topbarNote}>教程索引</span>
      </div>

      <main className={styles.main}>
        <p className={styles.kicker}>qmclaw / lessons</p>
        <h1 className={styles.title}>教程</h1>
        <p className={styles.subtitle}>
          测控与标定的交互讲义：把一条实验主线拆成能点、能拖、能看波形的小节，
          在浏览器里先建立直觉，再回控制台跑真流程。
        </p>
        <p className={styles.notice}>
          这些讲义是<strong>离线交互演示</strong>，纯前端跑在浏览器里，<strong>不接本仓执行层</strong>：
          页面里的 <code>sq.</code> / <code>acz.</code> 代码块只是教学示例，不会调用{" "}
          <code>quantum_service</code>，也不会下发任何真机指令。要真跑实验请走 QWF + 写闸门。
        </p>

        <div className={styles.grid}>
          {LESSONS.map((lesson) => {
            const open = lesson.status === "open" && lesson.href;
            return (
              <article
                key={lesson.slug}
                className={open ? styles.card : `${styles.card} ${styles.cardComing}`}
                data-testid={`lesson-card-${lesson.slug}`}
                data-lesson-status={lesson.status}
              >
                <div className={styles.cardHead}>
                  <h2 className={styles.cardTitle}>{lesson.title}</h2>
                  <span className={open ? styles.statusOpen : styles.statusComing}>
                    {open ? "可进入" : "整理中"}
                  </span>
                </div>
                <p className={styles.cardBlurb}>{lesson.blurb}</p>
                <ul className={styles.tags}>
                  {lesson.tags.map((tag) => (
                    <li key={tag} className={styles.tag}>
                      {tag}
                    </li>
                  ))}
                </ul>
                {open ? (
                  <Link href={lesson.href as string} className={styles.enter}>
                    进入讲义 →
                  </Link>
                ) : (
                  <span className={styles.disabled} aria-disabled="true">
                    即将上线
                  </span>
                )}
              </article>
            );
          })}
        </div>

        <p className={styles.foot}>
          加新讲义：把 HTML 放进 <code>web/public/lessons/</code>，在{" "}
          <code>web/src/app/lessons/&lt;slug&gt;/page.tsx</code> 建承载页，然后在本页{" "}
          <code>LESSONS</code> 数组里加一项并把 status 改成 <code>open</code>。
        </p>
      </main>
    </div>
  );
}
