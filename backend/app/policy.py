import threading
import yaml
from pathlib import Path

ACTIONS = {"allow", "approve", "deny"}
WRITE_TOOLS = {"gmail_create_draft"}


class PolicyError(ValueError):
    pass


def normalize(doc: dict) -> dict:
    if not isinstance(doc, dict) or not isinstance(doc.get("roles"), dict):
        raise PolicyError("policy must contain 'roles'")
    roles = {}
    for role, tools in doc["roles"].items():
        if not isinstance(tools, dict):
            raise PolicyError(f"role {role} must map tool->action")
        roles[role] = {}
        for tool, act in tools.items():
            if act not in ACTIONS:
                raise PolicyError(f"bad action {act!r} for {role}.{tool}")
            if tool in WRITE_TOOLS and act == "allow":
                act = "approve"  # writes are never auto-allowed
            roles[role][tool] = act
    approvers = doc.get("approvers", ["admin"])
    if not isinstance(approvers, list):
        raise PolicyError("approvers must be a list")
    return {"default": "deny", "approvers": approvers, "roles": roles}


class Policy:
    def __init__(self, path: str):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.doc = normalize(yaml.safe_load(self.path.read_text()))

    def action(self, role: str, tool: str) -> str:
        return self.doc["roles"].get(role, {}).get(tool, "deny")

    def can_approve(self, role: str) -> bool:
        return role in self.doc["approvers"]

    def allowed_tools(self, role: str) -> dict[str, str]:
        return {t: a for t, a in self.doc["roles"].get(role, {}).items() if a != "deny"}

    def update(self, doc: dict) -> dict:
        new = normalize(doc)
        with self._lock:
            self.path.write_text(yaml.safe_dump(new, sort_keys=False))
            self.doc = new
        return new
