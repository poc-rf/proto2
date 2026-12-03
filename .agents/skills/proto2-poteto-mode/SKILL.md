---
name: proto2-poteto-mode
description: Apply pstack's Poteto workflow in proto2 with Codex-native planning, verification, and user-directed delegation.
---

# Poteto mode for proto2

Read the repository's [pstack rules](../../../AGENTS.md#pstack-in-codex) first. Apply them throughout the task, including any upstream workflow that this skill loads.

1. Restate the goal and identify the smallest change that meets it. If the user only invoked this skill, acknowledge activation and wait for a task.
2. Find the installed `poteto-mode/SKILL.md` through Codex's user skills, typically at `~/.codex/skills/poteto-mode/SKILL.md`. Use its Principles and Playbooks sections to select guidance. Read the relevant principle, playbook, or routed skill from that installation when needed. The repository rules govern execution. If the installation is unavailable, continue with the project rules and the tools available.
3. Follow the selected playbook in the current chat. Use Codex's plan tool if available and useful. Otherwise keep the sequence in the work itself and verify each meaningful step before building on it. Delegate only within the explicit request recorded in the current task.
4. Verify the result on the surface the user actually uses. Report what changed, the evidence, and unresolved checks. Apply pstack's `unslop` skill to prose when available.
