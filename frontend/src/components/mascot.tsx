// 吉祥物「小灯」：纯 SVG，火苗暖光 + 墨色底座。四种状态（动画在 globals.css 的 .mascot--* 里，尊重"减少动态效果"）：
//   idle      默认：圆眼睛 + 微笑，静止
//   thinking  思考中：眼睛看向右上、嘴抿成一条线，火苗微晃，右上三个思考点依次闪
//   cheer     答对鼓励：眯眼笑 + 张嘴笑，整盏灯小跳
//   listening 等你说话：眼睛睁圆、小圆嘴，外圈琥珀光晕脉冲
//   speaking  正在说话（实时通话里小灯出声时）：圆眼睛 + 一张一合的小嘴
// 浅底上底座墨色；放在墨色底上（小灯卡片、登录页品牌区）设 onDark，底座换成白 / 浅灰。
// 尺寸约定：18～22 顶栏 / 卡片标题，20 浮窗头，40～64 首页 / 空态，96 以上登录页。
// 光晕与思考点画在 64×64 视框外一点（overflow visible），放进紧凑布局时注意留白。

import { cn } from "@/lib/utils";

const FLAME = "#F5AE39";
const INNER = "#FFE196";
const FACE = "#392A1E";

export type MascotState = "idle" | "thinking" | "cheer" | "listening" | "speaking";

interface Props {
  size?: number;
  /** 表情与动画（默认 idle） */
  state?: MascotState;
  /** 放在墨色底上（小灯卡片）：底座用白 / 浅灰 */
  onDark?: boolean;
  /** 装饰用（旁边已经写了"小灯"）时设 true，读屏跳过 */
  decorative?: boolean;
  className?: string;
}

const STATE_LABEL: Record<MascotState, string> = {
  idle: "小灯",
  thinking: "小灯正在思考",
  cheer: "小灯在为你鼓掌",
  listening: "小灯在等你说话",
  speaking: "小灯正在说话",
};

export function Mascot({ size = 22, state = "idle", onDark = false, decorative = true, className }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      overflow="visible"
      className={cn("mascot shrink-0", `mascot--${state}`, className)}
      {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": STATE_LABEL[state] })}
    >
      {state === "listening" && (
        <>
          <circle className="mascot-halo" cx="32" cy="36" r="27" fill="none" stroke={FLAME} strokeWidth="2" />
          <circle className="mascot-halo" cx="32" cy="36" r="27" fill="none" stroke={FLAME} strokeWidth="2" />
        </>
      )}
      <g className="mascot-body">
        <g className="mascot-flame">
          <path d="M32 6C43 19 50 27 50 38a18 18 0 0 1-36 0C14 27 21 19 32 6Z" fill={FLAME} />
          <path d="M32 18c6 8 10 13 10 20a10 10 0 0 1-20 0c0-7 4-12 10-20Z" fill={INNER} />
          <Face state={state} />
        </g>
        <rect x="25" y="53" width="14" height="5" rx="2.5" fill={onDark ? "#FFFFFF" : "#16213B"} />
        <rect x="20" y="57" width="24" height="4" rx="2" fill={onDark ? "#C9D1E0" : "#3B4760"} />
      </g>
      {state === "thinking" && (
        <g className="mascot-dots" fill={onDark ? "#C9D1E0" : "#5A6478"}>
          <circle cx="51" cy="15" r="1.8" />
          <circle cx="56.5" cy="9.5" r="2.3" />
          <circle cx="62.5" cy="3.5" r="2.8" />
        </g>
      )}
    </svg>
  );
}

function Face({ state }: { state: MascotState }) {
  switch (state) {
    case "thinking":
      return (
        <>
          <circle cx="27.5" cy="35" r="2.3" fill={FACE} />
          <circle cx="40" cy="35" r="2.3" fill={FACE} />
          <path d="M28.5 44.5h7" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
        </>
      );
    case "cheer":
      return (
        <>
          <path d="M22.5 38q3-4.5 6 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
          <path d="M35.5 38q3-4.5 6 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
          <path d="M25.5 42.5q6.5 7.5 13 0Z" fill={FACE} />
        </>
      );
    case "listening":
      return (
        <>
          <circle cx="25.5" cy="36.5" r="2.9" fill={FACE} />
          <circle cx="38.5" cy="36.5" r="2.9" fill={FACE} />
          <circle cx="24.5" cy="35.5" r="0.9" fill="#FFFFFF" />
          <circle cx="37.5" cy="35.5" r="0.9" fill="#FFFFFF" />
          <ellipse cx="32" cy="44.5" rx="2.4" ry="2.1" fill={FACE} />
        </>
      );
    case "speaking":
      return (
        <>
          <circle cx="25.5" cy="36.5" r="2.6" fill={FACE} />
          <circle cx="38.5" cy="36.5" r="2.6" fill={FACE} />
          <ellipse className="mascot-mouth" cx="32" cy="44.5" rx="3.6" ry="2.6" fill={FACE} />
        </>
      );
    default:
      return (
        <>
          <circle cx="25.5" cy="37" r="2.5" fill={FACE} />
          <circle cx="38.5" cy="37" r="2.5" fill={FACE} />
          <path d="M26 43q6 5 12 0" stroke={FACE} strokeWidth="2.4" fill="none" strokeLinecap="round" />
        </>
      );
  }
}
