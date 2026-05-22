from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from backend.app import app


client = TestClient(app)


def must(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


client.post('/api/reset')
must(client.get('/api/health').status_code == 200, 'health failed')
must(client.post('/api/seed').status_code == 200, 'seed failed')
state = client.get('/api/state').json()
must(len(state['roles']) >= 6, 'roles missing after seed')
must(len(state['tasks']) >= 3, 'tasks missing after seed')

orchestrated = client.post('/api/orchestrator/run').json()
must(orchestrated['ok'] is True, 'orchestrator failed')
state2 = client.get('/api/state').json()
first_task = state2['tasks'][0]
prompt_res = client.post(f"/api/integrations/claude/prompt/{first_task['id']}").json()
must(prompt_res['ok'] is True, 'prompt failed')

human_roles = [role for role in state2['roles'] if role['role_type'] == 'human']
must(client.get(f"/api/human/portal?role_id={human_roles[0]['id']}").status_code == 200, 'human portal failed')

new_role = client.post('/api/roles', json={
    'name': '测试人类',
    'role_type': 'human',
    'skills': ['资料整理'],
    'description': '测试',
    'availability': 100,
    'max_concurrency': 2,
    'tool_access': ['docs'],
    'notes': '',
    'is_fallback_owner': False,
}).json()
must(new_role['ok'] is True, 'create role failed')

new_task = client.post('/api/tasks', json={
    'title': '测试任务',
    'description': '测试描述',
    'completion_criteria': '测试完成标准',
    'required_skills': ['资料整理'],
    'preferred_role_type': 'human',
    'priority': 'medium',
    'effort': 2,
    'requester': '测试',
    'dependencies': [],
    'blockers': [],
    'tags': ['test'],
}).json()
must(new_task['ok'] is True, 'create task failed')

client.post(f"/api/tasks/{new_task['task']['id']}/dispatch")
client.post(f"/api/tasks/{new_task['task']['id']}/comment", json={'author': '测试人类', 'message': '已开始'})
help_task = client.post(f"/api/tasks/{new_task['task']['id']}/request-help", json={
    'skill_needed': '生成图片',
    'description': '需要一张图',
    'preferred_role_type': 'ai',
}).json()
must(help_task['ok'] is True, 'request help failed')
client.post('/api/orchestrator/run')
client.post(f"/api/tasks/{new_task['task']['id']}/fallback")
complete_resp = client.post(f"/api/tasks/{new_task['task']['id']}/complete", json={
    'outcome_summary': '已完成',
    'learned_skills': ['测试执行'],
}).json()
must(complete_resp['ok'] is True, 'complete task failed')
client.post('/api/learning/recompute')
print('SELF CHECK PASSED')
