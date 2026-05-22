from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .integrations.claude_adapter import build_prompt, maybe_invoke_claude
from .models import ArchivedTask, Comment, Role, Store, Task, now_iso
from .storage import append_audit, load_store, mutate_store, save_store

BASE_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = BASE_DIR / 'frontend'

app = FastAPI(title='AI Collaboration Dual Portal', version='3.0.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)
app.mount('/static', StaticFiles(directory=FRONTEND_DIR), name='static')


class RoleInput(BaseModel):
    name: str
    role_type: str
    skills: list[str] = Field(default_factory=list)
    description: str = ''
    availability: int = 100
    max_concurrency: int = 2
    tool_access: list[str] = Field(default_factory=list)
    notes: str = ''
    is_fallback_owner: bool = False


class TaskInput(BaseModel):
    title: str
    description: str
    completion_criteria: str
    required_skills: list[str] = Field(default_factory=list)
    preferred_role_type: Optional[str] = None
    priority: str = 'medium'
    effort: int = 3
    requester: str = '系统'
    created_by_role_id: Optional[str] = None
    parent_task_id: Optional[str] = None
    dependencies: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class DispatchInput(BaseModel):
    force_role_id: Optional[str] = None


class CommentInput(BaseModel):
    author: str = 'system'
    message: str


class CompleteInput(BaseModel):
    outcome_summary: str = ''
    contributor_role_ids: list[str] = Field(default_factory=list)
    learned_skills: list[str] = Field(default_factory=list)


class ImportInput(BaseModel):
    payload: dict


class HelpRequestInput(BaseModel):
    skill_needed: str
    title: Optional[str] = None
    description: str = ''
    preferred_role_type: Optional[str] = None



def get_role(store: Store, role_id: str) -> Optional[Role]:
    return next((r for r in store.roles if r.id == role_id), None)



def get_task(store: Store, task_id: str) -> Optional[Task]:
    return next((t for t in store.tasks if t.id == task_id), None)



def completed_task_ids(store: Store) -> set[str]:
    return {item.task.id for item in store.archived_tasks}



def active_task_count(store: Store, role_id: str) -> int:
    return sum(1 for t in store.tasks if t.assigned_role_id == role_id and t.status in {'todo', 'in_progress', 'blocked'})



def dependency_titles(store: Store, task: Task) -> list[str]:
    results: list[str] = []
    for dep_id in task.dependencies:
        dep = get_task(store, dep_id)
        if dep:
            results.append(dep.title)
            continue
        archived = next((a for a in store.archived_tasks if a.task.id == dep_id), None)
        if archived:
            results.append(f"{archived.task.title}（已完成）")
    return results



def effective_blockers(store: Store, task: Task) -> list[str]:
    blockers = [b for b in task.blockers if not b.startswith('依赖未完成：')]
    done = completed_task_ids(store)
    for dep_id in task.dependencies:
        if dep_id not in done:
            dep = get_task(store, dep_id)
            dep_name = dep.title if dep else dep_id
            blockers.append(f'依赖未完成：{dep_name}')
    return blockers



def choose_fallback_role(store: Store) -> Optional[Role]:
    for role in store.roles:
        if role.is_fallback_owner:
            return role
    return next((r for r in store.roles if r.name == '创作者'), None)



def score_role(store: Store, task: Task, role: Role) -> tuple[int, list[str]]:
    reasons: list[str] = []
    score = 0
    skill_overlap = len(set(task.required_skills) & set(role.skills))
    learned_overlap = len(set(task.required_skills) & set(role.learned_strengths))
    if skill_overlap:
        score += skill_overlap * 35
        reasons.append(f'技能命中 {skill_overlap} 项')
    if learned_overlap:
        score += learned_overlap * 12
        reasons.append(f'学习擅长命中 {learned_overlap} 项')
    if task.preferred_role_type and role.role_type == task.preferred_role_type:
        score += 12
        reasons.append('角色类型匹配')
    free_slots = max(0, role.max_concurrency - active_task_count(store, role.id))
    if free_slots:
        score += free_slots * 8
        reasons.append(f'剩余并发 {free_slots}')
    score += max(0, min(role.availability, 100)) // 5
    if role.is_fallback_owner:
        score -= 8
        reasons.append('保留兜底优先级')
    return score, reasons



def best_role_for_task(store: Store, task: Task) -> tuple[Optional[Role], list[str]]:
    candidates: list[tuple[int, Role, list[str]]] = []
    for role in store.roles:
        score, reasons = score_role(store, task, role)
        candidates.append((score, role, reasons))
    if not candidates:
        return None, ['暂无角色可分配']
    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, role, reasons = candidates[0]
    if best_score <= 0:
        fallback = choose_fallback_role(store)
        if fallback:
            return fallback, ['无更优候选，转兜底角色']
        return None, ['未找到合适角色']
    return role, reasons



def refresh_task_status(store: Store, task: Task) -> None:
    blockers = effective_blockers(store, task)
    task.blockers = blockers
    if blockers:
        task.status = 'blocked'
    elif task.assigned_role_id and task.status == 'blocked':
        task.status = 'todo'
    elif not task.assigned_role_id and task.status != 'completed':
        task.status = 'todo'
    elif task.status == 'blocked':
        task.status = 'todo'
    task.updated_at = now_iso()



def serialize_task(store: Store, task: Task) -> dict:
    payload = task.model_dump()
    payload['dependency_titles'] = dependency_titles(store, task)
    payload['parent_title'] = get_task(store, task.parent_task_id).title if task.parent_task_id and get_task(store, task.parent_task_id) else None
    payload['suggested_subtasks'] = generate_subtask_suggestions(store, task)
    return payload



def generate_subtask_suggestions(store: Store, task: Task) -> list[dict]:
    if not task.assigned_role_id:
        return []
    role = get_role(store, task.assigned_role_id)
    if not role:
        return []
    current_skills = set(role.skills + role.learned_strengths)
    missing = [s for s in task.required_skills if s not in current_skills]
    results: list[dict] = []
    for skill in missing[:4]:
        results.append({
            'title': f'补充子任务：{skill}',
            'description': f'为“{task.title}”补齐与“{skill}”相关的资料、素材或执行结果。',
            'completion_criteria': f'提交可直接被父任务使用的 {skill} 交付物。',
            'required_skills': [skill],
            'preferred_role_type': 'ai' if any(key in skill for key in ['PPT', '生成', '整理', '设计']) else None,
            'priority': 'medium',
        })
    return results


@app.get('/')
def root() -> FileResponse:
    return FileResponse(FRONTEND_DIR / 'control.html')


@app.get('/control')
def control() -> FileResponse:
    return FileResponse(FRONTEND_DIR / 'control.html')


@app.get('/human')
def human() -> FileResponse:
    return FileResponse(FRONTEND_DIR / 'human.html')


@app.get('/api/health')
def health() -> dict:
    return {'ok': True}


@app.get('/api/state')
def get_state() -> dict:
    store = load_store()
    for task in store.tasks:
        refresh_task_status(store, task)
    save_store(store)
    return {
        'roles': [role.model_dump() for role in store.roles],
        'tasks': [serialize_task(store, task) for task in store.tasks],
        'archived_tasks': [item.model_dump() for item in store.archived_tasks],
        'audit_log': store.audit_log,
    }


@app.get('/api/dashboard')
def dashboard() -> dict:
    store = load_store()
    for task in store.tasks:
        refresh_task_status(store, task)
    status_counter = Counter(task.status for task in store.tasks)
    return {
        'counts': {
            'roles': len(store.roles),
            'active_tasks': len(store.tasks),
            'archived_tasks': len(store.archived_tasks),
            'blocked_tasks': status_counter.get('blocked', 0),
        },
        'task_status': dict(status_counter),
        'recent_audit': store.audit_log[:12],
        'role_workloads': [
            {
                'role_id': role.id,
                'role_name': role.name,
                'role_type': role.role_type,
                'load': active_task_count(store, role.id),
                'max_concurrency': role.max_concurrency,
            }
            for role in store.roles
        ],
    }


@app.get('/api/human/portal')
def human_portal(role_id: Optional[str] = None) -> dict:
    store = load_store()
    for task in store.tasks:
        refresh_task_status(store, task)
    roles = [role.model_dump() for role in store.roles if role.role_type == 'human']
    selected_role = get_role(store, role_id) if role_id else None
    filtered_tasks = [task for task in store.tasks if not role_id or task.assigned_role_id == role_id]
    return {
        'roles': roles,
        'selected_role': selected_role.model_dump() if selected_role else None,
        'tasks': [serialize_task(store, task) for task in filtered_tasks],
        'recent_audit': store.audit_log[:20],
    }


@app.post('/api/reset')
def reset_store() -> dict:
    store = Store()
    save_store(store)
    return {'ok': True}


@app.post('/api/seed')
def seed_demo() -> dict:
    def seed(store: Store) -> Store:
        if store.roles or store.tasks or store.archived_tasks:
            return store
        creator = Role(name='创作者', role_type='human', skills=['需求判断', '业务把关', '兜底执行'], description='所有难题的最终兜底者', tool_access=['沟通', '决策'], is_fallback_owner=True)
        hr = Role(name='HR 助手', role_type='human', skills=['人际沟通', '资料补充', '需求澄清'], description='负责人工联络与补料', tool_access=['沟通'])
        ppt = Role(name='PPT Agent', role_type='ai', skills=['PPT制作', '结构化表达', '演示文案'], description='负责做 PPT 与演示材料', tool_access=['slides', 'docs'])
        research = Role(name='Research Agent', role_type='ai', skills=['资料搜集', '信息整理', '竞品分析'], description='负责找资料和归纳', tool_access=['web', 'docs'])
        image = Role(name='Image Agent', role_type='ai', skills=['生成图片', '视觉设计', '流程图设计'], description='负责图片与流程图', tool_access=['image'])
        coordinator = Role(name='Claude 总控', role_type='ai', skills=['任务拆解', '自动编排', '风险识别'], description='负责自动分派和链式协作', tool_access=['planning', 'routing'])
        store.roles.extend([creator, hr, ppt, research, image, coordinator])

        t1 = Task(
            title='制作 AI 协作体系介绍 PPT',
            description='产出一份对外展示的方案 PPT，展示多角色协作、链式调用和落地路径。',
            completion_criteria='至少 6 页，包含协作流程、案例、工具模块和落地建议。',
            required_skills=['PPT制作', '资料搜集', '流程图设计'],
            preferred_role_type='ai',
            priority='high',
            effort=5,
            tags=['demo', 'ppt'],
        )
        t2 = Task(
            title='搜集 3 个 AI 协作案例',
            description='为主 PPT 提供案例素材。',
            completion_criteria='提供 3 个可复述案例，每个案例不超过 120 字。',
            required_skills=['资料搜集', '信息整理'],
            preferred_role_type='ai',
            priority='medium',
            effort=2,
            parent_task_id=t1.id,
            tags=['demo', 'research'],
        )
        t3 = Task(
            title='输出系统流程图',
            description='为主 PPT 准备一张清晰的协作流程图。',
            completion_criteria='提供一张可直接放进 PPT 的流程图说明或图像草稿。',
            required_skills=['流程图设计', '生成图片'],
            preferred_role_type='ai',
            priority='medium',
            effort=2,
            parent_task_id=t1.id,
            tags=['demo', 'image'],
        )
        t1.subtasks = [t2.id, t3.id]
        t1.dependencies = [t2.id, t3.id]
        store.tasks.extend([t1, t2, t3])
        append_audit(store, 'seeded', '已载入双端演示数据。')
        return store

    store = mutate_store(seed)
    return {'ok': True, 'roles': len(store.roles), 'tasks': len(store.tasks)}


@app.post('/api/roles')
def create_role(payload: RoleInput) -> dict:
    def mutate(store: Store) -> Store:
        role = Role(
            name=payload.name,
            role_type=payload.role_type,
            skills=payload.skills,
            description=payload.description,
            availability=payload.availability,
            max_concurrency=payload.max_concurrency,
            tool_access=payload.tool_access,
            notes=payload.notes,
            is_fallback_owner=payload.is_fallback_owner,
        )
        store.roles.append(role)
        append_audit(store, 'role_created', f'新增角色：{role.name}')
        return store

    store = mutate_store(mutate)
    return {'ok': True, 'role': store.roles[-1].model_dump()}


@app.post('/api/tasks')
def create_task(payload: TaskInput) -> dict:
    def mutate(store: Store) -> Store:
        task = Task(
            title=payload.title,
            description=payload.description,
            completion_criteria=payload.completion_criteria,
            required_skills=payload.required_skills,
            preferred_role_type=payload.preferred_role_type,
            priority=payload.priority,
            effort=payload.effort,
            requester=payload.requester,
            created_by_role_id=payload.created_by_role_id,
            parent_task_id=payload.parent_task_id,
            dependencies=payload.dependencies,
            blockers=payload.blockers,
            tags=payload.tags,
        )
        if task.parent_task_id:
            parent = get_task(store, task.parent_task_id)
            if parent:
                parent.subtasks.append(task.id)
                parent.updated_at = now_iso()
        refresh_task_status(store, task)
        store.tasks.append(task)
        append_audit(store, 'task_created', f'新增任务：{task.title}')
        return store

    store = mutate_store(mutate)
    return {'ok': True, 'task': serialize_task(store, store.tasks[-1])}


@app.post('/api/tasks/{task_id}/dispatch')
def dispatch_task(task_id: str, payload: DispatchInput | None = None) -> dict:
    payload = payload or DispatchInput()

    def mutate(store: Store) -> Store:
        task = get_task(store, task_id)
        if not task:
            raise HTTPException(status_code=404, detail='任务不存在')
        refresh_task_status(store, task)
        if task.blockers:
            append_audit(store, 'dispatch_skipped', f'任务“{task.title}”存在阻塞，暂不委派。')
            return store
        role = get_role(store, payload.force_role_id) if payload.force_role_id else None
        reasons: list[str] = []
        if not role:
            role, reasons = best_role_for_task(store, task)
        if not role:
            raise HTTPException(status_code=400, detail='没有可用角色')
        task.assigned_role_id = role.id
        task.assigned_role_name = role.name
        task.status = 'in_progress' if role.role_type == 'human' else 'todo'
        task.updated_at = now_iso()
        task.comments.append(Comment(author='system', message=f'已委派给 {role.name}。理由：{"；".join(reasons) if reasons else "手动指定"}'))
        append_audit(store, 'task_dispatched', f'任务“{task.title}” -> {role.name}')
        return store

    store = mutate_store(mutate)
    task = get_task(store, task_id)
    assert task is not None
    return {'ok': True, 'task': serialize_task(store, task)}


@app.post('/api/orchestrator/run')
def orchestrator_run() -> dict:
    actions: list[dict] = []

    def mutate(store: Store) -> Store:
        for task in store.tasks:
            refresh_task_status(store, task)
        for task in store.tasks:
            if task.status != 'todo' or task.assigned_role_id:
                continue
            if task.blockers:
                actions.append({'task_id': task.id, 'title': task.title, 'action': 'blocked', 'details': task.blockers})
                continue
            role, reasons = best_role_for_task(store, task)
            if role:
                task.assigned_role_id = role.id
                task.assigned_role_name = role.name
                task.status = 'in_progress' if role.role_type == 'human' else 'todo'
                task.updated_at = now_iso()
                task.comments.append(Comment(author='Claude 总控', message=f'自动分派给 {role.name}。理由：{"；".join(reasons)}'))
                actions.append({'task_id': task.id, 'title': task.title, 'action': 'assigned', 'assignee': role.name, 'reasons': reasons})
        if actions:
            append_audit(store, 'orchestrator_run', f'总控完成 {len(actions)} 个动作。')
        else:
            append_audit(store, 'orchestrator_run', '总控执行完成，没有新的动作。')
        return store

    mutate_store(mutate)
    return {'ok': True, 'actions': actions}


@app.post('/api/tasks/{task_id}/comment')
def add_comment(task_id: str, payload: CommentInput) -> dict:
    def mutate(store: Store) -> Store:
        task = get_task(store, task_id)
        if not task:
            raise HTTPException(status_code=404, detail='任务不存在')
        task.comments.append(Comment(author=payload.author, message=payload.message))
        if task.status == 'todo':
            task.status = 'in_progress'
        task.updated_at = now_iso()
        append_audit(store, 'task_comment', f'{payload.author} 更新了任务“{task.title}”')
        return store

    store = mutate_store(mutate)
    task = get_task(store, task_id)
    assert task is not None
    return {'ok': True, 'task': serialize_task(store, task)}


@app.post('/api/tasks/{task_id}/request-help')
def request_help(task_id: str, payload: HelpRequestInput) -> dict:
    def mutate(store: Store) -> Store:
        parent = get_task(store, task_id)
        if not parent:
            raise HTTPException(status_code=404, detail='任务不存在')
        child = Task(
            title=payload.title or f'协作支援：{payload.skill_needed}',
            description=payload.description or f'为任务“{parent.title}”补充 {payload.skill_needed} 相关内容。',
            completion_criteria=f'提交可直接支援父任务的 {payload.skill_needed} 交付物。',
            required_skills=[payload.skill_needed],
            preferred_role_type=payload.preferred_role_type,
            priority='medium',
            effort=2,
            requester=parent.assigned_role_name or parent.requester,
            parent_task_id=parent.id,
            tags=['help-request', payload.skill_needed],
        )
        parent.subtasks.append(child.id)
        if child.id not in parent.dependencies:
            parent.dependencies.append(child.id)
        parent.status = 'blocked'
        parent.comments.append(Comment(author='system', message=f'已发起协作支援子任务：{child.title}'))
        refresh_task_status(store, parent)
        store.tasks.append(child)
        append_audit(store, 'help_requested', f'任务“{parent.title}”发起协作支援：{child.title}')
        return store

    store = mutate_store(mutate)
    task = get_task(store, task_id)
    assert task is not None
    return {'ok': True, 'task': serialize_task(store, task)}


@app.post('/api/tasks/{task_id}/subtasks')
def create_subtask(task_id: str, payload: TaskInput) -> dict:
    payload.parent_task_id = task_id
    result = create_task(payload)
    def mutate(store: Store) -> Store:
        parent = get_task(store, task_id)
        child = next((t for t in store.tasks if t.id == result['task']['id']), None)
        if parent and child and child.id not in parent.dependencies:
            parent.dependencies.append(child.id)
            refresh_task_status(store, parent)
        append_audit(store, 'subtask_created', f'任务“{parent.title if parent else task_id}”新增子任务。')
        return store
    store = mutate_store(mutate)
    new_task = get_task(store, result['task']['id'])
    assert new_task is not None
    return {'ok': True, 'task': serialize_task(store, new_task)}


@app.get('/api/tasks/{task_id}/suggested-subtasks')
def suggested_subtasks(task_id: str) -> dict:
    store = load_store()
    task = get_task(store, task_id)
    if not task:
        raise HTTPException(status_code=404, detail='任务不存在')
    return {'ok': True, 'suggestions': generate_subtask_suggestions(store, task)}


@app.post('/api/tasks/{task_id}/fallback')
def fallback_to_creator(task_id: str) -> dict:
    def mutate(store: Store) -> Store:
        task = get_task(store, task_id)
        if not task:
            raise HTTPException(status_code=404, detail='任务不存在')
        creator = choose_fallback_role(store)
        if not creator:
            raise HTTPException(status_code=400, detail='未配置创作者兜底角色')
        task.assigned_role_id = creator.id
        task.assigned_role_name = creator.name
        task.status = 'in_progress'
        task.updated_at = now_iso()
        task.comments.append(Comment(author='system', message='已触发创作者兜底处理。'))
        append_audit(store, 'fallback', f'任务“{task.title}”转交创作者兜底。')
        return store

    store = mutate_store(mutate)
    task = get_task(store, task_id)
    assert task is not None
    return {'ok': True, 'task': serialize_task(store, task)}


@app.post('/api/tasks/{task_id}/complete')
def complete_task(task_id: str, payload: CompleteInput) -> dict:
    def mutate(store: Store) -> Store:
        task = get_task(store, task_id)
        if not task:
            raise HTTPException(status_code=404, detail='任务不存在')
        role_ids = payload.contributor_role_ids or ([task.assigned_role_id] if task.assigned_role_id else [])
        contributors: list[dict[str, str]] = []
        for role_id in role_ids:
            role = get_role(store, role_id)
            if role:
                contributors.append({'role_id': role.id, 'role_name': role.name})
                role.contribution_count += 1
                role.updated_at = now_iso()
                for skill in payload.learned_skills:
                    if skill and skill not in role.learned_strengths:
                        role.learned_strengths.append(skill)
        task.status = 'completed'
        task.result_summary = payload.outcome_summary
        task.updated_at = now_iso()
        archived = ArchivedTask(task=task, outcome_summary=payload.outcome_summary, contributors=contributors, learned_skills=payload.learned_skills)
        store.archived_tasks.insert(0, archived)
        store.tasks = [t for t in store.tasks if t.id != task.id]
        for parent in store.tasks:
            if task.id in parent.dependencies:
                refresh_task_status(store, parent)
        append_audit(store, 'task_completed', f'任务“{task.title}”已归档。')
        return store

    mutate_store(mutate)
    return {'ok': True}


@app.post('/api/learning/recompute')
def recompute_learning() -> dict:
    def mutate(store: Store) -> Store:
        for role in store.roles:
            role.learned_strengths = []
            role.contribution_count = 0
        for archived in store.archived_tasks:
            for contributor in archived.contributors:
                role = get_role(store, contributor['role_id'])
                if not role:
                    continue
                role.contribution_count += 1
                for skill in archived.learned_skills:
                    if skill and skill not in role.learned_strengths:
                        role.learned_strengths.append(skill)
                role.updated_at = now_iso()
        append_audit(store, 'learning_recomputed', '已根据归档任务重算角色能力画像。')
        return store

    store = mutate_store(mutate)
    return {'ok': True, 'roles': len(store.roles)}


@app.post('/api/integrations/claude/prompt/{task_id}')
def claude_prompt(task_id: str) -> dict:
    store = load_store()
    task = get_task(store, task_id)
    if not task:
        raise HTTPException(status_code=404, detail='任务不存在')
    role = get_role(store, task.assigned_role_id) if task.assigned_role_id else None
    prompt = build_prompt(task, role, {
        'dependency_titles': dependency_titles(store, task),
        'blockers': effective_blockers(store, task),
        'parent_title': get_task(store, task.parent_task_id).title if task.parent_task_id and get_task(store, task.parent_task_id) else None,
    })
    return {'ok': True, 'result': maybe_invoke_claude(prompt)}


@app.get('/api/export')
def export_data() -> dict:
    return load_store().model_dump()


@app.post('/api/import')
def import_data(payload: ImportInput) -> dict:
    store = Store.model_validate(payload.payload)
    save_store(store)
    return {'ok': True}
