# AI Collaboration Dual Portal

A local web-based task orchestration system that simulates multi-agent (Human + AI) collaboration. A "Claude controller" automatically assigns tasks to roles based on skill matching, manages task dependencies and chaining, supports fallback mechanisms, and learns from completed tasks to update agent skill profiles.

## Dual-Portal Architecture

- **`/control`** — Controller Portal: manage roles, create tasks, auto-dispatch, generate Claude Code prompts, archive completed tasks, recompute agent capabilities
- **`/human`** — Human Portal: view assigned tasks, add progress comments, request collaborative help, submit completion, escalate to fallback

## Features

- **Smart Auto-Dispatch** — Scoring algorithm matches tasks to roles by skill overlap, learned strengths, role-type match, and availability
- **Task Dependency Management** — Subtask chaining, blocker detection, automatic status transitions
- **Collaborative Help Requests** — Create child tasks for missing skills, automatically blocking the parent
- **Claude Code Integration** — Generate structured prompts for Claude Code execution (dry-run by default)
- **Archival Learning** — Completed tasks update role skill profiles and contribution counts
- **Demo Data** — Pre-seeded roles and tasks for quick exploration

## Quick Start

```bash
# Windows
scripts\start_windows.bat

# macOS / Linux
bash scripts/start.sh
```

Then open:
- **Control Portal**: http://127.0.0.1:8091/control
- **Human Portal**: http://127.0.0.1:8091/human

### Quick Walkthrough

1. Open Control Portal, click "Load Demo Data"
2. Click "Run Auto Orchestrate" to auto-assign tasks
3. Open Human Portal, pick a role, view assigned tasks
4. Use "Request Collaborative Help" to simulate cross-role collaboration
5. Back on Control, "Archive Complete" on finished tasks
6. Click "Update Member Capabilities" to recompute skills

## Self-Check

```bash
python scripts/self_check.py
```

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3, FastAPI, Uvicorn, Pydantic v2 |
| Frontend | Vanilla HTML/CSS/JavaScript (no build step) |
| Storage | JSON file-based (`data/store.json`) |
| AI Integration | Optional Claude CLI (dry-run preview by default) |

## API Endpoints

All under `http://127.0.0.1:8091`:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/state` | Full state (roles, tasks, archives, audit) |
| POST | `/api/seed` | Load demo data |
| POST | `/api/roles` | Create a role |
| POST | `/api/tasks` | Create a task |
| POST | `/api/orchestrator/run` | Auto-dispatch all unassigned tasks |
| POST | `/api/tasks/{id}/complete` | Archive a completed task |
| POST | `/api/learning/recompute` | Rebuild learned strengths |
| POST | `/api/integrations/claude/prompt/{id}` | Generate Claude Code prompt |

## Project Structure

```
ai-collab-dual-portal/
├── backend/           # FastAPI app, models, storage, Claude adapter
├── frontend/          # Control + Human portal SPAs
├── data/              # JSON store
├── scripts/           # Start scripts + self-check
└── docs/              # Architecture notes
```
