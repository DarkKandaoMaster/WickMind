# 3.5 队列的类型定义与循环队列

### 要点：队列的抽象数据类型与顺序队（教材 p77–78）

ADT Queue 的数据关系约定 a1 端为队头、an 端为队尾；基本操作有 InitQueue(&Q)、DestroyQueue(&Q)、ClearQueue(&Q)、QueueEmpty(Q)、QueueLength(Q)、GetHead(Q)、EnQueue(&Q,e)（插入 e 为新的队尾元素）、DeQueue(&Q,&e)（删除队头元素并用 e 返回）、QueueTraverse(Q)。

顺序队用一组连续单元存放从队头到队尾的元素，另设两个整型变量 front、rear（称头指针、尾指针）：

```c
#define MAXQSIZE 100          // 队列可能达到的最大长度
typedef struct {
    QElemType *base;          // 存储空间的基地址
    int front;                // 头指针
    int rear;                 // 尾指针
}SqQueue;
```

约定：初始化时 front = rear = 0；入队 rear 增 1，出队 front 增 1。非空队列中，**头指针指向队头元素，尾指针指向队尾元素的下一个位置**。

### 教材例子：假溢出与循环队列（图 3.12～图 3.14，教材 p78–79）

图 3.12，最大空间为 6（下标 0～5）：（a）空队列 front = rear = 0；（b）J1、J2、J3 入队，rear = 3；（c）J1、J2 出队，front = 2；（d）J4、J5、J6 入队后 J3、J4 又出队，此时 front = 4、rear = 6，再入队就会数组越界。但下标 0～3 其实是空的，这叫"**假溢出**"，是"队尾入、队头出"造成的。

解决办法：把顺序队列看成首尾相接的环（图 3.13），称为**循环队列**。指针"依环状增 1"用取模实现：`Q.rear=(Q.rear+1)%MAXQSIZE`。

图 3.14（MAXQSIZE = 6）：
- （a）一般情况：J5 在下标 4、J6 在下标 5，front = 4；J6 入队前 rear = 5，入队后 rear = (5+1)%6 = 0，不再假溢出。
- （b）再让 J7、J8、J9、J10 入队，空间全满，front = rear = 4。
- （c）若从（a）出队 J5、J6，队列空，front = rear = 0。
可见**仅凭 front == rear 无法区分队空还是队满**。

### 要点：区分队空与队满（教材 p79）

（1）**少用一个元素空间**：空间大小为 m 时，有 m−1 个元素就认为队满。
- 队空：**Q.front == Q.rear**
- 队满：**(Q.rear + 1) % MAXQSIZE == Q.front**
图 3.14（d）：J7、J8、J9 进入（a）的队列后（存在下标 0、1、2），rear = 3，(3+1)%6 = 4 = front，认为队满，下标 3 空着不用。
（2）另设一个标志位区别"空"与"满"（教材算法设计题（7））。

### 算法与复杂度：算法 3.11～3.15（教材 p80–81）

```c
Status InitQueue(SqQueue &Q)                       // 算法 3.11
{
    Q.base=new QElemType[MAXQSIZE];
    if(!Q.base) exit(OVERFLOW);
    Q.front=Q.rear=0;
    return OK;
}
int QueueLength(SqQueue Q)                         // 算法 3.12
{   return (Q.rear-Q.front+MAXQSIZE)%MAXQSIZE; }
Status EnQueue(SqQueue &Q,QElemType e)             // 算法 3.13
{
    if((Q.rear+1)%MAXQSIZE==Q.front) return ERROR; // 队满
    Q.base[Q.rear]=e;
    Q.rear=(Q.rear+1)%MAXQSIZE;
    return OK;
}
Status DeQueue(SqQueue &Q,QElemType &e)            // 算法 3.14
{
    if(Q.front==Q.rear) return ERROR;              // 队空
    e=Q.base[Q.front];
    Q.front=(Q.front+1)%MAXQSIZE;
    return OK;
}
QElemType GetHead(SqQueue Q)                       // 算法 3.15
{   if(Q.front!=Q.rear) return Q.base[Q.front]; }
```

入队、出队、求长度、取队头都是 **O(1)**。求长度时 rear − front 可能为负，所以先加 MAXQSIZE 再取模。使用循环队列必须设定最大长度；无法预估时宜用链队（p81）。

### 易错点

- 凡是涉及头、尾指针的修改都要对 MAXQSIZE 取模（p101 小结），出队也是 `front=(front+1)%MAXQSIZE`，不是简单的 front++。
- 少用一个空间时，容量为 MAXQSIZE 的循环队列最多只能放 MAXQSIZE − 1 个元素。
- 数组是 A[0..m] 时共有 m+1 个单元，入队应 `rear=(rear+1)%(m+1)`（教材习题 1（12），p103）。
- 题目若约定 f 指向队头元素的**前一位置**、r 指向队尾元素，元素个数是 (n + r − f) % n（习题 1（3），p102）；先看清指针约定再套公式。

### 思考题

1. MAXQSIZE = 8，front = 6，rear = 2，队列中有几个元素？再入队 4 个元素会怎样？
2. 用数组 Q[m] 存循环队列，另设标志 tag（0 / 1）区分 front == rear 时是空还是满，写出入队和出队算法（教材算法设计题（7），p104）。tag 应在什么时候置 1、什么时候置 0？
