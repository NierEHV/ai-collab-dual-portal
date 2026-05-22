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
  byId('humanPromptBox').textContent = text;
}

function renderRoleInfo(role) {
  byId('humanRoleInfo').innerHTML = role ? `
    <div><strong>${role.name}</strong></div>
    <div class="small">类型：${role.role_type}</div>
    <div class="small">描述：${role.description || '暂无描述'}</div>
    <div class="small">技能：${(role.skills || []).join('，') || '无'}</div>
    <div class="small">学习后擅长：${(role.learned_strengths || []).join('，') || '无'}</div>
  ` : '<div class="small">请选择一个人类角色。</div>';
}

function renderSummary(tasks) {
  const todo = tasks.filter(task => task.status === 'todo').length;
  const progress = tasks.filter(task => task.status === 'in_progress').length;
  const blocked = tasks.filter(task => task.status === 'blocked').length;
  const cards = [
    ['待办', todo],
    ['进行中', progress],
    ['阻塞', blocked],
  ];
  byId('humanSummary').innerHTML = cards.map(([label, value]) => `
    <div class="metric-card">
      <div>${label}</div>
      <div class="value">${value}</div>
    </div>
  `).join('');
}

function taskCard(task) {
  return `
    <div class="task-card">
      <div><strong>${task.title}</strong></div>
      <div class="small">状态：<span class="status ${task.status}">${task.status}</span></div>
      <div class="small">任务描述：${task.description}</div>
      <div class="small">完成标准：${task.completion_criteria}</div>
      <div class="small">依赖：${(task.dependency_titles || []).join('；') || '无'}</div>
      <div class="small">阻塞：${(task.blockers || []).join('；') || '无'}</div>
      <div class="tag-list">${(task.required_skills || []).map(s => `<span class="tag">${s}</span>`).join('') || '<span class="small">未指定技能</span>'}</div>
      <div class="task-actions">
        <button onclick="addProgress('${task.id}')">补充进展</button>
        <button onclick="requestHelp('${task.id}')">请求协作支援</button>
        <button onclick="viewPrompt('${task.id}')">查看 Claude Prompt</button>
        <button onclick="submitDone('${task.id}')">提交完成</button>
        <button onclick="fallbackTask('${task.id}')">转创作者兜底</button>
      </div>
    </div>
  `;
}

function renderAudit(items) {
  byId('humanAudit').innerHTML = items.map(item => `
    <div class="role-card">
      <div><strong>${item.event}</strong></div>
      <div class="small">${item.at}</div>
      <div>${item.details}</div>
    </div>
  `).join('') || '<div class="small">暂无动态</div>';
}

async function loadPortal() {
  try {
    const roleId = byId('humanRoleSelect').value;
    const url = roleId ? `/api/human/portal?role_id=${encodeURIComponent(roleId)}` : '/api/human/portal';
    const data = await api.get(url);
    const select = byId('humanRoleSelect');
    const currentValue = select.value;
    const roles = data.roles || [];
    select.innerHTML = `<option value="">请选择人类角色</option>` + roles.map(role => `<option value="${role.id}">${role.name}</option>`).join('');
    if (currentValue) {
      select.value = currentValue;
    } else if (roles.length) {
      select.value = roles[0].id;
      if (!data.selected_role) {
        return await loadPortal();
      }
    }
    renderRoleInfo(data.selected_role);
    renderSummary(data.tasks || []);
    byId('humanTasks').innerHTML = (data.tasks || []).map(taskCard).join('') || '<div class="small">当前没有分配给这个角色的任务。</div>';
    renderAudit(data.recent_audit || []);
  } catch (error) {
    flash(`刷新失败：${error.message}`);
  }
}

async function addProgress(taskId) {
  const message = prompt('输入进展说明');
  if (!message) return;
  try {
    const roleName = byId('humanRoleSelect').selectedOptions[0]?.textContent || '人类端用户';
    await api.send(`/api/tasks/${taskId}/comment`, 'POST', { author: roleName, message });
    await loadPortal();
  } catch (error) {
    flash(`提交进展失败：${error.message}`);
  }
}

async function requestHelp(taskId) {
  const skill = prompt('需要哪种支援技能？', '资料搜集');
  if (!skill) return;
  const description = prompt('支援说明', '当前任务缺少这部分内容，请补充') || '';
  try {
    await api.send(`/api/tasks/${taskId}/request-help`, 'POST', {
      skill_needed: skill,
      description,
      preferred_role_type: null,
    });
    flash(`已为任务创建协作支援请求：${skill}`);
    await loadPortal();
  } catch (error) {
    flash(`请求协作失败：${error.message}`);
  }
}

async function viewPrompt(taskId) {
  try {
    const result = await api.send(`/api/integrations/claude/prompt/${taskId}`);
    flash(result.result.output || result.result.stdout || JSON.stringify(result.result, null, 2));
  } catch (error) {
    flash(`读取 Prompt 失败：${error.message}`);
  }
}

async function submitDone(taskId) {
  const summary = prompt('完成摘要', '已提交可交付结果') || '';
  const learned = prompt('建议学习到的技能标签（逗号分隔）', '协作沟通,任务执行') || '';
  try {
    await api.send(`/api/tasks/${taskId}/complete`, 'POST', {
      outcome_summary: summary,
      learned_skills: parseTags(learned),
    });
    await loadPortal();
  } catch (error) {
    flash(`提交完成失败：${error.message}`);
  }
}

async function fallbackTask(taskId) {
  try {
    await api.send(`/api/tasks/${taskId}/fallback`);
    await loadPortal();
  } catch (error) {
    flash(`转兜底失败：${error.message}`);
  }
}

byId('humanRefreshBtn').addEventListener('click', loadPortal);
byId('humanRoleSelect').addEventListener('change', loadPortal);

window.addProgress = addProgress;
window.requestHelp = requestHelp;
window.viewPrompt = viewPrompt;
window.submitDone = submitDone;
window.fallbackTask = fallbackTask;

loadPortal();
