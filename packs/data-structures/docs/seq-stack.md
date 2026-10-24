# 3.2 顺序栈的表示和实现

### 要点：栈的抽象数据类型（教材 p65）

```
ADT Stack{
  数据对象：D={ai | ai∈ElemSet, i=1,2,…,n, n≥0}
  数据关系：R={<ai-1,ai> | ai-1,ai∈D, i=2,…,n}，约定 an 端为栈顶，a1 端为栈底
  基本操作：InitStack(&S)、DestroyStack(&S)、ClearStack(&S)、StackEmpty(S)、
            StackLength(S)、GetTop(S)（返回栈顶元素，不修改栈顶指针）、
            Push(&S,e)（插入 e 为新的栈顶元素）、Pop(&S,&e)（删除栈顶元素并用 e 返回）、
            StackTraverse(S)（从栈底到栈顶依次访问）
}ADT Stack
```

栈有两种存储表示：顺序栈和链栈。

### 要点：顺序栈的存储结构（教材 p66）

顺序栈用一组地址连续的存储单元依次存放自栈底到栈顶的元素。因为 C 数组下标从 0 开始，用 top = 0 表示空栈不方便，教材另设栈底指针 base：

```c
#define MAXSIZE 100          // 顺序栈存储空间的初始分配量
typedef struct {
    SElemType *base;         // 栈底指针
    SElemType *top;          // 栈顶指针
    int stacksize;           // 栈可用的最大容量
}SqStack;
```

约定：
- base 始终指向栈底；base 为 NULL 表示栈结构不存在。
- top 初值指向栈底；入栈 top 增 1，出栈 top 减 1。
- **栈空：top == base**；**栈满：top − base == stacksize**。
- 栈非空时，**top 始终指向栈顶元素的下一个位置**。

### 教材例子：图 3.3 元素与栈指针的对应关系（教材 p66）

栈的容量为 5（自下而上 5 个单元，base 始终指向最下面一格）：

- （a）空栈：top 与 base 指向同一格（最下面一格）。
- （b）A 进栈：A 在最下面一格，top 指向 A 上面一格。
- （c）B、C、D、E 依次进栈：A～E 自下而上占满 5 格，top 指向 E 的上方（数组之外的下一个位置），此时 top − base = 5 = stacksize，栈满。
- （d）E、D、C 依次出栈：只剩 A、B，top 指向 B 上面一格。

```
(c) 栈满时              (d) 出栈 3 次后
top → (数组外)
      | E |                   |   |
      | D |                   |   |
      | C |             top → |   |
      | B |                   | B |
base →| A |             base →| A |
```

### 算法与复杂度：算法 3.1～3.4（教材 p66–68）

```c
Status InitStack(SqStack &S)                      // 算法 3.1
{
    S.base=new SElemType[MAXSIZE];
    if(!S.base) exit(OVERFLOW);
    S.top=S.base;                                 // 空栈
    S.stacksize=MAXSIZE;
    return OK;
}
Status Push(SqStack &S,SElemType e)               // 算法 3.2
{
    if(S.top-S.base==S.stacksize) return ERROR;   // 栈满
    *S.top++=e;                                   // 先存入，再 top 加 1
    return OK;
}
Status Pop(SqStack &S,SElemType &e)               // 算法 3.3
{
    if(S.top==S.base) return ERROR;               // 栈空
    e=*--S.top;                                   // 先 top 减 1，再取出
    return OK;
}
SElemType GetTop(SqStack S)                       // 算法 3.4
{
    if(S.top!=S.base) return *(S.top-1);          // 栈顶指针不变
}
```

入栈、出栈、取栈顶都只在栈顶操作，不移动元素，时间复杂度均为 **O(1)**，比顺序表的插入删除简单得多。顺序栈受最大容量限制，满员时虽可重新分配空间，但工作量大；无法预估最大容量时应使用链栈（p68）。

### 易错点

- `*S.top++=e` 是先赋值再加 1；`e=*--S.top` 是先减 1 再取值，因为 top 指向栈顶元素的**下一个**位置。
- 取栈顶要返回 `*(S.top-1)`，不是 `*S.top`；GetTop 不修改 top，Pop 修改 top。
- 入栈前判满、出栈前判空，两个条件不要写反。
- 有的教材让 top 指向栈顶元素本身（空栈 top = −1），入栈时先加 1 再存；做题时要看清题目的约定。例如用向量 V[1..n] 存栈、top 初值为 n+1 时，进栈应 `top--; V[top]=x;`（教材习题 1（9），p102）。

### 思考题

1. 两个栈共享一个数组 V[m]，栈底分别在数组两端、向中间生长，top[0] = −1 表示 0 号栈空，top[1] = m 表示 1 号栈空。栈满的条件是什么？写出双栈的进栈和出栈算法（教材算法设计题（1），p103）。
2. 判定一个字符序列是否为回文（如 "abba"、"abdba"），怎样借助栈来实现？（教材算法设计题（2），p103）
