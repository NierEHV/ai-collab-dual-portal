# AI 协作体系（双端版）

这是一个 **Python 即可运行** 的本地协作系统，不需要 Node.js，不需要 Electron。

## 你要的结构

### 1）Claude 总控端
访问：`http://127.0.0.1:8091/control`

作用：
- 维护 Human + AI 角色名单
- 新建任务卡
- 自动分配任务
- 生成 Claude Code Prompt
- 创建子任务
- 触发创作者兜底
- 归档已完成任务
- 根据归档更新角色能力

### 2）人类端
访问：`http://127.0.0.1:8091/human`

作用：
- 接收分配给自己的任务
- 查看任务描述和完成标准
- 补充进展
- 请求支援子任务
- 提交完成
- 需要时转交创作者兜底

## 启动（Windows）

双击：`scripts/start_windows.bat`

然后打开：
- 总控端：`http://127.0.0.1:8091/control`
- 人类端：`http://127.0.0.1:8091/human`

## 第一次怎么用

1. 在总控端点击 **载入演示数据**
2. 点击 **运行自动编排**
3. 到人类端选择一个人类角色，查看自己收到的任务
4. 用“请求协作支援”模拟 AI 调人 / 人调 AI / AI 调 AI
5. 回到总控端点 **归档完成**
6. 点 **更新成员能力**

## 真实落地时的建议

- 把 Claude Prompt 接到真实 Claude Code 或 Claude CLI
- 把数据存储从 JSON 升级到 SQLite / PostgreSQL
- 接入通知系统（飞书 / 邮件 / 企业微信）
- 接文件库或知识库
- 给不同角色加权限控制

## 自检

可在项目根目录执行：

```bash
python scripts/self_check.py
```

通过会输出：`SELF CHECK PASSED`
