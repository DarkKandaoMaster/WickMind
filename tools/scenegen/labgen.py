"""K12 Python 编程题库起草（packs/k12-ai/labs/<topic>/<lab>.yaml；schema 见 backend/app/agent/labbank.py）。

  python tools/scenegen/labgen.py [--only knn,neuron] [--profiles p3,p4] [--force] [--dry]

流程（每道题）：
1. gpt-6.2-astra 按"题目想法 + 知识点讲义（本学段小节）+ 课程包 codelab_notes"起草一道题（JSON）。
2. 本地规则检查：5 个用例（后 2 个隐藏）、只用标准库 / 不用 random、行数上限、starter 语法、precheck；
   参考答案用后端运行器真跑出每个用例的 expected；starter 原样不能通过全部用例（fix 题的 starter 还必须能跑）。
3. 交叉核对：gpt-6-luna 只看题面 + 可见用例 + starter 自己写一份答案，真跑全部 5 个用例（含隐藏）；
   对不上就把差异贴回给 astra 改题（题面说不清 / 参考答案错 / 用例超出题面），最多改 2 次；还不过就不入库。
4. 通过的写成 yaml（expected 已填），之后仍要跑 `python -m scripts.verify_labs --pack k12-ai`。

缓存：data/scenegen/_labs/<key>.json（起草结果与核对记录）；yaml 已存在的题跳过（--force 重做）。
花费记在 data/logs/scenegen-*.json（同 run.py）。题目想法（IDEAS）在本文件里，是人定的；题面、代码、用例由模型写。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from common import PACK_DIR, RUN, WORK, light_pack, read_json, respond_json, write_json  # noqa: E402

DRAFT_MODEL = "gpt-6.2-astra"
CHECK_MODEL = "gpt-6-luna"
CACHE = WORK / "_labs"

# (知识点, 学段, 模式, 题目想法)。学段 = 这道题的 profiles（p4 高中 / p3 初中）。
IDEAS: list[tuple[str, str, str, str]] = [
    # ---------------- p4：数据与计算（必修 1 一类）
    ("python-basics", "p4", "complete", "社团招新报名统计：读入若干名同学的年级和是否报名，统计每个年级报名人数并输出"),
    ("python-basics", "p4", "fix", "体质健康 BMI 计算与等级判断（偏瘦 / 正常 / 超重 / 肥胖），程序里有 2 处错误"),
    ("python-basics", "p4", "write", "猜数字裁判：给出秘密数字和一串猜测，逐个输出“大了 / 小了 / 猜中了”，猜中后停止并输出用了几次"),
    ("control-flow", "p4", "complete", "给定年份和月份，判断是否闰年并输出这个月有多少天（分支结构）"),
    ("control-flow", "p4", "fix", "自动售货机找零：用 5 元、1 元硬币找零，循环里有 1 处错误导致找零不对"),
    ("what-is-algorithm", "p4", "write", "用辗转相除法（欧几里得算法）求两个数的最大公约数，并输出做了几次取余"),
    ("what-is-algorithm", "p4", "complete", "“打擂台”找一组身高里的最高者：输出最大值以及它第一次出现的位置（从 1 数）"),
    ("computational-thinking", "p4", "write", "爬楼梯：每次走 1 级或 2 级，走到第 n 级有多少种走法（把大问题分解成小问题，用递推）"),
    ("data-analysis", "p4", "complete", "一周气温数据分析：输出平均气温（保留 1 位小数）、最高、最低和温差"),
    ("data-analysis", "p4", "fix", "成绩分数段统计（90 以上 / 80～89 / 60～79 / 60 以下），边界判断有错误"),
    ("data-analysis", "p4", "write", "班级投票选研学目的地：统计每个选项票数，按票数从高到低输出（票数相同按第一次出现的先后）"),
    ("info-and-data", "p4", "complete", "存储容量换算：给出若干文件大小（字节），换算成最合适的单位 B / KB / MB / GB（1024 进制，保留 2 位小数）"),
    ("data-collection", "p4", "fix", "数据清洗：传感器温度记录里有缺失值（写成 NA）和明显异常值（超出 -40～60），去掉后输出有效条数和平均值；程序有 2 处错误"),
    ("binary", "p4", "complete", "十进制正整数转二进制（除 2 取余，倒序输出），并输出二进制里 1 的个数"),
    ("binary", "p4", "write", "奇偶校验：每行一个由 0/1 组成的数据串和收到的校验位（偶校验），判断这一行传输是否可能出错"),
    ("encryption", "p4", "complete", "凯撒密码加密：只移动英文字母（大小写都要保持），其它字符不变"),
    ("encryption", "p4", "write", "破解凯撒密码：已知密文和明文里一定出现的一个单词，穷举 1～25 的密钥找出密钥并输出明文"),
    ("sorting", "p4", "complete", "冒泡排序：把一组成绩从小到大排好，并输出一共交换了几次"),
    ("sorting", "p4", "fix", "选择排序把商品价格从高到低排，程序有 1 处错误"),
    ("searching", "p4", "complete", "二分查找：在有序的学号表里查一个学号，输出位置（找不到输出 -1）和比较次数"),
    ("searching", "p4", "write", "顺序查找与二分查找比较次数对比：对每个查询分别输出两种方法的比较次数"),
    ("complexity", "p4", "write", "算法效率估算：给定数据规模 n，输出顺序查找最坏比较次数、二分查找最坏比较次数、冒泡排序比较次数"),
    ("shortest-path", "p4", "complete", "地铁站之间的最短用时：用迪杰斯特拉算法求起点到终点的最短距离（点数 ≤ 8，边带权）"),
    ("heuristic-search", "p4", "complete", "机器人走迷宫：用广度优先搜索求从 S 到 E 的最少步数（# 是墙，走不到输出 -1）"),
    ("heuristic-search", "p4", "write", "八数码问题的两个启发函数：给定当前状态和目标状态，输出“不在位的数码个数”和“曼哈顿距离之和”"),
    # ---------------- p4：人工智能（选必 4 一类）
    ("expert-system", "p4", "complete", "产生式规则正向推理：给出规则（若干条件 → 结论）和已知事实，反复匹配直到没有新结论，按推出顺序输出新事实"),
    ("expert-system", "p4", "fix", "简易动物识别专家系统（有毛发 → 哺乳动物 等几条规则），推理循环里有 1 处错误导致推不全"),
    ("knowledge-graph", "p4", "complete", "知识图谱三元组查询：给出若干（头实体, 关系, 尾实体），回答“某实体的某关系是什么”（多个按输入顺序）"),
    ("knowledge-graph", "p4", "write", "沿关系两跳推理：由“父亲”关系三元组回答“某人的祖父是谁”，不存在输出“未知”"),
    ("bayes", "p4", "complete", "贝叶斯公式：已知患病率、检测灵敏度、误报率，求检测阳性时真正患病的概率（保留 3 位小数）"),
    ("bayes", "p4", "write", "朴素贝叶斯垃圾短信分类：用已标注的短信（词已用空格分开）统计词频（拉普拉斯平滑），判断新短信是不是垃圾短信"),
    ("decision-tree", "p4", "complete", "按已经画好的决策树（天气 → 湿度 / 风）判断游客当天是否去游园，用 if/elif 实现这棵树"),
    ("decision-tree", "p4", "write", "计算一组样本类别的信息熵（以 2 为底，保留 3 位小数），再按某个特征划分后算信息增益"),
    ("decision-tree", "p4", "fix", "用基尼指数在两个候选特征里选更好的划分特征，程序有 2 处错误"),
    ("knn", "p4", "complete", "k 近邻分类：根据水果的重量和甜度，用欧氏距离找最近的 k 个样本投票（平票时取距离最近的那个样本的类别）"),
    ("knn", "p4", "fix", "k 近邻判断电影类型（打斗镜头数、接吻镜头数），程序有 2 处错误"),
    ("linear-regression", "p4", "write", "最小二乘法：根据学习时长和成绩数据求回归直线 y = a·x + b（a、b 保留 2 位小数），并预测给定时长的成绩"),
    ("linear-regression", "p4", "complete", "评价拟合好坏：给定直线参数和数据点，计算均方误差 MSE 和平均绝对误差 MAE（保留 2 位小数）"),
    ("kmeans", "p4", "complete", "K-均值聚类的一轮：把二维点分给最近的中心，再把每个中心更新为组内平均（保留 2 位小数）"),
    ("kmeans", "p4", "write", "一维 K-均值聚类：给定初始中心，反复“分配—更新”直到分组不再变化，输出迭代轮数和最终各组成员"),
    ("classification-regression", "p4", "complete", "评价分类器：由真实标签和预测标签算准确率、精确率、召回率（正类为 1，保留 2 位小数）"),
    ("ml-workflow", "p4", "write", "用训练集找最佳阈值（让训练集准确率最高的整数阈值），再在测试集上算准确率"),
    ("features", "p4", "complete", "从 0/1 点阵图里提取特征：黑点总数、黑点占比、上半部分与下半部分黑点数，用来区分手写数字"),
    ("neuron", "p4", "complete", "人工神经元：加权求和加偏置，再用阶跃函数激活；用给定权重实现“与”运算并输出真值表"),
    ("neuron", "p4", "fix", "带 sigmoid 激活的神经元计算输出（保留 4 位小数），程序有 2 处错误"),
    ("perceptron", "p4", "complete", "感知机学习规则：用“错了就改权重”的规则训练“或”运算，输出每一轮的错误数和最终权重"),
    ("perceptron", "p4", "write", "用感知机给出的权重判断一组样本，统计分类正确的个数，并找出第一个分错的样本"),
    ("neural-network", "p4", "complete", "两层神经网络前向传播：输入 2 个数，隐藏层 2 个 ReLU 神经元，输出层 1 个神经元（权重在题面给出）"),
    ("neural-network", "p4", "write", "用两层网络（给定权重和阶跃激活）计算异或，验证单层做不到、两层可以：输出四种输入的结果"),
    ("image-recognition", "p4", "complete", "用 3×3 卷积核在灰度图上做卷积（不填充，步长 1），输出特征图"),
    ("image-recognition", "p4", "fix", "用卷积检测竖直边缘：程序里窗口下标有 1 处错误、求和有 1 处错误"),
    ("cnn", "p4", "write", "2×2 最大池化（步长 2）：把特征图缩小一半"),
    ("pixels", "p4", "complete", "彩色图转灰度（Gray = 0.299R + 0.587G + 0.114B，取整）再按阈值二值化，输出 0/1 图"),
    ("vision", "p4", "write", "目标定位：在 0/1 图里找出所有 1 组成的目标的外接矩形（上、下、左、右边界），没有目标输出 none"),
    ("face-recognition", "p4", "complete", "人脸比对：把待识别人脸的特征向量和人脸库逐一算欧氏距离，最近且小于阈值的就是这个人，否则输出“陌生人”"),
    ("speech", "p4", "complete", "语音端点检测：把采样值按帧计算平均能量，能量超过阈值的连续帧算一段语音，输出每段的起止帧"),
    ("sensors-control", "p4", "complete", "恒温箱控制（带回差）：温度低于下限开加热，高于上限关加热，中间保持原状态；逐条读数输出开 / 关"),
    ("sensors-control", "p4", "fix", "光线传感器控制路灯：亮度低于阈值开灯、连续 3 次高于阈值才关灯，程序有 2 处错误"),
    ("iot", "p4", "write", "智慧农业：读入多个传感器的上报记录（编号 数值），按编号输出平均值，并列出低于阈值需要浇水的地块"),
    ("tokenization", "p4", "complete", "正向最大匹配分词：给定词典和句子，从左往右每次取最长的词典词，切不出的单字单独成词"),
    ("tokenization", "p4", "write", "英文词频统计：转成小写、去掉标点后统计词频，输出出现次数最多的前 3 个词（次数相同按字母序）"),
    ("llm", "p4", "complete", "二元语法（bigram）语言模型：统计语料里每个词后面跟的词，给定一个词输出最可能的下一个词（并列取字典序最小）"),
    ("llm", "p4", "write", "用 bigram 贪心续写：从给定开头词出发，每次接最常见的下一个词，续写 n 个词（没有后继就停）"),
    ("attention", "p4", "complete", "注意力权重：用点积算查询向量和每个词向量的相似度，再做 softmax 得到注意力权重（保留 3 位小数）"),
    ("reinforcement-learning", "p4", "complete", "井字棋裁判：读入 3×3 棋盘，判断 X 赢、O 赢、平局还是未结束"),
    ("reinforcement-learning", "p4", "write", "Q 学习更新：按给定的若干条经验（状态 动作 奖励 下一状态），用 Q ← Q + α(r + γ·max Q' − Q) 更新 Q 表并输出"),
    ("ai-platform", "p4", "complete", "解析 AI 开放平台返回的 JSON 识别结果：输出置信度最高的标签，并列出置信度不低于阈值的全部标签"),
    ("privacy", "p4", "complete", "个人信息脱敏：手机号保留前 3 位和后 4 位、姓名只留姓、身份证号只留前 6 位和后 4 位"),
    ("privacy", "p4", "write", "密码强度检测：按长度、是否含大写 / 小写 / 数字 / 符号打分，输出强 / 中 / 弱及缺少的种类"),
    # ---------------- p3：初中，简单
    ("tokenization", "p3", "complete", "句子里的词已经用空格分开，统计一共多少个词、多少个不同的词，并输出出现最多的词"),
    ("llm", "p3", "complete", "“下一个词”猜猜看：给出若干个“词 下一个词”的词对，统计某个词后面最常跟哪个词"),
    ("attention", "p3", "complete", "词向量相似度：用两个向量对应相乘再相加（点积）找出和“查询词”最相似的词"),
    ("decision-tree", "p3", "complete", "按画好的决策树推荐出行方式（看距离和天气）：用 if…elif…else 实现"),
    ("knn", "p3", "complete", "最近邻判断：根据身高和体重，找出离新同学最近的已知同学（距离用差的平方和），输出他所在的运动队"),
    ("kmeans", "p3", "fix", "把一组数分给最近的中心（两个中心），程序有 1 处错误"),
    ("knowledge-graph", "p3", "complete", "知识图谱查询：给出“实体 关系 实体”三元组，回答某个城市属于哪个省"),
    ("face-recognition", "p3", "complete", "人脸特征比对：两个特征向量对应项差的绝对值加起来，小于阈值就判为同一个人"),
    ("neuron", "p3", "complete", "人工神经元打分：几个输入乘以权重再相加，超过阈值就输出 1，否则输出 0"),
    ("neural-network", "p3", "fix", "两个神经元串起来：第一个的输出作为第二个的输入，程序有 1 处错误"),
    ("image-recognition", "p3", "complete", "灰度图二值化：亮度不小于阈值的像素变成 1，否则变成 0，并统计 1 的个数"),
    ("features", "p3", "complete", "用特征分辨水果：根据颜色值和直径，按给定规则判断是苹果、橙子还是葡萄"),
    ("reinforcement-learning", "p3", "complete", "游戏得分与奖励：小车每走一步按格子得到奖励（+1 / -1 / +10 终点），统计总奖励和是否到达终点"),
    ("sensors-control", "p3", "complete", "智能环境播报：读入温度和湿度，按阈值输出“适宜”“偏热”“偏冷”“潮湿”等播报"),
    ("iot", "p3", "complete", "物联网报警器：读入一串传感器读数，统计超过阈值的次数，连续 3 次超过就输出报警"),
    ("privacy", "p3", "complete", "手机号脱敏：把 11 位手机号中间 4 位换成 ****"),
    ("data-analysis", "p3", "complete", "跳绳成绩分析：求平均数（保留 1 位小数）、最高分和高于平均的人数"),
    ("searching", "p3", "complete", "顺序查找：在书架编号列表里找一本书，输出它是第几本（找不到输出 0）和比较了几次"),
    ("classification-regression", "p3", "complete", "判断分类结果准不准：比较真实类别和模型预测，输出预测对了几个和准确率（百分数，保留 1 位小数）"),
    ("speech", "p3", "complete", "有没有人在说话：一串声音振幅，绝对值超过阈值的算“有声音”，输出有声音的采样点个数和第一次出现的位置"),
    ("ai-platform", "p3", "complete", "解析识别结果：每行“标签 置信度”，输出置信度最高的标签和它的置信度"),
    # ---------------- p4：浙教版必修 1 / 必修 2 补题（11-29 加；只能往末尾追加，缓存键含序号）
    ("python-basics", "p4", "complete", "解析算法·答题卡填涂识别：读入一个信息点区域每个像素的 R G B，按 灰度 = 0.299R + 0.587G + 0.114B 算灰度，小于 132 算黑色像素；黑色像素不少于区域像素总数的 64% 判定为已填涂；输出黑色像素个数和“已填涂 / 未填涂”"),
    ("what-is-algorithm", "p4", "write", "枚举算法·纸币兑换：把 n 元整钱兑换成 5 元、2 元、1 元的零钱（每种至少 1 张），枚举输出所有方案（按 5 元张数、再按 2 元张数从小到大，每行“5 元张数 2 元张数 1 元张数”），最后输出方案总数；没有方案输出 0"),
    ("binary", "p4", "write", "数制转换：每行给一个数和它的进制（2 / 10 / 16），把它转换成另外两种进制，按 二进制 十进制 十六进制 的顺序输出一行（十六进制用大写字母，不带前缀）"),
    ("binary", "p4", "complete", "网页颜色码：读入若干个形如 #1E90FF 的十六进制颜色码，按位权展开把每两位转成十进制，输出 R G B 三个十进制分量"),
    ("info-and-data", "p4", "complete", "数据存储量计算（未压缩）：读入若干条记录——text 一串文字（汉字按 2 字节、ASCII 字符按 1 字节）、audio 采样频率 量化位数 声道数 秒数、image 宽 高 每像素位数；输出每条占用的字节数，以及换算成 KB 的值（1024 进制，保留 2 位小数）"),
    ("computational-thinking", "p4", "complete", "“动动有奖”计步奖励（抽象建模 → 设计算法 → 编程）：读入 n 天的步数，满 1000 步奖 0.3 金，之后每再满 2000 步加 0.1 金，单日最多 3 金，不足 1000 步没有奖励；输出每天奖金和 n 天总奖金（保留 1 位小数）"),
    ("iot", "p4", "complete", "室内环境实时监测系统：先读入传感器表（编号 名称 报警下限 报警上限），再读入上报记录（编号 数值 时间），逐条判断是否超出该传感器的报警范围并输出报警记录；最后按编号输出每个传感器的记录条数和平均值（保留 1 位小数）"),
    ("sensors-control", "p4", "write", "智能大棚温控：传感器每隔一段时间送来一个温度读数，超过 40℃ 输出“降温”，低于 18℃ 输出“加温”，否则输出“保持”；读到 end 结束，最后输出降温、加温各几次"),
    ("python-basics", "p4", "complete", "网络应用请求解析：读入若干条形如 /input?id=1&val=22.5 的请求地址，解析出传感器编号和数值；路径不是 /input 或缺少 id / val 参数的输出 error；最后按编号从小到大输出每个传感器最后一次上报的值"),
]

DRAFT_INSTR = """你是高中 / 初中信息技术（人工智能通识）课的出题老师，给在线判题系统出 **Python 编程题**。
只输出一个 JSON 对象（不要多余文字），字段：
{
  "slug": "2～4 个英文小写单词用连字符连起来，概括这道题（例如 knn-fruit）",
  "title": "中文标题，12 字以内",
  "goal": "题面（中文）：先一句话交代情境和要帮谁做什么，再说清做什么；然后单独写“输入：……”“输出：……”两段，格式要精确到每行写什么、用空格还是换行分开、小数保留几位、找不到 / 为空时输出什么。不写教材页码。",
  "starter": "学生拿到的起始代码（见下面的模式要求）",
  "solution": "完整、正确的参考答案",
  "tests": [{"name": "用例名（中文，说明测的是什么）", "stdin": "输入，每行以换行结尾", "hidden": false}, ...],
  "hints": ["提示 1", "提示 2"],
  "compare": "trim"
}
硬性要求：
- Python 3，只用 input() / print()；只许 import math、collections、json 这类标准库，不用 random、不读写文件、不用 eval / exec / open、不用 class。
- 同样的输入必须得到同样的输出；输出格式简单明确（小数一律用 f"{x:.Nf}" 或 round 后按题面位数格式化，避免 -0.00）。
- tests 恰好 5 个：前 3 个 hidden=false（第一个就是题面里那个典型情况），后 2 个 hidden=true（边界 / 特殊情况）；
  输入规模很小（每个用例几行、数字不大）；输入必须严格符合题面写的格式；不要写 expected（会用参考答案真跑出来）。
- hints 1～2 条，大白话，不直接给出整段代码。
- compare 一般用 "trim"（比较时忽略首尾空白）；只有输出是一串用空格分开的数而且行内空格数量不重要时才用 "tokens"。
- 代码变量名用有意义的英文，注释用中文；缩进 4 个空格；不要有行尾空格。
- 题面要简洁好读（高中不超过 400 字、初中不超过 260 字，含输入输出说明）：不要为平票、并列这类特殊情况设计复杂的附加规则，
  能用数据自然避开就避开（例如 k 取奇数、数据里没有等距）；确实要处理的特殊情况用一句话说清。
模式要求：
- complete（补全）：starter = 参考答案把 1～3 处关键代码换成 `# TODO：大白话说明这里要做什么` 加一个能让程序照常运行的占位（如 `pass`、`total = 0`），
  starter 必须没有语法错误、能运行，但不能通过用例。
- fix（改错）：starter = 参考答案里故意改出题目想法里说的那几处**逻辑错误**（不是语法错误；例如边界写错、变量用错、少一步），
  goal 里写明“下面的程序有 N 处错误，找出来改正”；starter 必须能正常运行完（不能死循环、不能报错退出），且至少一个可见用例输出不对；
  错误处不要加注释暴露位置。
- write（从零写）：starter 只给读入数据的几行和 `# TODO` 说明（或一个空函数框架），主要逻辑让学生自己写。
"""

CHECK_INSTR = """你是一名认真的学生。根据题面、起始代码和样例，写出完整正确的 Python 3 程序（只用 input() / print()，只用标准库）。
只输出 JSON：{"code": "完整程序"}"""


def notes_for(profile_id: str, path: Path) -> str:
    """课程包 codelab_notes.md 里通用部分 + 本学段小节。"""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^## ", text)
    head = parts[0].strip()
    sec = next((p for p in parts[1:] if p.split("\n", 1)[0].strip() == profile_id), "")
    return head + ("\n\n本学段要求：\n" + sec.split("\n", 1)[1].strip() if sec else "")


def draft_prompt(topic, profile, mode: str, idea: str, notes: str, lecture: str) -> str:
    lim = "参考答案不超过 40 行（不含空行和注释）" if profile.id == "p4" else "参考答案 10～22 行，学生要写 / 改的部分 2～5 行，题意要非常直白"
    return (
        f"学段：{profile.name}（{profile.audience}）\n知识点：{topic.title}——{topic.summary}\n"
        f"模式：{mode}\n题目想法：{idea}\n篇幅：{lim}\n\n课程的出题约定：\n{notes}\n\n"
        f"这个知识点本学段讲义（供你把握深度和用词，题面不必照抄）：\n{lecture[:3500]}"
    )


# ---------------------------------------------------------------- 本地检查
def _run(code: str, stdin: str):
    from app.coderun import runner

    for _ in range(20):
        try:
            return runner.run(code, "py", stdin)
        except runner.BusyError:
            import time

            time.sleep(0.5)
    raise RuntimeError("运行器一直忙")


_run_sem = asyncio.Semaphore(2)


async def run_py(code: str, stdin: str):
    async with _run_sem:
        return await asyncio.to_thread(_run, code, stdin)


def _code_lines(code: str) -> int:
    return sum(1 for ln in code.splitlines() if ln.strip() and not ln.strip().startswith("#"))


def _clean(code: str) -> str:
    return "\n".join(ln.rstrip() for ln in str(code).replace("\r\n", "\n").split("\n")).strip("\n") + "\n"


def static_problems(d: dict, mode: str, profile_id: str) -> list[str]:
    from app.coderun.precheck import precheck_python

    errs = []
    for k in ("slug", "title", "goal", "starter", "solution", "tests"):
        if not d.get(k):
            errs.append(f"缺少 {k}")
    if errs:
        return errs
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", str(d["slug"])):
        errs.append("slug 只能是小写英文单词加连字符")
    tests = d["tests"]
    if not isinstance(tests, list) or len(tests) != 5:
        errs.append("tests 要恰好 5 个")
    else:
        hid = [bool(t.get("hidden")) for t in tests]
        if hid != [False, False, False, True, True]:
            errs.append("tests 前 3 个 hidden=false，后 2 个 hidden=true")
        names = [str(t.get("name") or "") for t in tests]
        if len(set(names)) != 5 or not all(names):
            errs.append("用例 name 要有且不重复")
        for t in tests:
            if not isinstance(t.get("stdin"), str) or not t["stdin"].strip():
                errs.append(f"用例「{t.get('name')}」stdin 要是非空字符串")
    hints = d.get("hints") or []
    if not isinstance(hints, list) or not 1 <= len(hints) <= 2:
        errs.append("hints 要 1～2 条")
    if d.get("compare", "trim") not in ("trim", "tokens", "exact"):
        errs.append("compare 只能是 trim / tokens / exact")
    for k in ("starter", "solution"):
        code = str(d[k])
        if re.search(r"(?m)^\s*(import|from)\s+random\b", code):
            errs.append(f"{k} 不能用 random")
        why = precheck_python(code)
        if why:
            errs.append(f"{k} 预检不过：{why}")
        if re.search(r"(?m)^\s*class\s", code):
            errs.append(f"{k} 不要用 class")
    limit = 40 if profile_id == "p4" else 24
    if _code_lines(d["solution"]) > limit:
        errs.append(f"参考答案 {_code_lines(d['solution'])} 行（不含空行注释），超过 {limit} 行")
    if mode == "complete" and "TODO" not in d["starter"]:
        errs.append("complete 题的 starter 要有 # TODO 标出要补的地方")
    if mode == "fix" and "TODO" in d["starter"]:
        errs.append("fix 题的 starter 不要有 TODO（错误处不要暴露）")
    glim = 450 if profile_id == "p4" else 300
    if len(d["goal"]) > glim:
        errs.append(f"题面 {len(d['goal'])} 字，太长（不超过 {glim} 字）：删掉例子里的推演过程、合并重复说明")
    if re.search(r"第\s*\d+\s*页", d["goal"]):
        errs.append("题面不要写教材页码")
    return errs


async def dynamic_check(d: dict, mode: str) -> tuple[list[str], list[str] | None]:
    """参考答案真跑出 expected；starter 不能全过（fix 题 starter 还要能跑完）。返回 (问题, expected 列表)。"""
    from app.coderun import runner

    errs: list[str] = []
    expected: list[str] = []
    for t in d["tests"]:
        r = await run_py(d["solution"], t["stdin"])
        if r.status != "ok":
            errs.append(f"参考答案在用例「{t['name']}」上 {r.status}：{(r.message or '')[:120]} {(r.stderr or '')[-300:]}")
            continue
        if not r.stdout.strip():
            errs.append(f"参考答案在用例「{t['name']}」上没有输出")
        if r.truncated:
            errs.append(f"用例「{t['name']}」输出太长")
        expected.append(r.stdout)
    if errs:
        return errs, None
    if len(set(e.strip() for e in expected)) < 2:
        errs.append("5 个用例的输出几乎都一样，测不出对错：换一些能区分程序对错的输入")
    cmp = d.get("compare", "trim")
    passes = 0
    vis_fail = False
    for t, exp in zip(d["tests"], expected):
        r = await run_py(d["starter"], t["stdin"])
        if mode == "fix" and r.status != "ok":
            errs.append(f"fix 题的 starter 必须能正常跑完，用例「{t['name']}」上 {r.status}：{(r.stderr or r.message or '')[-200:]}")
            break
        ok = r.status == "ok" and runner.outputs_match(r.stdout, exp, cmp)
        passes += ok
        if not ok and not t.get("hidden"):
            vis_fail = True
    if passes == len(expected):
        errs.append("starter 原样就能通过全部用例，等于没出题")
    elif mode == "fix" and not vis_fail:
        errs.append("fix 题的 starter 在可见用例上全对，学生看不出错在哪：让至少一个可见用例暴露错误")
    return errs, expected


async def cross_check(d: dict, expected: list[str]) -> list[str]:
    """luna 只看题面 + 可见用例 + starter 写答案，跑全部用例；返回对不上的说明。"""
    from app.coderun import runner

    vis = [f"输入：\n{t['stdin']}输出：\n{e}" for t, e in zip(d["tests"], expected) if not t.get("hidden")]
    msg = f"题面：\n{d['goal']}\n\n起始代码：\n```python\n{d['starter']}```\n\n样例：\n" + "\n---\n".join(vis)
    obj = await respond_json(CHECK_MODEL, CHECK_INSTR, msg, kind="lab-check", effort="low",
                             check=lambda r: [] if isinstance(r, dict) and isinstance(r.get("code"), str) else ["要 code"])
    code = obj["code"]
    out = []
    for t, e in zip(d["tests"], expected):
        r = await run_py(code, t["stdin"])
        if r.status != "ok" or not runner.outputs_match(r.stdout, e, d.get("compare", "trim")):
            got = r.stdout if r.status == "ok" else f"{r.status}：{(r.stderr or r.message or '')[-200:]}"
            out.append(f"用例「{t['name']}」（{'隐藏' if t.get('hidden') else '可见'}）输入 {t['stdin']!r}：参考答案输出 {e!r}，另一份按题面写的程序输出 {got[:300]!r}")
    return out


# ---------------------------------------------------------------- 落盘
class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper, data: str):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_Dumper.add_representer(str, _str)


def lab_yaml(lab_id: str, topic: str, profile_id: str, mode: str, d: dict, expected: list[str]) -> str:
    tests = []
    for t, e in zip(d["tests"], expected):
        row = {"name": str(t["name"]).strip(), "stdin": t["stdin"] if t["stdin"].endswith("\n") else t["stdin"] + "\n"}
        if t.get("hidden"):
            row["hidden"] = True
        row["expected"] = e
        tests.append(row)
    data = {
        "id": lab_id, "topic": topic, "title": str(d["title"]).strip(), "mode": mode, "lang": "py",
        "profiles": [profile_id], "goal": str(d["goal"]).strip() + "\n",
        "starter": _clean(d["starter"]), "solution": _clean(d["solution"]), "tests": tests,
        "compare": d.get("compare", "trim"), "hints": [str(h).strip() for h in d.get("hints") or []][:2],
        "time_limit_ms": 1000,
    }
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=1000)


def existing_ids() -> dict[str, Path]:
    out = {}
    for f in (PACK_DIR / "labs").glob("*/*.yaml"):
        out[f.stem] = f
    return out


async def make_lab(i: int, topic_id: str, profile_id: str, mode: str, idea: str, *, force: bool, dry: bool) -> dict:
    pk = light_pack()
    topic, profile = pk.topic(topic_id), pk.profile(profile_id)
    if topic is None or not topic.visible_to(profile_id):
        return {"idea": idea, "status": f"跳过：{topic_id} 不是 {profile_id} 可见的知识点"}
    key = f"{topic_id}.{profile_id}.{mode}.{i:03d}"
    cache_p = CACHE / f"{key}.json"
    state = read_json(cache_p, {}) or {}
    if state.get("written") and not force and Path(state["written"]).is_file():
        return {"key": key, "status": "cached", "file": state["written"]}
    notes = notes_for(profile_id, PACK_DIR / "prompts" / "codelab_notes.md")
    lecture = pk.notes_markdown(topic_id, profile_id) or ""
    msgs = [{"role": "user", "content": draft_prompt(topic, profile, mode, idea, notes, lecture)}]
    log: list[str] = []
    d = None
    expected = None
    for rnd in range(4):
        d = await respond_json(DRAFT_MODEL, DRAFT_INSTR, msgs, kind="lab-draft", effort="low",
                               check=lambda r: static_problems(r, mode, profile_id) if isinstance(r, dict) else ["要 JSON 对象"])
        errs, expected = await dynamic_check(d, mode)
        cross = []
        if not errs:
            cross = await cross_check(d, expected)
        if not errs and not cross:
            break
        why = errs or ["另一位老师只看题面、起始代码和可见样例写的程序和参考答案对不上（说明题面没说清、参考答案有错，或者隐藏用例超出了题面的约定）：", *cross]
        log.append(f"第 {rnd + 1} 版不过：" + "；".join(why)[:1500])
        RUN.note("labs", f"{key} 第 {rnd + 1} 版不过", why="；".join(why)[:300])
        msgs = msgs + [
            {"role": "assistant", "content": json.dumps(d, ensure_ascii=False)[:20000]},
            {"role": "user", "content": "这道题有问题，请改好后重新输出完整 JSON（只输出 JSON）：\n- " + "\n- ".join(why)
             + "\n改法：把题面的输入输出格式和特殊情况写得更清楚，或修正参考答案 / 用例；不要靠删减用例回避。"},
        ]
        expected = None
    state = {"key": key, "idea": idea, "draft": d, "expected": expected, "log": log}
    if expected is None:
        state["status"] = "FAIL"
        write_json(cache_p, state)
        RUN.problem("labs", f"{key}（{idea[:30]}）4 版都没过，不入库")
        return {"key": key, "status": "FAIL", "log": log}
    ids = existing_ids()
    base = f"{topic_id}-{d['slug']}" if not d["slug"].startswith(topic_id) else d["slug"]
    base = re.sub(r"-(complete|fix|write)$", "", base) + f"-{mode}"
    lab_id = base
    old = (read_json(cache_p, {}) or {}).get("written")
    k = 2
    while lab_id in ids and (not old or Path(old).stem != lab_id):
        lab_id = f"{base}-{k}"
        k += 1
    text = lab_yaml(lab_id, topic_id, profile_id, mode, d, expected)
    out = PACK_DIR / "labs" / topic_id / f"{lab_id}.yaml"
    state["status"] = "ok"
    if not dry:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        state["written"] = str(out)
    write_json(cache_p, state)
    RUN.note("labs", f"{key} → {lab_id}", rounds=len(log) + 1)
    return {"key": key, "status": "ok", "file": str(out), "rounds": len(log) + 1}


async def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="K12 Python 编程题库起草")
    ap.add_argument("--only", default="", help="只做这些知识点（逗号分隔）")
    ap.add_argument("--profiles", default="", help="只做这些学段（逗号分隔）")
    ap.add_argument("--limit", type=int, default=0, help="最多做几道（试跑用）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true", help="不写 yaml")
    a = ap.parse_args(argv)
    only = {x for x in a.only.split(",") if x}
    profs = {x for x in a.profiles.split(",") if x}
    RUN.args = {"labgen": vars(a)}
    todo = [(i, *x) for i, x in enumerate(IDEAS) if (not only or x[0] in only) and (not profs or x[1] in profs)]
    if a.limit:
        todo = todo[: a.limit]
    res = await asyncio.gather(*(make_lab(*x, force=a.force, dry=a.dry) for x in todo), return_exceptions=True)
    ok = fail = 0
    for x, r in zip(todo, res):
        if isinstance(r, Exception):
            fail += 1
            RUN.problem("labs", f"{x[1]}.{x[2]} {x[4][:30]}：{r!r}"[:400])
        elif r.get("status") in ("ok", "cached"):
            ok += 1
        else:
            fail += 1
    RUN.save()
    print(f"\n完成 {ok} 道，失败 {fail} 道；花费 ≈ {RUN.totals()['usd']} 美元；日志 {RUN.log_path()}")
    for p in RUN.problems:
        print("  -", p[:300])
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
