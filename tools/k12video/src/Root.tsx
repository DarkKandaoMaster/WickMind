// 每条微视频一个 Composition（id = 视频 id = 成片文件名）。新加一条：在 src/<id>/ 写好 Video.tsx，在 REGISTRY 里登记。
import "./base/fonts";
import React from "react";
import { Composition } from "remotion";
import { VIDEO } from "./base/theme";
import { REGISTRY } from "./registry";

const V = { fps: VIDEO.fps, width: VIDEO.width, height: VIDEO.height };

export const RemotionRoot: React.FC = () => (
  <>
    {REGISTRY.map((r) => (
      <Composition key={r.id} id={r.id} component={r.component} durationInFrames={r.total} {...V} />
    ))}
  </>
);
