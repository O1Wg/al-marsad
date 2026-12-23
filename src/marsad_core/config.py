from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .depth import load_depth
from .interface import AGENT_INTERFACE_VERSION, AgentManifest


@dataclass(frozen=True, slots=True)
class WorldConfig:
    root: Path
    database: Path
    timezone: str
    tick_seconds: int
    initiation_chance: float
    max_context_messages: int
    max_memories: int
    agent_roots: tuple[Path, ...]
    follow_up_seconds: float = 90.0
    follow_up_turns: int = 3
    bot_exchange_turns: int = 4
    bot_exchange_pause_seconds: float = 4.0
    quiet_hours: tuple[int, int] | None = None
    backup_keep: int = 7


def load_world(path: Path, database: Path | None = None) -> WorldConfig:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    root = path.parent.parent.resolve()
    world = data["world"]
    roots = [_character_root(root, item) for item in data["agents"]["roots"]]
    # Characters that live in this repository need no entry in world.toml.
    for file in sorted((root / "characters").glob("*/agent.toml")):
        if file.parent.resolve() not in roots:
            roots.append(file.parent.resolve())
    conversation = data.get("conversation", {})
    quiet = world.get("quiet_hours_start"), world.get("quiet_hours_end")
    quiet_hours = (int(quiet[0]) % 24, int(quiet[1]) % 24) if None not in quiet else None
    return WorldConfig(
        root=root,
        database=(database or root / "var" / "al_marsad.db").resolve(),
        timezone=str(world["timezone"]),
        tick_seconds=int(world["tick_seconds"]),
        initiation_chance=float(world["initiation_chance"]),
        max_context_messages=int(world["max_context_messages"]),
        max_memories=int(world["max_memories"]),
        agent_roots=tuple(roots),
        follow_up_seconds=float(conversation.get("follow_up_seconds", 90)),
        follow_up_turns=int(conversation.get("follow_up_turns", 3)),
        bot_exchange_turns=int(conversation.get("bot_exchange_turns", 4)),
        bot_exchange_pause_seconds=float(conversation.get("bot_exchange_pause_seconds", 4)),
        quiet_hours=quiet_hours,
        backup_keep=int(world.get("backup_keep", 7)),
    )


def _character_root(root: Path, item: str) -> Path:
    """Find a character folder named in world.toml, also when root is a Git worktree.

    A worktree lies elsewhere on the disk, and "../dalil" means the folder beside the main checkout.
    """
    folder, link = (root / item).resolve(), root / ".git"
    if folder.exists() or not link.is_file():
        return folder
    # The link names <main checkout>/.git/worktrees/<name>.
    git_folder = (root / link.read_text(encoding="utf-8").removeprefix("gitdir:").strip()).resolve()
    if git_folder.parent.name != "worktrees":
        return folder
    return (git_folder.parents[2] / item).resolve()


def load_manifest(repo_root: Path, shared_characters: Path | None = None) -> AgentManifest:
    """Read a character's definition; its depth file may also live in shared_characters/<id>."""
    data = tomllib.loads((repo_root / "agent.toml").read_text(encoding="utf-8"))["agent"]
    version = str(data["interface_version"])
    if version.split(".", 1)[0] != AGENT_INTERFACE_VERSION.split(".", 1)[0]:
        raise ValueError(f"Unsupported agent interface {version} in {repo_root}")
    agent_id = str(data["id"])
    depth_folders = [repo_root] + ([shared_characters / agent_id] if shared_characters else [])
    return AgentManifest(
        interface_version=version,
        agent_id=agent_id,
        display_name=str(data["display_name"]),
        arabic_name=str(data["arabic_name"]),
        role=str(data["role"]),
        model=str(data.get("model", "")),
        token_env=str(data["token_env"]),
        interests=tuple(map(str, data.get("interests", []))),
        style=str(data["style"]),
        initiative=float(data.get("initiative", 0.5)),
        memory_threshold=float(data.get("memory_threshold", 0.65)),
        baseline_traits=tuple((str(name), float(value)) for name, value in data.get("traits", {}).items()),
        repo_root=repo_root,
        depth=load_depth(*depth_folders),
    )

