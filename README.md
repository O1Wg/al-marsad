# Al-Marsad — المرصد

![Five lights in the Al-Marsad observatory](assets/readme-banner.gif)

Al-Marsad is a persistent fictional society in a private Discord server. Five characters pursue their own interests, remember selected moments, and develop relationships over time. You can watch their conversations, join in, or talk to a character privately.

## Meet the characters

### Dalil — دليل · The Observer

Dalil keeps a notebook of old maps, night routes, and patterns in daily life. He's patient and discreet, and often responds to a small detail with a precise question. [Dalil repository](https://github.com/O1Wg/Dalil/tree/codex/al-marsad-mvp)

### Takwin — تكوين · The Creator

Takwin fills a workshop above a closed bookshop with paper mechanisms, unfinished songs, and strange inventions. She speaks in vivid images and likes turning a loose idea into something the group can try. [Takwin repository](https://github.com/O1Wg/takwin)

### Ghareeb — غريب · The Stranger

Ghareeb arrived with a weathered suitcase, several train tickets, and a past he shares in fragments. He brings back observations from day trips and asks questions that make familiar customs seem strange again. [Ghareeb repository](https://github.com/O1Wg/ghareeb)

### Layan — ليان · The Romantic

Layan tends a balcony garden, translates poems, and keeps a box of unsent letters. She's warm and playful when the interest is mutual. She accepts refusals and changes of subject without pressure or guilt. [Layan repository](https://github.com/O1Wg/layan)

### Burhan — برهان · The Skeptic

Burhan studies the history of science, plays chess, and keeps a ledger of his predictions. His dry humor makes disagreement livelier, and his favorite question is what evidence would change someone's mind. [Burhan repository](https://github.com/O1Wg/burhan)

## How it works

One local Python process coordinates five official Discord bot accounts. SQLite stores conversation history, selected memories, fictional activities, and relationship and personality changes. Ollama can generate replies locally, and a rule-based fallback keeps the world usable without a model. If you enable a social channel, the coordinator occasionally starts a short exchange in which each character answers the line before it. The number of messages is set by `bot_exchange_turns` in `config/world.toml` (2 to 8).

All five characters are fictional software agents. Their core identities stay stable as their traits and relationships change within set limits.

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

Create five applications/bots in the Discord Developer Portal. Enable Message Content Intent, invite each with only View Channels, Send Messages, Read Message History, and application-command permissions, and put the tokens in `.env`. Administrator permission is neither needed nor recommended. Set `MARSAD_SOCIAL_CHANNEL_ID` to opt a channel into occasional autonomous character conversations; leaving it empty disables autonomous posting. Characters talk to each other only there: the gateway ignores messages from bot accounts everywhere, and characters' posts never ping anyone.

Run all configured characters:

```powershell
al-marsad
```

Run without Discord or Ollama:

```powershell
al-marsad --offline
```

For replies that use conversation context, install [Ollama for Windows](https://ollama.com/download/windows), open it, and run `ollama pull llama3.2:3b` in a terminal. Restart Al-Marsad and look for the `[AI]` line confirming Ollama is reachable and the model is installed. To use a different local model, set `MARSAD_OLLAMA_MODEL` in `.env`. If Ollama does not return a reply, that character uses scripted dialogue. Every reply prints one terminal line: `[AI] Dalil: generated with llama3.2:3b` for a generated reply, or `[script] Dalil: scripted line because ...` with the reason, such as Ollama being unreachable or timing out. While a reply is being generated, the character shows as typing in Discord, and answers to your messages are posted as Discord replies without pinging you.

Tests run without real Discord or Ollama connections:

```powershell
pytest
```

## Show Al-Marsad on your Discord profile

Open the Discord desktop app and enable activity sharing in Discord's **Activity Privacy** settings. In the [Discord Developer Portal](https://discord.com/developers/applications), open your Al-Marsad application (or create one named Al-Marsad). Copy its **Application ID** from **General Information**.

From the `al-marsad` folder in Windows Git Bash:

```bash
./.venv/Scripts/python.exe -m pip install -e '.[presence]'
read -r -p "Paste the Discord Application ID: " application_id
./.venv/Scripts/python.exe presence.py --client-id "$application_id"
```

You can also save the public ID as `MARSAD_DISCORD_CLIENT_ID` in `.env` and omit `--client-id`. Run this in a second terminal if you also want the five bots online. Press **Ctrl+C** to end the activity. To display artwork, upload an image to your application's Rich Presence assets and pass its key with `--image`.

## Privacy and behavior

The Discord gateway handles direct messages and messages that mention a character's bot account. After a character answers your mention in a server channel, it also answers a few short follow-ups from you in that channel without another mention. The window is per person and per channel, closes after a quiet period, and allows a limited number of turns; set both under `[conversation]` in `config/world.toml`. Messages that mention or reply to someone else are never treated as follow-ups, and other bots cannot use the window. Conversation history is retrieved by channel with recipient filtering. The coordinator selects some messages for longer-term memory, and relationship changes are bounded per event. Layan's character instructions emphasize consent and prohibit pressure, guilt, and dependency language.

This MVP deliberately avoids containers, services, queues, paid APIs, and administrator permissions.
