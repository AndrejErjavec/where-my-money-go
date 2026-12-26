# Software factory

A GitHub issue goes in, a verified pull request comes out. You write the spec and merge.

1. Open an issue with the **Factory task** form.
2. When the spec is final, add the `factory:ready` label.
3. In Claude Code, run `/factory <issue number>`.
4. Review and merge the PR. If the issue became `factory:blocked`, answer it, edit the
   issue body, and relabel it.

The agent's steps and limits are in [the factory skill](../.claude/skills/factory/SKILL.md);
repository rules are in [AGENTS.md](../AGENTS.md). Those are instructions, not enforcement:
protect `main` on GitHub so changes need a pull request and passing checks.

## One-time setup

    brew install gh && gh auth login
    gh label create factory:ready --color 0E8A16
    gh label create factory:blocked --color D93F0B

Runs branch from `origin/main`, so push `main` first. After a merge, remove the run's
worktree with `git worktree remove .claude/worktrees/issue-<n>`.

## Current limits

- One run at a time: browser tests use fixed ports.
- CI runs the backend, frontend and browser checks. Require them in the `main` branch protection,
  otherwise a failing check does not block a merge.
- Browser tests mock the API, so they do not prove full-stack behavior.
