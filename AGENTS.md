# Instructions for proto2

## pstack in Codex

Use [proto2-poteto-mode](.agents/skills/proto2-poteto-mode/SKILL.md) when the user invokes `$proto2-poteto-mode` or asks for `$poteto-mode` in this repository. These rules also govern direct calls to any installed pstack skill and instructions in its playbooks, principles, and worker briefs.

### Before drafting

For every implementation or design task in proto2, including changes to agent instructions, start with pstack even when the user does not invoke it. Before writing a draft or editing files, read the installed `poteto-mode/SKILL.md` to choose the matching playbook and principles. Read that playbook and each applicable principle's `SKILL.md` in full, then use them to guide the work and its verification. Follow this repository's delegation and delivery rules throughout.

### Delegation

Work in the current chat by default. Spawn a subagent only when the user explicitly requests delegation for the task, such as “use subagents to review this” or an explicit `$swarm` or `$arena` invocation to perform work. Activating Poteto mode, reading a playbook, or asking for review or parallel checks alone does not grant delegation. A worker's assignment does not grant it permission to delegate further.

When authorized, use Codex's general-purpose `spawn_agent` and omit both model and reasoning-effort overrides so the agent inherits the parent's settings. Use only arguments the available tool supports. Include the task scope, the verification criteria, and a pointer to these rules in the worker brief. Give concurrent writers separate output paths or worktrees. For workflows tied to a second vendor, use a separate same-model review if requested within the delegation scope and identify it as such. A cross-vendor comparison is unavailable under this setup.

When delegation is absent or the tool is unavailable, perform investigation, implementation, and verification in the current chat. Compare alternatives or review from a separate pass when the playbook calls for it. Include any missing independent verification in the report.

### Tools and settings

- The parent model and reasoning effort are the only pstack model defaults in this repository. If asked to run `setup-pstack` here, explain that inheritance is already active. The upstream model picker and user-wide pstack model settings do not apply here.
- Use Codex tools available in the current session. Use the available plan tool or follow the playbook sequence directly. For UI and CLI checks, use the relevant browser, app, or shell tools. For diff cleanup, review the diff directly.
- Sending an external message or opening a PR requires explicit authorization.

## Commits and pushes

- Use `type: summary` in English. Start the summary with a verb. Use `feat` for new behavior, `fix` for corrections, `test` for test-only changes, `docs` for documentation, `refactor` for behavior-preserving changes, and `chore` for maintenance.
- For each completed change in this repository, run the relevant checks, stage only the files changed for the task, and commit. Group related implementation and tests in the same commit.
- After committing, push the working branch to `origin` and verify that the remote branch points to the local commit. Use `origin/main` when working on `main` and respect any branch or no-push instruction in the current task. If the remote rejects the push, inspect the cause before retrying. Never force-push.
