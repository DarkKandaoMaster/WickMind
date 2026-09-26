"""自动录制演示视频：按 提交材料/视频/演示视频脚本.md 的流程驱动无头 Edge，CDP 录屏，ffmpeg 合成 mp4。

    python tools/record_demo.py                      # 离线 mock（自己拉起 dev-up -Mock -Fast，录完 dev-down）
    python tools/record_demo.py --backend real       # 真实后端（先 start.bat 或 dev-up；产物慢，等待上限自动放大）
    python tools/record_demo.py --backend real --reset-real   # 同上，并先备份再重置真实库各学段学习记录
    python tools/record_demo.py --backend real --no-start --keep-db --login 小明同学:demo1234 --mic-wav data/media/demo-voice/ask.wav
                                                     # 正式录制（v2 界面，步骤见 tools/README.md）
    python tools/record_demo.py --list               # 只打印步骤表
    python tools/record_demo.py --only-scene s3      # 调试：只跑某一幕（前面的幕跳过，结果不保证连贯）

产物：提交材料/视频/demo-<backend>.mp4（1920×1080 / 30 fps / H.264 yuv420p / faststart）+ 同名 .srt 字幕
（每一幕的旁白要点，时间 = 实际录制时该幕开始时刻，不烧进画面）。

做法：
- Edge `--headless=new`，CSS 视口 1536×864 × `--force-device-scale-factor=1.25` = 1920×1080 物理像素
  （按 125% 缩放录，字比 100% 的 1920 宽大，视频里好认）；
- `Page.startScreencast` 收 jpeg 帧（画面不变时浏览器不发帧），帧 + 时间戳落临时目录，
  结束后按时间戳把"每个 1/30 s 时刻最新的一帧"硬链接成恒定 30 fps 序列，再交给 ffmpeg；
- 鼠标：`Input.dispatchMouseEvent` 插值移动；无头看不到系统光标，页面里画一个跟随的小圆点
  （由脚本直接设位置，所以移到 iframe 上方也跟得上），点击时有涟漪；
- sandbox iframe（产物）跨域：新版 Edge 把它放进独立进程（OOPIF），用 `Target.setAutoAttach(flatten)`
  拿到它的 session 执行 JS 定位元素；同进程时退回 `Page.createIsolatedWorld`；
- 流程是 `STEPS` 列表里的数据，每步可带 `wait`（超时给出清楚的报错；`optional` 的步骤失败只警告）；
- 开录前在页面里用 fetch 做数据准备（PREP_JS）：可选登录 / 注册（--login），再把 p2 1.1、1.2 记成已掌握、2.2 待复习
  （SEED_PROGRESS，已有记录的节跳过），这样首页"下一节"正好是 1.3，现场上这一节。
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import queue
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import websocket  # type: ignore

ROOT = Path(__file__).resolve().parents[1]
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
_MYENV_FFMPEG = r"D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\Library\bin\ffmpeg.exe"
# 环境变量 WICKMIND_FFMPEG 可指定别的 ffmpeg（例如 winget 装的新版）
FFMPEG = os.environ.get("WICKMIND_FFMPEG") or (_MYENV_FFMPEG if os.path.exists(_MYENV_FFMPEG) else (shutil.which("ffmpeg") or "ffmpeg"))
FRONT = "http://localhost:3000"
BACK = "http://127.0.0.1:8000"
MOCK_DB = ROOT / "data" / "wickmind-mock.db"

CSS_W, CSS_H, SCALE = 1536, 864, 1.25  # → 1920×1080 物理像素
OUT_W, OUT_H, FPS = 1920, 1080, 30


# ====================================================================== 演示流程（数据）
# 目标写法：{"text": "新对话"}（可见文本，优先完全相等的按钮/链接）、{"css": "...", "has_text": "...", "nth": -1}、
#           {"xy": [x, y]}；加 "frame": True 表示在右侧工作区的产物 iframe 里找。
# wait：{"js": "主页面里的布尔表达式"} / {"text": "..."} / {"css": "..."} / {"frame_css": "..."} / {"frame_js": "..."} / {"idle": True}
# timeout 是 mock 下的秒数；real 下乘 --real-factor（或用 real_timeout 单独指定）。
# pause 可带 mock_ms：mock 下用它（例如动画草稿在 mock 里 3 s 就写完，不必停 9 s）。
# 注意 cut_demo.py 只剪 op == "wait" 的段：想在成片里保留的画面（动画草稿）用 pause，别用 wait。
COMPOSER = {"css": 'textarea[aria-label="输入消息"]'}
SEND = {"css": 'button[aria-label="发送"]'}
IDLE = {"idle": True}  # 回答流式结束（没有"停止生成"按钮；输入框或按住说话按钮在）
BUSY = {"css": 'button[aria-label="停止生成"]'}  # 开始生成（上课开场是自动发的，先等它出现再等 IDLE）
ACCOUNT = {"css": 'button[aria-haspopup="menu"]'}


def S(scene, title, narration):
    return {"op": "scene", "id": scene, "title": title, "narration": narration}


def switch_profile(name: str) -> list[dict]:
    """左下账号区 → 菜单里的学段（学段是用户属性，全局生效）。"""
    return [
        {"op": "click", "to": ACCOUNT},
        {"op": "pause", "ms": 900},
        {"op": "click", "to": {"css": '[role="menuitemradio"]', "has_text": name}},
        {"op": "pause", "ms": 1200},
    ]


def ask(text: str) -> list[dict]:
    return [
        {"op": "type", "to": COMPOSER, "text": text},
        {"op": "pause", "ms": 500},
        {"op": "click", "to": SEND},
    ]


# 动画草稿的 aria-label 是“动画草稿：<阶段>”（构思画面 → 搭画面 → 上色 → 写动作）；草稿已经没了（mock 几秒就写完）也算过了
DRAFT_PAST = "(() => { const d = document.querySelector('[aria-label^=\"动画草稿\"]'); return !d || !d.getAttribute('aria-label').endsWith('%s'); })()"
DRAFT_AT = "(() => { const d = document.querySelector('[aria-label^=\"动画草稿\"]'); return !d || d.getAttribute('aria-label').endsWith('%s'); })()"
FRAME_BTN = "[...document.querySelectorAll('button')].some(b => b.offsetWidth > 0 && /%s/.test(b.textContent))"

STEPS: list[dict] = [
    # ---------------------------------------------------------------- 0:00 首页
    S("s1", "首页", "WickMind：多模态 K12 人工智能通识课教学助手「小灯」。两种学法：想到什么随便问，或者按路线一节一节上课。"),
    {"op": "goto", "path": "/"},
    {"op": "wait", "until": {"css": 'textarea[aria-label="输入消息"]'}, "timeout": 30},
    {"op": "wait", "until": {"text": "按路线上课"}, "timeout": 20, "optional": True},
    {"op": "pause", "ms": 2000},
    {"op": "move", "to": {"css": "main h1"}, "optional": True},
    {"op": "pause", "ms": 1800},
    {"op": "move", "to": COMPOSER},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"css": "main .grid > button", "nth": 0}, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "move", "to": {"css": "main .grid > button", "nth": 3}, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "move", "to": {"text": "按路线上课"}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "hover", "to": {"css": "main section button", "has_text": "开始这一节"}, "ms": 1500},
    # ---------------------------------------------------------------- 进入上课 1.3
    S("s2", "按路线上课", "点“下一节”进入上课：一节课绑定一个知识点，步骤写在课程包里，每个学段不同。小灯先讲一讲，并给出资料出处。"),
    {"op": "click", "to": {"css": "main section button", "has_text": "开始这一节"}},
    {"op": "wait", "until": {"css": "[aria-current='step']"}, "timeout": 30},
    {"op": "wait", "until": BUSY, "timeout": 20, "real_timeout": 60, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "move", "to": {"css": "[aria-current='step']"}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"css": "header span[title^='本节掌握度到']"}, "optional": True},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"text": "出处："}, "optional": True},
    {"op": "pause", "ms": 2500},
    # ---------------------------------------------------------------- 动画（流式草稿）
    S("s3", "动画讲解", "说“继续”进入看动画：动画是模型整段写的 HTML，等待时纸面上是按真实字符数前进的草稿——搭画面、上色、写动作；每轮只给模型当前步骤的工具。"),
    *ask("继续"),
    {"op": "wait", "until": {"css": '[aria-label^="动画草稿"]'}, "timeout": 60, "real_timeout": 120},
    # 草稿先是“构思画面”（一个字没出），等到开始写再停；再等到“写动作”停一次——成片里能看到 搭画面 → 上色 → 写动作 的进展
    {"op": "wait", "until": {"js": DRAFT_PAST % "构思画面"}, "timeout": 30, "real_timeout": 120, "optional": True},
    {"op": "move", "to": {"css": '[aria-label^="动画草稿"]'}, "optional": True},
    {"op": "pause", "ms": 4500, "mock_ms": 1000},  # 成片保留这段草稿（cut_demo 不剪 pause）
    {"op": "wait", "until": {"js": DRAFT_AT % "写动作"}, "timeout": 30, "real_timeout": 150, "optional": True},
    {"op": "pause", "ms": 4500, "mock_ms": 500},  # 成片保留这段草稿（cut_demo 不剪 pause）
    {"op": "wait", "until": {"frame_js": FRAME_BTN % "开始|播放"}, "timeout": 60, "real_timeout": 360},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 180},
    {"op": "pause", "ms": 2000},
    {"op": "click", "to": {"css": "button", "has_text": "开始", "frame": True}},
    {"op": "pause", "ms": 6000},
    {"op": "click", "to": {"css": "button", "has_text": "单步", "frame": True}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "slide", "to": {"css": 'input[type="range"]', "frame": True}, "optional": True},
    {"op": "pause", "ms": 2500},
    # ---------------------------------------------------------------- 闯关练习
    S("s4", "闯关练习", "“看完了，继续”进入闯关练习：选择、判断、连线、排序四种题型，先选再提交，即时解析；故意答错一题看解析，做完出成绩单，结果写入本节掌握度。"),
    *ask("看完了，继续"),
    {"op": "wait", "until": {"frame_css": "#submit-btn"}, "timeout": 60, "real_timeout": 240},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "pause", "ms": 1500},
    {"op": "quiz", "wrong": [1], "max_items": 99, "gap_ms": 1300},  # 做完全部题才会结算、写入掌握度
    {"op": "pause", "ms": 2500},
    # ---------------------------------------------------------------- 小结
    S("s5", "小结与解锁", "练习一交卷就自动小结：先肯定答对的，再按题目内容点评错题；掌握度卡显示本节变化，掌握到 60% 就解锁下一节——学、练、测、评、荐的闭环。"),
    {"op": "wait", "until": {"text": "本节掌握度"}, "timeout": 60, "real_timeout": 120},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"text": "本节掌握度"}, "optional": True},
    {"op": "pause", "ms": 2500},
    {"op": "move", "to": {"css": "header button.ink-button"}, "optional": True},
    {"op": "pause", "ms": 2500},
    # ---------------------------------------------------------------- 学习地图
    S("s6", "学习地图", "学习地图：已掌握、继续上课、下一节、建议先学一目了然；前置没学完只提示、不锁死。地图、首页三卡和学习报告用的是同一套推荐。"),
    {"op": "click", "to": {"css": 'aside a[href="/map"]'}},
    {"op": "wait", "until": {"text": "小灯的建议"}, "timeout": 30},
    {"op": "pause", "ms": 2000},
    {"op": "move", "to": {"css": "main section button", "has_text": "AI 能做什么"}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"text": "下一节 · 开始"}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"text": "建议先学", "nth": 0}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "hover", "to": {"text": "小灯的建议"}, "ms": 2000, "optional": True},
    {"op": "move", "to": {"text": "最近的学习"}, "optional": True},
    {"op": "pause", "ms": 2000},
    # ---------------------------------------------------------------- p1 绘本 + 按住说话
    S("s7", "低年级：绘本 + 按住说话", "换到小学低年级：上课第一步就是听故事，绘本配图配音；输入框默认“按住说话”，识别在本地完成，松开就发送，回答自动朗读。"),
    *switch_profile("小学低年级"),
    {"op": "wait", "until": {"css": 'main[data-theme="sunrise"] section'}, "timeout": 20},
    {"op": "pause", "ms": 1200},
    {"op": "click", "to": {"css": "main section button", "has_text": "计算机视觉"}},
    {"op": "wait", "until": {"frame_css": "#next-btn"}, "timeout": 60, "real_timeout": 300},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "wait", "until": {"frame_js": "!!document.querySelector('#img') && document.querySelector('#img').complete && document.querySelector('#img').naturalWidth > 0"},
     "timeout": 20, "real_timeout": 120, "optional": True},
    {"op": "pause", "ms": 2500},
    {"op": "click", "to": {"css": "#next-btn", "frame": True}},
    {"op": "pause", "ms": 2400},
    {"op": "click", "to": {"css": "#next-btn", "frame": True}},
    {"op": "pause", "ms": 2400},
    {"op": "move", "to": {"css": "#read-btn", "frame": True}, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "move", "to": {"css": "button[data-voice-state]"}, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "voice", "text": "机器是怎么认出小猫的？", "hold_ms": 3000},
    {"op": "wait", "until": BUSY, "timeout": 20, "real_timeout": 40, "optional": True},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 180},
    {"op": "wait", "until": {"text": "正在朗读"}, "timeout": 20, "real_timeout": 40, "optional": True},
    {"op": "pause", "ms": 1000},
    {"op": "move", "to": {"text": "正在朗读"}, "optional": True},
    {"op": "pause", "ms": 3500},
    # ---------------------------------------------------------------- p4 编程
    S("s8", "高中：编程实践", "高中学段自由提问：浏览器里的 Python 编程环境（Pyodide），“运行”就逐条跑测试，失败时显示期望和实际；参考答案在服务端实跑校验过。回答末尾还会推荐“去上这一节”。"),
    *switch_profile("高中"),
    {"op": "click", "to": {"text": "新对话"}},
    {"op": "wait", "until": {"css": 'textarea[aria-label="输入消息"]'}, "timeout": 20},
    {"op": "pause", "ms": 1000},
    *ask("给我一道用代码算神经元加权求和的题"),
    {"op": "wait", "until": {"frame_css": "#run-btn"}, "timeout": 60, "real_timeout": 300},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "wait", "until": {"frame_js": "(document.getElementById('status')||{}).textContent.indexOf('就绪') >= 0"},
     "timeout": 90, "optional": True},
    {"op": "pause", "ms": 1200},
    {"op": "click", "to": {"css": "#run-btn", "frame": True}},
    {"op": "wait", "until": {"frame_js": "/通过/.test((document.getElementById('pass-count')||{}).textContent)"}, "timeout": 30, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "move", "to": {"css": "#tests", "frame": True}, "optional": True},
    {"op": "pause", "ms": 2000},
    {"op": "code_fix"},
    {"op": "pause", "ms": 800},
    {"op": "click", "to": {"css": "#run-btn", "frame": True}},
    {"op": "wait", "until": {"frame_css": "#result.pass"}, "timeout": 30, "optional": True},
    {"op": "pause", "ms": 2500},
    {"op": "move", "to": {"css": "button", "has_text": "去上这一节"}, "optional": True},
    {"op": "pause", "ms": 1500},
    # ---------------------------------------------------------------- p3 PPT
    S("s9", "初中：教学资料", "也服务老师备课：一句话把知识点整理成 PPT，模型只写内容、程序排版，纸面上预览大纲与讲者备注，可以直接下载 pptx。"),
    *switch_profile("初中"),
    {"op": "click", "to": {"text": "新对话"}},
    {"op": "wait", "until": {"css": 'textarea[aria-label="输入消息"]'}, "timeout": 20},
    {"op": "pause", "ms": 800},
    *ask("把神经网络是怎么工作的整理成 PPT"),
    {"op": "wait", "until": {"css": "a[download]"}, "timeout": 60, "real_timeout": 300},
    {"op": "wait", "until": IDLE, "timeout": 60, "real_timeout": 120},
    {"op": "pause", "ms": 1500},
    {"op": "hover", "to": {"css": "a[download]"}, "ms": 2000},
    {"op": "scroll", "to": {"css": "section[aria-label='工作区'] ol > li", "nth": 0}, "dy": 420, "optional": True},
    {"op": "pause", "ms": 2500},
    # ---------------------------------------------------------------- 账号
    S("s10", "账号", "不登录也能用；登录后会话、学习记录、学段偏好按账号隔离，注册时本机的记录并入新账号。账号区可以切学段、导出学习报告、退出。"),
    {"op": "click", "to": ACCOUNT},
    {"op": "pause", "ms": 1500},
    {"op": "hover", "to": {"css": '[role="menuitem"]', "has_text": "导出学习报告"}, "ms": 1000},
    {"op": "hover", "to": {"css": '[role="menuitem"]', "has_text": "退出登录"}, "ms": 900, "optional": True},
    # 切回小学高年级（顺便收起菜单），下一幕的学习报告默认就是这个学段
    {"op": "click", "to": {"css": '[role="menuitemradio"]', "has_text": "小学高年级"}},
    {"op": "pause", "ms": 800},
    {"op": "goto", "path": "/login", "login_page": True, "optional": True},
    {"op": "pause", "ms": 2500},
    {"op": "goto", "path": "/"},
    {"op": "pause", "ms": 1000},
    # ---------------------------------------------------------------- 学习报告
    S("s11", "学习报告", "“导出学习报告”生成给家长和老师的一页 A4：练习次数、答对率、各节掌握度变化、每日活动和小灯的话。课程包驱动，换课程只换目录。WickMind，点亮每一次提问。"),
    {"op": "click", "to": ACCOUNT},
    {"op": "pause", "ms": 900},
    {"op": "click", "to": {"css": '[role="menuitem"]', "has_text": "导出学习报告"}},
    {"op": "wait", "until": {"js": "location.pathname === '/report' && !!document.querySelector('article.report-paper header')"}, "timeout": 30},
    {"op": "pause", "ms": 1000},
    {"op": "pause", "ms": 3000},
    {"op": "move", "to": {"css": '[aria-label="概览"]'}, "optional": True},
    {"op": "pause", "ms": 1500},
    {"op": "scroll", "to": {"css": "article.report-paper"}, "dy": 220, "optional": True},
    {"op": "pause", "ms": 4500},
]


# ====================================================================== CDP
class CDP:
    """一条 websocket，后台线程收消息：带 id 的是响应，带 method 的是事件（按 method 分发）。"""

    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url)
        self.ws.settimeout(None)
        self.lock = threading.Lock()
        self.seq = 0
        self.pending: dict[int, list] = {}
        self.handlers: dict[str, list] = {}
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        while self.alive:
            try:
                raw = self.ws.recv()
            except Exception:  # noqa: BLE001
                self.alive = False
                break
            if not raw:
                continue
            msg = json.loads(raw)
            if "id" in msg and msg["id"] in self.pending:
                slot = self.pending[msg["id"]]
                slot[1] = msg
                slot[0].set()
            elif "method" in msg:
                for fn in self.handlers.get(msg["method"], []):
                    try:
                        fn(msg.get("params", {}), msg.get("sessionId"))
                    except Exception as e:  # noqa: BLE001
                        print(f"  [handler {msg['method']}] {e}", flush=True)

    def _post(self, method: str, params: dict, session: str | None) -> int:
        with self.lock:
            self.seq += 1
            mid = self.seq
            body = {"id": mid, "method": method, "params": params}
            if session:
                body["sessionId"] = session
            self.pending[mid] = [threading.Event(), None]
            self.ws.send(json.dumps(body))
        return mid

    def send(self, method: str, session: str | None = None, timeout: float = 60, **params):
        mid = self._post(method, params, session)
        slot = self.pending[mid]
        if not slot[0].wait(timeout):
            self.pending.pop(mid, None)
            raise TimeoutError(f"{method} 超时")
        self.pending.pop(mid, None)
        msg = slot[1]
        if "error" in msg:
            raise RuntimeError(f"{method}: {msg['error']}")
        return msg.get("result", {})

    def send_nowait(self, method: str, session: str | None = None, **params) -> None:
        mid = self._post(method, params, session)
        self.pending.pop(mid, None)  # 不关心响应

    def on(self, method: str, fn) -> None:
        self.handlers.setdefault(method, []).append(fn)

    def evaluate(self, expr: str, session: str | None = None, context_id: int | None = None):
        kw = {"expression": expr, "returnByValue": True, "awaitPromise": True}
        if context_id is not None:
            kw["contextId"] = context_id
        r = self.send("Runtime.evaluate", session=session, **kw)
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            raise RuntimeError((d.get("exception") or {}).get("description") or d.get("text"))
        return r["result"].get("value")


# ====================================================================== 页面注入
PAGE_JS = r"""
(() => {
  if (window.top !== window || window.__recMove) return;
  function ensure() {
    if (!document.getElementById('__rec_style')) {
      const s = document.createElement('style'); s.id = '__rec_style';
      s.textContent = 'nextjs-portal,[data-nextjs-dev-tools-button],[data-nextjs-toast]{display:none!important}' +
        '@keyframes __recRip{from{transform:scale(.4);opacity:.7}to{transform:scale(2.4);opacity:0}}';
      document.documentElement.appendChild(s);
    }
    let c = document.getElementById('__rec_cursor');
    if (!c) {
      c = document.createElement('div'); c.id = '__rec_cursor';
      c.style.cssText = 'position:fixed;left:-50px;top:-50px;width:20px;height:20px;margin:-10px 0 0 -10px;border-radius:50%;' +
        'border:2px solid rgba(255,255,255,.95);box-shadow:0 1px 6px rgba(0,0,0,.35);pointer-events:none;z-index:2147483647;' +
        'transition:transform .12s ease;';
      document.documentElement.appendChild(c);
    }
    const t = document.querySelector('[data-theme]');
    const p = t ? getComputedStyle(t).getPropertyValue('--primary').trim() : '';
    c.style.background = p ? `color-mix(in srgb, ${p} 60%, transparent)` : 'rgba(40,40,40,.4)';
    return c;
  }
  window.__recMove = (x, y) => { const c = ensure(); c.style.left = x + 'px'; c.style.top = y + 'px'; };
  window.__recDown = (down) => { const c = ensure(); c.style.transform = down ? 'scale(.75)' : ''; };
  window.__recRipple = (x, y) => {
    ensure();
    const r = document.createElement('div');
    r.style.cssText = `position:fixed;left:${x - 18}px;top:${y - 18}px;width:36px;height:36px;border-radius:50%;` +
      'border:2px solid rgba(255,255,255,.9);background:rgba(0,0,0,.12);pointer-events:none;z-index:2147483646;' +
      'animation:__recRip .5s ease-out forwards';
    document.documentElement.appendChild(r); setTimeout(() => r.remove(), 600);
  };
})();
"""

FIND_JS = r"""
(function (q) {
  function vis(e) {
    const r = e.getBoundingClientRect(); if (r.width <= 0 || r.height <= 0) return false;
    const st = getComputedStyle(e); return st.visibility !== 'hidden' && st.display !== 'none' && st.opacity !== '0';
  }
  function pick(list, nth) { if (!list.length) return null; const i = nth == null ? 0 : (nth < 0 ? list.length + nth : nth); return list[i] || null; }
  let el = null;
  if (q.text != null) {
    const all = [...document.querySelectorAll('body *')].filter(e => e.id !== '__rec_cursor' && vis(e));
    const t = q.text;
    const exact = all.filter(e => e.textContent.trim() === t);
    const inter = exact.filter(e => e.matches('button,a,[role=option],[role=button],input,textarea,label'));
    if (inter.length) el = pick(inter, q.nth);
    else if (exact.length) el = pick(exact.filter(e => !exact.some(o => o !== e && e.contains(o))), q.nth);
    else {
      const hits = all.filter(e => e.textContent.includes(t));
      el = pick(hits.filter(e => !hits.some(o => o !== e && e.contains(o))), q.nth == null ? -1 : q.nth);
    }
  } else {
    let list = [...document.querySelectorAll(q.css)].filter(vis);
    if (q.has_text) {  // 优先完全相等（"AI 容易错" 不该命中 "AI 容易错过"）
      const eq = list.filter(e => e.textContent.trim() === q.has_text);
      list = eq.length ? eq : list.filter(e => e.textContent.includes(q.has_text));
    }
    el = pick(list, q.nth);
  }
  if (!el) return null;
  let r = el.getBoundingClientRect();
  if (r.top < 0 || r.bottom > innerHeight) { el.scrollIntoView({block: 'center'}); r = el.getBoundingClientRect(); }
  return {x: r.x, y: r.y, w: r.width, h: r.height, tag: el.tagName, disabled: !!el.disabled};
})(%s)
"""

IFRAME_RECT_JS = r"""
(() => { const f = [...document.querySelectorAll('iframe[sandbox]')].filter(e => e.getBoundingClientRect().width > 0).pop();
  if (!f) return null; const r = f.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; })()
"""

# 生成中输入框右侧是"停止生成"按钮；空闲时有"发送"按钮，或（voice_first 学段）"按住说话"大按钮。
# "读给我听"朗读中的"停止朗读"不算生成中。
IDLE_JS = r"""
(() => !document.querySelector('button[aria-label="停止生成"]') && !document.querySelector('[aria-label="正在思考"]') &&
        !!document.querySelector('button[aria-label="发送"], button[data-voice-state]'))()
"""

# 录制前的数据准备（在页面里用 fetch 调，cookie 跟着浏览器走，所以登录后的数据归这个账号）：
# 可选登录（没有这个账号就注册），学段偏好设成开场学段，再把"已经上完的几节"记成已掌握。幂等：已掌握的节跳过。
PREP_JS = r"""
(async (cfg) => {
  const j = async (url, method, body) => {
    const r = await fetch(url, {method: method || 'GET', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});
    let data = null; try { data = await r.json(); } catch (e) {}
    return {ok: r.ok, status: r.status, data};
  };
  const out = {user: null, seeded: [], skipped: []};
  if (cfg.login) {
    let r = await j('/api/auth/login', 'POST', cfg.login);
    if (!r.ok) r = await j('/api/auth/register', 'POST', cfg.login);
    if (!r.ok) throw new Error('登录 / 注册失败 ' + r.status + ' ' + JSON.stringify(r.data));
    out.user = r.data.user.username;
    await j('/api/auth/me', 'PATCH', {profile_id: cfg.profile});
  }
  for (const [pid, tid, correct, total, lesson] of cfg.seed) {
    const ms = await j('/api/learner/mastery?profile_id=' + pid);
    const m = (ms.data || []).find(x => x.topic_id === tid);
    if (m && m.attempts > 0) { out.skipped.push(pid + ':' + tid); continue; }
    const s = await j('/api/sessions', 'POST', lesson ? {profile_id: pid, topic_id: tid} : {profile_id: pid});
    if (!s.ok) throw new Error('建会话失败 ' + s.status);
    const e = await j('/api/learner/events', 'POST', {session_id: s.data.id, kind: 'quiz_result', topic_id: tid,
      payload: {correct, total}});
    if (!e.ok) throw new Error('记学习事件失败 ' + e.status);
    out.seeded.push(pid + ':' + tid);
  }
  return out;
})(%s)
"""
# 开录前预置的学习记录：(学段, 知识点, 答对, 总题数, 是否上课会话)。上课会话里的练习 α=0.8，5/5 → 80%、4/5 → 64%（已掌握）；
# 自由会话 α=0.5，1/5 → 10%（首页"该复习了"；别用 1/4，12.5% 环上显示 13%、说明里写 12%）。这样 p2 首页"下一节"正好是 1.3，现场上这一节。
SEED_PROGRESS = [
    ["p2", "what-is-ai", 5, 5, True],
    ["p2", "ai-around-us", 4, 5, True],
    ["p2", "pixels", 1, 5, False],
]
START_PROFILE = "p2"

# --mic-wav：把 getUserMedia 换成"播放一段 wav 的音频流"，让真实 ASR 能识别出字。
# wav 放在 data/media/ 下，经后端 /api/media/ 取；每次 getUserMedia 都从头播一遍。
MIC_JS = r"""
(() => {
  if (window.top !== window || !navigator.mediaDevices) return;
  const url = %s;
  let buf = null;
  navigator.mediaDevices.getUserMedia = async () => {
    const ctx = new AudioContext();
    if (!buf) buf = await (await fetch(url)).arrayBuffer();
    const audio = await ctx.decodeAudioData(buf.slice(0));
    const src = ctx.createBufferSource(); src.buffer = audio;
    const dest = ctx.createMediaStreamDestination();
    src.connect(dest); src.start(ctx.currentTime + 0.15);
    const stream = dest.stream;
    const tr = stream.getAudioTracks()[0]; const stop0 = tr.stop.bind(tr);
    tr.stop = () => { stop0(); try { src.stop(); ctx.close(); } catch (e) {} };
    window.__recMicStarted = Date.now();
    return stream;
  };
})();
"""


# ====================================================================== 录制器
class Recorder:
    def __init__(self, cdp: CDP, frames_dir: Path, quality: int) -> None:
        self.cdp, self.dir, self.quality = cdp, frames_dir, quality
        self.frames: list[tuple[float, Path]] = []
        self.q: queue.Queue = queue.Queue()
        self.running = False
        self.size = None
        cdp.on("Page.screencastFrame", self._on_frame)
        threading.Thread(target=self._writer, daemon=True).start()

    def _on_frame(self, p: dict, session) -> None:
        if session:  # 只要主页面的帧
            return
        self.cdp.send_nowait("Page.screencastFrameAck", sessionId=p["sessionId"])
        if not self.running:
            return
        ts = p["metadata"].get("timestamp") or time.time()
        self.size = (p["metadata"].get("deviceWidth"), p["metadata"].get("deviceHeight"))
        self.q.put((ts, p["data"]))

    def _writer(self) -> None:
        n = 0
        while True:
            ts, data = self.q.get()
            n += 1
            path = self.dir / f"f{n:06d}.jpg"
            path.write_bytes(base64.b64decode(data))
            self.frames.append((ts, path))
            self.q.task_done()

    def start(self) -> float:
        self.running = True
        self.cdp.send("Page.startScreencast", format="jpeg", quality=self.quality,
                      maxWidth=OUT_W, maxHeight=OUT_H, everyNthFrame=1)
        self.t0 = time.time()
        return self.t0

    def stop(self) -> float:
        self.t_end = time.time()
        self.cdp.send("Page.stopScreencast")
        self.running = False
        self.q.join()
        return self.t_end

    def encode(self, out: Path, t0: float) -> None:
        frames = sorted(self.frames)
        if not frames:
            raise SystemExit("一帧也没收到，录制失败")
        # 恒定帧率序列：第 k 个输出帧（时刻 t0 + k/FPS）取当时最新的一张截帧，用硬链接铺成 %06d.jpg。
        # （concat demuxer 的 duration 对 <0.04 s 的图片会被抬高，时长会越拼越长，所以不用它。）
        seq = self.dir / "seq"
        seq.mkdir(exist_ok=True)
        total = int((self.t_end - t0) * FPS)
        j = 0
        for k in range(total):
            t = t0 + k / FPS
            while j + 1 < len(frames) and frames[j + 1][0] <= t:
                j += 1
            dst = seq / f"{k:06d}.jpg"
            try:
                os.link(frames[j][1], dst)
            except OSError:
                shutil.copyfile(frames[j][1], dst)
        (self.dir / "frames.json").write_text(json.dumps({"t0": t0, "t_end": self.t_end, "frames": [[ts, p.name] for ts, p in frames]}),
                                              encoding="utf-8")
        # 帧可能差一两个像素（125% 缩放下视口 1537.6 宽），直接拉到 1920×1080，比例误差 <0.1%；
        # jpeg 是全范围 YUV，转成 TV 范围的 yuv420p（yuvj420p 在部分播放器里颜色会发灰或打不开）
        vf = f"scale={OUT_W}:{OUT_H}:flags=lanczos:in_range=full:out_range=tv,format=yuv420p"
        cmd = [FFMPEG, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(seq / "%06d.jpg"),
               "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "high",
               "-level", "4.1", "-pix_fmt", "yuv420p", "-color_range", "tv", "-movflags", "+faststart", "-an", str(out)]
        print(f"ffmpeg 合成 {len(frames)} 张截帧 → {total} 帧 @{FPS}fps → {out}", flush=True)
        subprocess.run(cmd, check=True)


# ====================================================================== 驱动
class StepFailed(RuntimeError):
    pass


class Driver:
    def __init__(self, cdp: CDP, factor: float, real: bool, voice: bool, speed: float, mic_seconds: float = 0) -> None:
        self.cdp, self.factor, self.real, self.use_voice, self.speed = cdp, factor, real, voice, speed
        self.mic_seconds = mic_seconds  # --mic-wav 的时长：按住到音频播完再松开
        self.pos = (CSS_W * 0.6, CSS_H * 0.5)
        self.iframe_sessions: list[str] = []
        cdp.on("Target.attachedToTarget", self._attached)
        cdp.on("Target.detachedFromTarget", self._detached)

    # ---------------------------------------------------------- iframe
    def _attached(self, p, _session) -> None:
        if p.get("targetInfo", {}).get("type") == "iframe":
            self.iframe_sessions.append(p["sessionId"])

    def _detached(self, p, _session) -> None:
        sid = p.get("sessionId")
        if sid in self.iframe_sessions:
            self.iframe_sessions.remove(sid)

    def frame_eval(self, expr: str):
        """在产物 iframe（带 #widget-config 的那个）里求值；返回 (找到了?, 值)。"""
        wrapped = f"(document.getElementById('widget-config') ? {{ok: 1, v: ({expr})}} : null)"
        for sid in reversed(list(self.iframe_sessions)):
            try:
                r = self.cdp.evaluate(wrapped, session=sid)
            except Exception:  # noqa: BLE001
                continue
            if r:
                return True, r.get("v")
        try:
            tree = self.cdp.send("Page.getFrameTree")["frameTree"]
        except Exception:  # noqa: BLE001
            return False, None
        for child in reversed(tree.get("childFrames", [])):
            fid = child["frame"]["id"]
            try:
                ctx = self.cdp.send("Page.createIsolatedWorld", frameId=fid, worldName="rec",
                                    grantUniveralAccess=True)["executionContextId"]
                r = self.cdp.evaluate(wrapped, context_id=ctx)
            except Exception:  # noqa: BLE001
                continue
            if r:
                return True, r.get("v")
        return False, None

    # ---------------------------------------------------------- 定位
    def locate(self, t: dict) -> tuple[float, float, dict]:
        if "xy" in t:
            return t["xy"][0], t["xy"][1], {}
        q = {k: v for k, v in t.items() if k in ("text", "css", "has_text", "nth")}
        js = FIND_JS % json.dumps(q, ensure_ascii=False)
        if t.get("frame"):
            ok, r = self.frame_eval(js)
            if not ok:
                raise StepFailed("右侧工作区没有产物 iframe")
            if not r:
                raise StepFailed(f"iframe 里找不到元素: {q}（iframe 会话 {len(self.iframe_sessions)} 个）")
            fr = self.cdp.evaluate(IFRAME_RECT_JS)
            if not fr:
                raise StepFailed("主页面里找不到 iframe")
            return fr["x"] + r["x"] + r["w"] / 2, fr["y"] + r["y"] + r["h"] / 2, r
        r = self.cdp.evaluate(js)
        if not r:
            raise StepFailed(f"找不到元素: {q}")
        return r["x"] + r["w"] / 2, r["y"] + r["h"] / 2, r

    # ---------------------------------------------------------- 鼠标 / 键盘
    def _mouse(self, kind: str, x: float, y: float, buttons: int = 0) -> None:
        kw = {"type": kind, "x": x, "y": y, "button": "none" if kind == "mouseMoved" else "left",
              "buttons": buttons, "clickCount": 0 if kind == "mouseMoved" else 1, "pointerType": "mouse"}
        self.cdp.send("Input.dispatchMouseEvent", **kw)

    def cursor(self, x: float, y: float) -> None:
        try:
            self.cdp.evaluate(f"window.__recMove && window.__recMove({x:.1f},{y:.1f})")
        except Exception:  # noqa: BLE001
            pass

    def move_to(self, x: float, y: float, buttons: int = 0) -> None:
        x0, y0 = self.pos
        dist = math.hypot(x - x0, y - y0)
        if dist < 1:
            self._mouse("mouseMoved", x, y, buttons)
            self.cursor(x, y)
            return
        dur = min(0.95, max(0.3, 0.25 + dist / 1600)) / self.speed
        n = max(6, int(dur * 50))
        # 轻微弧线：垂直方向偏一点
        nx, ny = -(y - y0) / dist, (x - x0) / dist
        bow = random.uniform(-0.06, 0.06) * dist
        t_start = time.time()
        for i in range(1, n + 1):
            u = i / n
            e = u * u * (3 - 2 * u)
            off = math.sin(math.pi * u) * bow
            px, py = x0 + (x - x0) * e + nx * off, y0 + (y - y0) * e + ny * off
            if i < n:  # 中间点不等响应（每步同步往返要 20～40 ms，dev 前端下一次移动会拖到 2～3 s）
                self.cdp.send_nowait("Input.dispatchMouseEvent", type="mouseMoved", x=px, y=py, button="none",
                                     buttons=buttons, clickCount=0, pointerType="mouse")
                self.cdp.send_nowait("Runtime.evaluate", expression=f"window.__recMove && window.__recMove({px:.1f},{py:.1f})")
            else:
                self._mouse("mouseMoved", px, py, buttons)
                self.cursor(px, py)
            lag = t_start + dur * u - time.time()
            if lag > 0:
                time.sleep(lag)
        self.pos = (x, y)

    def click_xy(self, x: float, y: float) -> None:
        self.move_to(x, y)
        time.sleep(0.12)
        self.cdp.evaluate("window.__recDown && (window.__recDown(true), window.__recRipple(%f,%f))" % (x, y))
        self._mouse("mousePressed", x, y, 1)
        time.sleep(0.07)
        self._mouse("mouseReleased", x, y, 0)
        self.cdp.evaluate("window.__recDown && window.__recDown(false)")

    def type_text(self, text: str) -> None:
        for ch in text:
            self.cdp.send("Input.insertText", text=ch)
            time.sleep(random.uniform(0.045, 0.085) / self.speed)

    # ---------------------------------------------------------- 等待
    def check(self, until: dict) -> bool:
        if until.get("idle"):
            return bool(self.cdp.evaluate(IDLE_JS))
        if "js" in until:
            return bool(self.cdp.evaluate(until["js"]))
        if "text" in until:
            return bool(self.cdp.evaluate(f"document.body.innerText.includes({json.dumps(until['text'], ensure_ascii=False)})"))
        if "css" in until:
            return bool(self.cdp.evaluate(f"!!document.querySelector({json.dumps(until['css'])})"))
        if "frame_css" in until:
            ok, v = self.frame_eval(f"!!document.querySelector({json.dumps(until['frame_css'])})")
            return ok and bool(v)
        if "frame_js" in until:
            ok, v = self.frame_eval(until["frame_js"])
            return ok and bool(v)
        raise StepFailed(f"不认识的 wait: {until}")

    def wait(self, step: dict) -> float:
        timeout = step.get("real_timeout") if self.real and "real_timeout" in step else step.get("timeout", 30) * (self.factor if self.real else 1)
        t = time.time()
        while time.time() - t < timeout:
            try:
                if self.check(step["until"]):
                    return time.time() - t
            except StepFailed:
                raise
            except Exception:  # noqa: BLE001 —— 页面在跳转时求值会失败，下一轮再试
                pass
            time.sleep(0.25)
        # 超时时把页面上的报错带出来，方便看是哪里卡住
        hint = ""
        try:
            hint = self.cdp.evaluate("(document.querySelector('[role=alert]')||{}).innerText || ''") or ""
        except Exception:  # noqa: BLE001
            pass
        raise StepFailed(f"等待超时 {timeout:.0f}s: {step['until']}" + (f"（页面提示：{hint[:120]}）" if hint else ""))

    # ---------------------------------------------------------- 复合动作
    def quiz(self, step: dict) -> None:
        """读 iframe 里的 widget-config，按题型答题；wrong 里的题号（0 起）故意答错。"""
        ok, cfg = self.frame_eval("JSON.parse(document.getElementById('widget-config').textContent)")
        if not ok or not cfg:
            raise StepFailed("读不到练习配置")
        items = cfg.get("items", [])[: step.get("max_items", 99)]
        gap = step.get("gap_ms", 1200) / 1000
        wrong = set(step.get("wrong", []))
        for i, it in enumerate(items):
            typ = it.get("type")
            bad = i in wrong
            print(f"    第 {i + 1} 题 {typ}{'（故意答错）' if bad else ''}", flush=True)
            if typ == "truefalse":
                ans = bool(it.get("answer")) != bad
                self.click({"css": "#body .opts.tf .opt", "nth": 0 if ans else 1, "frame": True})
            elif typ == "match":
                pairs = it.get("pairs", [])
                if bad and len(pairs) >= 2:  # 先连错一次再连对
                    self.click({"css": ".cols .opts:first-child .opt", "has_text": pairs[0][0], "frame": True})
                    time.sleep(0.4)
                    self.click({"css": ".cols .opts:last-child .opt", "has_text": pairs[1][1], "frame": True})
                    time.sleep(0.7)
                for a, b in pairs:
                    self.click({"css": ".cols .opts:first-child .opt:not(.locked)", "has_text": a, "frame": True})
                    time.sleep(0.35)
                    self.click({"css": ".cols .opts:last-child .opt:not(.locked)", "has_text": b, "frame": True})
                    time.sleep(0.45)
            elif typ == "order":
                steps = list(it.get("steps", []))
                if bad and len(steps) >= 2:
                    steps[0], steps[1] = steps[1], steps[0]
                for s in steps:
                    self.click({"css": "#body > .opts .opt", "has_text": s, "frame": True})
                    time.sleep(0.4)
                time.sleep(0.3)
                self.click({"css": "#submit-btn", "frame": True})
            else:  # choice
                n = len(it.get("options", []))
                idx = int(it.get("answer", 0))
                if bad:
                    idx = (idx + 1) % max(n, 1)
                self.click({"css": "#body .opts .opt", "nth": idx, "frame": True})
            if typ in ("truefalse", "choice"):  # 先选、再提交（连线题即点即判，排序题上面已提交）
                time.sleep(0.6)
                self.click({"css": "#submit-btn", "frame": True})
            time.sleep(gap * (1.8 if bad else 1))
            self.click({"css": "#next-btn", "frame": True})  # 最后一题按钮文字是"看结果"，id 不变
            time.sleep(0.9)

    def code_fix(self) -> None:
        """把起始代码改成参考答案：只改前后缀以外的中间一段，像人在补空。"""
        ok, cfg = self.frame_eval("JSON.parse(document.getElementById('widget-config').textContent)")
        if not ok or not cfg:
            raise StepFailed("读不到编程题配置")
        ok, cur = self.frame_eval("document.getElementById('code-input').value")
        sol = cfg.get("solution") or ""
        cur = cur or ""
        if not sol or cur.strip() == sol.strip():
            return
        import difflib

        ops = [o for o in difflib.SequenceMatcher(None, cur, sol, autojunk=False).get_opcodes() if o[0] != "equal"]
        # 起始代码里多出来的整行注释（"# 把下面补完整"）留着，不删
        def only_comments(txt: str) -> bool:
            return all(not ln.strip() or ln.strip().startswith("#") for ln in txt.splitlines())
        all_ops = ops
        ops = [o for o in ops if not (o[0] == "delete" and only_comments(cur[o[1]:o[2]]))]

        def apply(opl):
            txt = cur
            for _t, a, b, j1, j2 in reversed(opl):
                txt = txt[:a] + sol[j1:j2] + txt[b:]
            return txt

        def code_only(txt: str) -> str:
            return "\n".join(ln.rstrip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("#"))
        # 留注释只在不改变代码时才行（真实题目里 "# TODO: 用 for ..." 可能正是要替换成代码的那一行）
        if code_only(apply(ops)) != code_only(sol):
            ops = all_ops
        if len(ops) > 8:  # 差得太多：整段替换第一处到最后一处差异
            ops = [("replace", ops[0][1], ops[-1][2], ops[0][3], ops[-1][4])]
        x, y, _ = self.locate({"css": "#code-input", "frame": True})
        self.click_xy(x, y)
        time.sleep(0.3)
        ta = "var t=document.getElementById('code-input');"
        for _tag, a, b, j1, j2 in reversed(ops):  # 从后往前改，前面的下标不受影响
            self.frame_eval(f"(function(){{{ta}t.focus();t.setSelectionRange({a},{b});return 1}})()")
            time.sleep(0.6 if b > a else 0.2)
            if b > a:
                self.frame_eval(f"(function(){{{ta}t.setRangeText('',{a},{b},'end');t.dispatchEvent(new Event('input'));return 1}})()")
                time.sleep(0.25)
            for ch in sol[j1:j2]:
                self.frame_eval(f"(function(){{{ta}t.setRangeText(%s,t.selectionStart,t.selectionEnd,'end');"
                                "t.dispatchEvent(new Event('input'));return 1})()" % json.dumps(ch))
                time.sleep(random.uniform(0.06, 0.11) / self.speed)
            time.sleep(0.3)

    def click(self, t: dict) -> None:
        x, y, r = self.locate(t)
        self.click_xy(x, y)

    def voice(self, step: dict) -> None:
        mic = {"css": "button[data-voice-state]"}
        if self.use_voice:
            try:
                x, y, r = self.locate(mic)
                if not r.get("disabled"):
                    self.move_to(x, y)
                    time.sleep(0.3)
                    self.cdp.evaluate("window.__recDown && (window.__recDown(true), window.__recRipple(%f,%f))" % (x, y))
                    self._mouse("mousePressed", x, y, 1)
                    hold = step.get("hold_ms", 2500) / 1000
                    if self.mic_seconds:
                        hold = max(hold, self.mic_seconds + 1.0)
                    time.sleep(hold)
                    self._mouse("mouseReleased", x, y, 0)
                    self.cdp.evaluate("window.__recDown && window.__recDown(false)")
                    return
                print("    麦克风不可用，改用文字输入", flush=True)
            except StepFailed:
                print("    没有麦克风按钮，改用文字输入", flush=True)
        self.do({"op": "type", "to": COMPOSER, "text": step["text"]})
        time.sleep(0.5)
        self.click(SEND)

    # ---------------------------------------------------------- 分发
    def do(self, step: dict) -> None:
        op = step["op"]
        if op == "goto":
            self.cdp.send("Page.navigate", url=FRONT + step["path"])
            time.sleep(1.5)
            self.wait({"until": {"js": "document.readyState === 'complete'"}, "timeout": 60})
            time.sleep(0.5)
            self.cursor(*self.pos)
        elif op == "pause":
            ms = step["mock_ms"] if not self.real and "mock_ms" in step else step["ms"]
            time.sleep(ms / 1000 / self.speed)
        elif op == "move":
            x, y, _ = self.locate(step["to"])
            self.move_to(x, y)
        elif op == "hover":
            x, y, _ = self.locate(step["to"])
            self.move_to(x, y)
            time.sleep(step.get("ms", 800) / 1000 / self.speed)
        elif op == "click":
            self.click(step["to"])
        elif op == "type":
            self.click(step["to"])
            time.sleep(0.3)
            self.type_text(step["text"])
        elif op == "wait":
            took = self.wait(step)
            print(f"    等到了（{took:.1f}s）", flush=True)
        elif op == "slide":
            x, y, r = self.locate(step["to"])
            w = r.get("w", 100)
            x1, x2 = x - w * 0.2, x + w * 0.3
            self.move_to(x1, y)
            self._mouse("mousePressed", x1, y, 1)
            self.move_to(x2, y, buttons=1)
            self._mouse("mouseReleased", x2, y, 0)
        elif op == "scroll":
            x, y, _ = self.locate(step["to"])
            self.move_to(x, y)
            for _ in range(6):
                self.cdp.send("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0,
                              deltaY=step.get("dy", 300) / 6)
                time.sleep(0.08)
        elif op == "quiz":
            self.quiz(step)
        elif op == "code_fix":
            self.code_fix()
        elif op == "voice":
            self.voice(step)
        elif op == "key":
            key = step["key"]
            code = {"Escape": 27, "Enter": 13, "Tab": 9}.get(key, 0)
            for kind in ("keyDown", "keyUp"):
                self.cdp.send("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=code)
                time.sleep(0.05)
        elif op == "eval":
            self.cdp.evaluate(step["js"])
        else:
            raise StepFailed(f"未知步骤 {op}")


# ====================================================================== 服务 / 数据
def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def http(method: str, url: str, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def ps(script: str, *args: str) -> str:
    # 不能用管道收输出：dev-up 用 Start-Process 拉起的子进程会继承管道句柄，管道永远等不到 EOF
    with tempfile.TemporaryFile() as f:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / script), *args],
                       stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        f.seek(0)
        return f.read().decode("utf-8", "replace").strip()


def reset_mock_db() -> None:
    if not MOCK_DB.exists():
        return
    bak = MOCK_DB.with_name(f"wickmind-mock.db.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(MOCK_DB, bak)
    con = sqlite3.connect(MOCK_DB)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("messages", "learner_events", "mastery", "chat_sessions"):
            if t in tables:
                con.execute(f"DELETE FROM {t}")
        con.commit()
    finally:
        con.close()
    print(f"mock 库已清空（备份 {bak.name}）", flush=True)


def backend_health(timeout: float = 5) -> dict | None:
    """后端 /api/health；不通或不是 {"ok": true, ...} 就返回 None（mock_server 会多带 "mock": true）。"""
    try:
        h = json.loads(http("GET", f"{BACK}/api/health", timeout=timeout))
    except Exception:  # noqa: BLE001
        return None
    return h if isinstance(h, dict) and h.get("ok") else None


def is_wickmind() -> bool:
    """只有一个端口在监听时，杀之前先确认它是我们的服务：8000 看 /api/health，3000 看首页是不是 WickMind。"""
    if port_open(8000):
        return backend_health() is not None
    try:
        return b"WickMind" in http("GET", FRONT + "/", timeout=60)
    except Exception:  # noqa: BLE001
        return False


def backup_mastery() -> Path:
    """重置前把各学段掌握度导出到 %TEMP%\\wickmind-rec-backup-*\\mastery-backup.json（不自动删）。"""
    pack = json.loads(http("GET", f"{BACK}/api/pack"))
    data = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "backend": BACK, "profiles": {}}
    for p in pack["profiles"]:
        data["profiles"][p["id"]] = json.loads(http("GET", f"{BACK}/api/learner/mastery?profile_id={p['id']}"))
    out = Path(tempfile.mkdtemp(prefix="wickmind-rec-backup-")) / "mastery-backup.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def reset_mastery() -> None:
    try:
        bak = backup_mastery()
    except Exception as e:  # noqa: BLE001
        print(f"导出学习记录备份失败，不重置：{e}", flush=True)
        return
    print(f"学习记录已备份：{bak}", flush=True)
    try:
        pack = json.loads(http("GET", f"{BACK}/api/pack"))
        for p in pack["profiles"]:
            http("DELETE", f"{BACK}/api/learner/mastery?profile_id={p['id']}")
        print("各学段学习记录已重置", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"重置学习记录失败：{e}", flush=True)


def warmup() -> None:
    """dev 模式首次访问会现编译：先把首页、会话页、/api/chat 这条 Route Handler 编译好。"""
    t = time.time()
    for path in ("/", "/chat/warmup", "/map", "/report", "/login"):
        try:
            http("GET", FRONT + path, timeout=180)
        except Exception:  # noqa: BLE001
            pass
    try:
        s = json.loads(http("POST", f"{FRONT}/api/sessions", {"profile_id": "p2"}, timeout=60))
        try:
            http("POST", f"{FRONT}/api/chat", {"session_id": s["id"], "text": "你好"}, timeout=180)
        finally:
            http("DELETE", f"{FRONT}/api/sessions/{s['id']}", timeout=30)
    except Exception as e:  # noqa: BLE001
        print(f"  预热 /api/chat 失败（不影响录制）：{e}", flush=True)
    print(f"前端预热完成（{time.time() - t:.0f}s）", flush=True)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def launch_edge(headed: bool):
    port = free_port()
    prof = tempfile.mkdtemp(prefix="edge-rec-")
    args = [EDGE, "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            f"--user-data-dir={prof}", f"--remote-debugging-port={port}", "--remote-allow-origins=*",
            f"--force-device-scale-factor={SCALE}", f"--window-size={CSS_W},{CSS_H}",
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            "--autoplay-policy=no-user-gesture-required", "--mute-audio",
            "--disable-features=Translate,msEdgeTranslate,EdgeCollections", "--lang=zh-CN", "about:blank"]
    if not headed:
        args.insert(1, "--headless=new")
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        shutil.rmtree(prof, ignore_errors=True)
        raise
    for _ in range(60):
        time.sleep(0.5)
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
            page = [t for t in tabs if t["type"] == "page"]
            if page:
                return proc, prof, page[0]["webSocketDebuggerUrl"]
        except Exception:  # noqa: BLE001
            pass
    proc.kill()
    try:
        proc.wait(timeout=10)
    except Exception:  # noqa: BLE001
        pass
    shutil.rmtree(prof, ignore_errors=True)
    raise SystemExit("连不上 Edge 的 CDP")


def fmt_srt(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def fmt_mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


# ====================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backend", choices=["mock", "real"], default="mock")
    ap.add_argument("--out", help="输出 mp4，默认 提交材料/视频/demo-<backend>.mp4")
    ap.add_argument("--keep-db", action="store_true", help="不清空 mock 库 / 不重置学习记录")
    ap.add_argument("--reset-real", action="store_true",
                    help="real 下开录前重置各学段学习记录（默认不动真实库；重置前导出到 %%TEMP%%\\wickmind-rec-backup-*\\mastery-backup.json）")
    ap.add_argument("--keep-servers", action="store_true", help="录完不关自己拉起的服务")
    ap.add_argument("--no-start", action="store_true", help="不自动拉起服务（服务没起就报错）")
    ap.add_argument("--headed", action="store_true", help="有头窗口（能看着它录；注意窗口别被遮挡/最小化）")
    ap.add_argument("--voice", choices=["auto", "on", "off"], default="auto",
                    help="p1 用按住说话还是打字；auto = mock 下用假麦克风，real 下打字（假设备只有嘀声，识别不出字）")
    ap.add_argument("--mic-wav", help="p1 按住说话时麦克风里播这段 wav（须在 data/media/ 下，经 /api/media/ 取；隐含 --voice on）")
    ap.add_argument("--real-factor", type=float, default=5.0, help="real 下等待上限相对 mock 的倍数（没写 real_timeout 的步骤）")
    ap.add_argument("--speed", type=float, default=1.0, help=">1 更快（停顿、鼠标、打字都按比例缩短）")
    ap.add_argument("--quality", type=int, default=88, help="录屏 jpeg 质量")
    ap.add_argument("--keep-frames", action="store_true", help="保留原始帧目录")
    ap.add_argument("--only-scene", help="调试：只跑这一幕")
    ap.add_argument("--list", action="store_true", help="只打印步骤表")
    ap.add_argument("--timeline", help="把每一步的开始/结束时刻（相对录制开始，秒）写成 JSON，剪辑等待段用")
    ap.add_argument("--login", help="用户名:密码——开录前在浏览器里登录（账号不存在就注册），账号区显示用户名；不填 = 未登录录制")
    ap.add_argument("--no-seed", action="store_true", help="不预置 p2 1.1 / 1.2 已掌握、2.2 待复习（默认预置，已有记录的节跳过）")
    a = ap.parse_args()

    if a.list:
        for i, s in enumerate(STEPS):
            if s["op"] == "scene":
                print(f"\n[{s['id']}] {s['title']}：{s['narration']}")
            else:
                print(f"  {i:3d} " + json.dumps({k: v for k, v in s.items()}, ensure_ascii=False))
        return 0

    real = a.backend == "real"
    if a.reset_real and (not real or a.keep_db):
        raise SystemExit("--reset-real 只用于 --backend real，且不能和 --keep-db 同用")
    voice = a.voice == "on" or (a.voice == "auto" and not real) or bool(a.mic_wav)
    mic_url, mic_seconds = None, 0.0
    if a.mic_wav:
        import wave

        wav = Path(a.mic_wav).resolve()
        media = (ROOT / "data" / "media").resolve()
        if not wav.exists() or media not in wav.parents:
            raise SystemExit(f"--mic-wav 必须是 data/media/ 下已存在的文件：{wav}")
        with wave.open(str(wav)) as w:
            mic_seconds = w.getnframes() / w.getframerate()
        mic_url = "/api/media/" + wav.relative_to(media).as_posix()
        print(f"假麦克风：{mic_url}（{mic_seconds:.1f}s）", flush=True)
    out = Path(a.out) if a.out else ROOT / "提交材料" / "视频" / f"demo-{a.backend}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------ 服务
    # 服务拉起之后的任何失败（健康检查、学段核对、Edge 起不来）都要走下面的 finally：关自己拉起的服务、删临时目录
    started = False
    proc = prof = frames_dir = rec = None
    marks: list[tuple[float, dict]] = []
    timeline: list[dict] = []
    problems: list[str] = []
    try:
        if not a.keep_db and not real:
            reset_mock_db()
        if not (port_open(8000) and port_open(3000)):
            if a.no_start:
                raise SystemExit("8000 / 3000 没起，先 start.bat 或 tools/dev-up.ps1")
            if port_open(8000) or port_open(3000):
                if not is_wickmind():
                    raise SystemExit("只有一个端口在监听，且确认不了是 WickMind（/api/health 不通）——不替你杀进程，请手动处理后重试")
                print("只有一个端口在监听（已确认是 WickMind），先 dev-down 再重新拉起", flush=True)
                print(ps("dev-down.ps1"))
            print("拉起服务…", flush=True)
            r = ps("dev-up.ps1", *(["-Mock", "-Fast"] if not real else []))
            print(r, flush=True)
            if "UP" not in r:
                started = port_open(8000) or port_open(3000)  # 起了一半也要收拾
                raise SystemExit("服务没起来，日志在 %TEMP%\\wickmind-dev\\")
            started = True
        else:
            print("8000 / 3000 已在运行，直接用", flush=True)
        health = backend_health()
        if health is None:
            raise SystemExit("后端不健康：GET /api/health 没有返回 ok")
        if bool(health.get("mock")) != (not real):
            raise SystemExit(f"正在运行的后端是 {'mock' if health.get('mock') else 'real'}，与 --backend {a.backend} 不一致；"
                             "先 tools/dev-down.ps1 再重试，或改 --backend")
        if a.keep_db:
            pass
        elif not real or a.reset_real:
            reset_mastery()
        else:
            print("真实后端：保留学习记录（要重置请加 --reset-real，会先导出备份）", flush=True)
        warmup()

        # ------------------------------------------------ 浏览器
        # 刚起的无头 Edge 偶尔会把第一个 page 目标换掉（连上的 websocket 随即被关，视口也停在 400×394），
        # 所以连上后等一下再验一次，不行就换一个浏览器重来
        for attempt in range(3):
            proc, prof, ws_url = launch_edge(a.headed)
            cdp = CDP(ws_url)
            time.sleep(2)
            try:
                if cdp.alive and cdp.evaluate("1") == 1:
                    break
            except Exception:  # noqa: BLE001
                pass
            print(f"Edge 的 CDP 连接被关，重开浏览器（第 {attempt + 1} 次）", flush=True)
            cdp.alive = False
            proc.kill()
            shutil.rmtree(prof, ignore_errors=True)
            proc = prof = None
            time.sleep(1)
        else:
            raise SystemExit("连续 3 次连不稳 Edge 的 CDP")
        frames_dir = Path(tempfile.mkdtemp(prefix="wickmind-rec-"))
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)
        win = None
        for _ in range(20):  # 刚起的无头 Edge 偶尔还没有"窗口"（Browser window not found），等一下再要
            try:
                win = cdp.send("Browser.getWindowForTarget")["windowId"]
                break
            except RuntimeError:
                time.sleep(0.5)
        for _ in range(3 if win is not None else 0):  # 让 CSS 视口正好是 CSS_W × CSS_H
            iw, ih = cdp.evaluate("[innerWidth, innerHeight]")
            if abs(iw - CSS_W) <= 2 and abs(ih - CSS_H) <= 2:  # 125% 下可能差 1～2 px，够了
                break
            b = cdp.send("Browser.getWindowBounds", windowId=win)["bounds"]
            cdp.send("Browser.setWindowBounds", windowId=win,
                     bounds={"width": b["width"] + CSS_W - iw, "height": b["height"] + CSS_H - ih})
            time.sleep(0.3)
        print(f"视口 {cdp.evaluate('[innerWidth, innerHeight, devicePixelRatio]')}", flush=True)
        cdp.send("Page.addScriptToEvaluateOnNewDocument", source=PAGE_JS)
        if mic_url:
            cdp.send("Page.addScriptToEvaluateOnNewDocument", source=MIC_JS % json.dumps(mic_url))
        # 开录前：登录（可选）→ 预置学习记录 → 起始学段设成小学高年级
        cdp.send("Page.navigate", url=FRONT + "/")
        time.sleep(3)
        login = None
        if a.login:
            name, _, pwd = a.login.partition(":")
            if not name or not pwd:
                raise SystemExit("--login 的格式是 用户名:密码")
            login = {"username": name, "password": pwd}
        prep = cdp.evaluate(PREP_JS % json.dumps({"login": login, "profile": START_PROFILE,
                                                  "seed": [] if a.no_seed else SEED_PROGRESS}, ensure_ascii=False))
        print(f"数据准备：{prep}", flush=True)
        cdp.evaluate(f"localStorage.setItem('wickmind.profile',{json.dumps(START_PROFILE)}); localStorage.removeItem('wickmind.durations'); 1")
        cdp.send("Page.navigate", url=FRONT + "/")
        time.sleep(3)

        drv = Driver(cdp, a.real_factor, real, voice, a.speed, mic_seconds)
        rec = Recorder(cdp, frames_dir, a.quality)
        t0 = rec.start()
        print(f"开始录制（{a.backend}，语音={'按住说话' if voice else '打字'}）", flush=True)

        skipping = bool(a.only_scene)
        for i, step in enumerate(STEPS):
            if step["op"] == "scene":
                skipping = bool(a.only_scene) and step["id"] != a.only_scene
                if not skipping:
                    marks.append((time.time() - t0, step))
                    print(f"[{fmt_mmss(time.time() - t0)}] {step['id']} {step['title']}", flush=True)
                continue
            if skipping:
                continue
            desc = step["op"] + " " + json.dumps(step.get("to") or step.get("until") or step.get("text") or "", ensure_ascii=False)[:70]
            print(f"  {i:3d} {desc}", flush=True)
            ev = {"i": i, "op": step["op"], "desc": desc, "t0": round(time.time() - t0, 3)}
            timeline.append(ev)
            try:
                drv.do(step)
                ev["t1"] = round(time.time() - t0, 3)
            except Exception as e:  # noqa: BLE001 —— 单步出错不中断整段录制
                ev["t1"], ev["error"] = round(time.time() - t0, 3), str(e)
                msg = f"步骤 {i}（{desc}）失败：{e}"
                if step.get("optional"):
                    print("    [可选步骤跳过] " + str(e), flush=True)
                    continue
                problems.append(msg)
                print("    [失败] " + msg, flush=True)
                if step["op"] == "wait" or step["op"] == "quiz":
                    continue  # 等待超时 / 答题出错：记下来继续，后面的步骤多半还能跑
                continue
        t_end = rec.stop()
        dur = t_end - t0
        print(f"录制结束：{fmt_mmss(dur)}，{len(rec.frames)} 帧，帧尺寸 {rec.size}", flush=True)

        # ------------------------------------------------ 合成
        if a.timeline:
            Path(a.timeline).write_text(json.dumps({"scenes": [{"id": s["id"], "title": s["title"], "t": round(ts, 3)} for ts, s in marks],
                                                    "steps": timeline, "duration": round(dur, 3)}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
        rec.encode(out, t0)
        srt = out.with_suffix(".srt")
        lines = []
        for k, (ts, s) in enumerate(marks):
            end = marks[k + 1][0] if k + 1 < len(marks) else dur
            text = s["narration"]
            if k == 0 and not real:
                text = "（离线演示：回答为固定文案，绘本为占位图）" + text
            lines.append(f"{k + 1}\n{fmt_srt(ts)} --> {fmt_srt(max(ts + 1, end - 0.05))}\n{text}\n")
        srt.write_text("\n".join(lines), encoding="utf-8-sig")
        print(f"字幕 {srt}", flush=True)
        print("\n各幕开始时间：")
        for ts, s in marks:
            print(f"  {fmt_mmss(ts):>7}  {s['id']} {s['title']}")
        size = out.stat().st_size / 1024 / 1024
        print(f"\n视频 {out}  {fmt_mmss(dur)}  {size:.1f} MB")
        if dur > 300:
            problems.append(f"总时长 {fmt_mmss(dur)} 超过 5 分钟，需要剪辑或用 --speed 调快")
        if size >= 100:
            problems.append(f"文件 {size:.1f} MB ≥ 100 MB")
    finally:
        if rec and rec.running:
            try:
                rec.stop()
            except Exception:  # noqa: BLE001
                pass
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                proc.kill()
        if prof:
            shutil.rmtree(prof, ignore_errors=True)
        if frames_dir is not None:
            if a.keep_frames:
                print(f"帧目录保留：{frames_dir}")
            else:
                shutil.rmtree(frames_dir, ignore_errors=True)
        if started and not a.keep_servers:
            print(ps("dev-down.ps1"))
    if problems:
        print("\n问题：")
        for p in problems:
            print("  - " + p)
        return 2
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
