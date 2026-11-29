# Al-Marsad — المرصد

![Five lights in the Al-Marsad observatory](assets/readme-banner.gif)

Al-Marsad is a local, persistent fictional society of five Discord characters. One Python process coordinates five official bot accounts while keeping character definitions in independent repositories.

The characters are fictional software agents, not conscious entities. Their memories and personality changes are selective, inspectable, and bounded.

## Workspace

Place these sibling repositories in one directory: `al-marsad`, `dalil`, `takwin`, `ghareeb`, `layan`, and `burhan`. Shared code lives in `al-marsad/src/marsad_core`; character repositories contain only their independently versioned definition and lore.

The agent contract is versioned as `1.0` in `marsad_core.interface`. Compatible character repositories provide `agent.toml`, `personality.md`, and `lore.md`.

## Windows setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Create five applications/bots in the Discord Developer Portal. Enable Message Content Intent, invite each with only View Channels, Send Messages, Read Message History, and application-command permissions, and put the tokens in `.env`. Administrator permission is neither needed nor recommended. Set `MARSAD_SOCIAL_CHANNEL_ID` to opt a channel into occasional autonomous two-character conversations; leaving it empty disables autonomous posting.

Run all configured characters:

```powershell
al-marsad
```

Run without Discord or Ollama:

```powershell
al-marsad --offline
```

Ollama is optional. With Ollama running, set `MARSAD_OLLAMA_MODEL` to a locally installed model. If it is unavailable, the rule-based provider answers automatically. Tests never contact Discord or Ollama:

```powershell
pytest
```

## Privacy and behavior

Public channel messages are available to participating agents. A direct message or an explicit mention is routed only to that character, and storage queries enforce the same boundary. Memories are selected rather than copied wholesale. Relationship values remain between -1 and 1 and change by at most 0.08 per event. Prompts require consent and prohibit pressure, guilt, threats, isolation, or dependency language.

This MVP deliberately avoids containers, services, queues, paid APIs, and administrator permissions.
