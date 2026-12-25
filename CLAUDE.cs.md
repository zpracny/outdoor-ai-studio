<!-- translation-of: CLAUDE.md sha256=6c632249d1a417a21df009f2805e3d6d60c64f53577c747a8ab17fb2cbbf201e -->
# Claude Code
Přečti AGENTS.md a docs/ (běžné použití: QUICKSTART.md, instalace: INSTALL.md). Film řídí skill
`outdoor-video-director`. Skilly ze složky skills/ se samy neinstalují: nainstaluj je příkazem
`python tools/install_skills.py <pracovní složka>/.claude/skills` a ověř formát i umístění, které aktuální
verze Claude Code podporuje (typicky .claude/skills/). Vizuální nástroje používej jen tehdy, když jsou skutečně
dostupné. Neobcházej oprávnění. Pro Codex obdobně ověř jeho podporovanou cestu (typicky .agents/skills/);
v Codexu je ověřena jen instalace skillů, vizuální analýza a základní práce s nástroji, zatím ne celý film.
Dokončení filmu (výchozí režim Autonomous, závěrečná brána `ready`): AGENTS.md. Jazyk komunikace a osobní preference určuje profil uživatele
(`python run_studio.py profile show`), výslovné zadání uživatele má přednost.

Bez výslovného pokynu uživatele nezahajuj vývoj – verze 0.3.3 je stabilní.
