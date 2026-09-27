// 三种字体从 public/fonts 加载（文件从 C:\Windows\Fonts 复制，见 README）。
// loadFont 内部会 delayRender，字体没载完不会截帧，所以不会出现豆腐块或回退字体。
// 可变字重字体用一个范围声明全部字重。
import { loadFont } from "@remotion/fonts";
import { staticFile } from "remotion";

let loaded: Promise<unknown> | null = null;

export const loadVideoFonts = (): Promise<unknown> => {
  if (!loaded) {
    loaded = Promise.all([
      loadFont({ family: "WM Sans", url: staticFile("fonts/NotoSansSC-VF.ttf"), weight: "100 900", format: "truetype" }),
      loadFont({ family: "WM Serif", url: staticFile("fonts/NotoSerifSC-VF.ttf"), weight: "200 900", format: "truetype" }),
      loadFont({ family: "WM Mono", url: staticFile("fonts/consola.ttf"), weight: "400", format: "truetype" }),
      loadFont({ family: "WM Mono", url: staticFile("fonts/consolab.ttf"), weight: "700", format: "truetype" }),
    ]);
  }
  return loaded;
};

loadVideoFonts();
