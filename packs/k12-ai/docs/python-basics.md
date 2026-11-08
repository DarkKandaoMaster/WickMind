# Python 入门

## p3

### 为什么学 Python

Python 语法接近自然语言，是人工智能领域使用最广的语言：几乎所有机器学习框架（PyTorch、TensorFlow、scikit-learn）都以 Python 为主要接口。

### 变量与数据类型

变量是给数据起的名字。
```python
name = "小灯"        # 字符串 str
age = 13            # 整数 int
height = 1.62       # 小数 float
is_student = True   # 布尔值 bool
```
用 `type(age)` 可以查看类型。

### 输入与输出

```python
name = input("你叫什么名字？")
print("你好，", name)
print(f"{name} 今年 {age} 岁")   # f-string 格式化
```
`input()` 返回的是字符串，要当数字用需转换：`n = int(input())`。

### 运算

`+ - * /` 四则运算；`//` 整除，`%` 取余，`**` 乘方。字符串可以用 `+` 拼接、用 `*` 重复。

### 条件语句

```python
score = int(input("分数："))
if score >= 60:
    print("及格")
else:
    print("不及格")
```

### 循环

```python
for i in range(5):        # 0,1,2,3,4
    print(i)

count = 0
while count < 3:
    print("你好")
    count += 1
```

### 列表

装多个数据的"盒子"，可以按位置取。
```python
fruits = ["苹果", "香蕉", "橙子"]
print(fruits[0])          # 苹果，下标从 0 开始
fruits.append("葡萄")
for f in fruits:
    print(f)
print(len(fruits))        # 4
```

### 函数

把一段代码打包起来，起个名字，可以重复使用。
```python
def greet(who):
    return "你好，" + who

print(greet("小明"))
```

### 综合小例子：统计平均分

```python
scores = [88, 92, 75, 60]
total = 0
for s in scores:
    total += s
print("平均分：", total / len(scores))
```

### 常见错误

- 忘记冒号 `:`、缩进不一致。
- 把字符串和数字直接相加：`"3" + 4` 会报错，要先 `int("3")`。
- 变量名拼错。

## p4

### 语言特点

Python 是解释型、动态类型、面向对象的高级语言，以缩进定义代码块。凭借简洁语法和 NumPy / pandas / scikit-learn / PyTorch 等生态，成为数据科学与 AI 的主流语言。

### 基本类型与容器

| 类型 | 例子 | 特点 |
|---|---|---|
| int / float / bool / str | `3`, `3.14`, `True`, `"ai"` | 不可变 |
| list | `[1, 2, 3]` | 有序、可变 |
| tuple | `(1, 2)` | 有序、不可变 |
| dict | `{"a": 1}` | 键值映射，平均 O(1) 查找 |
| set | `{1, 2}` | 无序、去重 |

### 函数

```python
def mean(xs, default=0.0):
    """返回平均值；空列表返回 default。"""
    return sum(xs) / len(xs) if xs else default
```
支持默认参数、关键字参数、`*args` / `**kwargs`、lambda 匿名函数。函数是一等对象，可以作为参数传递。

### 推导式与切片

```python
squares = [x * x for x in range(10) if x % 2 == 0]
a = [0, 1, 2, 3, 4, 5]
print(a[1:4], a[::-1], a[-2:])   # [1, 2, 3] [5, 4, 3, 2, 1, 0] [4, 5]
```

### 字符串处理

```python
s = "Hello, AI"
print(s.lower(), s.split(","), s.replace("AI", "World"))
print(f"{3.14159:.2f}")   # 3.14
```

### 文件与异常

```python
try:
    with open("data.txt", encoding="utf-8") as f:
        lines = f.read().splitlines()
except FileNotFoundError:
    lines = []
```

### 模块

```python
import math, random
from collections import Counter
print(math.sqrt(2), random.randint(1, 6))
print(Counter("mississippi").most_common(2))
```

### 面向对象（了解）

```python
class Counter:
    def __init__(self):
        self.n = 0
    def hit(self):
        self.n += 1
        return self
```

### 综合示例：用纯 Python 实现 k 近邻分类

```python
def knn(train, x, k=3):
    dist = lambda p, q: sum((a - b) ** 2 for a, b in zip(p, q)) ** 0.5
    nearest = sorted(train, key=lambda t: dist(t[0], x))[:k]
    labels = [lab for _, lab in nearest]
    return max(set(labels), key=labels.count)

train = [((1, 1), "A"), ((1, 2), "A"), ((5, 5), "B"), ((6, 5), "B")]
print(knn(train, (2, 1)))  # A
```

### 与 AI 工具链的衔接

- **NumPy**：向量化数组运算，替代 for 循环，快 10–100 倍。
- **pandas**：表格数据处理。
- **matplotlib**：绘图。
- **scikit-learn**：经典机器学习算法统一接口 `fit` / `predict`。

### 延伸思考

把上面的 `knn` 改写成用 NumPy 实现，比较代码长度和运行速度。
