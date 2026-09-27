import "./fonts";
import React from "react";
import { Composition, Folder } from "remotion";
import { MAIN_DURATION, Main, SCENES } from "./Main";
import { VIDEO } from "./theme";

// 主 Composition "WickMind" = 正片；Folder "Scenes" 里每个场景一个 Composition，便于单独预览 / 渲染。
export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="WickMind"
        component={Main}
        durationInFrames={Math.max(1, MAIN_DURATION)}
        fps={VIDEO.fps}
        width={VIDEO.width}
        height={VIDEO.height}
      />
      <Folder name="Scenes">
        {SCENES.map((s) => (
          <Composition
            key={s.id}
            id={s.id}
            component={s.component}
            durationInFrames={s.durationInFrames}
            fps={VIDEO.fps}
            width={VIDEO.width}
            height={VIDEO.height}
          />
        ))}
      </Folder>
    </>
  );
};
