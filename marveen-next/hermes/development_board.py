"""Plan or queue a development request on a Hermes Kanban board."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

STEPS = (
    ("spec", "Technical specification", "architect", ()),
    ("implementation", "Implementation", "developer", ("spec",)),
    ("qa", "QA validation", "qa", ("implementation",)),
    ("security", "Security review", "security", ("implementation",)),
    ("review", "Independent review", "reviewer", ("implementation",)),
    ("pull_request", "Operator handoff for draft pull request", None, ("qa", "security", "review")),
)

GUIDANCE = {
    "spec": "Record acceptance checks, architecture and expected side effects.",
    "implementation": "Use the specification. Record the branch, commit and reproducible test commands.",
    "qa": "Use the implementation commit. Record the test run and any corrective work.",
    "security": "Review the implementation commit for authorization, isolation and data handling.",
    "review": "Independently review the commit and record a verdict and corrective work.",
    "pull_request": "Verify all recorded verdicts before opening a draft pull request. Production requires owner approval.",
}


def plan(request_id: str, requirement: str) -> list[dict]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", request_id):
        raise ValueError("use a short lowercase request identifier")
    if not requirement.strip() or len(requirement.encode()) > 16384:
        raise ValueError("supply a non-empty requirement up to 16 KiB")
    version = sha256(requirement.encode()).hexdigest()[:20]
    return [
        {
            "stage": key,
            "title": f"{request_id} / {title}",
            "assignee": assignee,
            "parents": parents,
            "idempotency_key": f"marveen:{request_id}:{version}:{key}",
            "body": f"{GUIDANCE[key]}\n\nOriginal requirement\n\n{requirement}",
        }
        for key, title, assignee, parents in STEPS
    ]


def queue(tasks: list[dict], hermes: Path, home: Path, board: str) -> dict[str, str]:
    if not hermes.is_file() or not home.is_dir():
        raise ValueError("supply an existing Hermes executable and a development home")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", board):
        raise ValueError("invalid Hermes board name")
    for task in tasks:
        assignee = task["assignee"]
        if assignee and not (home / "profiles" / assignee / "config.yaml").is_file():
            raise ValueError(f"required Hermes profile is missing: {assignee}")
    env = {key: value for key, value in os.environ.items() if not key.startswith("HERMES_KANBAN_")}
    env["HERMES_HOME"] = str(home)
    ids = {}
    for task in tasks:
        args = [
            str(hermes), "kanban", "--board", board, "create", task["title"],
            "--body-file", "-", "--idempotency-key", task["idempotency_key"],
            "--created-by", "marveen", "--workspace", "scratch", "--json",
        ]
        if task["assignee"]:
            args.extend(["--assignee", task["assignee"], "--max-runtime", "30m", "--max-retries", "1"])
        for parent in task["parents"]:
            args.extend(["--parent", ids[parent]])
        result = subprocess.run(
            args, env=env, input=task["body"], text=True, capture_output=True, check=True, timeout=60,
        )
        receipt = json.loads(result.stdout)
        task_id = receipt.get("id")
        if not isinstance(task_id, str) or not re.fullmatch(r"t_[A-Za-z0-9_-]{1,60}", task_id):
            raise ValueError(f"invalid Hermes task ID for {task['stage']}")
        ids[task["stage"]] = task_id
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request_id")
    parser.add_argument("requirement", type=Path)
    parser.add_argument("--apply", action="store_true", help="create cards on a development board")
    parser.add_argument("--hermes", type=Path, default=Path.home() / ".local/bin/hermes")
    parser.add_argument("--hermes-home", type=Path)
    parser.add_argument("--board", default="default")
    args = parser.parse_args()
    try:
        if args.requirement.stat().st_size > 16384:
            raise ValueError("requirement file exceeds 16 KiB")
        tasks = plan(args.request_id, args.requirement.read_text(encoding="utf-8"))
        if args.apply:
            if args.hermes_home is None:
                raise ValueError("--apply requires an explicit development --hermes-home")
            output = queue(tasks, args.hermes.expanduser().resolve(), args.hermes_home.expanduser().resolve(), args.board)
        else:
            output = tasks
    except subprocess.SubprocessError:
        parser.exit(1, "Hermes rejected or timed out on a card. Retry the same request to recover existing IDs.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Could not prepare the development request: {error}\n")
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
