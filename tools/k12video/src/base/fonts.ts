// 字体从 public/fonts 加载（Noto Sans SC 可变字体，OFL；不入 git，见 README「准备」）。
// loadFont 内部会 delayRender，字体没载完不会截帧。不拉任何网络字体。
import { loadFont } from "@remotion/fonts";
import { staticFile } from "remotion";

let loaded: Promise<unknown> | null = null;

export const loadVideoFonts = (): Promise<unknown> => {
  if (!loaded) {
    loaded = loadFont({ family: "WM Sans", url: staticFile("fonts/NotoSansSC-VF.ttf"), weight: "100 900", format: "truetype" });
  }
  return loaded;
};

loadVideoFonts();
