# 6.7 最小生成树：普里姆算法与克鲁斯卡尔算法

### 要点：最小生成树与 MST 性质（教材 p200–201）

在 n 个城市间建通信网，只需 n − 1 条线路。用连通网表示：顶点是城市，边是可能的线路，权是代价。一个连通网的所有生成树中，**各边代价之和最小**的那棵叫最小代价生成树（Minimum Cost Spanning Tree），简称最小生成树。

MST 性质：设 N = (V, E) 是连通网，U 是 V 的非空子集。若 (u, v) 是一条具有最小权值的边，其中 u ∈ U、v ∈ V − U，则必存在一棵包含边 (u, v) 的最小生成树。（反证：若某棵最小生成树 T 不含 (u, v)，把 (u, v) 加入 T 形成回路，回路上必有另一条跨 U 与 V − U 的边 (u′, v′)，删去它得到 T′，代价不高于 T。）普里姆算法和克鲁斯卡尔算法都利用了这个性质。

### 教材例子：连通网 G5（图 6.19、表 6.1，教材 p201–203）

G5 有 6 个顶点、10 条边：(v1,v2)6 (v1,v3)1 (v1,v4)5 (v2,v3)5 (v2,v5)3 (v3,v4)5 (v3,v5)6 (v3,v6)4 (v4,v6)2 (v5,v6)6。

**普里姆（加点法）**，从 v1 出发，closedge[j] = {adjvex, lowcost} 记录 V − U 中每个顶点到 U 的最小边：

| 步 | U | 各顶点 closedge（adjvex, lowcost） | 选出的边 |
|---|---|---|---|
| 初始 | {v1} | v2(v1,6) v3(v1,1) v4(v1,5) v5 ∞ v6 ∞ | (v1, v3) 1 |
| 2 | {v1,v3} | v2(v3,5) v4(v1,5) v5(v3,6) v6(v3,4) | (v3, v6) 4 |
| 3 | +v6 | v2(v3,5) v4(v6,2) v5(v3,6) | (v6, v4) 2 |
| 4 | +v4 | v2(v3,5) v5(v3,6) | (v3, v2) 5 |
| 5 | +v2 | v5(v2,3) | (v2, v5) 3 |

最小生成树代价 = 1 + 4 + 2 + 5 + 3 = 15。

**克鲁斯卡尔（加边法）**（图 6.20，p203）：按权从小到大依次考察：1 (v1,v3) 加入、2 (v4,v6) 加入、3 (v2,v5) 加入、4 (v3,v6) 加入；权为 5 的 (v1,v4)、(v3,v4) 两端已在同一连通分量，舍去；(v2,v3) 连接两个分量，加入。得到同一棵代价为 15 的树。

### 算法与复杂度：算法 6.8 普里姆算法（教材 p202）

```c
void MiniSpanTree_Prim(AMGraph G, VerTexType u)
{
    k=LocateVex(G,u);
    for(j=0;j<G.vexnum;++j)
        if(j!=k) closedge[j]={u,G.arcs[k][j]};   // {adjvex, lowcost}
    closedge[k].lowcost=0;                       // 初始 U={u}
    for(i=1;i<G.vexnum;++i){                     // 再选 n-1 个顶点
        k=Min(closedge);                         // lowcost 最小且非 0 的分量
        u0=closedge[k].adjvex; v0=G.vexs[k];
        cout<<u0<<v0;                            // 输出边 (u0, v0)
        closedge[k].lowcost=0;                   // 第 k 个顶点并入 U
        for(j=0;j<G.vexnum;++j)
            if(G.arcs[k][j]<closedge[j].lowcost)
                closedge[j]={G.vexs[k],G.arcs[k][j]};
    }
}
```

时间复杂度 O(n²)，与边数无关，适合**稠密网**。

### 算法与复杂度：算法 6.9 克鲁斯卡尔算法（教材 p204–205）

辅助结构：Edge[] 存每条边的 Head、Tail、lowcost；Vexset[i] 标识顶点 i 所属连通分量，初始 Vexset[i] = i。

```c
void MiniSpanTree_Kruskal(AMGraph G)
{
    Sort(Edge);                                  // 按权值从小到大排序
    for(i=0;i<G.vexnum;++i) Vexset[i]=i;         // 各顶点自成一个分量
    for(i=0;i<G.arcnum;++i){
        v1=LocateVex(G,Edge[i].Head); v2=LocateVex(G,Edge[i].Tail);
        vs1=Vexset[v1]; vs2=Vexset[v2];
        if(vs1!=vs2){                            // 不在同一分量，不会成环
            cout<<Edge[i].Head<<Edge[i].Tail;
            for(j=0;j<G.vexnum;++j)              // 合并两个分量
                if(Vexset[j]==vs2) Vexset[j]=vs1;
        }
    }
}
```

用堆排序排边 O(e log₂e)；合并分量若采用合适的数据结构（如第 5 章的并查集）每次 O(log₂e)，总时间 O(e log₂e)，与边数有关，适合**稀疏网**（教材 p205）。

### 易错点

- 普里姆每次选的是"U 到 V − U 之间"的最小边，不是全图最小边；克鲁斯卡尔每次选全图剩余最小边，但要跳过会成环的边。
- closedge[k].lowcost = 0 表示顶点 k 已在 U 中，Min 时要跳过 0。
- 权值相同的边可任选，所以最小生成树可能不唯一，但最小代价唯一。
- 普里姆 O(n²) 配稠密网，克鲁斯卡尔 O(e log e) 配稀疏网，选择题常考（教材习题 1（7），p227）。
- 克鲁斯卡尔判断成环靠"两端点是否在同一连通分量"，不是靠"两端点是否都已被选过"。

### 思考题

1. 对教材图 6.35 的无向网，分别用普里姆和克鲁斯卡尔算法求最小生成树，写出边被选中的次序（教材习题 2（2），p228）。
2. 如果网中所有边的权值互不相同，最小生成树是否唯一？为什么？
