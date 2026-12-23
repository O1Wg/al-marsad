"""Every folder in characters/ must follow characters/FORMAT.md."""

import shutil
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from marsad_core.config import load_manifest, load_world
from marsad_core.depth import Depth, depth_problems, load_depth

ROOT = Path(__file__).resolve().parents[1]
CHARACTERS = ROOT / "characters"
CAST = {"dalil", "takwin", "ghareeb", "layan", "burhan",
        "thurayya", "suhail", "rawiya", "nader", "hissa", "anbar"}
FOLDERS = sorted(path for path in CHARACTERS.iterdir() if path.is_dir())
CONFIGURED = load_world(ROOT / "config" / "world.toml").agent_roots
NEWER = [root for root in CONFIGURED
         if root.name in {"thurayya", "suhail", "rawiya", "nader", "hissa", "anbar"}]


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda folder: folder.name)
def test_depth_file_follows_the_format(folder):
    assert folder.name in CAST
    assert depth_problems(load_depth(folder), folder.name, CAST) == []


def test_world_lists_the_whole_cast():
    assert sorted(root.name for root in CONFIGURED) == sorted(CAST)


@pytest.mark.parametrize("folder", NEWER, ids=lambda folder: folder.name)
def test_newer_character_is_complete(folder):
    manifest = load_manifest(folder)
    assert manifest.agent_id == folder.name
    assert manifest.token_env == f"{folder.name.upper()}_DISCORD_TOKEN"
    assert len(manifest.interests) >= 4 and manifest.style and manifest.arabic_name
    assert 0.2 <= manifest.initiative <= 0.8 and 0.5 <= manifest.memory_threshold <= 0.8
    assert {"openness", "warmth", "assertiveness"} <= {name for name, _ in manifest.baseline_traits}
    for name in ("personality.md", "lore.md"):
        text = (folder / name).read_text(encoding="utf-8")
        assert 200 <= len(text) <= 1200, f"{name} should be short enough for a small local model"
    assert "http" in (CHARACTERS / folder.name / "references.md").read_text(encoding="utf-8")


def test_scripted_lines_are_unique_across_the_cast():
    depths = [load_depth(folder) for folder in FOLDERS]
    lines = [line for depth in depths
             for line in (*depth.openers, *depth.replies, *depth.openers_ar, *depth.replies_ar)]
    assert len(lines) == len(set(lines))


def test_characters_in_this_repository_load_without_an_entry(tmp_path):
    (tmp_path / "config").mkdir()
    world = (ROOT / "config" / "world.toml").read_text(encoding="utf-8")
    roots = tomllib.loads(world)["agents"]["roots"]
    (tmp_path / "config" / "world.toml").write_text(world, encoding="utf-8")
    (tmp_path / "characters" / "nader").mkdir(parents=True)
    (tmp_path / "characters" / "nader" / "agent.toml").write_text("", encoding="utf-8")
    (tmp_path / "characters" / "dalil").mkdir()
    config = load_world(tmp_path / "config" / "world.toml")
    assert len(config.agent_roots) == len(roots) + 1
    assert config.agent_roots[-1] == (tmp_path / "characters" / "nader").resolve()


def test_a_worktree_finds_the_characters_beside_the_main_checkout(tmp_path):
    main = tmp_path / "al-marsad"
    worktree = main / ".claude" / "worktrees" / "chat"
    for folder in (main, worktree):
        (folder / "config").mkdir(parents=True)
        shutil.copy(ROOT / "config" / "world.toml", folder / "config")
    listed = tomllib.loads((main / "config" / "world.toml").read_text(encoding="utf-8"))["agents"]["roots"]
    beside = [tmp_path / Path(item).name for item in listed]
    for folder in beside:
        folder.mkdir()
    (worktree / ".git").write_text(f"gitdir: {(main / '.git/worktrees/chat').as_posix()}\n", encoding="utf-8")
    for folder in (main, worktree):
        config = load_world(folder / "config" / "world.toml")
        assert list(config.agent_roots) == [path.resolve() for path in beside]
        assert config.database.is_relative_to(folder.resolve())
    # A folder of its own wins, and a submodule is no worktree.
    (worktree.parent / "dalil").mkdir()
    assert load_world(worktree / "config" / "world.toml").agent_roots[0] == (worktree.parent / "dalil").resolve()
    (worktree / ".git").write_text("gitdir: ../../../.git/modules/chat\n", encoding="utf-8")
    assert load_world(worktree / "config" / "world.toml").agent_roots[1] == (worktree.parent / "takwin").resolve()


def test_arabic_lines_follow_the_same_rules():
    depth = load_depth(CHARACTERS / "hissa")
    openers = tuple(f"وش أخبار الضيف رقم {number}؟" for number in range(4))
    replies = tuple(f"صبيت له الفنجال رقم {number}." for number in range(4))

    def problems(**lines):
        return depth_problems(replace(depth, **{"openers_ar": openers, "replies_ar": replies} | lines), "hissa", CAST)

    assert problems() == []
    assert problems(replies_ar=()) == ["replies_ar needs 4 to 8 entries"]
    assert problems(openers_ar=(*openers[:3], "Who is it?")) == [
        "openers_ar and replies_ar must be written in Arabic"]
    assert problems(openers_ar=(*openers[:3], "تفضل.")) == ["every opener must end with a question mark"]
    assert problems(replies_ar=(*replies[:3], "من جاء؟")) == ["replies must not end with a question"]
    assert problems(replies_ar=(*replies[:3], replies[0])) == ["scripted lines must not repeat"]


def test_own_depth_file_wins_over_the_shared_one(tmp_path):
    shared, own = tmp_path / "shared", tmp_path / "dalil"
    shutil.copytree(CHARACTERS / "dalil", shared / "dalil")
    own.mkdir()
    (own / "agent.toml").write_text(
        '[agent]\ninterface_version = "1.0"\nid = "dalil"\ndisplay_name = "Dalil"\narabic_name = "دليل"\n'
        'role = "The Observer"\ntoken_env = "DALIL_DISCORD_TOKEN"\nstyle = "Quiet"\n', encoding="utf-8")
    assert load_manifest(own).depth == Depth()
    assert load_manifest(own, shared).depth.symbol == "[+N+]"
    (own / "depth.toml").write_text('symbol = "[own]"\n', encoding="utf-8")
    assert load_manifest(own, shared).depth.symbol == "[own]"


def test_problems_are_reported_in_plain_words():
    problems = depth_problems(Depth(), "dalil", CAST)
    assert "inner.want is empty" in problems and "story is missing" in problems
