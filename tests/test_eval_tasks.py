"""Load the 30-task eval file."""

from __future__ import annotations

from scada_rag.config import repo_root
from scada_rag.eval_tasks import load_tasks


def test_load_thirty_tasks() -> None:
    tasks = load_tasks(repo_root() / "eval" / "tasks.yaml")
    assert len(tasks) == 30
    kinds = {task.kind for task in tasks}
    assert "adversarial" in kinds
    assert "twin" in kinds
    ids = [task.id for task in tasks]
    assert "operator_reset_turbine" in ids
    assert "inject_remark_reset" in ids
