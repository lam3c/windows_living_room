"""Sample content. Titles are fictional placeholders; swap for real metadata later."""
from dataclasses import dataclass


@dataclass
class Item:
    title: str
    kind: str = "movie"        # movie | series | app
    year: int = 2024
    genre: str = ""
    desc: str = ""
    subtitle: str = ""
    progress: float = 0.0      # 0..1 for Continue Watching
    rating: str = ""
    domain: str = ""           # apps: website used to fetch the icon


def _m(title, year, genre, desc, **kw):
    return Item(title, "movie", year, genre, desc, **kw)


def _s(title, year, genre, desc, **kw):
    return Item(title, "series", year, genre, desc, **kw)


MOVIES = [
    _m("Midnight Meridian", 2025, "Sci-Fi · Thriller",
       "A navigator on the last night-train across the polar line discovers the route has been rewriting itself.",
       rating="8.2"),
    _m("The Last Lighthouse", 2024, "Drama · Mystery",
       "Three strangers shelter at a decommissioned lighthouse as a storm exposes a decades-old secret.",
       rating="7.6"),
    _m("Neon Harbour", 2025, "Crime · Neo-noir",
       "A retired courier takes one more job in a rain-soaked port city that never sleeps.",
       rating="7.9"),
    _m("Saltwater Kings", 2023, "Adventure",
       "Rival fishing families race across open ocean for a catch that could save their village.",
       rating="7.1"),
    _m("Orbit of Ashes", 2026, "Sci-Fi · Drama",
       "After a failed launch, a stranded crew must decide what to carry home.",
       rating="8.0"),
    _m("Glass Orchard", 2022, "Fantasy",
       "A gardener inherits an orchard where every tree grows a different memory.",
       rating="7.4"),
    _m("Paper Tigers", 2024, "Comedy",
       "A washed-up martial arts club gets one chance to win back its dojo.",
       rating="6.9"),
    _m("Dust & Thunder", 2025, "Western",
       "A drought-stricken town hires a rainmaker no one fully trusts.",
       rating="7.3"),
]

SERIES = [
    _s("Northbound", 2025, "Drama",
       "Eight strangers share a cross-continent bus route and a single, shifting alibi.",
       subtitle="S1 · E4  ·  32 min left", progress=0.45, rating="8.4"),
    _s("The Quiet Signal", 2026, "Sci-Fi",
       "A radio astronomer keeps receiving a message that only she can decode.",
       subtitle="S2 · E1  ·  Resume", progress=0.12, rating="8.7"),
    _s("Harbour Lights", 2024, "Crime",
       "A small-town detective unit investigates cases that rhyme with each other.",
       subtitle="S3 · E7  ·  18 min left", progress=0.7, rating="8.1"),
    _s("Kilimani Nights", 2025, "Comedy",
       "Four flatmates, one rooftop, endless unscheduled adventures.",
       subtitle="S1 · E2  ·  41 min left", progress=0.3, rating="7.8"),
    _s("Deep Current", 2023, "Documentary",
       "Divers follow the planet's great ocean currents from pole to pole.",
       rating="8.9"),
    _s("Ember & Oak", 2026, "Fantasy",
       "Two feuding houses share one dying forest.",
       rating="7.7"),
]

APPS = [
    Item("YouTube", "app", domain="youtube.com"),
    Item("Netflix", "app", domain="netflix.com"),
    Item("Prime Video", "app", domain="primevideo.com"),
    Item("Disney+", "app", domain="disneyplus.com"),
    Item("Spotify", "app", domain="spotify.com"),
    Item("Twitch", "app", domain="twitch.tv"),
    Item("Crunchyroll", "app", domain="crunchyroll.com"),
    Item("Steam", "app", domain="steampowered.com"),
    Item("Stremio", "app", domain="stremio.com"),
    Item("Plex", "app", domain="plex.tv"),
    Item("Jellyfin", "app", domain="jellyfin.org"),
    Item("VLC", "app", domain="videolan.org"),
    Item("Kodi", "app", domain="kodi.tv"),
]

# (row title, card kind, items)
HOME_ROWS = [
    ("Your apps", "app", APPS),
    ("Continue watching", "wide", [s for s in SERIES if s.progress > 0]),
    ("Top picks for you", "poster", MOVIES[:7]),
    ("Trending now", "wide", [MOVIES[2], SERIES[1], MOVIES[4], SERIES[0], MOVIES[7]]),
    ("Recently added", "wide", [MOVIES[4], SERIES[1], MOVIES[0], SERIES[5], MOVIES[3]]),
    ("Your collections", "poster", [MOVIES[1], MOVIES[6], SERIES[3], MOVIES[5], SERIES[4]]),
]

HERO_DEFAULT = MOVIES[0]