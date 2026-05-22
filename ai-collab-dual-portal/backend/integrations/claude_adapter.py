from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

from ..models import Role, Task


def build_prompt(task: Task, role: Role | None, context: dict[str, Any] | None = None) -> str:
    context = context or {}
    role_text = '待自动选择角色'
    if role is not None:
        role_text = (
            f"{role.name}（{role.role_type}）\n"
            f"技能：{', '.join(role.skills or ['无'])}\n"
            f"学习后擅长：{', '.join(role.learned_strengths or ['无'])}\n"
            f"工具访问：{', '.join(role.tool_access or ['未指定'])}"
        )

    deps = '\n'.join(f"- {item}" for item in (context.get('dependency_titles') or [])) or '- 无'
    blockers = '\n'.join(f"- {item}" for item in (context.get('blockers') or task.blockers or [])) or '- 无'
    parent_title = context.get('parent_title')
    parent_line = f"\n父任务：{parent_title}" if parent_title else ''

    return f"""你正在 Claude Code 协作体系中扮演执行代理。

当前角色：{role_text}
任务标题：{task.title}
任务描述：{task.description}
完成标准：{task.completion_criteria}
所需技能：{', '.join(task.required_skills or ['未指定'])}
优先角色类型：{task.preferred_role_type or '未指定'}
优先级：{task.priority}
预估工作量：{task.effort}
依赖任务：
{deps}
当前阻塞：
{blockers}{parent_line}
标签：{', '.join(task.tags or ['无'])}

请严格按以下格式输出：
1. 任务理解
2. 最小可行执行方案
3. 是否需要新增子任务；如需要，按“标题 / 描述 / 完成标准 / 所需技能”列出
4. 可直接交付的草稿内容
5. 若需要人类协助，给出一句沟通请求
6. 建议归档摘要
7. 建议更新技能标签
"""


def maybe_invoke_claude(prompt: str) -> dict[str, Any]:
    if os.getenv('ENABLE_CLAUDE_CLI', '0') != '1':
        return {'mode': 'dry_run', 'output': prompt, 'message': '未启用 Claude CLI，返回预览提示词。'}

    cli = shutil.which('claude')
    if not cli:
        return {'mode': 'dry_run', 'output': prompt, 'message': '未检测到 claude 命令，返回预览提示词。'}

    proc = subprocess.run([cli, '-p', prompt], capture_output=True, text=True, timeout=180, check=False)
    return {
        'mode': 'live' if proc.returncode == 0 else 'error',
        'returncode': proc.returncode,
        'stdout': proc.stdout,
        'stderr': proc.stderr,
    }
