"""Activity categorizer mapping apps and window titles to productivity categories."""

from __future__ import annotations

from collections.abc import Sequence
from fnmatch import fnmatchcase

from activity_tracker.models import AppRule, CategoryResult

_DEEP_WORK_APPS = frozenset(
    {
        "code",
        "code.exe",
        "vscodium",
        "cursor",
        "cursor.exe",
        "windsurf",
        "pycharm",
        "pycharm64.exe",
        "idea",
        "idea64.exe",
        "intellij",
        "webstorm",
        "goland",
        "rustrover",
        "clion",
        "vim",
        "nvim",
        "emacs",
        "sublime_text",
        "terminal",
        "windowsterminal",
        "windowsterminal.exe",
        "wt",
        "wt.exe",
        "alacritty",
        "kitty",
        "wezterm",
        "iterm2",
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
        "cmd.exe",
        "bash",
        "zsh",
        "obsidian",
        "notion",
        "figma",
        "docker desktop",
        "dbeaver",
        "datagrip",
        "postman",
    }
)

_WORK_COMM_APPS = frozenset(
    {
        "slack",
        "slack.exe",
        "teams",
        "teams.exe",
        "ms-teams",
        "ms-teams.exe",
        "zoom",
        "zoom.exe",
        "outlook",
        "outlook.exe",
        "thunderbird",
        "linear",
    }
)

_SOCIAL_COMM_APPS = frozenset(
    {
        "discord",
        "discord.exe",
        "telegram",
        "telegram.exe",
        "whatsapp",
        "whatsapp.exe",
        "signal",
    }
)

_MEDIA_APPS = frozenset(
    {
        "spotify",
        "spotify.exe",
        "vlc",
        "vlc.exe",
        "apple music",
        "itunes",
        "foobar2000",
        "mpv",
    }
)

_GAMING_APPS = frozenset(
    {
        "steam",
        "steam.exe",
        "epicgameslauncher",
        "epicgameslauncher.exe",
        "riotclientservices.exe",
        "minecraft",
        "roblox",
    }
)

_SYSTEM_APPS = frozenset(
    {
        "explorer.exe",
        "finder",
        "taskmgr.exe",
        "systemsettings.exe",
        "control.exe",
    }
)

_BROWSER_APPS = frozenset(
    {
        "chrome",
        "chrome.exe",
        "google chrome",
        "msedge",
        "msedge.exe",
        "edge",
        "firefox",
        "firefox.exe",
        "brave",
        "brave.exe",
        "arc",
        "safari",
        "opera",
        "vivaldi",
    }
)

_ENTERTAINMENT_TITLE_CUES = (
    "youtube",
    "netflix",
    "twitch",
    "reddit",
    "twitter",
    "x.com",
    "instagram",
    "tiktok",
    "facebook",
    "prime video",
    "hulu",
    "disney+",
    "9gag",
)

_RESEARCH_TITLE_CUES = (
    "github",
    "gitlab",
    "stackoverflow",
    "stack overflow",
    "docs",
    "documentation",
    "arxiv",
    "wikipedia",
    "mdn",
    "python",
    "fastapi",
    "pytest",
    "localhost",
    "127.0.0.1",
    "jupyter",
    "colab",
    "aws",
    "console.cloud",
    "jira",
    "linear",
    "confluence",
    "claude",
    "chatgpt",
    "gemini",
    "rfc",
    "api reference",
)


def _match_custom_rule(app_name: str, rules: Sequence[AppRule]) -> AppRule | None:
    """Match an application name against user-defined rules (exact, glob, or substring)."""
    normalized = app_name.strip().lower()
    stem = normalized[:-4] if normalized.endswith(".exe") else normalized

    # Sort exact matches first, then longer/more specific patterns.
    ordered = sorted(
        rules,
        key=lambda r: (
            0 if r.app_pattern.lower() in {normalized, stem} else 1,
            -len(r.app_pattern),
        ),
    )

    for rule in ordered:
        pattern = rule.app_pattern.strip().lower()
        if not pattern:
            continue
        if pattern in {normalized, stem}:
            return rule
        if ("*" in pattern or "?" in pattern) and (
            fnmatchcase(normalized, pattern) or fnmatchcase(stem, pattern)
        ):
            return rule
        if pattern in normalized:
            return rule
    return None


def categorize_activity(
    app_name: str,
    window_title: str = "",
    custom_rules: Sequence[AppRule] = (),
) -> CategoryResult:
    """Classify an application + window title into a category and productivity flag."""
    matched_rule = _match_custom_rule(app_name, custom_rules)
    if matched_rule is not None:
        return CategoryResult(
            category=matched_rule.category,
            is_productive=matched_rule.is_productive,
            matched_rule=matched_rule.app_pattern,
        )

    normalized = app_name.strip().lower()
    stem = normalized[:-4] if normalized.endswith(".exe") else normalized
    title_lower = window_title.strip().lower()

    if normalized in _DEEP_WORK_APPS or stem in _DEEP_WORK_APPS:
        return CategoryResult(category="Deep Work", is_productive=True)

    if normalized in _WORK_COMM_APPS or stem in _WORK_COMM_APPS:
        return CategoryResult(category="Communication", is_productive=True)

    if normalized in _SOCIAL_COMM_APPS or stem in _SOCIAL_COMM_APPS:
        return CategoryResult(category="Communication", is_productive=False)

    if normalized in _MEDIA_APPS or stem in _MEDIA_APPS:
        return CategoryResult(category="Media", is_productive=False)

    if normalized in _GAMING_APPS or stem in _GAMING_APPS:
        return CategoryResult(category="Gaming", is_productive=False)

    if normalized in _SYSTEM_APPS or stem in _SYSTEM_APPS:
        return CategoryResult(category="System", is_productive=False)

    if normalized in _BROWSER_APPS or stem in _BROWSER_APPS:
        if any(cue in title_lower for cue in _ENTERTAINMENT_TITLE_CUES):
            return CategoryResult(category="Entertainment", is_productive=False)
        if any(cue in title_lower for cue in _RESEARCH_TITLE_CUES):
            return CategoryResult(category="Research", is_productive=True)
        return CategoryResult(category="Browsing", is_productive=False)

    return CategoryResult(category="Uncategorized", is_productive=False)
