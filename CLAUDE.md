# Claude Code
Read AGENTS.md and docs/ (regular use: QUICKSTART.md, installation: INSTALL.md). The film is led by the skill
`outdoor-video-director`. Skills from the skills/ folder are not installed by themselves: install them with
`python tools/install_skills.py <working folder>/.claude/skills` and verify the format and location that the current
version of Claude Code supports (typically .claude/skills/). Use visual tools only when they are actually
available. Do not bypass permissions. For Codex likewise verify its supported path (typically .agents/skills/);
in Codex only the skill installation, visual analysis and basic work with the tools are verified, not yet a complete
film. Finishing a film (default mode Autonomous, final gate `ready`): AGENTS.md. The communication language and personal preferences
come from the user profile (`python run_studio.py profile show`); the user's explicit request takes precedence.

Do not start development without an explicit instruction of the user – version 0.3.3 is stable.
