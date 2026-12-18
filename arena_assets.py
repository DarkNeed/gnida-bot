"""Keep the Mini App stylesheet and client on the same content revision."""

import hashlib
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path


def arena_winter_flags(
    *, theme_override: str | None = None, hats_override: str | None = None, day: date | None = None,
) -> tuple[bool, bool]:
    day = day or datetime.now(timezone(timedelta(hours=3))).date()
    seasonal = day.month == 12 or (day.month == 1 and day.day <= 14)
    theme = theme_override == "1" if theme_override in {"0", "1"} else seasonal
    hats = hats_override == "1" if hats_override in {"0", "1"} else theme
    return theme, hats


def render_arena_index(
    root: Path, *, winter_boss_hats: bool = False, winter_theme: bool = False,
) -> str:
    root = root.resolve()
    # Stat rather than read megabytes of JS/CSS on every app opening. Include
    # index.html and absent optional files so local edits/deployments invalidate
    # the cache without a restart. Atomic replacements also change inode/ctime.
    signature = []
    for name in ("index.html", *REQUIRED_ASSETS, *OPTIONAL_ASSETS):
        try:
            info = (root / name).stat()
        except FileNotFoundError:
            if name == "index.html" or name in REQUIRED_ASSETS:
                raise
            signature.append(None)
        else:
            signature.append((info.st_mtime_ns, info.st_ctime_ns, info.st_size, info.st_ino))
    html, version = _render_arena_index(root, tuple(signature))
    flags = (' data-winter-theme="1"' if winter_theme else '') + (
        ' data-winter-boss-hats="1"' if winter_boss_hats else ''
    )
    seasonal = (
        f'<link rel="stylesheet" href="/static/arena-winter.css?v={version}">'
        f'<script defer src="/static/arena-winter.js?v={version}"></script>'
        if winter_theme else ''
    )
    return html.replace('<html lang="ru">', f'<html lang="ru"{flags}>', 1).replace(
        '<!--arena-winter-assets-->', seasonal, 1,
    )


REQUIRED_ASSETS = ("style.css", "battle-client", "arena-audio")
OPTIONAL_ASSETS = (
    "arena-lobby.css", "arena-hats.js", "arena-winter.css", "arena-winter.js",
    "mirror-dungeon.css", "mirror-dungeon.js",
    "holdings.css", "holdings-client", "npc-workers.js", "npc-workers.css",
    "qte-live", "qte-combined.js", "raid-intents.js", "raid-timeline.js",
    "raid-intents.css", "nazarick-qte.js", "ainz-qte.js", "ainz-qte-art.js",
    "nazarick-dungeon-qte.js", "nazarick-dungeon.js", "nazarick-dungeon.css",
    "qte-watch", "qte-live.css", "qte-lab/engine", "qte-input", "qte-input.css",
    "qte-unique/engine", "qte-view", "qte-art.js", "guild.js", "guild.css",
    "kingdom.js", "kingdom-map.js", "kingdom-army.js", "kingdom-diplomacy.js",
    "kingdom-diplomacy.css", "kingdom-budget.js", "kingdom-budget.css", "kingdom.css",
    "city-casino.js", "city-casino.css",
    "city-services.js", "city-services.css",
    "equipment.js", "equipment.css", "qte-casino-view", "qte-casino-chance",
    "qte-casino-chance.css", "qte-block/engine", "qte-block-view", "rp-client", "rp.css",
)


@lru_cache(maxsize=8)
def _render_arena_index(root: Path, signature: tuple) -> tuple[str, str]:
    revision = hashlib.sha256()
    for name in REQUIRED_ASSETS:
        revision.update((root / name).read_bytes())
    for name in OPTIONAL_ASSETS:
        if (root / name).exists():
            revision.update((root / name).read_bytes())
    version = revision.hexdigest()[:16]
    return (
        (root / "index.html")
        .read_text(encoding="utf-8")
        .replace('href="/static/arena-lobby.css"', f'href="/static/arena-lobby.css?v={version}"')
        .replace('src="/static/arena-hats.js"', f'src="/static/arena-hats.js?v={version}"')
        .replace('src="/static/winter-patterns.js"', f'src="/static/winter-patterns.js?v={version}"')
        .replace('href="/static/mirror-dungeon.css"', f'href="/static/mirror-dungeon.css?v={version}"')
        .replace('src="/static/mirror-dungeon.js"', f'src="/static/mirror-dungeon.js?v={version}"')
        .replace('<script src="/static/holdings.js"', f'<link rel="stylesheet" href="/static/npc-workers.css?v={version}"><script src="/static/npc-workers.js?v={version}"></script><script src="/static/holdings.js"')
        .replace('href="/static/style.css"', f'href="/static/style.css?v={version}"')
        .replace('src="/static/client.js"', f'src="/static/client.js?v={version}"')
        .replace('src="/static/audio.js"', f'src="/static/audio.js?v={version}"')
        .replace('src="/static/nazarick-qte.js"', f'src="/static/nazarick-qte.js?v={version}"')
        .replace('src="/static/ainz-qte.js"', f'src="/static/ainz-qte.js?v={version}"')
        .replace('src="/static/ainz-qte-art.js"', f'src="/static/ainz-qte-art.js?v={version}"')
        .replace('src="/static/nazarick-dungeon-qte.js"', f'src="/static/nazarick-dungeon-qte.js?v={version}"')
        .replace('src="/static/nazarick-dungeon.js"', f'src="/static/nazarick-dungeon.js?v={version}"')
        .replace('href="/static/nazarick-dungeon.css"', f'href="/static/nazarick-dungeon.css?v={version}"')
        .replace('src="/rp/client.js"', f'src="/rp/client.js?v={version}"')
        .replace('href="/static/rp.css"', f'href="/static/rp.css?v={version}"')
        .replace('src="/static/holdings.js"', f'src="/static/holdings.js?v={version}"')
        .replace(
            'href="/static/holdings.css"', f'href="/static/holdings.css?v={version}"'
        )
        .replace('src="/static/qte-live.js"', f'src="/static/qte-live.js?v={version}"')
        .replace('src="/static/qte-combined.js"', f'src="/static/qte-combined.js?v={version}"')
        .replace('src="/static/raid-intents.js"', f'src="/static/raid-intents.js?v={version}"')
        .replace('src="/static/raid-timeline.js"', f'src="/static/raid-timeline.js?v={version}"')
        .replace('href="/static/raid-intents.css"', f'href="/static/raid-intents.css?v={version}"')
        .replace('src="/static/qte-watch.js"', f'src="/static/qte-watch.js?v={version}"')
        .replace(
            'src="/static/qte-engine.js"', f'src="/static/qte-engine.js?v={version}"'
        )
        .replace('src="/static/qte-view.js"', f'src="/static/qte-view.js?v={version}"')
        .replace('src="/static/qte-art.js"', f'src="/static/qte-art.js?v={version}"')
        .replace('src="/static/guild.js"', f'src="/static/guild.js?v={version}"')
        .replace('href="/static/guild.css"', f'href="/static/guild.css?v={version}"')
        .replace('src="/static/kingdom.js"', f'src="/static/kingdom.js?v={version}"')
        .replace('src="/static/kingdom-map.js"', f'src="/static/kingdom-map.js?v={version}"')
        .replace('src="/static/kingdom-army.js"', f'src="/static/kingdom-army.js?v={version}"')
        .replace('src="/static/kingdom-diplomacy.js"', f'src="/static/kingdom-diplomacy.js?v={version}"')
        .replace('href="/static/kingdom-diplomacy.css"', f'href="/static/kingdom-diplomacy.css?v={version}"')
        .replace('src="/static/kingdom-budget.js"', f'src="/static/kingdom-budget.js?v={version}"')
        .replace('href="/static/kingdom-budget.css"', f'href="/static/kingdom-budget.css?v={version}"')
        .replace('href="/static/kingdom.css"', f'href="/static/kingdom.css?v={version}"')
        .replace('src="/static/city-casino.js"', f'src="/static/city-casino.js?v={version}"')
        .replace('href="/static/city-casino.css"', f'href="/static/city-casino.css?v={version}"')
        .replace('src="/static/city-services.js"', f'src="/static/city-services.js?v={version}"')
        .replace('href="/static/city-services.css"', f'href="/static/city-services.css?v={version}"')
        .replace('src="/static/equipment.js"', f'src="/static/equipment.js?v={version}"')
        .replace('href="/static/equipment.css"', f'href="/static/equipment.css?v={version}"')
        .replace('src="/static/qte-casino-view.js"', f'src="/static/qte-casino-view.js?v={version}"')
        .replace('src="/static/qte-casino-chance.js"', f'src="/static/qte-casino-chance.js?v={version}"')
        .replace('href="/static/qte-casino-chance.css"', f'href="/static/qte-casino-chance.css?v={version}"')
        .replace('src="/qte-lab/block/engine.js"', f'src="/qte-lab/block/engine.js?v={version}"')
        .replace('src="/static/qte-block-view.js"', f'src="/static/qte-block-view.js?v={version}"')
        .replace('src="/qte-lab/engine.js"', f'src="/qte-lab/engine.js?v={version}"')
        .replace(
            'href="/static/qte-live.css"', f'href="/static/qte-live.css?v={version}"'
        )
        .replace(
            'src="/static/qte-input.js"', f'src="/static/qte-input.js?v={version}"'
        )
        .replace(
            'href="/static/qte-input.css"', f'href="/static/qte-input.css?v={version}"'
        )
    ), version
