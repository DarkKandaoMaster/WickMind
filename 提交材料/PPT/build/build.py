# -*- coding: utf-8 -*-
import copy, sys, os
from pptx import Presentation
from pptx.util import Emu
from pptx.oxml.ns import qn
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import script_text as T

ROOT = 'D:/Release/WickMind'
SRC = ROOT + '/_待删除/WickMind-答辩PPT-v2.pptx'
DST = ROOT + '/提交材料/PPT/WickMind-答辩PPT.pptx'
S = os.path.dirname(os.path.abspath(__file__))

prs = Presentation(SRC)
SL = list(prs.slides)


def shp(slide, name):
    r = [s for s in slide.shapes if s.name == name]
    assert len(r) == 1, (name, len(r))
    return r[0]


def fill_tf(txBody, items, size=None):
    ps = txBody.findall(qn('a:p'))
    tmpl = [copy.deepcopy(p) for p in ps]
    for p in ps:
        txBody.remove(p)
    for i, it in enumerate(items):
        text, sz = (it if isinstance(it, tuple) else (it, size))
        p = copy.deepcopy(tmpl[min(i, len(tmpl) - 1)])
        runs = p.findall(qn('a:r'))
        for r in runs[1:]:
            p.remove(r)
        for br in p.findall(qn('a:br')):
            p.remove(br)
        r = runs[0]
        r.find(qn('a:t')).text = text
        if sz:
            r.find(qn('a:rPr')).set('sz', str(int(sz * 100)))
        txBody.append(p)


def set_text(shape, items, size=None):
    fill_tf(shape.text_frame._txBody, items, size)


def table_of(slide):
    return [s for s in slide.shapes if s.has_table][0]


def set_rows(gf, rows, row_h=None, size=None):
    tbl = gf.table._tbl
    while len(tbl.tr_lst) < len(rows):
        tbl.append(copy.deepcopy(tbl.tr_lst[-1]))
    while len(tbl.tr_lst) > len(rows):
        tbl.remove(tbl.tr_lst[-1])
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            fill_tf(gf.table.cell(r, c).text_frame._txBody, val.split('\n'), size)
    if row_h:
        for tr in tbl.tr_lst:
            tr.set('h', str(row_h))
    gf.height = Emu(sum(int(tr.get('h')) for tr in tbl.tr_lst))


def add_pic(slide, path, left, top, width=None, height=None):
    return slide.shapes.add_picture(path, Emu(left), Emu(top),
                                    Emu(width) if width else None, Emu(height) if height else None)


def title(slide, text):
    set_text(slide.shapes.title, [text])


def geom(s, l=None, t=None, w=None, h=None):
    if l is not None: s.left = Emu(l)
    if t is not None: s.top = Emu(t)
    if w is not None: s.width = Emu(w)
    if h is not None: s.height = Emu(h)


def textbox_like(slide, ref, l, t, w, h, items, size, bullet=False):
    el = copy.deepcopy(ref._element)
    slide.shapes._spTree.append(el)
    new = slide.shapes[-1]
    # 新 id，避免重复
    ids = [int(x.get('id')) for x in slide.shapes._spTree.iter(qn('p:cNvPr'))]
    el.find('.//' + qn('p:cNvPr')).set('id', str(max(ids) + 1))
    el.find('.//' + qn('p:cNvPr')).set('name', 'Note %d' % (max(ids) + 1))
    geom(new, l, t, w, h)
    set_text(new, items, size)
    if not bullet:
        for p in new.text_frame._txBody.findall(qn('a:p')):
            pPr = p.find(qn('a:pPr'))
            if pPr is not None:
                for tag in ('a:buChar', 'a:buFont', 'a:buClr'):
                    e = pPr.find(qn(tag))
                    if e is not None:
                        pPr.remove(e)
                pPr.set('marL', '0'); pPr.set('indent', '0')
                bn = pPr.makeelement(qn('a:buNone'), {})
                pPr.append(bn)
            for r in p.findall(qn('a:r')):
                sf = r.find(qn('a:rPr')).find(qn('a:solidFill'))
                if sf is not None:
                    sf.find(qn('a:srgbClr')).set('val', '4B5563')
    return new


# ---------- 1 封面
s = SL[0]
set_text(shp(s, 'TextBox 7'), ['赛题编号：JBGS-2026-02', '一盏随学段调亮度的小灯：四学段自适应 · 按路线上课 · 六种教学模态加语音'])

# ---------- 2 应用背景与目标
s = SL[1]
title(s, '应用背景与目标')
set_text(shp(s, 'Text Placeholder 2'), ['三个缺口'])
set_text(shp(s, 'Content Placeholder 3'), [
    '优质师资不足，AI 通识课开不齐、讲不深',
    '个性化资源匮乏，同一套课件难兼顾一年级与高三',
    '自主学习缺少引导，课后问题无人解答，不知下一步学什么',
    '低年级难读长文字，抽象概念需要可视化',
], 16)
set_text(shp(s, 'Text Placeholder 4'), ['本作品的目标'])
set_text(shp(s, 'Content Placeholder 5'), [
    '随时在线的助手「小灯」',
    '四个学段调整语气、深度与上课流程',
    '自由提问与按路线上课两种学习方式',
    '六种教学模态加语音',
    '掌握度决定下一步学什么，≥60% 解锁下一节',
], 16)
set_text(shp(s, 'Rounded Rectangle 12'), ['课后自学  自由提问、标出处，按需生成动画与练习'], 14)
set_text(shp(s, 'Rounded Rectangle 13'), ['按路线上课与复习  首页卡片与学习地图按掌握度排路线'], 14)
set_text(shp(s, 'Rounded Rectangle 14'), ['教师备课与家长了解学情  生成课件讲义、导出学习报告'], 14)

# ---------- 3 总体架构
s = SL[2]
title(s, '总体架构：编排器每轮检索、组装、调用、续接')
old = shp(s, 'Picture 7')
l, t, w = old.left, old.top, old.width
old._element.getparent().remove(old._element)
im = Image.open(ROOT + '/提交材料/截图/architecture.png')
crop = im.crop((0, 100, im.width, im.height))
cpath = S + '/architecture_crop.png'
crop.save(cpath)
add_pic(s, cpath, l, t, width=w)
set_text(shp(s, 'TextBox 8'), [
    '① 检索课程资料，上课会话先限本节',
    '② 组装学段画像、学习记录摘要、参考段落与近期历史',
    '③ 携带本轮允许的工具首轮调用模型',
    '④ 运行生成器，以函数调用结果续接次轮',
    '服务器推送事件逐条送达，前端按事件类型渲染',
    '单机运行；后端 120 个自动化测试',
], 14)

# ---------- 4 年级自适应机制
s = SL[3]
title(s, '年级自适应机制：学段 = 课程包里的一组画像')
gf = table_of(s)
set_rows(gf, [
    ['学段', '人设', '语气', '知识深度', '字数上限', '上课步骤'],
    ['小学低年级\n6～9 岁', '温柔、爱讲故事', '短句口语，每句 ≤20 字', '是什么与身边例子，讲解不出现公式与代码', '200 字', '听故事 → 小练习 → 小结'],
    ['小学高年级\n9～12 岁', '活泼、爱动手', '口语化，比喻须点明真实概念', '大致怎么做到，≤5 行 Python', '400 字', '讲一讲 → 看动画 → 闯关练习 → 小结'],
    ['初中\n12～15 岁', '条理清楚、鼓励探究', '准确分点', '为什么有效，≤20 行代码', '700 字', '讲一讲 → 看动画 → 练习 → 小结'],
    ['高中\n15～18 岁', '严谨、善于启发', '术语先定义，附延伸题', '原理、推导与权衡，含公式与完整代码', '1200 字', '讲一讲 → 写代码 → 练习 → 小结'],
])
set_text(shp(s, 'Rounded Rectangle 8'), ['零学段字面量', '学段只是课程包里的画像，代码不写条件分支'])
set_text(shp(s, 'Rounded Rectangle 9'), ['画像决定工具集', '四学段现开放全部模态，裁剪为保留配置'])
set_text(shp(s, 'Rounded Rectangle 10'), ['检索按学段过滤', '只召回本学段与通用段落'])

# ---------- 5 大模型调用策略
s = SL[4]
title(s, '大模型调用策略：模型分工与两轮函数调用')
gf = table_of(s)
set_rows(gf, [
    ['任务', '模型', '关键设置', '实测耗时'],
    ['编排与讲课', 'gpt-6-luna', 'reasoning = low · 流式', '首字约 3～5 s\n小结约 5～6 s'],
    ['五个生成器', 'gpt-6-sol', 'reasoning = low', '动画整轮 47～51 s'],
    ['向量化', 'text-embedding-3-small', '1536 维', '查询约 0.4 s'],
    ['绘本插图', 'gpt-image-1-mini', 'quality = low · 并行', '5 张约 11 s'],
    ['朗读', 'gpt-4o-mini-tts', '分段并行 · 流式', '首声约 1.4～3.7 s'],
    ['语音识别', '本地 SenseVoiceSmall', 'funasr + VAD', '一句话约 0.3～0.4 s'],
])
for ci, cw in enumerate([1150000, 1950000, 1700000, 1875119]):
    gf.table.columns[ci].width = Emu(cw)
set_text(shp(s, 'TextBox 8'), [
    '固定模板加结构化输出：练习、编程、绘本与资料由模型按约定字段写 JSON，后端逐字段校验后填入模板；动画直接写自包含 HTML，保证表现力。',
    '工作区状态进入对话：回传题号、作答与对错；练习未交卷先引导，回复“确认”才给答案。',
], 13)
set_text(shp(s, 'Rounded Rectangle 9'), ['① 首轮', '携带本轮工具集流式作答，先说一句再调用'])
set_text(shp(s, 'Rounded Rectangle 11'), ['② 运行生成器', '后台运行，进度事件汇报阶段'])
set_text(shp(s, 'Rounded Rectangle 13'), ['③ 推送产物', '显示在右侧工作区并入库'])
set_text(shp(s, 'Rounded Rectangle 15'), ['④ 次轮', '以响应编号续接结果，只介绍看法与操作'])

# ---------- 6 问答
s = SL[5]
title(s, '① 问答与讲解：检索增强生成与出处')
set_text(shp(s, 'TextBox 9'), [
    '人设、语气、字数上限随学段注入',
    '检索增强生成：Top-4 参考段落注入提示词',
    '回答下方一行出处「文档 › 小节」',
    '得分 <0.35 不引用，避免张冠李戴',
    '末尾“去上这一节”卡，把提问引回课程路线',
])
set_text(shp(s, 'Rounded Rectangle 10'), ['首字约 3～5 s', '流式输出 · 服务器推送事件'])

# ---------- 7 动画
s = SL[6]
title(s, '② 可视化：动画讲解与渐进式渲染')
set_text(shp(s, 'TextBox 11'), [
    '模型直接写自包含 HTML，页内 JSON 配置声明步骤与变量',
    '统一提供开始 / 单步 / 重置 / 参数滑块',
    '渐进式渲染：约每 1600 字符或 1.5 s 汇报进度，按阶段画草稿',
    '写完成品淡入；sandbox iframe 隔离渲染',
], 15)
set_text(shp(s, 'Rounded Rectangle 12'), ['整轮 47～51 s', 'gpt-6-sol · reasoning=low · 等待时看草稿成形'])

# ---------- 8 编程
s = SL[7]
title(s, '③ 编程环境：浏览器内运行 Python')
set_text(shp(s, 'TextBox 9'), [
    '题面、起始代码、参考答案、期望输出、测试断言、两级提示',
    '参考答案先在本机实跑，真实输出覆盖期望输出',
    'Pyodide 在浏览器内执行，每条断言一个测试',
    '前两次只给提示，第三次或确认后给参考代码',
], 15)
set_text(shp(s, 'Rounded Rectangle 10'), ['15～18 s', '从提问到题目就绪（真实模型实测）'])

# ---------- 9 练习
s = SL[8]
title(s, '④ 游戏化练习：四种题型加连对加成')
set_text(shp(s, 'TextBox 9'), [
    '单选 / 判断 / 连线 / 排序四种题型',
    '先选后提交，即时解析；连对加成、星级结算',
    '后端逐题校验字段与选项，不合格的题丢弃',
    '上课练习只考本节讲过的，结算写入掌握度',
], 15)
set_text(shp(s, 'Rounded Rectangle 10'), ['14～22 s 出 5～6 题', 'gpt-6-sol 写题目 JSON + 固定模板'])

# ---------- 10 绘本
s = SL[9]
title(s, '⑤ 绘本：分页插图、配音与翻页')
set_text(shp(s, 'TextBox 9'), [
    '先写分页故事 JSON',
    '角色外形与画风用固定描述拼入每页生图提示，各页一致',
    '插图与配音并行生成，翻页即可“读给我听”',
    '进度汇报：写故事 → 画插图 → 配音 → 装订',
], 15)

# ---------- 11 教学资料
s = SL[10]
title(s, '⑥ 教学资料：课件与讲义（PPT / Word）')
set_text(shp(s, 'TextBox 9'), [
    '面向教师备课，按知识点生成',
    '模型写各页要点、例子与备注，后端排版成文件',
    '工作区显示大纲，一键下载',
    '“多模态教学”一项以课件与讲义实现，未含教学视频',
], 15)
set_text(shp(s, 'Rounded Rectangle 10'), ['约 30 s', '9 页 PPT（实测 29.7 s）'])

# ---------- 12 语音
s = SL[11]
title(s, '语音交互：低年级张口就能学')
set_text(shp(s, 'Rounded Rectangle 8'), ['按住说话 → ffmpeg 转 16 kHz → 本地 SenseVoice 识别 → 文本直接发送'])
set_text(shp(s, 'Rounded Rectangle 16'), ['按句切成 ≤80 字的段、首段减半 → 3 路并行合成 → 边合成边播 → 按文本缓存'])
set_text(shp(s, 'Rounded Rectangle 23'), ['0.3～0.4 s', '一句话识别，不出本机'])
set_text(shp(s, 'Rounded Rectangle 24'), ['1.4～3.7 s', '分段流式朗读首次出声'])
set_text(shp(s, 'Rounded Rectangle 25'), ['10 s', '未出声改用浏览器朗读'])
set_text(shp(s, 'TextBox 26'), ['语音优先的学段默认“按住说话”，语音提问的回答自动朗读；每条回答都可“读给我听”。'])

# ---------- 13 知识库
s = SL[12]
title(s, '知识库构建与检索：混合检索与追问改写')
set_text(shp(s, 'Rounded Rectangle 7'), ['30 篇知识文档', '7 章 30 个知识点'])
set_text(shp(s, 'Rounded Rectangle 9'), ['按学段 / 小节切块', '476 块，带来源与小节 / 页码'])
set_text(shp(s, 'Rounded Rectangle 13'), ['numpy 进程内索引', '按文件哈希增量，全量 14 s'])
set_text(shp(s, 'Rounded Rectangle 15'), ['混合检索', '余弦 + 词法加分 → 学段过滤 → 阈值'])
gf = table_of(s)
set_rows(gf, [
    ['检索改进', '查询示例', '改进前', '改进后'],
    ['中文两字组合词法加分', '用动画演示二分查找怎么缩小范围', '首位为「卷积」', '0.60 命中「二分查找」'],
    ['追问改写（规则，不调模型）', '那它为什么慢（追问）', '最高 0.33', '1.00（含词法加分）'],
    ['相似度阈值 0.35', '中午吃什么（无关问题）', '—', '最高 0.29，不引用'],
], row_h=420000)
tb = shp(s, 'TextBox 17')
fimg = S + '/f_retrieval.png'
fw, fh = Image.open(fimg).size
H = 460000
W = int(H * fw / fh)
tb_top = gf.top + gf.height + 140000
add_pic(s, fimg, 502920, tb_top, width=W, height=H)
geom(tb, 502920, tb_top + H + 40000, 11155680, 600000)
set_text(tb, ['z 为嵌入向量，Γ(·) 取中文相邻两字组合与英文整词，h 为标题、b 为正文；词法加分封顶 0.3。追问（≤12 字或含指代 / 疑问词）拼上前两句提问与上轮出处标题再检索。'], 12)

# ---------- 14 按路线上课
s = SL[13]
title(s, '按路线上课：当前步骤决定工具与检索')
bl = shp(s, 'TextBox 9')
geom(bl, h=1650000)
set_text(bl, [
    '一节课绑定一个知识点，进度由会话内容推算',
    '每轮只给当前步骤的生成器；检索先限本节',
    '练完自动小结：对题错题一起点评，错题用题目内容指代',
    '本节掌握度 ≥60% 解锁下一节',
], 15)
fimg = S + '/f_lesson.png'
fw, fh = Image.open(fimg).size
H = 780000
W = int(H * fw / fh)
add_pic(s, fimg, 6640000, 3250000, width=W, height=H)
textbox_like(s, bl, 6548865, 4080000, 5185935, 900000,
             ['σ 当前步骤 = 首个未完成的步骤；κ 步骤类型；G 本轮工具集 = 本学段生成器中模态与当前步骤一致者（讲解不给工具，小结只给练习）'], 12)
set_text(shp(s, 'Rounded Rectangle 10'), ['等待合计约 1.5 分钟 / 节', '开场约 7～9 s · 动画 47～51 s · 练习 14～22 s · 小结约 5～6 s'])

# ---------- 15 掌握度
s = SL[14]
title(s, '掌握度与解锁：指数移动平均')
rr = shp(s, 'Rounded Rectangle 9')
set_text(rr, [''])
geom(rr, h=900000)
fimg = S + '/f_mastery.png'
fw, fh = Image.open(fimg).size
H = 800000
W = int(H * fw / fh)
add_pic(s, fimg, rr.left + 180000, rr.top + (rr.height - H) // 2, width=W, height=H)
note_ref = shp(s, 'TextBox 11')
textbox_like(s, note_ref, rr.left + W + 400000, rr.top + 60000, rr.width - W - 500000, rr.height - 120000,
             ['m 掌握度 ∈ [0, 1]；o 事件观测值；α 平滑系数；θ 掌握阈值；达标解锁下一节'], 13)
gf = table_of(s)
set_rows(gf, [
    ['学习事件', '观测值 o', 'α'],
    ['上课会话本节练习', '答对率', '0.8'],
    ['其他练习结算', '答对率', '0.5'],
    ['编程检查通过', '1', '0.4'],
    ['查看参考答案', '0.3', '0.2'],
    ['看完动画（只升不降）', '0.5', '0.15'],
], row_h=330000)
geom(gf, t=gf.top + 170000)
geom(note_ref, t=note_ref.top + 170000)
set_text(note_ref, [
    '按账号 × 学段 × 知识点分别保存',
    '解锁只控制上课“下一节”入口，地图不锁定',
    '不依赖训练数据的轻量启发式，不是贝叶斯知识追踪',
])
b1 = shp(s, 'Rounded Rectangle 12'); b2 = shp(s, 'Rounded Rectangle 13')
geom(b1, t=gf.top + gf.height + 110000)
geom(b2, t=b1.top + b1.height + 100000)
set_text(b1, ['推荐（先修有向无环图）：下一节候选 = 自身 <60% 且本学段先修都 ≥60%；待复习 = 学过且 <50%。'], 14)
set_text(b2, ['实测：从 0 起答对 4/5，m = 0.8 × 0.8 = 64% ≥ 60%，解锁 1.3；上课实测 4/6 得 53% 未解锁，5/6 得 67% 解锁。'], 14)

# ---------- 16 地图 / 报告
s = SL[15]
title(s, '学习地图与学习报告')
set_text(shp(s, 'TextBox 11'), [
    '先修有向无环图：“建议先学”只提示前置节号，不锁定',
    '首页三卡、地图、报告共用同一份掌握度',
    '报告：近 7 / 30 天练习次数、答对率、估算时长、掌握度变化',
], 14)

# ---------- 17 用户体验
s = SL[16]
title(s, '用户体验：灯下书页与可预期的等待')
set_text(shp(s, 'TextBox 9'), [
    '灯下书页：暖纸色底、衬线正文，学段只换主色',
    '工作区是桌上一张纸，产物在纸下切换',
    '预计时长取本机最近至多 5 次的中位数，进度封顶 90%',
    '超过 60 s 或生成失败可重试',
    '账号可选：scrypt 加盐哈希、HttpOnly Cookie，按账号隔离',
], 15)
set_text(shp(s, 'Rounded Rectangle 10'), ['约 3～5 s', '问答首字'])
set_text(shp(s, 'Rounded Rectangle 11'), ['15～18 s', '编程题'])
set_text(shp(s, 'Rounded Rectangle 12'), ['14～22 s', '练习 5～6 题'])
set_text(shp(s, 'Rounded Rectangle 13'), ['29～33 s', '绘本 5 页'])
set_text(shp(s, 'Rounded Rectangle 14'), ['约 30 s', '课件 9 页'])
set_text(shp(s, 'Rounded Rectangle 15'), ['47～51 s', '动画整轮'])

# ---------- 18 难题
s = SL[17]
title(s, '遇到的难题与解决方案')
gf = table_of(s)
set_rows(gf, [
    ['难题', '解决方案', '效果'],
    ['推理模型在 chat.completions 同时带工具与推理强度会报错', '改用 Responses API 的函数调用', '工具调用稳定'],
    ['生成器推理强度 medium，单个动画 108～225 s', '调为 low；其余等待以渐进式渲染画草稿', '约 40 s / 个（整轮 47～51 s）'],
    ['Next.js 代理整段缓冲服务器推送事件', '对话流与朗读音频改由路由处理函数直接转发', '提问首字约 3～5 s'],
    ['真实上课：小结夸到答错的点、练习考未讲内容、错题只说题号', '小结同时给出对错题；练习只考已讲要点；错题用题目内容指代', '修改后重跑上课实测'],
    ['朗读首字节 6～19 s，偶发断连', '按句切 ≤80 字、首段减半、3 路并行、边合成边播；10 s 未出声改用浏览器', '首声约 1.4～3.7 s'],
    ['追问单独检索命不中', '规则改写：拼前两句提问与上轮出处标题', '0.33 → 1.00'],
])
set_text(shp(s, 'TextBox 17'), ['质量保障：后端 120 个自动化测试全部通过（内存 SQLite + 假模型），覆盖事件流、上课进度、掌握度与账号隔离；前端类型检查与 lint 零告警。'])

# ---------- 19 创新点
s = SL[18]
title(s, '创新点与总结')
set_text(shp(s, 'Rounded Rectangle 7'), ['01', '课程包驱动的一节课', '学段画像、知识点树与上课步骤都是数据，编排器按当前步骤裁剪工具'])
set_text(shp(s, 'Rounded Rectangle 8'), ['02', '掌握度驱动的自适应学习', '指数移动平均更新掌握度，达标解锁下一节，地图与报告据此推荐'])
set_text(shp(s, 'Rounded Rectangle 9'), ['03', '工作区状态进入对话与答案实跑校正', '先引导、确认后才给答案；编程题期望输出以参考答案实跑为准'])
set_text(shp(s, 'Rounded Rectangle 10'), ['VS', '与同类工作相比', 'OpenMAIC 侧重生成完整课堂，Khanmigo 类侧重对话辅导；本作品在一个编排器中结合三者'])
set_text(shp(s, 'TextBox 13'), [
    '新增课程包并改配置即可换课',
    '赛后新增大学《数据结构》课程包',
    '对外只有一组 HTTP 与服务器推送事件接口',
])
set_text(shp(s, 'TextBox 15'), [
    '兴趣偏好参与推荐',
    '按遗忘曲线安排复习',
    '数据结构课程包按教材页码引用',
])

# ---------- notes
for i, (ttl, sec, txt) in enumerate(T.PAGES):
    n = txt
    if i == len(T.PAGES) - 1:
        n += '\n\n【可能的追问与回答要点（不上页面）】'
        for k, (q, a) in enumerate(T.QA, 1):
            n += '\n\n问 %d：%s\n答：%s' % (k, q, a)
    SL[i].notes_slide.notes_text_frame.text = n

# ---------- metadata
cp = prs.core_properties
cp.author = ''
cp.last_modified_by = ''
cp.title = 'WickMind'
cp.subject = ''
cp.keywords = ''
cp.comments = ''
cp.category = ''
prs.save(DST)
print('saved', DST)
