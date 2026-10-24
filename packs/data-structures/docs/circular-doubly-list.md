# 2.4 循环链表与双向链表

### 要点：循环链表（教材 p38）

**循环链表（Circular Linked List）**的特点是表中最后一个结点的指针域指向头结点，整个链表形成一个环，从表中任一结点出发均可找到其他结点（图 2.17）：

```
非空表：L → [头结点] → [a1] → [a2] → … → [an] ─┐
             ↑──────────────────────────────────┘
空表：  L → [头结点] ─┐   （头结点的 next 指向自己）
             ↑────────┘
```

循环单链表的操作与单链表基本一致，差别只在**遍历终止条件**：单链表用 `p!=NULL` 或 `p->next!=NULL`，循环单链表用 **`p!=L` 或 `p->next!=L`**。

### 教材例子：仅设尾指针的循环链表合并（图 2.18，教材 p38）

若循环链表只设**尾指针**不设头指针，首元结点是 `R->next->next`、尾结点就是 R，两者都能 O(1) 找到。把表 B 接到表 A 后面：A 的尾结点指向 B 的首元结点，B 的尾结点指向 A 的头结点，再释放 B 的头结点。A、B 都是尾指针：

```c
p = B->next->next;    // p 指向 B 的首元结点
B->next = A->next;    // B 的尾结点指向 A 的头结点
A->next = p;          // A 的尾结点指向 B 的首元结点
```

只改两个指针，时间复杂度 O(1)；合并后表的尾指针是 B（教材的语句段没写释放 B 原头结点那一步，实际实现时要在改 B->next 之前保存它）。

### 要点：双向链表（教材 p38–39）

单链表中找直接后继 O(1)，找直接前驱要从头指针出发 O(n)。**双向链表（Double Linked List）**的结点有两个指针域，一个指向直接后继、一个指向直接前驱（图 2.19（a）：prior | element | next）：

```c
typedef struct DuLNode {
    ElemType data;              // 数据域
    struct DuLNode *prior;      // 指向直接前驱
    struct DuLNode *next;       // 指向直接后继
}DuLNode,*DuLinkList;
```

双向链表也可以做成循环表，链中有两个环（图 2.19（c））；只有头结点的空双向循环链表，头结点的 prior 和 next 都指向自己（图 2.19（b））。若 d 指向表中某结点，则 **d->next->prior = d->prior->next = d**。

### 算法与复杂度：双向链表的插入与删除（算法 2.13、2.14，教材 p39–40）

ListLength、GetElem、LocateElem 只用一个方向的指针，与单链表相同；插入、删除要同时修改两个方向的指针：插入改 **4 个**，删除改 **2 个**（图 2.20、2.21）。

```c
Status ListInsert_DuL(DuLinkList &L,int i,ElemType e)   // 在第 i 个结点 p 之前插入
{
    if(!(p=GetElem_DuL(L,i))) return ERROR;
    s=new DuLNode; s->data=e;
    s->prior=p->prior;      // ①
    p->prior->next=s;       // ②
    s->next=p;              // ③
    p->prior=s;             // ④
    return OK;
}
Status ListDelete_DuL(DuLinkList &L,int i)
{
    if(!(p=GetElem_DuL(L,i))) return ERROR;
    p->prior->next=p->next;     // ① 前驱的后继改为 p 的后继
    p->next->prior=p->prior;    // ② 后继的前驱改为 p 的前驱
    delete p;
    return OK;
}
```

因为要先定位第 i 个结点，两个算法都是 O(n)。

教材表 2.3 的比较（p59）：带头结点的单链表、仅设头指针的循环单链表，找表尾都要 O(n)；仅设尾指针 R 的循环单链表找首元 `R->next->next`、找表尾 R 都是 O(1)；双向循环链表找表尾 `L->prior`、找 *p 的前驱 `p->prior` 都是 O(1)。

### 易错点

- 双向链表插入的 4 步中，`p->prior=s` 必须放在用到 `p->prior` 的 ①② 之后，否则找不到原前驱。
- 在 p **之后**插入 q（双向循环链表）的正确次序：`q->prior=p; q->next=p->next; p->next->prior=q; p->next=q;`，最后才改 p->next（教材习题 1（15），p61）。
- 循环链表遍历不能再用 `p!=NULL` 作终止条件，否则死循环。
- 仅设尾指针的循环链表，首元结点是 `R->next->next`，不是 `R->next`（那是头结点）。
- 循环单链表虽然能从 p 绕一圈找到前驱，但仍需 O(n)。

### 思考题

1. 已知 p 指向双向循环链表中的一个结点，设计算法 change(p)，交换 p 所指结点与其前驱结点的顺序（教材算法设计题（9），p61）。
2. 为什么"约瑟夫环"这类报数出局的问题适合用循环链表来模拟？
