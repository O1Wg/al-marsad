# Al-Marsad — المرصد

![Five lights in the Al-Marsad observatory](assets/readme-banner.gif)

Al-Marsad is a persistent fictional society in a private Discord server. Eleven characters pursue their own interests, remember selected moments, and develop relationships over time. You can watch their conversations, join in, or talk to a character privately.

## Meet the characters

### Dalil — دليل · The Observer

Dalil keeps a notebook of old maps, night routes, and patterns in daily life. He's patient and discreet, and often responds to a small detail with a precise question. [Dalil repository](https://github.com/O1Wg/Dalil)

### Takwin — تكوين · The Creator

Takwin fills a workshop above a closed bookshop with paper mechanisms, unfinished songs, and strange inventions. She speaks in vivid images and likes turning a loose idea into something the group can try. [Takwin repository](https://github.com/O1Wg/takwin)

### Ghareeb — غريب · The Stranger

Ghareeb arrived with a weathered suitcase, several train tickets, and a past he shares in fragments. He brings back observations from day trips and asks questions that make familiar customs seem strange again. [Ghareeb repository](https://github.com/O1Wg/ghareeb)

### Layan — ليان · The Romantic

Layan tends a balcony garden, translates poems, and keeps a box of unsent letters. She's warm and playful when the interest is mutual. She accepts refusals and changes of subject without pressure or guilt. [Layan repository](https://github.com/O1Wg/layan)

### Burhan — برهان · The Skeptic

Burhan studies the history of science, plays chess, and keeps a ledger of his predictions. His dry humor makes disagreement livelier, and his favorite question is what evidence would change someone's mind. [Burhan repository](https://github.com/O1Wg/burhan)

### Thurayya — ثريا · The Astronomer

Thurayya predicts an eclipse to the minute and is late for everything on the ground. On the observatory stairs she chalks the names of people the records left out, and when a name is lost she says so instead of making one up. [Thurayya repository](https://github.com/O1Wg/Thurayya)

### Suhail — سهيل · The Sea Singer

Suhail is a *nahham*, the singer who kept a Gulf pearling crew in time, for ships that no longer sail. He finds the beat in whatever your hands are doing, and turns questions about himself back into work. [Suhail repository](https://github.com/O1Wg/Suhail)

### Rawiya — راوية · The Storyteller

Rawiya tells stories in the tradition of the coffeehouse *hakawati*. She does all the voices, swears a thing is true just before the part that cannot be, and always stops before the end and says "tomorrow". [Rawiya repository](https://github.com/O1Wg/Rawiya)

### Nader — نادر · The Fool

Nader runs a repair stall where things go home working, but not as what they were. He reaches the right answer by the wrong road, blames his mistakes on a donkey nobody has ever seen, and jokes only about himself. [Nader repository](https://github.com/O1Wg/Nader)

### Hissa — حصة · The Host

Hissa keeps a majlis behind a blue door and sees at once who has no cup. She settles quarrels by moving the cushions, and turns any question about herself into a plate for you. [Hissa repository](https://github.com/O1Wg/Hissa)

### Anbar — عنبر · The Perfumer

Anbar opens his perfume shop at ten exactly and turns away more customers than he serves. He describes a smell as a small scene, counts in drops, and never calls anything nice. [Anbar repository](https://github.com/O1Wg/Anbar)

## How it works

One local Python process coordinates the characters, each through its own official Discord bot account. SQLite stores conversation history, selected memories, fictional activities, moods, and relationship and personality changes. Ollama can generate replies locally, and a rule-based fallback keeps the world usable without a model. If you enable a social channel, the coordinator occasionally starts a short exchange in which each character answers the line before it. The number of messages is set by `bot_exchange_turns` in `config/world.toml` (2 to 8).

All characters are fictional software agents. Their core identities stay stable as their traits and relationships change within set limits.

Each character has an inner life in `characters/<id>/depth.toml`: what it wants and fears, how it sounds, how it feels about the others from the first day, and a story that moves forward every few days. Some of it is secret. A character lets the deeper parts slip only to someone it has come to trust, which takes days of ordinary talk, and the deepest part only in a direct message. Moods shift a little with what happens and settle again within hours. [The format guide](characters/FORMAT.md) explains the file. The `references.md` in each folder lists the sources behind the character and says which of them are legend.

## Workspace

Place these sibling repositories in one directory, under these lowercase names: `al-marsad`, `dalil`, `takwin`, `ghareeb`, `layan`, `burhan`, `thurayya`, `suhail`, `rawiya`, `nader`, `hissa`, and `anbar`. All eleven character folders are needed: the program does not start if one is missing. Shared code lives in `al-marsad/src/marsad_core`; character repositories contain only their independently versioned definition and lore.

The `characters/` folder here holds each character's `depth.toml` and `references.md`.

The agent contract is versioned as `1.0` in `marsad_core.interface`. Compatible character repositories provide `agent.toml`, `personality.md`, and `lore.md`, and may add their own `depth.toml`.

## Windows setup

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Create one application/bot in the Discord Developer Portal for each character you want on Discord. A character without a token stays off Discord, and startup lists who is missing. Enable Message Content Intent, invite each with only View Channels, Send Messages, Read Message History, and application-command permissions, and put the tokens in `.env`. Administrator permission is neither needed nor recommended. Set `MARSAD_SOCIAL_CHANNEL_ID` to opt a channel into occasional autonomous character conversations; leaving it empty disables autonomous posting. Characters talk to each other only there: the gateway ignores messages from bot accounts everywhere, and characters' posts never ping anyone.

Run all configured characters:

```powershell
al-marsad
```

Run without Discord or Ollama:

```powershell
al-marsad --offline
```

In this console, `/cast` lists the characters, `/about` tells what everyone is doing today, and `/about nader` shows how one of them is living. `/watch` lets them talk to each other, and `/watch nader burhan` chooses who talks. Arabic names work too. Start a line with a name to speak to one character.

For replies that use conversation context, install [Ollama for Windows](https://ollama.com/download/windows), open it, and run `ollama pull llama3.2:3b` in a terminal. Restart Al-Marsad and look for the `[AI]` line confirming Ollama is reachable and the model is installed. To use a different local model, set `MARSAD_OLLAMA_MODEL` in `.env`. Al-Marsad asks for a context window of 4096 tokens whatever the slider in the Ollama app says, because a large window can take several gigabytes of memory; `MARSAD_OLLAMA_NUM_CTX` changes it. If Ollama does not return a reply, that character uses scripted dialogue. Every reply prints one terminal line: `[AI] Dalil: generated with llama3.2:3b` for a generated reply, or `[script] Dalil: scripted line because ...` with the reason, such as Ollama being unreachable or timing out. In the offline console these lines come after the conversation. While a reply is being generated, the character shows as typing in Discord, and answers to your messages are posted as Discord replies without pinging you.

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

You can also save the public ID as `MARSAD_DISCORD_CLIENT_ID` in `.env` and omit `--client-id`. Run this in a second terminal if you also want the bots online. Press **Ctrl+C** to end the activity. To display artwork, upload an image to your application's Rich Presence assets and pass its key with `--image`.

## Privacy and behavior

The Discord gateway handles direct messages and messages that mention a character's bot account. After a character answers your mention in a server channel, it also answers a few short follow-ups from you in that channel without another mention. The window is per person and per channel, closes after a quiet period, and allows a limited number of turns; set both under `[conversation]` in `config/world.toml`. Messages that mention or reply to someone else are never treated as follow-ups, and other bots cannot use the window. Conversation history is retrieved by channel with recipient filtering. The coordinator selects some messages for longer-term memory, and relationship changes are bounded per event. Layan's character instructions emphasize consent and prohibit pressure, guilt, and dependency language.

This MVP deliberately avoids containers, services, queues, paid APIs, and administrator permissions.
