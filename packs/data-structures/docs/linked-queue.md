# 3.6 链队的表示和实现

### 要点：链队的存储结构（教材 p81）

采用链式存储结构实现的队列称为**链队**，通常用单链表表示（图 3.15）。一个链队需要**队头、队尾两个指针**才能唯一确定。和单链表一样，为了操作方便给链队**添加一个头结点**，头指针始终指向头结点。

```c
typedef struct QNode {
    QElemType data;
    struct QNode *next;
}QNode,*QueuePtr;
typedef struct {
    QueuePtr front;           // 队头指针（指向头结点）
    QueuePtr rear;            // 队尾指针（指向队尾结点）
}LinkQueue;
```

链队的操作是单链表插入（在表尾）和删除（在表头）的特殊情况，只是要进一步修改尾指针或头指针。

### 教材例子：图 3.16 队列运算时指针的变化（教材 p82）

```
(a) 空队列：     front ┐
                rear  ┴→ [头结点|^]
(b) x 入队：     front → [头结点| ] → [x|^] ← rear
(c) y 入队：     front → [头结点| ] → [x| ] → [y|^] ← rear
(d) x 出队：     front → [头结点| ] → [y|^] ← rear      （x 结点释放回存储池）
```

空队列时 front 与 rear 都指向头结点；入队只动 rear，出队只改头结点的 next。

### 算法与复杂度：算法 3.16～3.19（教材 p82–83）

```c
Status InitQueue(LinkQueue &Q)                 // 算法 3.16
{
    Q.front=Q.rear=new QNode;                  // 头结点，队头队尾都指向它
    Q.front->next=NULL;
    return OK;
}
Status EnQueue(LinkQueue &Q,QElemType e)       // 算法 3.17
{
    p=new QNode; p->data=e;
    p->next=NULL; Q.rear->next=p;              // 插到队尾
    Q.rear=p;                                  // 修改队尾指针
    return OK;
}
Status DeQueue(LinkQueue &Q,QElemType &e)      // 算法 3.18
{
    if(Q.front==Q.rear) return ERROR;          // 队空
    p=Q.front->next;                           // p 指向队头元素
    e=p->data;
    Q.front->next=p->next;                     // 修改头结点的指针域
    if(Q.rear==p) Q.rear=Q.front;              // 最后一个元素被删，队尾指针指回头结点
    delete p;
    return OK;
}
QElemType GetHead(LinkQueue Q)                 // 算法 3.19
{   if(Q.front!=Q.rear) return Q.front->next->data; }
```

各操作均为 **O(1)**。与循环队列相比：链队入队前**不需要判断队满**，出队后要释放结点空间；不需要预设最大长度，元素个数可以自由扩充。

### 易错点

- 出队时若删掉的是**最后一个元素**，队尾指针也会丢失（还指着已释放的结点），必须让 `Q.rear=Q.front`（p83）。所以链队删除时"头、尾指针**可能**都要修改"（教材习题 1（11），p102）。
- 链队判空是 `Q.front==Q.rear`（都指向头结点），不是 `Q.front==NULL`。
- 入队时新结点的 next 要先置 NULL；链队的头指针指向头结点，队头元素是 `Q.front->next`。
- 链队和链栈不同：链栈不设头结点、只有一个栈顶指针；链队设头结点、有头尾两个指针。

### 思考题

1. 以带头结点的循环链表表示队列，只设一个指向队尾结点的指针（不设头指针），写出置空队列、判空、入队和出队算法（教材算法设计题（6），p104）。
2. 舞伴问题（案例 3.4）里用的是循环队列，如果改用链队，算法 3.23 需要改动哪些地方？
