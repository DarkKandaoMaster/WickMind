"use client";

import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
// 中文标点紧挨 `**` 时 CommonMark 的 flanking 规则会让加粗失效（如「…吗？**为什么」），这个插件按 CJK 规则放宽
import remarkCjkFriendly from "remark-cjk-friendly/parseOnly";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { PreBlock } from "./code-block";

const remarkPlugins = [remarkGfm, remarkCjkFriendly, remarkMath];
const rehypePlugins = [rehypeKatex];
// 围栏代码块交给 shiki（code-block.tsx），行内 code 仍是原生样式
const components = { pre: PreBlock };

/**
 * 模型常把公式写成独占一行的 `$$ … $$`；remark-math 6 把单行的 `$$…$$` 当行内公式（不居中、没有公式框），
 * 这里把这种行拆成三行，变成真正的块级公式。围栏代码块里的内容不动。
 */
function displayMath(md: string): string {
  if (!md.includes("$$")) return md;
  let fenced = false;
  const NL = "\n";
  return md
    .split(NL)
    .map((line) => {
      if (/^\s*(```|~~~)/.test(line)) fenced = !fenced;
      if (fenced) return line;
      const m = /^(\s*)\$\$(.+?)\$\$\s*$/.exec(line);
      return m ? [`${m[1]}$$`, `${m[1]}${m[2].trim()}`, `${m[1]}$$`].join(NL) : line;
    })
    .join(NL);
}

// 不走 HTML 注入（skipHtml），避免 <stdio.h> 之类被当标签吞掉。
export const Markdown = memo(function Markdown({ content }: { content: string }) {
  return (
    <div className="prose-chat">
      <ReactMarkdown remarkPlugins={remarkPlugins} rehypePlugins={rehypePlugins} components={components} skipHtml>
        {displayMath(content)}
      </ReactMarkdown>
    </div>
  );
});
