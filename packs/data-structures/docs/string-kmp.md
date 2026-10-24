# 4.3 串的模式匹配：KMP 算法与 next / nextval 函数

### 要点：KMP 的改进思路（教材 p112–113）

KMP 算法由克努特（Knuth）、莫里斯（Morris）和普拉特（Pratt）共同设计，能在 **O(n + m)** 时间内完成匹配。改进在于：失配时**主串指针 i 不回溯**，模式指针 j 也不必回到开头，而是让模式尽可能向右"滑动"。

为什么 i 可以不回溯：S = "abcdefghi"、T = "abcdx"，第一趟前 4 个字符相等、第 5 个 'e' ≠ 'x'。T 的首字符 'a' 与 "bcd" 都不相等，所以 'a' 不可能与 S 的第 2～4 个字符相等，BF 的第二～四趟都是多余的（图 4.5）。

j 回溯到哪里：设失配时 j 前面的串为 T' = t1…tj−1。**前缀**是从开头连续取的若干字符，**后缀**是从末尾连续取的若干字符，都不能取 T' 本身。若 T' 的相等前后缀最大长度为 l_max，则 i 不变，j 回到 **l_max + 1**。例 4.1 第一趟在 j = 6 失配，T' = "abaab"：长度 1 前缀 a / 后缀 b 不等，长度 2 ab / ab 相等，长度 3 aba / aab、长度 4 abaa / baab 不等，l_max = 2，j 回到 3（图 4.7）。于是 KMP 两趟（6 次 + 4 次比较）就完成了匹配（图 4.8）。

### 要点：next 函数的定义（式 4-1、4-5，教材 p114–115）

next[j] 表示模式第 j 个字符失配时，模式中需要重新与主串该字符比较的字符位置：
- next[j] = **0**，当 j = 1（t1 与 si 不等，下一步比较 t1 与 si+1）；
- next[j] = **Max{ k | 1 < k < j 且 "t1…tk−1" = "tj−k+1…tj−1" }**，即 T' 的相等前后缀最大长度 + 1；
- next[j] = **1**，其他情况（不存在相同子串，下一步比较 t1 与 si）。

next 只取决于模式串本身，与主串无关。

### 教材例子：next 值与匹配过程（图 4.9～图 4.11，教材 p114–115）

| j | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| 模式 "abaabc" | a | b | a | a | b | c |
| next[j] | 0 | 1 | 1 | 2 | 2 | 3 |

| j | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| 模式 "abaabcac" | a | b | a | a | b | c | a | c |
| next[j] | 0 | 1 | 1 | 2 | 2 | 3 | 1 | 2 |

图 4.11 用 "abaabcac" 匹配主串 "acabaabaabcacaabc"：
- 第一趟：i = 2、j = 2 失配（c ≠ b），j = next[2] = 1；
- 第二趟：i = 2、j = 1 仍失配，j = next[1] = 0，i、j 同时加 1；
- 第三趟：i = 3～8、j = 1～6，在 i = 8、j = 6 失配，j = next[6] = 3；
- 第四趟：i = 8～14、j = 3～9，模式比较完毕，匹配成功，返回 14 − 8 = 6。

### 算法与复杂度：算法 4.2 KMP 匹配、算法 4.3 求 next（教材 p116–117）

```c
int Index_KMP(SString S,SString T,int pos)
{
    i=pos; j=1;
    while(i<=S.length && j<=T.length) {
        if(j==0||S.ch[i]==T.ch[j]) {++i;++j;}   // 继续比较后继字符
        else j=next[j];                         // i 不动，模式右移
    }
    if(j>T.length) return i-T.length;
    else return 0;
}
void get_next(SString T,int next[])
{
    i=1; next[1]=0; j=0;
    while(i<T.length) {
        if(j==0||T.ch[i]==T.ch[j]) {++i;++j;next[i]=j;}
        else j=next[j];
    }
}
```

求 next 的递推（p116）：设 next[j] = k。若 tk = tj，则 next[j+1] = next[j] + 1；若 tk ≠ tj，把求 next 看成模式与自身的匹配，令 k = next[k] 继续比较，直到相等（next[j+1] = k' + 1）或退到 0（next[j+1] = 1）。例：图 4.12 求 next[7]，next[6] = 3 而 t6 ≠ t3，再比 t6 与 t1（next[3] = 1），仍不等且 next[1] = 0，所以 next[7] = 1；又 t7 = t1，所以 next[8] = 2。

get_next 为 O(m)，匹配为 O(n)，总体 O(n + m)。KMP 的最大特点是主串指针不回溯，对主串只需从头到尾扫一遍，适合边读入边匹配的大文件（p117）。

### 算法与复杂度：算法 4.4 nextval 修正值（教材 p117–118）

next 在模式中有连续相同字符时仍有多余比较：模式 "aaaab" 与主串 "aaabaaaab" 匹配，i = 4、j = 4 失配后还要依次比 j = 3、2、1，而这三个字符都等于 t4，必然失配。修正：若 next[j] = k 且 tj = tk，则 **nextval[j] = nextval[k]**，否则 nextval[j] = k。

| j | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| 模式 "aaaab" | a | a | a | a | b |
| next[j] | 0 | 1 | 2 | 3 | 4 |
| nextval[j] | 0 | 0 | 0 | 0 | 4 |

```c
void get_nextval(SString T,int nextval[])
{
    i=1; nextval[1]=0; j=0;
    while(i<T.length) {
        if(j==0||T.ch[i]==T.ch[j]) {
            ++i;++j;
            if(T.ch[i]!=T.ch[j]) nextval[i]=j;
            else nextval[i]=nextval[j];
        }
        else j=nextval[j];
    }
}
```

匹配算法不变，只是把 next 换成 nextval。按同样规则，"abaabcac" 的 nextval 为 0 1 0 2 1 3 0 2。

### 易错点

- 本教材 next[1] = 0、位置从 1 开始；有的资料下标从 0 开始、next[0] = −1，整体差 1，答题要按教材约定。
- next[j] 看的是 tj **之前**的串 t1…tj−1 的相等前后缀，不包括 tj 本身；前后缀不能取整个串。
- KMP 中 `j==0` 时 i、j 要**同时**加 1，即从主串下一个字符和模式第一个字符重新比较。
- 求 nextval 时比较的是 tj 与 t_next[j]，相等才继承 nextval[next[j]]，不相等直接取 next[j]。
- KMP 只在模式与主串存在许多"部分匹配"时才明显快于 BF（p117）。

### 思考题

1. 写出模式串 t = "abcaabbabcab" 每个字符的 next 和 nextval 值（教材应用题（1），p135）。
2. 模式 p = "abcabaa"，目标 t = "abcaabbabcabaacbacba"，计算 p 的 nextval，并画出 KMP 每一趟的匹配过程（教材应用题（2），p135）。
