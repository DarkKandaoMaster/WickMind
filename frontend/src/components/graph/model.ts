// 知识图谱数据的整理：把 /api/learner/graph 的回包变成页面好用的形状，兼容字段缺省。
// - 节点：契约字段之外，后端还会带 number（节号）/ optional（选学），这里当可选读。
// - interests.topics / modalities：契约写的是 string[]，后端实际给 {id, title|label, count}[]，两种都认。
// - status 只认 mastered / learning，其余一律当 new；mastery 夹到 0～1。

import type { GraphNode, LearnerGraph } from "@/lib/api";
import { MODALITY_META } from "@/lib/theme";

export type NodeStatus = "mastered" | "learning" | "new";

export interface GNode extends GraphNode {
  status: NodeStatus;
  /** 节号（"5.5" / "2.3"），没有为空串 */
  number: string;
  optional: boolean;
  /** 模块短名（去掉"第 x 章 / 单元"前缀） */
  moduleShort: string;
}

export interface GraphData {
  nodes: GNode[];
  byId: Map<string, GNode>;
  edges: { from: string; to: string }[];
  path: string[];
  reasons: Record<string, string>;
  /** 有没有任何节点在当前教材里（没有就不提供"只看本册"） */
  hasTextbook: boolean;
  interests: { topics: { id: string | null; label: string }[]; modalities: string[] };
}

export const STATUS_LABEL: Record<NodeStatus, string> = { mastered: "已掌握", learning: "学习中", new: "未开始" };

function moduleShortName(title: string): string {
  const t = (title || "").replace(/^第\s*[0-9一二三四五六七八九十百]+\s*[章单元部分篇]\s*/, "").trim();
  return t || title || "";
}

function asNumber(v: unknown): number {
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : 0;
}

export function normalizeGraph(raw: LearnerGraph): GraphData {
  const nodes: GNode[] = (raw.nodes ?? []).map((n) => {
    const extra = n as GraphNode & { number?: unknown; optional?: unknown };
    const status: NodeStatus = n.status === "mastered" || n.status === "learning" ? n.status : "new";
    return {
      ...n,
      title: n.title || n.id,
      module: n.module || "",
      module_title: n.module_title || "",
      mastery: asNumber(n.mastery),
      status,
      in_textbook: !!n.in_textbook,
      number: typeof extra.number === "string" ? extra.number : "",
      optional: extra.optional === true,
      moduleShort: moduleShortName(n.module_title || n.module || ""),
    };
  });
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const edges = (raw.edges ?? []).filter((e) => byId.has(e.from) && byId.has(e.to) && e.from !== e.to);
  const path = (raw.path ?? []).filter((id) => byId.has(id));

  const rawInt = (raw.interests ?? {}) as { topics?: unknown[]; modalities?: unknown[] };
  const topics = (rawInt.topics ?? [])
    .map((x) => {
      if (typeof x === "string") return { id: byId.has(x) ? x : null, label: byId.get(x)?.title ?? x };
      const o = (x ?? {}) as { id?: unknown; title?: unknown; label?: unknown };
      const id = typeof o.id === "string" ? o.id : null;
      const label = (typeof o.title === "string" && o.title) || (typeof o.label === "string" && o.label) || (id ? byId.get(id)?.title : "") || id || "";
      return { id: id && byId.has(id) ? id : null, label };
    })
    .filter((x) => x.label);
  const metaLabel = (k: string) => (MODALITY_META as Record<string, { label: string } | undefined>)[k]?.label ?? k;
  const modalities = (rawInt.modalities ?? [])
    .map((x) => {
      if (typeof x === "string") return metaLabel(x);
      const o = (x ?? {}) as { id?: unknown; label?: unknown };
      if (typeof o.label === "string" && o.label) return o.label;
      return typeof o.id === "string" ? metaLabel(o.id) : "";
    })
    .filter(Boolean);

  return {
    nodes,
    byId,
    edges,
    path,
    reasons: raw.reasons ?? {},
    hasTextbook: nodes.some((n) => n.in_textbook),
    interests: { topics, modalities: [...new Set(modalities)] },
  };
}

/** 节点的直接先修 / 后继（按原始边，不受"只看本册"影响） */
export function neighbors(data: GraphData, id: string): { prereqs: GNode[]; next: GNode[] } {
  const prereqs = data.edges.filter((e) => e.to === id).map((e) => data.byId.get(e.from)!);
  const next = data.edges.filter((e) => e.from === id).map((e) => data.byId.get(e.to)!);
  return { prereqs, next };
}

/** 节点的完整标签："5.5 遍历二叉树" */
export function nodeLabel(n: Pick<GNode, "number" | "title">): string {
  return n.number ? `${n.number} ${n.title}` : n.title;
}
