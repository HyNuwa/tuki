# Shared project skills

`.agents/skills` is a local Windows directory junction to `.claude/skills`, the
canonical installation directory. Both paths expose the same files, including
future skill installations. The junction is ignored by Git; skills are not copied.

To recreate it in another Windows checkout, run from the repository root while
`.agents/skills` does not exist:

```powershell
New-Item -ItemType Directory -Path .agents -Force | Out-Null
New-Item -ItemType Junction -Path .agents/skills -Target (Resolve-Path .claude/skills).Path
```

Read the relevant `SKILL.md` before using a skill. The local discovery index is
`.atl/skill-registry.md`; regenerate it after skill changes:

```powershell
gentle-ai skill-registry refresh --cwd (Get-Location).Path --force
```

Codex supports linked skill directories under `.agents/skills`. If the skill list
does not refresh, restart the Codex session. See the
[official skill documentation](https://learn.chatgpt.com/docs/build-skills).
