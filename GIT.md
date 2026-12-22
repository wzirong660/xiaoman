# 小满 v2 · Git 更新准则

## 0. Git 是什么

**Git 是本地版本管理：每次 commit 给项目拍一张快照。**

```
改文件 → git status 看变了什么
       → git diff 看具体改了什么
       → git add . 放进下一次快照
       → git commit -m "说明" 拍照
       → git log 看历史
```

**不是网盘，不是自动备份；是“可以回退的历史”。**

---

## 1. 什么进 Git，什么不进

### 进 Git

```
代码：*.py
人设：persona-v2.md
动态库种子：lore_seed.jsonl、life_stages.jsonl
文档：README / FRAMEWORK / REVIEW / GIT
日志：logs/*.md（开发日志、审计、报告）
参考：data/reference/ 场景卡、语体规则
单测：tests/*.py（不触网）
实验脚本：scripts/*.py（烧 API，需要 key）
```

### 不进 Git

```
lore.db          运行数据库，含状态/事件；单独备份
traces/          每轮聊天记录
data/legacy-*    旧聊天/旧沙盒隐私
data/human-chat  LCCC 语料；体积/第三方
logs/*.json      测试原始结果
*key*.txt        密钥
*.pdf            生成的报告；由 md 重新生成
```

**原则：代码和可重建的文档进 Git；隐私、运行状态、生成物不进。**

---

## 2. 一次 commit 只做一件事

**不要把所有改动混成一张快照。**

好：

```
feat: 加关系自动演进
fix: 修审稿 rewrite 不复检
docs: 更新定义审计
test: 加关系阈值测试
```

不好：

```
改了一堆东西
```

**一个 commit 应该能一句话说清，也能单独回退。**

---

## 3. 提交前必须做的检查

```
1. git status       确认只改了自己想改的
2. 跑测试           python -m unittest discover -s tests
3. 查日志           开发日志有没有更新
4. 查口径           人设/动态库/表达层的说法有没有冲突
5. 查密钥           没有 sk-/ark-/ofox-key 的真实值
6. 查隐私           没有旧聊天、QQ 原文、数据库
```

**测试不过，不提交。**
**口径没对齐，不提交。**

---

## 4. 不同改动的更新要求

### 改代码

```
代码 + 对应测试 + 开发日志
```

### 改静态人设

```
persona-v2.md + 开发日志
必要时重新生成静态人设 PDF
```

### 改动态库结构/字段

```
domain/memory.py / lore_seed.jsonl / life_stages.jsonl
+ 测试
+ 开发日志“动态库”一节
+ 树状图/审计（如果数量或层级变了）
```

**`lore.db` 不提交；它由种子重建。**
**但当前状态/事件要另外备份。**

### 改关系阶段/分寸

```
domain/relationship.py / domain/prompt.py
+ 测试
+ 开发日志“关系”一节
+ 定义审计
+ 树状图
```

**关系规则和当前 stage 必须分开写。**

### 换模型/改模型行为

```
infrastructure/llm.py / domain/prompt.py 的 provider 分支
+ 开发日志“模型”一节
+ 试聊报告头部写清“生成模型 / 审查模型”
```

### 改语料/示例

```
data/reference/ 或 logs/*.md
+ 说明来源和用途
+ 不把隐私语料提交
```

---

## 5. Commit 消息格式

统一用“类型：说明”。

```
feat: 新功能
fix: 修 bug / 修口径
docs: 文档 / 日志 / 审计
test: 只加/改测试
chore: 工程杂项
data: 种子/参考数据（不含隐私）
```

例子：

```
feat: 加豆包 2.1 Pro 切换
fix: 修 mood 字符串被地基忽略
docs: 对齐动态库 10 个状态字段
test: 加关系阈值边界测试
```

---

## 6. 版本标签

**重要节点才打 tag，不是每次提交。**

```
v0.1-prototype   可跑原型：人设/动态库/表达层/CLI
v0.2             真实事件 + 他的事实
v0.3             记忆整理/离线做梦
v0.4             QQ 接入
v1.0             长期稳定
```

命令：

```
git tag -a v0.2 -m "真实事件与他的事实"
git tag
```

---

## 7. 分支规则

一个人开发可以一直在 `main`，但**高风险实验**开分支：

```
git switch -c feature/relationship-v2
# 改、测、提交
git switch main
git merge feature/relationship-v2
```

**分支不是必须；但大改前开分支，失败可直接丢。**

---

## 8. 回退规则

### 没提交的改动

```
git restore 文件名
```

### 已提交，想撤销这次

```
git revert <commit>
```

### 想看某个旧版本

```
git checkout v0.1-prototype
```

**不要删 `.git` 目录。**
**不要用 `git reset --hard` 除非确定不要当前改动。**

---

## 9. 远程仓库

现在只有本地仓库。

以后要换电脑/多人看：

```
git remote add origin <私有仓库地址>
git push -u origin main
```

**必须是私有仓库。**
**推送前再查一次密钥/旧聊天/数据库。**

---

## 10. 每日工作流

```
开始：
  git status

改：
  改代码/人设/数据
  跑测试
  更新开发日志

提交：
  git add .
  git commit -m "类型: 说明"

节点：
  git tag -a v0.x -m "节点说明"
```

---

## 11. 当前仓库状态

```
位置：~/Desktop/小满/项目
旧路径：~/dafeiyu/xiaoman-v2（软链接）
分支：main
首个快照：40ba133
标签：v0.1-prototype
测试：156 项
```

**当前工作区应保持干净；有未提交改动先处理，不要一直堆着。**


---

## 12. 桌面同步规则

```
Desktop/小满/          只放最新交付物
Desktop/小满/项目/     Git 仓库
```

- 新报告同名覆盖，不堆日期版本。
- 旧 PDF 移废纸篓，不留在桌面。
- md 历史保留在 `项目/logs/`。
- 代码、人设、日志进 Git；数据库/隐私/生成物不进。
- 每次更新后：测试 → 日志 → 桌面同步 → Git commit。
