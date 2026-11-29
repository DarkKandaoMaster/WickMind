# K-均值聚类

## p3

### 没有标签也能分组

前面学的分类，训练数据都带着"标准答案"（标签），这叫**监督学习**。可很多时候数据没有标签：比如一家商店有上万名顾客的消费记录，想知道顾客大致分成几类，却没人事先告诉它答案。把相似的数据自动归成一组，叫**聚类**，它属于**无监督学习**。

### K-均值的步骤

**K-均值**（K-means）是最常用的聚类算法，K 是事先定好的组数：

1. **随便选 K 个点**当作每组的"中心"。
2. **分组**：每个数据点归到离它最近的中心那一组。
3. **挪中心**：把每组的中心移到这组所有点的平均位置。
4. **重复**第 2、3 步，直到分组不再变化。

就像操场上的同学按离谁近站成几队，每队的"队长位置"挪到队伍中间，大家再按新位置重新站队，几轮之后就稳定了。

### 用在哪里、要注意什么

应用：给顾客分群做个性化推荐、把相似的新闻归到一个话题、把车展上的车按价格和性能"车以类聚"、压缩图片颜色（把相近的颜色合并成 K 种）。

注意：K 要人来定，定得不同结果不同；一开始中心选得不好，结果可能不理想，所以常常多跑几次取最好的；特征的单位也要统一，否则数值大的特征说了算。

## p4

### 目标函数

给定样本 $x_1,\dots,x_n \in \mathbb{R}^d$ 和簇数 $K$，K-means 寻找划分 $C_1,\dots,C_K$ 与中心 $\mu_1,\dots,\mu_K$，最小化**簇内平方误差**：

$$J = \sum_{k=1}^{K}\sum_{x_i \in C_k} \lVert x_i - \mu_k \rVert^2$$

算法交替执行两步：**分配**（每个样本归入最近的中心，固定 $\mu$ 时使 $J$ 最小）与**更新**（$\mu_k = \frac{1}{|C_k|}\sum_{x_i\in C_k} x_i$，固定划分时使 $J$ 最小）。每步 $J$ 不增，且划分方式有限，因此算法必然收敛，但只保证**局部最优**。每轮复杂度 $O(nKd)$。

### 手算示例

一维数据 $\{1, 2, 3, 10, 11, 12\}$，$K = 2$，初始中心 $\mu_1 = 1, \mu_2 = 2$。

- 第 1 轮：1 归簇 1；2、3、10、11、12 归簇 2。更新 $\mu_1 = 1$，$\mu_2 = 7.6$。
- 第 2 轮：1、2、3 离 1 更近（3 到 1 距离 2，到 7.6 距离 4.6）归簇 1；10、11、12 归簇 2。更新 $\mu_1 = 2$，$\mu_2 = 11$。
- 第 3 轮：划分不变，收敛。

### 实现与 K 的选择

```python
import random
def assign(points, centers):
    groups = [[] for _ in centers]
    for p in points:
        i = min(range(len(centers)), key=lambda j: sum((a - b) ** 2 for a, b in zip(p, centers[j])))
        groups[i].append(p)
    return groups

def kmeans(points, k, iters=100, seed=0):
    random.seed(seed)
    centers = random.sample(points, k)
    for _ in range(iters):
        groups = assign(points, centers)
        new = [tuple(sum(c) / len(g) for c in zip(*g)) if g else centers[i] for i, g in enumerate(groups)]
        if new == centers:
            break
        centers = new
    return centers, assign(points, centers)  # 按最终中心再分一次，分组和中心对得上

pts = [(1, 1), (1.5, 2), (2, 1.5), (8, 8), (8.5, 9), (9, 8)]
print(kmeans(pts, 2)[0])
```

- **K 的选择**：画出 $J$ 随 $K$ 变化的曲线，取下降明显变缓的"肘部"；或用轮廓系数评价。
- **初始化**：K-means++ 让初始中心彼此尽量远离，显著减少陷入差的局部最优。
- **局限**：假设簇大致为球形、大小相近，对离群点敏感；非凸形状的簇可用 DBSCAN 等密度聚类。

### 延伸思考

用 K-means 把一张照片的颜色压缩到 8 种（每个像素的 RGB 当作三维点），观察 K 取 2、8、32 时图像的变化，并解释这为什么是一种压缩。
