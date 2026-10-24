# 遍历二叉树：先序、中序、后序（递归）

### 三种遍历
先序遍历：访问根结点，先序遍历左子树，先序遍历右子树。中序遍历：中序遍历左子树，访问根结点，中序遍历右子树。后序遍历：后序遍历左子树，后序遍历右子树，访问根结点。

### 中序遍历的递归算法
```cpp
void InOrderTraverse(BiTree T){
    if(T){
        InOrderTraverse(T->lchild);
        cout<<T->data;
        InOrderTraverse(T->rchild);
    }
}
```

### 复杂度
每个结点恰好访问一次，时间复杂度 O(n)；递归工作栈的深度等于树的深度，空间复杂度 O(h)，最坏 O(n)。
