from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from .models import Store, now_iso

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / 'data'
STORE_PATH = DATA_DIR / 'store.json'


def ensure_store() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not STORE_PATH.exists():
        STORE_PATH.write_text(Store().model_dump_json(indent=2), encoding='utf-8')


def load_store() -> Store:
    ensure_store()
    payload = json.loads(STORE_PATH.read_text(encoding='utf-8'))
    return Store.model_validate(payload)


def save_store(store: Store) -> None:
    ensure_store()
    STORE_PATH.write_text(store.model_dump_json(indent=2), encoding='utf-8')


def mutate_store(mutator: Callable[[Store], Store | None]) -> Store:
    store = load_store()
    maybe_store = mutator(store)
    save_store(maybe_store or store)
    return maybe_store or store


def append_audit(store: Store, event: str, details: str) -> None:
    store.audit_log.insert(0, {
        'at': now_iso(),
        'event': event,
        'details': details,
    })
    del store.audit_log[300:]
