"""Curated Blue · Violet · Pink · White editorial terminal design system + inline arrow-key selector."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Sequence

from prompt_toolkit.application import Application
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.styles import Style as PTStyle
from rich.console import Console
from rich.text import Text
from rich.theme import Theme

# === Curated 24-bit TrueColor Palette: Blue · Violet · Pink · Pearl White ===
# Restrained, luminous, editorial craftsmanship — zero harsh neon saturation.
PALETTE: dict[str, str] = {
    "white": "#F4F5FA",          # Crisp pearl white — primary text & brand title
    "white_soft": "#D8DAF0",     # Soft cloud white — body copy & secondary values
    "muted": "#9CA3C4",          # Mist lavender-gray — metadata labels
    "subtle": "#6B7296",         # Dusk slate-violet — quiet hints & unselected keys
    "border": "#3E415E",         # Architectural indigo hairline border
    "blue": "#82AAFF",           # Glacial periwinkle blue — primary accent & prompt chevron
    "violet": "#B997FF",         # Velvet lavender violet — milestone cards & headings
    "pink": "#F3A6C8",           # Silk sakura-rose pink — interactive approvals & badges
    "rose_danger": "#F27999",    # Harmonious deep rose — overwrite warnings & errors
    "aqua_ok": "#8BD5CA",        # Frosted aqua-mint — calm success checkmark
    "surface": "#1B1C2B",        # Deep twilight indigo — popup menu surface
    "surface_active": "#2B2C45", # Soft violet-slate — active menu selection
}

SYNTAX_THEME = "one-dark"

RICH_THEME = Theme(
    {
        "brand": f"bold {PALETTE['white']}",
        "accent": f"bold {PALETTE['blue']}",
        "violet": f"bold {PALETTE['violet']}",
        "pink": f"bold {PALETTE['pink']}",
        "muted": PALETTE["muted"],
        "subtle": PALETTE["subtle"],
        "border": PALETTE["border"],
        "ok": PALETTE["aqua_ok"],
        "danger": f"bold {PALETTE['rose_danger']}",
        # Editorial Markdown hierarchy in Blue · Violet · Pink · White
        "markdown.h1": f"bold {PALETTE['white']}",
        "markdown.h2": f"bold {PALETTE['violet']}",
        "markdown.h3": f"bold {PALETTE['blue']}",
        "markdown.h4": f"bold {PALETTE['pink']}",
        "markdown.code": PALETTE["pink"],
        "markdown.code_block": PALETTE["white_soft"],
        "markdown.block_quote": f"italic {PALETTE['muted']}",
        "markdown.link": f"underline {PALETTE['blue']}",
        "markdown.link_url": PALETTE["subtle"],
        "markdown.item.bullet": PALETTE["violet"],
        "markdown.item.number": PALETTE["blue"],
        "markdown.hr": PALETTE["border"],
    }
)

PT_STYLE = PTStyle.from_dict(
    {
        # Input prompt
        "prompt.chevron": f"bold {PALETTE['blue']}",
        "prompt.text": PALETTE["white"],
        # Clean, transparent bottom status strip (no harsh inverted gray block)
        "bottom-toolbar": f"noreverse bg:default {PALETTE['subtle']}",
        "bottom-toolbar.text": f"noreverse bg:default {PALETTE['subtle']}",
        "tb.key": f"noreverse bg:default {PALETTE['muted']}",
        "tb.val": f"noreverse bg:default {PALETTE['white']}",
        "tb.blue": f"noreverse bg:default bold {PALETTE['blue']}",
        "tb.violet": f"noreverse bg:default bold {PALETTE['violet']}",
        "tb.pink": f"noreverse bg:default bold {PALETTE['pink']}",
        "tb.sep": f"noreverse bg:default {PALETTE['border']}",
        # Sleek twilight-indigo completion menu
        "completion-menu": f"bg:{PALETTE['surface']} {PALETTE['white_soft']}",
        "completion-menu.completion": f"bg:{PALETTE['surface']} {PALETTE['white_soft']}",
        "completion-menu.completion.current": f"bg:{PALETTE['surface_active']} bold {PALETTE['pink']}",
        "completion-menu.meta.completion": f"bg:{PALETTE['surface']} {PALETTE['muted']}",
        "completion-menu.meta.completion.current": f"bg:{PALETTE['surface_active']} {PALETTE['white']}",
        "scrollbar.background": f"bg:{PALETTE['surface']}",
        "scrollbar.button": f"bg:{PALETTE['border']}",
        # Inline arrow-key selector
        "sel.pointer": f"bold {PALETTE['pink']}",
        "sel.active": f"bold {PALETTE['white']}",
        "sel.inactive": PALETTE["muted"],
        "sel.hint": PALETTE["subtle"],
        "sel.hotkey": PALETTE["violet"],
        "sel.danger": f"bold {PALETTE['rose_danger']}",
    }
)


def create_console() -> Console:
    return Console(theme=RICH_THEME, highlight=False)


def gradient_brand_mark(title: str = "Course Paper Writer", version: str = "v0.1") -> Text:
    """Subtle, restrained Blue -> Violet -> Pink -> White brand signature."""
    return Text.assemble(
        ("◆", f"bold {PALETTE['blue']}"),
        ("◇", f"{PALETTE['violet']}"),
        ("·", f"{PALETTE['pink']}"),
        ("  ", ""),
        (title, f"bold {PALETTE['white']}"),
        ("   ", ""),
        (version, PALETTE["pink"]),
    )


@dataclass(frozen=True, slots=True)
class SelectChoice:
    key: str
    label: str
    hint: str = ""
    hotkey: str = ""
    danger: bool = False


async def inline_select(
    choices: Sequence[SelectChoice],
    *,
    default_index: int = 0,
    footer_hint: str = "↑↓ 选择  ·  Enter 确认  ·  快捷键直达  ·  Esc 取消",
) -> SelectChoice | None:
    """Codex-style inline arrow-key selector that erases cleanly once confirmed."""
    if not choices:
        return None

    # Graceful fallback for non-TTY pipes / automated environments
    if not sys.stdin.isatty():
        return choices[default_index]

    selected_idx = max(0, min(default_index, len(choices) - 1))
    hotkey_map = {c.hotkey.lower(): idx for idx, c in enumerate(choices) if c.hotkey}

    def _render() -> StyleAndTextTuples:
        fragments: StyleAndTextTuples = []
        for idx, ch in enumerate(choices):
            is_cur = idx == selected_idx
            if is_cur:
                fragments.append(("class:sel.pointer", "  ❯ "))
                label_style = "class:sel.danger" if ch.danger else "class:sel.active"
                fragments.append((label_style, ch.label))
            else:
                fragments.append(("", "    "))
                fragments.append(("class:sel.inactive", ch.label))

            if ch.hint:
                fragments.append(("class:sel.hint", f"   {ch.hint}"))
            if ch.hotkey:
                fragments.append(("class:sel.hotkey" if is_cur else "class:sel.hint", f"  [{ch.hotkey}]"))
            fragments.append(("", "\n"))

        fragments.append(("class:sel.hint", f"\n    {footer_hint}"))
        return fragments

    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _up(event: object) -> None:
        nonlocal selected_idx
        selected_idx = (selected_idx - 1) % len(choices)

    @kb.add("down")
    @kb.add("j")
    def _down(event: object) -> None:
        nonlocal selected_idx
        selected_idx = (selected_idx + 1) % len(choices)

    @kb.add("enter")
    def _confirm(event: object) -> None:
        event.app.exit(result=choices[selected_idx])  # type: ignore[attr-defined]

    @kb.add("escape")
    @kb.add("c-c")
    def _cancel(event: object) -> None:
        event.app.exit(result=None)  # type: ignore[attr-defined]

    for hk, idx in hotkey_map.items():
        if len(hk) == 1 and hk not in {"j", "k"}:

            def _make_handler(target: int) -> object:
                def _handler(event: object) -> None:
                    event.app.exit(result=choices[target])  # type: ignore[attr-defined]

                return _handler

            kb.add(hk)(_make_handler(idx))  # type: ignore[arg-type]

    app: Application[SelectChoice | None] = Application(
        layout=Layout(Window(content=FormattedTextControl(_render), always_hide_cursor=True)),
        key_bindings=kb,
        style=PT_STYLE,
        full_screen=False,
        erase_when_done=True,
    )
    try:
        return await app.run_async()
    except Exception:
        return choices[default_index]
