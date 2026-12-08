"""Application data models and static application shortcuts"""

from dataclasses import dataclass

@dataclass
class Item:
   title: str
   kind: str = "movie"
   year : int = 0
   genre: str = ""
   desc: str = ""
   subtitle: str = ""
   progress: float = 0.0
   rating: str = ""
   domain: str = ""
   
APPS = [
   Item("YouTube", "app", domain="youtube.com"),
   Item("Ambient", "app"),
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

# Movie rows will be populated asynchronously from TMDB.
HOME_ROWS = [
   ("Your apps", "app", APPS),
]

#Temporary neutral hero state util TMDB supplies a real movie.
HERO_DEFAULT = Item(
   title="Discover movies",
   kind="movie",
   desc="Discover movies from TMDB.",
)