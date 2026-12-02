import json
from subprocess import CompletedProcess

from pytest import raises

from hermes import development_board


def test_native_kanban_dependency_submission_and_retries(tmp_path, monkeypatch):
    content = "Add a read-only status check."
    tasks = development_board.plan("staging-1", content)
    assert tasks[-1]["assignee"] is None
    assert tasks == development_board.plan("staging-1", content)
    assert tasks[0]["idempotency_key"] != development_board.plan("staging-1", "New scope.")[0]["idempotency_key"]

    binary = tmp_path / "hermes"
    binary.touch()
    home = tmp_path / "stage"
    commands = []
    for task in tasks:
        if task["assignee"]:
            profile = home / "profiles" / task["assignee"]
            profile.mkdir(parents=True)
            (profile / "config.yaml").touch()

    def run(command, **kwargs):
        commands.append(command)
        assert content in kwargs["input"]
        assert content not in " ".join(command)
        assert kwargs["env"]["HERMES_HOME"] == str(home)
        return CompletedProcess(command, 0, stdout=json.dumps({"id": f"t_{len(commands)}"}))

    monkeypatch.setattr(development_board.subprocess, "run", run)
    created = development_board.queue(tasks, binary, home, "dev")
    assert set(created) == {task["stage"] for task in tasks}
    assert "--assignee" not in commands[-1]
    assert [commands[-1][idx + 1] for idx, item in enumerate(commands[-1]) if item == "--parent"] == [
        created[stage] for stage in ("qa", "security", "review")
    ]
    assert commands[1][commands[1].index("--parent") + 1] == created["spec"]
    (home / "profiles" / "qa" / "config.yaml").unlink()
    with raises(ValueError, match="required Hermes profile"):
        development_board.queue(tasks, binary, home, "dev")
    assert len(commands) == len(tasks)
