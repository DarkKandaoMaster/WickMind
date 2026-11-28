// 彩纸（原型同款）：全屏 canvas，140 片，约 2.6 s 落完自己清掉；系统开了"减少动态效果"时不放。

const COLORS = ["#FF7A6B", "#FFB443", "#5CC46B", "#4FB3FF", "#B36BFF"];

export function confetti(colors: string[] = COLORS) {
  if (typeof window === "undefined") return;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const c = document.createElement("canvas");
  c.className = "g-confetti";
  c.width = window.innerWidth;
  c.height = window.innerHeight;
  document.body.appendChild(c);
  const x = c.getContext("2d");
  if (!x) {
    c.remove();
    return;
  }
  const W = window.innerWidth;
  const H = window.innerHeight;
  const ps = Array.from({ length: 140 }, () => ({
    x: W / 2 + (Math.random() - 0.5) * 200,
    y: H * 0.35,
    vx: (Math.random() - 0.5) * 14,
    vy: -Math.random() * 14 - 4,
    r: Math.random() * 8 + 5,
    c: colors[(Math.random() * colors.length) | 0],
    a: Math.random() * 6,
    s: (Math.random() - 0.5) * 0.3,
  }));
  let t = 0;
  const frame = () => {
    x.clearRect(0, 0, c.width, c.height);
    for (const p of ps) {
      p.vy += 0.35;
      p.x += p.vx;
      p.y += p.vy;
      p.a += p.s;
      x.save();
      x.translate(p.x, p.y);
      x.rotate(p.a);
      x.fillStyle = p.c;
      x.fillRect(-p.r / 2, -p.r / 4, p.r, p.r / 2);
      x.restore();
    }
    if (++t < 160) requestAnimationFrame(frame);
    else c.remove();
  };
  requestAnimationFrame(frame);
}
