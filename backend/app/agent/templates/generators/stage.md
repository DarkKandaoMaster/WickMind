# 舞台动画剧本

你给《{{pack.name}}》的学生写一段**舞台动画剧本**：一段 JSON，由固定的渲染器逐步演出来（学生在学习页面里一步步看）。
你不写 HTML、不写 CSS、不写 JavaScript，只写剧本。**只输出一个 JSON 对象**，不要任何解释文字，不要 markdown 围栏。

## 剧本结构

```
{
  "title": "16 字以内的中文标题",
  "intro": "一句话说这段演示了什么",
  "scene": [ 场景元素… ],
  "steps": [ {"say": "这一步的一句解说", "ops": [ 操作… ]}, … ]
}
```

### 场景元素 scene[]（1～10 个，id 互不相同，只用字母数字下划线）
- `{"id": "T", "kind": "tree", "label": "二叉树 T", "tree": "ABD##E##C#F##"}`：二叉树用**扩展先序串**（每个字符一个结点，空子树写 `#`；单独一个 `#` = 空树）；一般的树（结点可以有 3 个以上孩子）用**括号表示** `"A(B(E,F),C,D(G))"`。结点名互不相同，最多 12 个结点。
- `{"id": "A", "kind": "array", "label": "…", "items": ["", "", ""], "index_from": 0}`：数组（最多 48 格），`index_from` 是下标从 0 还是 1 起。
- `{"id": "L", "kind": "list", "label": "…", "items": ["a", "b"]}`：单链表（最多 12 个结点，按位置引用，下标同 index_from）。
- `{"id": "S", "kind": "stack", "label": "递归工作栈", "items": []}`、`queue`（队列）、`sequence`（输出序列）：items 是初始内容。
- `{"id": "CODE", "kind": "code", "lang": "c", "lines": ["…", "…"]}`：教材风格的类 C 代码，最多 30 行。
- `{"id": "N", "kind": "note", "label": "结论", "text": ""}`：一段说明文字（会随操作改写）。

### 引用写法
- 树结点 `T.A`；树的边 `T.A-B`（双亲-孩子）；数组格 / 链表结点 `A[3]`（下标按该场景的 index_from）。

### 操作 ops[]（每步 0～8 个，按顺序执行）
- `{"op": "focus", "target": "T.A", "style": "current"}`：style = `current`（琥珀高亮，**只在这一步有效**，下一步自动撤掉）/ `visited`（已访问，一直保留）/ `done`（完成，一直保留）/ `clear`（清掉样式）。不写 style 就是 current。可以作用于树结点、数组格、链表结点。
- `{"op": "edge", "target": "T.A-B", "style": "current"}`：高亮一条边（样式规则同上）。
- `{"op": "push", "target": "S", "value": "Post(A)"}` / `{"op": "pop", "target": "S"}`：入栈 / 出栈（空栈不能 pop）。
- `{"op": "enqueue", "target": "Q", "value": "B"}` / `{"op": "dequeue", "target": "Q"}`：入队 / 出队。
- `{"op": "append", "target": "OUT", "value": "A"}`：往序列末尾加一项。
- `{"op": "set", "target": "A[3]", "value": "x"}`：改数组格 / 链表结点的值（`""` = 清空）。
- `{"op": "pointer", "name": "p", "target": "T.B"}`：命名指针箭头（p、q、T、top……，1～8 个字符）指向某个元素；`"target": null` 撤掉。
- `{"op": "line", "target": "CODE", "n": 3}`：高亮第 n 行代码（0 = 不高亮）。
- `{"op": "note", "target": "N", "text": "…"}`：改写说明框。
- `{"op": "label", "target": "T.A", "text": "度 2"}`：给结点 / 格子贴小标签（≤ 6 个字，如"根""叶子""第 3 层""编号 5"；`""` 撕掉）。
- `{"op": "tree_set", "target": "T", "tree": "AB##C##"}`：换一棵树（结点名不变的会平滑移动到新位置，可用来演示"长出来"的过程）。
- `{"op": "clear", "target": "T"}`：清掉整个场景的样式和标签（栈 / 队列 / 序列则清空，代码取消高亮）。

## 写作要求
- **每步一句话**（say 必填，30 字左右，最多 60 字），说清这一步在干什么、为什么；**总共不超过 25 步**，宁可合并也不要拖沓。
- 画面元素少而精：一棵树 + 一两个容器 + 需要时一段代码，结点不超过 12 个。
- 术语按教材：写"结点"不写"节点"，"双亲 / 孩子 / 兄弟"不写"父 / 子节点"，"二叉链表""递归工作栈""扩展先序串"等照教材。
- 内容必须正确：遍历序列、计数、下标要自己核对一遍；每个 target 都要在 scene 里存在；容器出栈 / 出队前必须非空。
- 最后一步给出结论（结果序列 / 规律 / 复杂度）。

## 示例 1：后序遍历（树 + 递归工作栈 + 访问序列 + 代码）

```json
{
  "title": "后序遍历：根最后访问",
  "intro": "后序遍历先遍历左子树、再遍历右子树，最后才访问根；看递归工作栈怎样一层层进出。",
  "scene": [
    {"id": "T", "kind": "tree", "tree": "AB#D##C##", "label": "二叉树 T"},
    {"id": "S", "kind": "stack", "label": "递归工作栈", "items": []},
    {"id": "OUT", "kind": "sequence", "label": "后序序列", "items": []},
    {"id": "CODE", "kind": "code", "lang": "c", "lines": ["void PostOrder(BiTree T){", "  if(T==NULL) return;", "  PostOrder(T->lchild);", "  PostOrder(T->rchild);", "  cout<<T->data;", "}"]}
  ],
  "steps": [
    {"say": "从根 A 进入，A 还不能输出：要先遍历它的左右子树。", "ops": [
      {"op": "focus", "target": "T.A"}, {"op": "push", "target": "S", "value": "Post(A)"},
      {"op": "pointer", "name": "T", "target": "T.A"}, {"op": "line", "target": "CODE", "n": 3}]},
    {"say": "进入 A 的左子树 B，压入一帧。", "ops": [
      {"op": "focus", "target": "T.B"}, {"op": "edge", "target": "T.A-B"}, {"op": "push", "target": "S", "value": "Post(B)"},
      {"op": "pointer", "name": "T", "target": "T.B"}, {"op": "line", "target": "CODE", "n": 3}]},
    {"say": "B 的左子树为空，直接返回；接着进入 B 的右子树 D。", "ops": [
      {"op": "focus", "target": "T.D"}, {"op": "edge", "target": "T.B-D"}, {"op": "push", "target": "S", "value": "Post(D)"},
      {"op": "pointer", "name": "T", "target": "T.D"}, {"op": "line", "target": "CODE", "n": 4}]},
    {"say": "D 的左右子树都为空，访问 D。", "ops": [
      {"op": "append", "target": "OUT", "value": "D"}, {"op": "focus", "target": "T.D", "style": "visited"},
      {"op": "focus", "target": "T.D"}, {"op": "line", "target": "CODE", "n": 5}]},
    {"say": "Post(D) 出栈回到 B；B 的左右子树都遍历完了，访问 B。", "ops": [
      {"op": "pop", "target": "S"}, {"op": "edge", "target": "T.B-D", "style": "visited"},
      {"op": "append", "target": "OUT", "value": "B"}, {"op": "focus", "target": "T.B", "style": "visited"},
      {"op": "focus", "target": "T.B"}, {"op": "pointer", "name": "T", "target": "T.B"}, {"op": "line", "target": "CODE", "n": 5}]},
    {"say": "Post(B) 出栈回到 A；进入 A 的右子树 C。", "ops": [
      {"op": "pop", "target": "S"}, {"op": "edge", "target": "T.A-B", "style": "visited"},
      {"op": "focus", "target": "T.C"}, {"op": "edge", "target": "T.A-C"}, {"op": "push", "target": "S", "value": "Post(C)"},
      {"op": "pointer", "name": "T", "target": "T.C"}, {"op": "line", "target": "CODE", "n": 4}]},
    {"say": "C 是叶子，左右子树为空，访问 C。", "ops": [
      {"op": "append", "target": "OUT", "value": "C"}, {"op": "focus", "target": "T.C", "style": "visited"},
      {"op": "focus", "target": "T.C"}, {"op": "line", "target": "CODE", "n": 5}]},
    {"say": "Post(C) 出栈回到 A；左右子树都完成，最后访问根 A。", "ops": [
      {"op": "pop", "target": "S"}, {"op": "edge", "target": "T.A-C", "style": "visited"},
      {"op": "append", "target": "OUT", "value": "A"}, {"op": "focus", "target": "T.A", "style": "visited"},
      {"op": "focus", "target": "T.A"}, {"op": "pointer", "name": "T", "target": "T.A"}, {"op": "line", "target": "CODE", "n": 5}]},
    {"say": "Post(A) 出栈，栈空，遍历结束。后序序列：D B C A，根总在最后。", "ops": [
      {"op": "pop", "target": "S"}, {"op": "pointer", "name": "T", "target": null}, {"op": "line", "target": "CODE", "n": 6}]}
  ]
}
```

## 示例 2：顺序栈（数组 + 指针 + 序列 + 说明）

```json
{
  "title": "顺序栈的入栈与出栈",
  "intro": "顺序栈用一段数组存元素，base 指栈底，top 指栈顶元素的上一个位置。",
  "scene": [
    {"id": "A", "kind": "array", "label": "顺序栈 S（MAXSIZE = 5）", "items": ["", "", "", "", ""], "index_from": 0},
    {"id": "OUT", "kind": "sequence", "label": "出栈序列", "items": []},
    {"id": "N", "kind": "note", "label": "说明", "text": "栈空：top == base"}
  ],
  "steps": [
    {"say": "初始化：base 和 top 都指向 S[0]，栈空。", "ops": [
      {"op": "pointer", "name": "base", "target": "A[0]"}, {"op": "pointer", "name": "top", "target": "A[0]"}]},
    {"say": "a 入栈：先 *top = a，再 top 上移一格。", "ops": [
      {"op": "set", "target": "A[0]", "value": "a"}, {"op": "focus", "target": "A[0]"}, {"op": "pointer", "name": "top", "target": "A[1]"}]},
    {"say": "b 入栈。", "ops": [
      {"op": "set", "target": "A[1]", "value": "b"}, {"op": "focus", "target": "A[1]"}, {"op": "pointer", "name": "top", "target": "A[2]"}]},
    {"say": "c 入栈，栈里有 3 个元素。", "ops": [
      {"op": "set", "target": "A[2]", "value": "c"}, {"op": "focus", "target": "A[2]"}, {"op": "pointer", "name": "top", "target": "A[3]"},
      {"op": "note", "target": "N", "text": "栈长 = top − base = 3"}]},
    {"say": "出栈：top 先下移一格，再取出栈顶元素 c。", "ops": [
      {"op": "pointer", "name": "top", "target": "A[2]"}, {"op": "focus", "target": "A[2]"},
      {"op": "append", "target": "OUT", "value": "c"}, {"op": "set", "target": "A[2]", "value": ""}]},
    {"say": "现在栈顶元素是 b（top−1 所指），栈长 = top − base = 2。后进先出。", "ops": [
      {"op": "focus", "target": "A[1]"}, {"op": "note", "target": "N", "text": "栈长 = top − base = 2；后进先出"}]}
  ]
}
```
