"""Long-term memory in a LangGraph Store: what a user chose before, offered back as suggestions.

Nothing here is applied by itself. There is no login, so each browser has its own random ID.
Every function accepts a missing store or ID and then does nothing.
"""

import re

from langgraph.store.base import BaseStore

MAX_REMEMBERED = 5


def role_key(role: str) -> str:
    """'Product  Intern' and 'product intern' are the same role."""
    return " ".join(re.findall(r"[a-z0-9]+", role.lower()))


def _space(client_id: str) -> tuple[str, str]:
    return ("memory", client_id)


def _get(store: BaseStore, client_id: str, key: str) -> dict:
    item = store.get(_space(client_id), key)
    return dict(item.value) if item else {}


def remember_settings(store: BaseStore | None, client_id: str, **chosen: str) -> None:
    """Only what the user actually filled in; a blank field keeps the earlier choice."""
    chosen = {name: value for name, value in chosen.items() if value}
    if store and client_id and chosen:
        store.put(_space(client_id), "settings", _get(store, client_id, "settings") | chosen)


def remember_company(store: BaseStore | None, client_id: str, **details: str) -> None:
    details = {name: value for name, value in details.items() if value}
    if store and client_id and details:
        store.put(_space(client_id), "company", _get(store, client_id, "company") | details)


def for_role(store: BaseStore | None, client_id: str, role: str) -> dict:
    if not (store and client_id and role_key(role)):
        return {}
    return _get(store, client_id, f"role:{role_key(role)}")


def _save_role(store: BaseStore, client_id: str, role: str, **changed) -> None:
    value = for_role(store, client_id, role) | {"role": role.strip()} | changed
    store.put(_space(client_id), f"role:{role_key(role)}", value)


def remember_titles(store: BaseStore | None, client_id: str, role: str, added: list[str],
                    removed: list[str] = ()) -> None:
    """Titles the user added for this role; removing one later forgets it."""
    if not (store and client_id and role_key(role) and (added or removed)):
        return
    gone = {title.lower() for title in removed}
    titles = [*added, *for_role(store, client_id, role).get("titles", [])]
    unique = {title.lower(): title for title in reversed(titles) if title.lower() not in gone}
    _save_role(store, client_id, role, titles=list(unique.values())[::-1][:MAX_REMEMBERED])


def remember_answers(store: BaseStore | None, client_id: str, role: str, answers: list[str]) -> None:
    answers = [answer for answer in answers if answer]
    if store and client_id and role_key(role) and answers:
        _save_role(store, client_id, role, answers=answers[:3])


def everything(store: BaseStore, client_id: str) -> dict:
    items = {item.key: item.value for item in store.search(_space(client_id), limit=200)}
    return {
        "settings": items.get("settings", {}),
        "company": items.get("company", {}),
        "roles": {key.removeprefix("role:"): value for key, value in items.items() if key.startswith("role:")},
    }


def forget(store: BaseStore, client_id: str, key: str) -> None:
    """key is 'settings', 'company' or 'role:<role>'."""
    store.delete(_space(client_id), key)
