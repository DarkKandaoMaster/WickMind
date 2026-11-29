# 贝叶斯推理与分类

## p4

### 条件概率与贝叶斯公式

事件 $B$ 发生的条件下事件 $A$ 发生的概率 $P(A\mid B) = \dfrac{P(AB)}{P(B)}$。由乘法公式 $P(AB) = P(B\mid A)P(A)$ 得到**贝叶斯公式**：

$$P(A\mid B) = \frac{P(B\mid A)\,P(A)}{P(B)}, \qquad P(B) = \sum_i P(B\mid A_i)P(A_i)$$

这里要求 $P(B)>0$，用上式时还要 $P(A)>0$；求和中的 $A_1, A_2, \dots$ 要把所有可能情况分成互不重叠、合起来不漏的几类（如"患病"和"未患病"），概率为 0 的类可以略去。

各项含义：$P(A)$ 是**先验概率**（看到证据前的判断），$P(B\mid A)$ 是**似然**（假设成立时出现该证据的可能性），$P(A\mid B)$ 是**后验概率**（看到证据后更新的判断）。贝叶斯推理的本质是：**用新证据修正原有判断**。

### 一个反直觉的例子

某种疾病的患病率为 1%。检测的灵敏度为 99%（患者检测阳性的概率），误报率为 5%（健康人检测阳性的概率）。某人检测阳性，他真正患病的概率是多少？

$$P(\text{病}\mid +) = \frac{0.99 \times 0.01}{0.99\times0.01 + 0.05\times0.99} = \frac{0.0099}{0.0099+0.0495} \approx 16.7\%$$

只有约六分之一。原因是健康人基数大，即使误报率不高，误报的人数也远多于真正的患者。这说明**先验概率不能忽略**，也解释了为什么初筛阳性还要复查。

### 朴素贝叶斯分类器

分类问题：已知特征 $x = (x_1,\dots,x_n)$，判断类别 $c$。由贝叶斯公式，$P(c\mid x) \propto P(c)\,P(x\mid c)$。"朴素"指假设各特征在给定类别下**条件独立**：

$$\hat c = \arg\max_c \; P(c)\prod_{i=1}^{n} P(x_i\mid c)$$

所需概率都可以从训练数据中**数频率**得到。为避免某个词在训练集中从未出现导致概率为 0，常用**拉普拉斯平滑**：$P(x_i\mid c) = \dfrac{N_{c,x_i}+1}{N_c + K}$（$K$ 为该特征可能取值的个数）。实际计算时对概率取对数相加，防止连乘下溢。

### 垃圾邮件过滤示例

```python
from collections import Counter
import math
train = [("免费 中奖 领取", "垃圾"), ("中奖 链接 免费", "垃圾"),
         ("明天 开会 资料", "正常"), ("资料 发 你 明天", "正常")]
words = {c: Counter() for c in ("垃圾", "正常")}
docs = Counter()
for text, c in train:
    docs[c] += 1
    words[c].update(text.split())
vocab = {w for c in words for w in words[c]}

def predict(text):
    best, score = None, -math.inf
    for c in words:
        s = math.log(docs[c] / len(train))
        total = sum(words[c].values())
        for w in text.split():
            s += math.log((words[c][w] + 1) / (total + len(vocab)))
        if s > score:
            best, score = c, s
    return best

print(predict("免费 领取 资料"))   # 垃圾
```

朴素贝叶斯训练快、需要的数据少，在文本分类中效果常常不错；但条件独立假设在现实中往往不成立，概率估计本身可能不准，分类结果却仍可用。

### 延伸思考

在上例中把"资料"在两类中的出现次数改变，观察预测结果如何变化；再思考：如果邮件里出现训练时从没见过的新词，算法如何处理？
