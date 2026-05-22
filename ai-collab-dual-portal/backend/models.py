from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

RoleType = Literal['human', 'ai']
TaskStatus = Literal['todo', 'in_progress', 'blocked', 'completed']
Priority = Literal['low', 'medium', 'high']


def now_iso() -> str:
    return datetime.utcnow().isoformat(timespec='seconds') + 'Z'


def make_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


class Comment(BaseModel):
    at: str = Field(default_factory=now_iso)
    author: str = 'system'
    message: str


class Role(BaseModel):
    id: str = Field(default_factory=lambda: make_id('role'))
    name: str
    role_type: RoleType
    skills: List[str] = Field(default_factory=list)
    description: str = ''
    availability: int = 100
    max_concurrency: int = 2
    tool_access: List[str] = Field(default_factory=list)
    notes: str = ''
    learned_strengths: List[str] = Field(default_factory=list)
    contribution_count: int = 0
    is_fallback_owner: bool = False
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)


class Task(BaseModel):
    id: str = Field(default_factory=lambda: make_id('task'))
    title: str
    description: str
    completion_criteria: str
    required_skills: List[str] = Field(default_factory=list)
    preferred_role_type: Optional[RoleType] = None
    priority: Priority = 'medium'
    effort: int = 3
    requester: str = '系统'
    assigned_role_id: Optional[str] = None
    assigned_role_name: Optional[str] = None
    created_by_role_id: Optional[str] = None
    parent_task_id: Optional[str] = None
    dependencies: List[str] = Field(default_factory=list)
    blockers: List[str] = Field(default_factory=list)
    subtasks: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    status: TaskStatus = 'todo'
    comments: List[Comment] = Field(default_factory=list)
    contribution_log: List[Dict[str, str]] = Field(default_factory=list)
    result_summary: str = ''
    suggested_next_actions: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)


class ArchivedTask(BaseModel):
    task: Task
    archived_at: str = Field(default_factory=now_iso)
    outcome_summary: str = ''
    contributors: List[Dict[str, str]] = Field(default_factory=list)
    learned_skills: List[str] = Field(default_factory=list)


class Store(BaseModel):
    roles: List[Role] = Field(default_factory=list)
    tasks: List[Task] = Field(default_factory=list)
    archived_tasks: List[ArchivedTask] = Field(default_factory=list)
    audit_log: List[Dict[str, str]] = Field(default_factory=list)
