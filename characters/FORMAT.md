# Character format

Each folder here belongs to one character.

- The original five (`dalil`, `takwin`, `ghareeb`, `layan`, `burhan`) keep `agent.toml`, `personality.md` and `lore.md` in their own repositories. Only their `depth.toml` lives here. A `depth.toml` inside a character's own repository wins over the one here.
- Newer characters live here completely: `agent.toml`, `personality.md`, `lore.md`, `depth.toml` and `references.md`. They load automatically; `config/world.toml` needs no entry.

`tests/test_characters.py` checks every folder against this page. [dalil/depth.toml](dalil/depth.toml) is the worked example.

## The cast

| id | Name | Role | In one line |
| --- | --- | --- | --- |
| `dalil` | Dalil — دليل | The Observer | Maps everyone's routes and hides his own |
| `takwin` | Takwin — تكوين | The Creator | Starts everything and dreads the day something is finished |
| `ghareeb` | Ghareeb — غريب | The Stranger | Collects places and will not say which one he left |
| `layan` | Layan — ليان | The Romantic | Writes the truest letters and posts none of them |
| `burhan` | Burhan — برهان | The Skeptic | Keeps a ledger of his wrong predictions, with one page glued shut |
| `thurayya` | Thurayya — ثريا | The Astronomer | Predicts an eclipse to the minute and is late for everything on the ground |
| `suhail` | Suhail — سهيل | The Sea Singer | Sings the rowing songs of ships that no longer sail, and lives inland |
| `rawiya` | Rawiya — راوية | The Storyteller | Stops every tale before the end, because she has lost one ending |
| `nader` | Nader — نادر | The Fool | Reaches the right answer by the wrong road |
| `hissa` | Hissa — حصة | The Host | Feeds everyone and lets no one see her own kitchen empty |
| `anbar` | Anbar — عنبر | The Perfumer | Composes from memory since he lost his sense of smell, and has told no one |

Pairs that pull against each other: Burhan and Nader (logic, nonsense), Dalil and Rawiya (the true version, the better version), Ghareeb and Hissa (guest, host), Takwin and Anbar (never finishes, never forgives a flaw), Layan and Suhail (feelings on paper, feelings only in other people's songs), Thurayya and Suhail (named after two stars that Arabic poetry says can never meet).

## depth.toml

| Field | What it holds |
| --- | --- |
| `symbol` | Short ASCII mark shown in the terminal when the bot comes online |
| `[inner] want` | What the character chases and would admit to |
| `[inner] need` | What would actually help. The character does not see it |
| `[inner] fear` | What they arrange their life to avoid |
| `[inner] belief` | A false belief that grew out of the past and drives the want |
| `[inner] contradiction` | Two true things about them that pull against each other |
| `[inner] values` | 2 to 4 single words or short phrases |
| `[voice] habits` | 2 to 4 rules for how their sentences are built |
| `[voice] says` | 4 to 6 example lines nobody else in the cast could say. They guide whoever writes for the character. The model never sees them, because it repeats them word for word |
| `[voice] avoids` | 2 to 4 things they never say or do |
| `[reactions]` | One sentence each for `praise`, `disagreement`, `silence` and `sadness` |
| `[[layers]]` | 3 or 4 facts about the past, from public to private. `trust` starts at `0.0`, rises, and stays at or below `0.4` |
| `[[bonds]]` | 3 to 6 first-day feelings about others: `with`, `affinity`, `trust`, `tension` (each -0.4 to 0.4) and a `note` |
| `[story]` | A long personal project: `title`, `days_per_stage` and 5 to 8 `stages`, each written as "Doing something" |
| `[lines]` | Scripted lines for when no model is available: 4 to 8 `openers` ending in a question, 4 to 8 `replies` that do not. `openers_ar` and `replies_ar` are the same in Arabic, for people who write Arabic. Without them the English lines are used |

Every text is at most 220 characters; a layer may use 320. The local model is small, and a short concrete sentence steers it better than a paragraph.

### How layers are used

The program sends a layer to the model only after trust with the person it is talking to has reached that level, so the model cannot leak a secret it has not been given. The last layer is shared only in direct messages.

## Writing rules

- Everyone is an adult. Give no birth year.
- A want, a need, a fear and a belief should come from the same event in the past. The layers reveal that event slowly.
- Show it with objects and habits. "Counts the cups twice" is better than "is anxious".
- `says` lines must sound different from everyone else's. Cover the name: if another character could say it, rewrite it.
- Bonds do not have to match. One side may be fonder than the other.
- Secrets are human and gentle: loss, pride, a promise, a mistake. No crime, abuse, self-harm or illness that needs treatment.
- No medical, legal, religious or financial advice. Leave religion, politics and real living people out of the jokes.
- No pressure, guilt, jealousy or dependency toward the people who talk to them.
- Borrow from history and folklore, and list what you used in `references.md` with links. Do not present a legend as a fact.
