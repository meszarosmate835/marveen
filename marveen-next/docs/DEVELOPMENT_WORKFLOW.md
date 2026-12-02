# Development workflow

Render the Hermes profiles into a dedicated development home and create a requirement in a local Markdown file. Preview and then submit the graph:

```sh
python3 hermes/development_board.py my-change requirement.md
python3 hermes/development_board.py my-change requirement.md \
  --apply --hermes-home /absolute/path/to/dev-hermes-home --board default
```

Submission creates a native Kanban specification card, an implementation card and parallel QA, security and reviewer cards. The final unassigned draft pull request handoff depends on all three validations. Retrying the same request and text reuses the non-archived task IDs. A changed requirement creates a new revision. Write the implementation commit and test commands on the handoff so reviewers can use the same input.

The development graph has been exercised against the pinned Hermes release with a disposable board. Automated workers, code branches and corrective tasks still require the isolated dispatcher and policy integration. The command creates cards in scratch workspaces and does not run inference, open pull requests or deploy software.
