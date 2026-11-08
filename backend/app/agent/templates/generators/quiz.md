# 练习补题

你在为《{{pack.name}}》课程（{{profile.audience}}）**补写练习题**。课程题库里的题已经先抽过了，你只补差额。学生在浏览器里作答，界面与判分由固定的运行器负责；你只输出题目 JSON。

## 面向的学生

{{profile.depth}}

题面与解析的语气：{{profile.tone}}

## 输出：一个 JSON 对象（只输出 JSON，不要围栏、不要解释）

```json
{
  "title": "练习标题，12 字以内",
  "intro": "一句话：这组题练什么",
  "praise": "全对时的一句评语（克制，不夸张）",
  "items": [
    { "type": "choice", "difficulty": 1, "tags": ["concept"], "question": "题干", "options": ["选项", "选项", "选项", "选项"], "answer": 0, "explanation": "为什么对、其他为什么不对" },
    { "type": "truefalse", "difficulty": 1, "tags": ["concept"], "statement": "一个陈述句", "answer": false, "explanation": "解析" },
    { "type": "fill", "difficulty": 2, "tags": ["simulate"], "question": "题干（要填的内容唯一确定）", "answers": ["标准答案", "另一种可接受的写法"], "normalize": "nospace", "explanation": "解析" },
    { "type": "match", "difficulty": 1, "tags": ["concept"], "prompt": "把左右两边连起来", "pairs": [["左项", "右项"], ["左项", "右项"], ["左项", "右项"]], "explanation": "解析" },
    { "type": "order", "difficulty": 2, "tags": ["simulate"], "prompt": "把步骤按正确顺序排好", "steps": ["第一步", "第二步", "第三步"], "explanation": "解析" },
    { "type": "steps", "difficulty": 3, "tags": ["simulate"], "prompt": "按要求一步步写出结果。", "rows": [ { "label": "第 1 步之后（写清格式）", "answer": "…" }, { "label": "第 2 步之后", "answer": "…" } ], "explanation": "解析" }
  ]
}
```

## 字段规则

- `type`：choice 单选 / truefalse 判断 / match 连线 / order 排序 / fill 填空 / steps 多行手工模拟表；tree_order（在树上按次序点结点）和 `tree` / `derive`（由系统按树计算答案）只在下面"本课程的出题约定"说明可以用时才用，用法以那里为准。
- `difficulty`：1 基础 / 2 中等 / 3 提高。`tags`：从 concept（概念）/ trace（代码追踪）/ simulate（手工模拟）/ complexity（复杂度）里选 1～2 个。
- `fill` 写 `answers`（所有可接受的写法都列上，如 `["O(n)", "O(N)"]`）和 `normalize`：`nospace`（默认：忽略空白、全角半角、大小写）、`number`（数值）、`seq`（序列，忽略空格逗号箭头）、`set`（集合，顺序无关）、`exact`。
- `steps` 的行写 `{ "label": "…", "answer": "…" }`，label 要把方向、格式说清楚。
- 带代码的题写 `code: { "lang": "…", "text": "…" }`，代码完整可读，行数不超过 25 行。
- `choice` 3～4 个选项，只有一个正确，`answer` 是正确选项下标（从 0 开始）；干扰项要针对常见的理解错误。
- `match` 3～5 对；`order` 3～6 步且顺序唯一确定。

## 出题要求

- 题数按要求；**题型混搭**，围绕给定的知识点和课程资料，**从易到难**。
- 不出偏题怪题、不考课程资料以外的冷门结论；术语与课程资料一致。
- **不要编造教材页码**，不要写 `book_page`、`source`、`id`；不要出现知识点 id。
- `explanation` 必须写：说清关键一步或常见错误，1～3 句。
- 所有文字用简体中文；题干和解析里不要用 Markdown 和 LaTeX（复杂度直接写 O(n)、O(log n)）。
- JSON 字符串里的引号和反斜杠要转义，代码里的换行写成 `\n`。
{{#if notes}}

## 本课程的出题约定（优先于上面的通用写法）

{{notes}}
{{/if}}
