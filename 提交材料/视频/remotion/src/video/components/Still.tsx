// 底片截帧缩略图：public/stills/<秒>.png（node scripts/stills.mjs 生成，整帧 1920×1080），
// 按 crop（底片像素）裁出一块，缩放到给定宽度。用于动画镜头里的"真实产物"小图（s04 / s17 / s19）。
import React from "react";
import { Img, staticFile } from "remotion";

export interface Crop {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** 右侧纸面上半部（标题 + 主要内容），约 16:10 */
export const PAPER_CROP: Crop = { x: 967, y: 130, w: 913, h: 570 };

/** 各截帧的常用裁切框 */
export const STILL_CROPS: Record<string, Crop> = {
  // s04 / s17：右侧纸面
  "95": PAPER_CROP, // 动画《认图与猜测》
  "172": { x: 967, y: 160, w: 913, h: 570 }, // 练习《AI本领挑战》5/6
  "352": PAPER_CROP, // 编程《计算加权求和》
  "261": PAPER_CROP, // 绘本《图片侦探》第 1 页
  "398": PAPER_CROP, // 课件《神经网络怎么工作》
  // s19：4:3 小图
  "29": { x: 352, y: 150, w: 576, h: 432 }, // 学：1.3 节讲解（对话栏）
  "128": { x: 990, y: 160, w: 872, h: 654 }, // 练：练习题
  "172s": { x: 990, y: 240, w: 872, h: 654 }, // 测：成绩单 5/6
  "181": { x: 360, y: 560, w: 540, h: 405 }, // 评：掌握度卡 8% → 68%
  "190": { x: 1478, y: 160, w: 392, h: 294 }, // 荐：小灯的建议
};

export interface StillProps {
  /** 截帧秒数（文件名） */
  t: number;
  crop: Crop;
  /** 输出宽度（px），高度按裁切框比例 */
  width: number;
  style?: React.CSSProperties;
}

export const Still: React.FC<StillProps> = ({ t, crop, width, style }) => {
  const k = width / crop.w;
  return (
    <div style={{ position: "relative", width, height: crop.h * k, overflow: "hidden", ...style }}>
      <Img
        src={staticFile(`stills/${t}.png`)}
        style={{
          position: "absolute",
          left: -crop.x * k,
          top: -crop.y * k,
          width: 1920 * k,
          height: 1080 * k,
          maxWidth: "none",
        }}
      />
    </div>
  );
};
