const api = {
  async get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  async send(path, method = 'POST', body = null) {
    const res = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : null,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }
};

const byId = (id) => document.getElementById(id);
const parseTags = (value) => (value || '').split(/[，,、\n]/).map(item => item.trim()).filter(Boolean);

function flash(text) {
  byId('promptBox').textContent = text;
}

function renderSummary(dashboard) {
  const cards = [
    ['角色数', dashboard.counts.roles],
    ['进行中任务', dashboard.counts.active_tasks],
    ['已归档任务', dashboard.counts.archived_tasks],
    ['阻塞任务', dashboard.counts.blocked_tasks],
  ];
  byId('summaryCards').innerHTML = cards.map(([label, value]) => `
    <div class="metric-card">
      <div>${label}</div>
      <div class="value">${value}</div>
    </div>
  `).join('');
}

function roleCard(role, tasks) {
  const assigned = tasks.filter(task => task.assigned_role_id === role.id).length;
  return `
    <div class="role-card">
      <div><strong>${role.name}</strong> <span class="small">${role.role_type}</span></div>
      <div class="small">${role.description || '暂无描述'}</div>
      <div class="small">当前负载：${assigned}/${role.max_concurrency} · 可用度：${role.availability}</div>
      <div class="tag-list">${[...role.skills, ...role.learned_strengths].map(item => `<span class="tag">${item}</span>`).join('') || '<span class="small">暂无技能</span>'}</div>
      <div class="small">工具：${(role.tool_access || []).join('，') || '未指定'}</div>
      ${role.is_fallback_owner ? '<div class="small">已设为创作者兜底角色</div>' : ''}
    </div>
  `;
}

function taskCard(task) {
  const deps = (task.dependency_titles || []).join('；') || '无';
  const blockers = (task.blockers || []).join('；') || '无';
  return `
    <div class="task-card">
      <div><strong>${task.title}</strong></div>
      <div class="small">负责人：${task.assigned_role_name || '未分派'}</div>
      <div class="small">状态：<span class="status ${task.status}">${task.status}</span> · 优先级：${task.priority}</div>
      <div class="small">任务描述：${task.description}</div>
      <div class="small">完成标准：${task.completion_criteria}</div>
      <div class="small">依赖：${deps}</div>
      <div class="small">阻塞：${blockers}</div>
      <div class="tag-list">${(task.required_skills || []).map(item => `<span class="tag">${item}</span>`).join('') || '<span class="small">未指定技能</span>'}</div>
      <div class="task-actions">
        <button onclick="dispatchTask('${task.id}')">智能委派</button>
        <button onclick="previewPrompt('${task.id}')">Claude Prompt</button>
        <button onclick="createSubtask('${task.id}')">创建子任务</button>
        <button onclick="suggestSubtasks('${task.id}')">建议子任务</button>
        <button onclick="addComment('${task.id}')">评论</button>
        <button onclick="fallbackTask('${task.id}')">创作者兜底</button>
        <button onclick="completeTask('${task.id}')">归档完成</button>
      </div>
    </div>
  `;
}

function renderKanban(tasks) {
  const groups = {
    todo: tasks.filter(task => task.status === 'todo'),
    in_progress: tasks.filter(task => task.status === 'in_progress'),
    blocked: tasks.filter(task => task.status === 'blocked'),
  };
  const titles = {
    todo: '待处理',
    in_progress: '进行中',
    blocked: '阻塞',
  };
  byId('kanbanBoard').innerHTML = Object.entries(groups).map(([key, items]) => `
    <div class="kanban-column">
      <h3>${titles[key]}</h3>
      ${items.map(taskCard).join('') || '<div class="small">暂无任务</div>'}
    </div>
  `).join('');
}

function renderArchive(items) {
  byId('archiveList').innerHTML = items.map(item => `
    <div class="archive-card">
      <div><strong>${item.task.title}</strong></div>
      <div class="small">归档摘要：${item.outcome_summary || '无'}</div>
      <div class="small">参与者：${(item.contributors || []).map(c => c.role_name).join('，') || '未记录'}</div>
      <div class="tag-list">${(item.learned_skills || []).map(s => `<span class="tag">${s}</span>`).join('') || '<span class="small">无学习标签</span>'}</div>
    </div>
  `).join('') || '<div class="small">暂无归档任务</div>';
}

function renderAudit(items) {
  byId('auditList').innerHTML = items.map(item => `
    <div class="role-card">
      <div><strong>${item.event}</strong></div>
      <div class="small">${item.at}</div>
      <div>${item.details}</div>
    </div>
  `).join('') || '<div class="small">暂无日志</div>';
}

async function refreshAll() {
  try {
    const [state, dashboard] = await Promise.all([api.get('/api/state'), api.get('/api/dashboard')]);
    renderSummary(dashboard);
    byId('rolesList').innerHTML = state.roles.map(role => roleCard(role, state.tasks)).join('') || '<div class="small">暂无角色</div>';
    renderKanban(state.tasks);
    renderArchive(state.archived_tasks);
    renderAudit(state.audit_log);
  } catch (error) {
    flash(`刷新失败：${error.message}`);
  }
}

async function dispatchTask(taskId) {
  try {
    await api.send(`/api/tasks/${taskId}/dispatch`);
    await refreshAll();
  } catch (error) {
    flash(`委派失败：${error.message}`);
  }
}

async function previewPrompt(taskId) {
  try {
    const result = await api.send(`/api/integrations/claude/prompt/${taskId}`);
    const output = result.result.output || result.result.stdout || JSON.stringify(result.result, null, 2);
    flash(output);
  } catch (error) {
    flash(`生成 Prompt 失败：${error.message}`);
  }
}

async function createSubtask(taskId) {
  const title = prompt('子任务标题');
  if (!title) return;
  const description = prompt('子任务描述', '补充当前任务需要的资料、图片或中间结果') || '';
  const completion = prompt('子任务完成标准', '提交可直接复用的结果') || '';
  const skills = prompt('子任务所需技能（逗号分隔）', '资料搜集') || '';
  try {
    await api.send(`/api/tasks/${taskId}/subtasks`, 'POST', {
      title,
      description,
      completion_criteria: completion,
      required_skills: parseTags(skills),
      priority: 'medium',
    });
    await refreshAll();
  } catch (error) {
    flash(`创建子任务失败：${error.message}`);
  }
}

async function suggestSubtasks(taskId) {
  try {
    const result = await api.get(`/api/tasks/${taskId}/suggested-subtasks`);
    flash(JSON.stringify(result.suggestions || [], null, 2));
  } catch (error) {
    flash(`生成建议失败：${error.message}`);
  }
}

async function addComment(taskId) {
  const message = prompt('输入评论 / 进展');
  if (!message) return;
  try {
    await api.send(`/api/tasks/${taskId}/comment`, 'POST', { author: '总控端用户', message });
    await refreshAll();
  } catch (error) {
    flash(`评论失败：${error.message}`);
  }
}

async function fallbackTask(taskId) {
  try {
    await api.send(`/api/tasks/${taskId}/fallback`);
    await refreshAll();
  } catch (error) {
    flash(`兜底失败：${error.message}`);
  }
}

async function completeTask(taskId) {
  const summary = prompt('归档摘要', '任务已完成并产出可交付结果') || '';
  const learned = prompt('建议学习到的技能标签（逗号分隔）', '协作交付,任务拆解') || '';
  try {
    await api.send(`/api/tasks/${taskId}/complete`, 'POST', {
      outcome_summary: summary,
      learned_skills: parseTags(learned),
    });
    await refreshAll();
  } catch (error) {
    flash(`归档失败：${error.message}`);
  }
}

byId('seedBtn').addEventListener('click', async () => { await api.send('/api/seed'); await refreshAll(); });
byId('refreshBtn').addEventListener('click', refreshAll);
byId('recomputeBtn').addEventListener('click', async () => { await api.send('/api/learning/recompute'); await refreshAll(); });
byId('orchestrateBtn').addEventListener('click', async () => {
  try {
    const result = await api.send('/api/orchestrator/run');
    flash(JSON.stringify(result.actions || [], null, 2));
    await refreshAll();
  } catch (error) {
    flash(`自动编排失败：${error.message}`);
  }
});
byId('exportBtn').addEventListener('click', async () => {
  try {
    const data = await api.get('/api/export');
    flash(JSON.stringify(data, null, 2));
  } catch (error) {
    flash(`导出失败：${error.message}`);
  }
});
byId('resetBtn').addEventListener('click', async () => {
  if (!confirm('确定重置所有数据？')) return;
  await api.send('/api/reset');
  await refreshAll();
});

byId('roleForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    await api.send('/api/roles', 'POST', {
      name: form.get('name'),
      role_type: form.get('role_type'),
      skills: parseTags(form.get('skills')),
      description: form.get('description') || '',
      availability: Number(form.get('availability') || 100),
      max_concurrency: Number(form.get('max_concurrency') || 2),
      tool_access: parseTags(form.get('tool_access')),
      notes: form.get('notes') || '',
      is_fallback_owner: form.get('is_fallback_owner') === 'on',
    });
    event.target.reset();
    await refreshAll();
  } catch (error) {
    flash(`创建角色失败：${error.message}`);
  }
});

byId('taskForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    await api.send('/api/tasks', 'POST', {
      title: form.get('title'),
      description: form.get('description'),
      completion_criteria: form.get('completion_criteria'),
      required_skills: parseTags(form.get('required_skills')),
      preferred_role_type: form.get('preferred_role_type') || null,
      priority: form.get('priority') || 'medium',
      effort: Number(form.get('effort') || 3),
      requester: form.get('requester') || '系统',
      dependencies: parseTags(form.get('dependencies')),
      blockers: parseTags(form.get('blockers')),
      tags: parseTags(form.get('tags')),
    });
    event.target.reset();
    await refreshAll();
  } catch (error) {
    flash(`创建任务失败：${error.message}`);
  }
});

window.dispatchTask = dispatchTask;
window.previewPrompt = previewPrompt;
window.createSubtask = createSubtask;
window.suggestSubtasks = suggestSubtasks;
window.addComment = addComment;
window.completeTask = completeTask;
window.fallbackTask = fallbackTask;

refreshAll();
