# 2.6 线性表的应用：线性表的合并与有序表的合并

### 要点：两类合并问题（教材 p41–42）

- **线性表的合并**（例 2.1，一般集合的并集）：A = A ∪ B。从 LB 中依次取每个元素，在 LA 中按值查找，不存在就插到 LA 的最后。例：A = (7, 5, 3, 11)，B = (2, 6, 3)，合并后 A = (7, 5, 3, 11, 2, 6)。
- **有序表**：元素可以比较，且依值非递减或非递增有序排列的线性表（Ordered List）。
- **有序表的合并**（例 2.2，有序集合的并集）：A、B 非递减，求 C = A ∪ B 仍非递减。例：A = (3, 5, 8, 11)，B = (2, 6, 8, 9, 11, 15, 20)，C = (2, 3, 5, 6, 8, 8, 9, 11, 11, 15, 20)。设 pa、pb 分别指向 LA、LB 的当前元素 a、b，当前插入 LC 的元素 c = a（a ≤ b）或 b（a > b），插入后对应指针后移。

### 算法与复杂度：算法 2.15 线性表的合并（教材 p41–42）

```c
void MergeList(List &LA,List LB)
{// 将所有在 LB 中但不在 LA 中的元素插入 LA
    m=ListLength(LA); n=ListLength(LB);
    for(i=1;i<=n;i++) {
        GetElem(LB,i,e);                  // 取 LB 中第 i 个元素
        if(!LocateElem(LA,e))             // LA 中不存在
            ListInsert(LA,++m,e);         // 插在 LA 的最后
    }
}
```

只用了 ADT 的基本操作，顺序表、链表都能实现。顺序存储时 LocateElem 与 m 成正比，O(m×n)；链式存储时 GetElem 与 n 成正比、LocateElem 和 ListInsert 与 m 成正比，设 m > n 也是 O(m×n)。

### 算法与复杂度：算法 2.16 顺序有序表的合并（教材 p42–43）

```c
void MergeList_Sq(SqList LA,SqList LB,SqList &LC)
{
    LC.length=LA.length+LB.length;
    LC.elem=new ElemType[LC.length];          // 新开 m+n 的空间
    pc=LC.elem; pa=LA.elem; pb=LB.elem;
    pa_last=LA.elem+LA.length-1; pb_last=LB.elem+LB.length-1;
    while((pa<=pa_last)&&(pb<=pb_last))
        if(*pa<=*pb) *pc++=*pa++;             // 摘取较小者插入 LC 的最后
        else *pc++=*pb++;
    while(pa<=pa_last) *pc++=*pa++;           // LB 已到表尾，插入 LA 剩余段
    while(pb<=pb_last) *pc++=*pb++;           // LA 已到表尾，插入 LB 剩余段
}
```

循环总次数最多 m+n，时间 O(m+n)；要开辟新数组，空间 O(m+n)。若在循环里分出 `*pa==*pb` 的第三种情况只插一个，就能完成和算法 2.15 相同的"集合并"，但时间从 O(m×n) 降到 O(m+n)。

### 算法与复杂度：算法 2.17 链式有序表的合并（教材 p43–44）

pa、pb 指向 LA、LB 当前待比较的结点，pc 指向 LC 当前最后一个结点，**LC 借用 LA 的头结点**：

```c
void MergeList_L(LinkList &LA,LinkList &LB,LinkList &LC)
{
    pa=LA->next; pb=LB->next;
    LC=LA; pc=LC;                             // 用 LA 的头结点作为 LC 的头结点
    while(pa&&pb) {
        if(pa->data<=pb->data) {pc->next=pa; pc=pa; pa=pa->next;}
        else                   {pc->next=pb; pc=pb; pb=pb->next;}
    }
    pc->next=pa?pa:pb;                        // 插入非空表的剩余段
    delete LB;                                // 释放 LB 的头结点
}
```

时间 O(m+n)，不建新结点，只重新链接原有结点，空间 **O(1)**。

### 易错点

- 剩余段处理：顺序表要用 while 逐个复制；链表只需一句 `pc->next=pa?pa:pb` 把整段接上。
- 链式合并后 LA、LB 原来的结构被破坏，结果占用的就是原来两个表的结点。
- 比较用 `<=` 时，相等元素先取 LA 的，结果保留重复（例 2.2 中 8、11 都出现两次）；要去重需单独处理相等情况。
- 两个各有 n 个元素的有序表归并，**最少**比较 n 次（一个表的元素全部小于另一个表时），最多 2n−1 次（教材习题 1（8），p60）。

### 思考题

1. 将两个递增的有序链表合并为一个递增的有序链表，要求使用原来两个链表的存储空间，且结果中不允许有重复数据（教材算法设计题（1），p61）。
2. 将两个非递减的有序链表合并为一个**非递增**的有序链表，仍使用原空间（教材算法设计题（2），p61）。提示：想想前插法。
