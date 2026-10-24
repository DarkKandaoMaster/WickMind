# 6.3 图的存储结构：邻接表

### 要点：邻接表表示法（教材 p191–192）

邻接表（Adjacency List）是图的一种链式存储结构：对每个顶点 vi 建一个单链表，把与 vi 邻接的顶点放进这个链表。由两部分组成：

- 表头结点表：所有表头结点顺序存储，便于随机访问任一顶点的边链表。表头结点 = data（顶点信息）+ firstarc（指向第一个边结点）。
- 边表：n 个边链表。边结点 = adjvex（邻接点在图中的位置）+ info（权值等）+ nextarc（指向下一条边）。

```c
typedef struct ArcNode {        // 边结点
    int adjvex;                 // 该边所指向的顶点的位置
    struct ArcNode *nextarc;    // 指向下一条边的指针
    OtherInfo info;             // 和边相关的信息
} ArcNode;
typedef struct VNode {          // 顶点信息
    VerTexType data;
    ArcNode *firstarc;          // 指向第一条依附该顶点的边
} VNode, AdjList[MVNum];
typedef struct {
    AdjList vertices;
    int vexnum, arcnum;
} ALGraph;
```

### 教材例子：图 6.12 邻接表与逆邻接表（教材 p191）

下标从 0 开始，箭头后是 adjvex：

```
(a) G1 的邻接表        (b) G2 的邻接表          (c) G1 的逆邻接表
0 v1 → 2 → 1 ^        0 v1 → 3 → 1 ^           0 v1 → 3 ^
1 v2 ^                1 v2 → 4 → 2 → 0 ^       1 v2 → 0 ^
2 v3 → 3 ^            2 v3 → 4 → 3 → 1 ^       2 v3 → 0 ^
3 v4 → 0 ^            3 v4 → 2 → 0 ^           3 v4 → 2 ^
                      4 v5 → 2 → 1 ^
```

- 无向图：vi 的度 = 第 i 个链表的结点个数；G2 有 6 条边，边结点共 12 个（2e）。
- 有向图：第 i 个链表的结点数只是出度；求入度要遍历整个邻接表（统计 adjvex = i 的结点）。为便于求入度可建逆邻接表，每个顶点链接所有进入它的弧。

### 算法与复杂度：算法 6.2 采用邻接表表示法创建无向图（教材 p192–193）

```c
Status CreateUDG(ALGraph &G)
{
    cin>>G.vexnum>>G.arcnum;
    for(i=0;i<G.vexnum;++i){
        cin>>G.vertices[i].data;
        G.vertices[i].firstarc=NULL;          // 表头指针初始化
    }
    for(k=0;k<G.arcnum;++k){
        cin>>v1>>v2;
        i=LocateVex(G,v1); j=LocateVex(G,v2);
        p1=new ArcNode; p1->adjvex=j;         // 插到 vi 边表的头部
        p1->nextarc=G.vertices[i].firstarc; G.vertices[i].firstarc=p1;
        p2=new ArcNode; p2->adjvex=i;         // 对称边结点插到 vj 边表头部
        p2->nextarc=G.vertices[j].firstarc; G.vertices[j].firstarc=p2;
    }
    return OK;
}
```

时间复杂度 O(n×e)（每条边调用 LocateVex）。有向图只生成一个结点；网的权值存在 info 域。因为用头插法，**边的输入次序不同，链表次序就不同，所以邻接表表示不唯一**，而邻接矩阵唯一（教材 p193）。

### 要点：优缺点与两种结构的比较（教材 p193、表 6.9 p226）

优点：便于增删顶点；统计边数 O(n + e)；空间 O(n + e)——无向图 n 个表头 + 2e 个边结点，有向图 n + e，适合稀疏图。
缺点：判断 vi、vj 间是否有边要查第 i 个边表，最坏 O(n)（教材正文写 O(e)）；有向图求入度难（逆邻接表则求出度难）。

| 比较项 | 邻接矩阵 | 邻接表 |
|---|---|---|
| 空间 | 无向可压缩到 n(n−1)/2，有向 n² | 无向 n + 2e，有向 n + e |
| 求顶点度 | O(n)（行 / 列） | 无向查边表；有向求入度 O(n + e) |
| 求边数 | O(n²) | O(n + e) |
| 判定边是否存在 | O(1) | 最坏 O(n) |
| 适用 | 稠密图 | 稀疏图 |

### 易错点

- 无向图每条边对应两个边结点，边结点数是 2e 不是 e。
- 有向图邻接表第 i 个链表长度是出度，不是度。
- 边结点的 adjvex 存的是邻接点的下标，不是顶点值。
- 头插法下链表顺序与输入顺序相反，遍历结果会随之变化；题目给定邻接表时要按表中实际顺序走。

### 思考题

1. 对有 n 个顶点、e 条边的有向图，怎样由邻接表在 O(n + e) 时间内构造出逆邻接表？
2. 分别以邻接矩阵和邻接表为存储结构实现 InsertVex、DeleteVex、InsertArc、DeleteArc（教材算法设计题（1），p229），比较它们的时间复杂度。
