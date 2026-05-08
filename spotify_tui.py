#!/usr/bin/env python3
"""
Spotify TUI - A beautiful terminal Spotify client.
Requires a .env file with SPOTIPY_CLIENT_ID, SPOTIPY_CLIENT_SECRET,
and SPOTIPY_REDIRECT_URI=http://127.0.0.1:8888/callback
"""

import colorsys
import os
import sys
import time
from io import BytesIO
from typing import Optional

import requests
import spotipy
import spotipy.exceptions
from dotenv import load_dotenv
from PIL import Image
from spotipy.oauth2 import SpotifyOAuth
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, Footer, Label, ListItem, ListView, Static

load_dotenv()

SCOPES = " ".join([
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "playlist-read-private",
    "playlist-read-collaborative",
    "user-library-read",
    "user-read-recently-played",
])

# ── Image helpers ─────────────────────────────────────────────────────────────

def render_album_art(url: str, cols: int = 30) -> str:
    """
    Render album art as unicode half-block art.
    Each terminal character covers 2 image rows (top=fg ▀, bottom=bg).
    With correct aspect ratio: cols wide, cols//2 tall in terminal lines.
    """
    try:
        resp = requests.get(url, timeout=6)
        img = Image.open(BytesIO(resp.content)).convert("RGB")
        # Resize to cols wide x cols tall image pixels
        # → cols//2 terminal rows (each row = 2 image pixels via ▀)
        img = img.resize((cols, cols), Image.LANCZOS)

        lines = []
        for row in range(0, cols, 2):
            line = ""
            for col in range(cols):
                r1, g1, b1 = img.getpixel((col, row))
                r2, g2, b2 = img.getpixel((col, row + 1))
                line += (
                    f"[rgb({r1},{g1},{b1}) on rgb({r2},{g2},{b2})]\u2580[/]"
                )
            lines.append(line)
        return "\n".join(lines)
    except Exception:
        return _placeholder_art(cols)


def _placeholder_art(cols: int) -> str:
    rows = cols // 2
    shades = [
        (18, 185, 75), (22, 160, 65), (25, 130, 55),
        (18, 100, 42), (12, 70, 30),  (8,  45, 18),
    ]
    lines = []
    for i in range(rows):
        shade = shades[min(i * len(shades) // max(rows, 1), len(shades) - 1)]
        r, g, b = shade
        lines.append(
            f"[rgb({r},{g},{b}) on rgb({r},{g},{b})]"
            + "\u2580" * cols
            + "[/]"
        )
    return "\n".join(lines)


def get_ambient_color(url: str) -> tuple[int, int, int]:
    """Extract the most vibrant color from album art for ambient background."""
    try:
        resp = requests.get(url, timeout=6)
        img = Image.open(BytesIO(resp.content)).convert("RGB")
        img = img.resize((40, 40))

        best_score = 0.0
        best_rgb = (30, 30, 40)
        for r, g, b in img.getdata():
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            score = s * v
            if score > best_score:
                best_score = score
                best_rgb = (r, g, b)

        # Darken significantly so text remains readable
        factor = 0.28
        r, g, b = best_rgb
        return (int(r * factor), int(g * factor), int(b * factor))
    except Exception:
        return (22, 22, 28)


def make_progress_bar(position_ms: int, duration_ms: int, width: int = 34) -> str:
    if duration_ms <= 0:
        return ""
    ratio = max(0.0, min(1.0, position_ms / duration_ms))
    filled = int(width * ratio)
    empty = width - filled
    return (
        "[rgb(30,215,96)]"
        + "\u2501" * filled          # ━  heavy horizontal
        + "[/][dim]"
        + "\u2501" * empty
        + "[/]"
    )


def make_volume_bar(vol: int, width: int = 10) -> str:
    """Volume as a solid color bar — no special glyphs."""
    filled = max(0, min(width, int(vol * width / 100)))
    empty = width - filled
    bar = (
        "[on rgb(30,215,96)]" + " " * filled + "[/]"
        + "[on rgb(50,50,55)]" + " " * empty + "[/]"
    )
    return f" {bar} "


def ms_to_mmss(ms: int) -> str:
    s = ms // 1000
    return f"{s // 60}:{s % 60:02d}"


# ── Spotify client ────────────────────────────────────────────────────────────

class SpotifyClient:
    def __init__(self):
        self.sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=os.getenv("SPOTIPY_CLIENT_ID"),
            client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
            redirect_uri=os.getenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8888/callback"),
            scope=SCOPES,
            open_browser=True,
            cache_path=os.path.expanduser("~/.cache/spotify-tui-token"),
        ))
        self._device_id: Optional[str] = None

    # ── Device management ─────────────────────────────────────────────────────

    def get_devices(self) -> list[dict]:
        try:
            return self.sp.devices().get("devices", [])
        except Exception:
            return []

    def pick_device(self) -> Optional[str]:
        """
        Return the best device_id to use:
        1. Already-active device
        2. First available device (forces transfer of playback)
        3. None if nothing found
        """
        devices = self.get_devices()
        if not devices:
            return None
        # Prefer whichever is already active
        for d in devices:
            if d.get("is_active"):
                self._device_id = d["id"]
                return self._device_id
        # Fall back to first available and transfer playback to it
        self._device_id = devices[0]["id"]
        try:
            self.sp.transfer_playback(self._device_id, force_play=False)
            time.sleep(0.5)
        except Exception:
            pass
        return self._device_id

    # ── Playback ──────────────────────────────────────────────────────────────

    def get_playback(self) -> Optional[dict]:
        try:
            return self.sp.current_playback()
        except Exception:
            return None

    def get_playlists(self) -> list[dict]:
        try:
            return self.sp.current_user_playlists(limit=50).get("items", [])
        except Exception:
            return []

    def get_liked_songs(self, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        """Returns (tracks, total_count)."""
        try:
            result = self.sp.current_user_saved_tracks(limit=limit, offset=offset)
            tracks = [i["track"] for i in result.get("items", []) if i.get("track")]
            total  = result.get("total", 0)
            return tracks, total
        except Exception:
            return [], 0

    def get_playlist_tracks(self, playlist_id: str) -> list[dict]:
        """Fetches ALL tracks by paginating through the API (up to 500)."""
        tracks: list[dict] = []
        offset = 0
        while True:
            try:
                result = self.sp.playlist_tracks(playlist_id, limit=100, offset=offset)
            except Exception as e:
                raise RuntimeError(f"playlist_tracks failed at offset {offset}: {e}") from e
            items = result.get("items", [])
            tracks.extend(t["track"] for t in items if t.get("track"))
            # Stop if no more pages
            if not result.get("next") or len(items) < 100:
                break
            offset += 100
            if offset >= 500:
                break
        return tracks

    def play_track(self, uri: str, context_uri: Optional[str] = None) -> None:
        """Raises SpotifyException so callers can show meaningful errors."""
        device_id = self.pick_device()
        if context_uri:
            self.sp.start_playback(
                device_id=device_id,
                context_uri=context_uri,
                offset={"uri": uri},
            )
        else:
            self.sp.start_playback(device_id=device_id, uris=[uri])

    def pause(self) -> None:
        try:
            self.sp.pause_playback(device_id=self._device_id)
        except Exception:
            pass

    def resume(self) -> None:
        try:
            device_id = self.pick_device()
            self.sp.start_playback(device_id=device_id)
        except Exception:
            pass

    def next_track(self) -> None:
        try: self.sp.next_track(device_id=self._device_id)
        except Exception: pass

    def previous_track(self) -> None:
        try: self.sp.previous_track(device_id=self._device_id)
        except Exception: pass

    def toggle_shuffle(self, state: bool) -> None:
        try: self.sp.shuffle(state, device_id=self._device_id)
        except Exception: pass

    def set_repeat(self, mode: str) -> None:
        try: self.sp.repeat(mode, device_id=self._device_id)
        except Exception: pass

    def set_volume(self, volume: int) -> None:
        try: self.sp.volume(max(0, min(100, volume)), device_id=self._device_id)
        except Exception: pass

    def get_user(self) -> dict:
        try: return self.sp.current_user()
        except Exception: return {}

    def get_queue(self) -> list[dict]:
        try:
            result = self.sp.queue()
            return result.get("queue", [])[:5]
        except Exception:
            return []


# ── Spinner widget ───────────────────────────────────────────────────────────

class Spinner(Static, can_focus=False):
    """ASCII spinning indicator — animates while playing, pauses otherwise."""

    FRAMES = ["|", "/", "-", "\\", "|", "/", "-", "\\"]
    _idx:     int  = 0
    _playing: bool = False

    def on_mount(self) -> None:
        self.set_interval(0.1, self._tick)

    def _tick(self) -> None:
        if not self._playing:
            return
        self._idx = (self._idx + 1) % len(self.FRAMES)
        self.update(f"[rgb(30,215,96)]{self.FRAMES[self._idx]}[/]")

    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        if not playing:
            self.update("[dim]=[/]")


# ── VolumeBar widget ─────────────────────────────────────────────────────────

class VolumeBar(Static, can_focus=False):
    """
    Clickable and draggable volume bar.
    Note: the mouse cursor cannot be changed to a pointer in terminal apps —
    that's a browser-only feature. The bar still responds to click and drag.
    """

    BAR_WIDTH = 14

    class Changed(Message):
        def __init__(self, volume: int) -> None:
            super().__init__()
            self.volume = volume

    _dragging: bool = False
    _vol: int = 50

    def set_vol(self, vol: int) -> None:
        self._vol = max(0, min(100, vol))
        self.update(make_volume_bar(self._vol, self.BAR_WIDTH))

    def on_mount(self) -> None:
        self.set_vol(self._vol)

    def _vol_from_x(self, x: int) -> int:
        return max(0, min(100, round(x / self.BAR_WIDTH * 100)))

    def on_mouse_down(self, event) -> None:
        self._dragging = True
        vol = self._vol_from_x(event.x)
        self.set_vol(vol)
        self.post_message(self.Changed(vol))
        self.capture_mouse()
        event.stop()

    def on_mouse_move(self, event) -> None:
        if self._dragging:
            vol = self._vol_from_x(event.x)
            self.set_vol(vol)
            self.post_message(self.Changed(vol))
            event.stop()

    def on_mouse_up(self, event) -> None:
        if self._dragging:
            self._dragging = False
            self.release_mouse()
            event.stop()


# ── CSS ───────────────────────────────────────────────────────────────────────

APP_CSS = """
/* ── Global ── */
Screen {
    background: #0d0d0d;
    layout: vertical;
}

/* ── Now playing ── */
#now-playing {
    height: 18;
    background: #181818;
    border-bottom: solid $primary 10%;
    padding: 1 2;
    layout: horizontal;
}
#art-col {
    width: 30;
    height: 100%;
    align: center middle;
    background: transparent;
}
#album-art {
    width: 28;
    height: 14;
    background: transparent;
}
#info-col {
    width: 1fr;
    height: 100%;
    padding: 0 2;
    layout: vertical;
    align: left top;
    background: transparent;
}

/* ── Track info ── */
#track-title  { height: 2; background: transparent; }
#track-artist { height: 1; color: $text-muted; background: transparent; }
#track-album  { height: 1; color: $text-muted; text-style: italic; background: transparent; }

/* ── Progress ── */
#progress-bar  { height: 1; margin-top: 1; background: transparent; }
#progress-row  { height: 1; layout: horizontal; background: transparent; }
#progress-time { height: 1; width: 1fr; color: $text-muted; background: transparent; }
Spinner        { height: 1; width: 3; content-align: center middle; background: transparent; }

/* ── Controls ── */
#controls {
    height: 3;
    margin-top: 1;
    layout: horizontal;
    align: left middle;
    background: transparent;
}
#controls Button {
    height: 1;
    min-width: 4;
    margin: 0 1 0 0;
    border: none;
    background: transparent;
    color: $text-muted;
    padding: 0 1;
}
#controls Button:hover {
    background: rgb(30,215,96) 22%;
    color: white;
}
#controls Button:focus {
    border: none;
    background: transparent;
    color: $text-muted;
}
#controls #btn-play {
    color: rgb(30,215,96);
    text-style: bold;
    min-width: 5;
}
#controls #btn-play:focus {
    border: none;
    background: transparent;
    color: rgb(30,215,96);
}
#controls #btn-play:hover {
    background: rgb(30,215,96) 28%;
    color: rgb(30,215,96);
}
#controls .active {
    color: rgb(30,215,96);
}
#controls .active:focus {
    background: transparent;
    border: none;
    color: rgb(30,215,96);
}
#vol-section {
    height: 1;
    align: left middle;
    margin-left: 3;
    layout: horizontal;
    background: transparent;
}
#vol-down  { height: 1; min-width: 3; border: none; background: transparent; color: $text-muted; padding: 0 0; }
#vol-up    { height: 1; min-width: 3; border: none; background: transparent; color: $text-muted; padding: 0 0; }
#vol-down:hover { color: white; background: rgb(30,215,96) 18%; }
#vol-up:hover   { color: white; background: rgb(30,215,96) 18%; }
#vol-down:focus { border: none; background: transparent; }
#vol-up:focus   { border: none; background: transparent; }
VolumeBar  { width: 14; height: 1; margin: 0 1; }
#vol-pct   { width: 5; height: 1; content-align: left middle; color: $text-muted; background: transparent; }

/* ── Queue panel (Up Next) ── */
#queue-col {
    width: 34;
    height: 100%;
    border-left: solid $primary 10%;
    padding: 0 1;
    background: transparent;
    display: none;
}
#queue-col Label.section-title {
    padding: 1 1;
    color: $text-muted;
    text-style: bold;
    background: transparent;
}
.queue-item {
    height: 2;
    padding: 0 1;
    color: $text-muted;
    background: transparent;
}

/* ── Browse ── */
#browse {
    height: 1fr;
    layout: horizontal;
}

/* ── Playlist panel ── */
#playlist-panel {
    width: 28;
    height: 100%;
    background: #111111;
    border-right: solid $primary 12%;
}
#playlist-panel Label.section-title {
    padding: 1 2;
    color: $text-muted;
    text-style: bold;
}
#playlist-panel ListView {
    background: transparent;
    height: 1fr;
    border: none;
}
#playlist-panel ListItem {
    padding: 0 2;
    background: transparent;
    border-left: solid transparent 0%;
}
#playlist-panel ListItem:hover {
    background: rgb(30,215,96) 15%;
    border-left: solid rgb(30,215,96) 80%;
}
#playlist-panel ListItem.--highlight {
    background: rgb(30,215,96) 22%;
    border-left: solid rgb(30,215,96);
}

/* ── Track panel ── */
#track-panel {
    width: 1fr;
    height: 100%;
    background: #0d0d0d;
}
#track-panel Label.section-title {
    padding: 1 2;
    color: $text-muted;
    text-style: bold;
}
#track-panel ListView {
    background: transparent;
    height: 1fr;
    border: none;
}
#track-panel ListItem {
    padding: 0 2;
    background: transparent;
    border-left: solid transparent 0%;
}
#track-panel ListItem:hover {
    background: rgb(30,215,96) 15%;
    border-left: solid rgb(30,215,96) 80%;
}
#track-panel ListItem.--highlight {
    background: rgb(30,215,96) 22%;
    border-left: solid rgb(30,215,96);
}

/* ── Footer ── */
Footer {
    background: #0d0d0d;
    border-top: solid $primary 12%;
    color: $text-muted;
}
"""


# ── App ───────────────────────────────────────────────────────────────────────

class SpotifyApp(App):
    CSS = APP_CSS

    BINDINGS = [
        Binding("space", "toggle_play",     "Play/Pause", priority=True),
        Binding("n",     "next_track",      "Next"),
        Binding("p",     "previous_track",  "Prev"),
        Binding("s",     "toggle_shuffle",  "Shuffle"),
        Binding("r",     "cycle_repeat",    "Repeat"),
        Binding("up",    "volume_up",       "Vol+",  show=False),
        Binding("down",  "volume_down",     "Vol-",  show=False),
        Binding("q",     "quit",            "Quit"),
    ]

    is_playing:  reactive[bool] = reactive(False)
    shuffle_on:  reactive[bool] = reactive(False)
    repeat_mode: reactive[str]  = reactive("off")
    volume:      reactive[int]  = reactive(50)

    _sp:                   Optional[SpotifyClient] = None
    _current_art_url:      str                     = ""
    _playlists:            list[dict]              = []
    _tracks:               list[dict]              = []
    _current_playlist_uri: Optional[str]           = None
    _current_context:      str                     = ""   # "liked" | playlist_id
    _liked_offset:         int                     = 0
    _liked_total:          int                     = 0
    _art_cols:             int                     = 28

    # ── Layout ────────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        with Horizontal(id="now-playing"):
            with Vertical(id="art-col"):
                yield Static("", id="album-art")
            with Vertical(id="info-col"):
                yield Static("",  id="track-title")
                yield Static("",  id="track-artist")
                yield Static("",  id="track-album")
                yield Static("",  id="progress-bar")
                with Horizontal(id="progress-row"):
                    yield Static("", id="progress-time")
                    yield Spinner(id="spinner")
                with Horizontal(id="controls"):
                    yield Button("|<",  id="btn-prev")
                    yield Button(">",   id="btn-play")
                    yield Button(">|",  id="btn-next")
                    yield Button("><",  id="btn-shuffle")
                    yield Button("<>",  id="btn-repeat")
                    with Horizontal(id="vol-section"):
                        yield Button("-", id="vol-down")
                        yield VolumeBar(id="vol-bar")
                        yield Button("+", id="vol-up")
                        yield Static("",  id="vol-pct")
            with Vertical(id="queue-col"):
                yield Label("Up Next", classes="section-title")
                for i in range(5):
                    yield Static("", id=f"queue-{i}", classes="queue-item")

        with Horizontal(id="browse"):
            with Vertical(id="playlist-panel"):
                yield Label("Playlists", classes="section-title")
                yield ListView(
                    ListItem(Label("[rgb(30,215,96)]Liked Songs[/]"), id="liked"),
                    id="playlist-list",
                )
            with Vertical(id="track-panel"):
                yield Label("Tracks", classes="section-title")
                yield ListView(id="track-list")

        yield Footer()

    # ── Layout responsiveness ─────────────────────────────────────────────────

    def on_resize(self, event) -> None:
        self._update_layout()

    def _update_layout(self) -> None:
        w = self.size.width
        h = self.size.height

        # Art: at most 30% of terminal width, between 16 and 44 cols, always even
        art_cols = int(w * 0.28)
        art_cols = max(16, min(44, art_cols))
        if art_cols % 2:
            art_cols -= 1
        art_rows = art_cols // 2  # square aspect ratio (▀ covers 2 image rows)

        # Now-playing panel: art rows + 2 padding + 7 for info/controls, max 50% height
        np_h = max(14, min(art_rows + 9, h // 2))

        try:
            self.query_one("#now-playing").styles.height        = np_h
            self.query_one("#art-col").styles.width             = art_cols + 2
            self.query_one("#album-art", Static).styles.width   = art_cols
            self.query_one("#album-art", Static).styles.height  = art_rows
            # Show queue column only when there's enough horizontal space
            queue_col = self.query_one("#queue-col")
            queue_col.display = w >= 110
        except Exception:
            return

        if art_cols != self._art_cols:
            self._art_cols = art_cols
            # Re-render art at new resolution if we have one
            if self._current_art_url:
                self._worker_fetch_art(self._current_art_url)

    # ── Mount ─────────────────────────────────────────────────────────────────

    def on_mount(self) -> None:
        self._update_layout()
        self._worker_connect()

    @work(thread=True)
    def _worker_connect(self) -> None:
        try:
            self._sp = SpotifyClient()
            self.call_from_thread(self._worker_load_playlists)
            self.call_from_thread(self._start_polling)
        except Exception as e:
            self.call_from_thread(
                lambda: self.query_one("#track-title", Static).update(
                    f"[red]Error de conexion:[/]\n[dim]{e}[/]"
                )
            )

    # ── Polling ───────────────────────────────────────────────────────────────

    def _start_polling(self) -> None:
        self.set_interval(2.0, self._worker_fetch_playback)
        self._worker_fetch_playback()

    @work(thread=True)
    def _worker_fetch_playback(self) -> None:
        if not self._sp:
            return
        pb = self._sp.get_playback()
        self.call_from_thread(self._apply_playback, pb)

    def _apply_playback(self, pb: Optional[dict]) -> None:
        if not pb or not pb.get("item"):
            return

        item    = pb["item"]
        playing = pb.get("is_playing", False)
        pos     = pb.get("progress_ms", 0)
        dur     = item.get("duration_ms", 0)
        shuffle = pb.get("shuffle_state", False)
        repeat  = pb.get("repeat_state", "off")
        device  = pb.get("device") or {}
        vol     = device.get("volume_percent", self.volume)

        # Album art + queue (refresh when track changes)
        images  = item.get("album", {}).get("images", [])
        art_url = images[0]["url"] if images else None
        if art_url and art_url != self._current_art_url:
            self._current_art_url = art_url
            self._worker_fetch_art(art_url)
            self._worker_fetch_queue()

        # Track info
        title   = item.get("name", "")
        artists = ", ".join(a["name"] for a in item.get("artists", []))
        album   = item.get("album", {}).get("name", "")
        max_w   = 42
        self.query_one("#track-title",  Static).update(
            f"[bold white]{title[:max_w]}{'...' if len(title) > max_w else ''}[/]"
        )
        self.query_one("#track-artist", Static).update(artists[:max_w])
        self.query_one("#track-album",  Static).update(album[:max_w])

        # Progress
        bar = make_progress_bar(pos, dur)
        self.query_one("#progress-bar",  Static).update(bar)
        self.query_one("#progress-time", Static).update(
            f"[dim]{ms_to_mmss(pos)}  /  {ms_to_mmss(dur)}[/]"
        )

        # Volume bar
        self.query_one("#vol-bar", VolumeBar).set_vol(vol)
        self.query_one("#vol-pct", Static).update(f"[dim]{vol}%[/]")

        # Play button + spinner
        self.query_one("#btn-play", Button).label = "||" if playing else " >"
        self.query_one("#spinner", Spinner).set_playing(playing)

        # Shuffle  ><  (green when on)
        btn_sh = self.query_one("#btn-shuffle", Button)
        btn_sh.label = "><"
        if shuffle:
            btn_sh.add_class("active")
        else:
            btn_sh.remove_class("active")

        # Repeat  <> / <-> / <1>
        repeat_labels = {"off": "<>", "context": "<->", "track": "<1>"}
        btn_rp = self.query_one("#btn-repeat", Button)
        btn_rp.label = repeat_labels.get(repeat, "<>")
        if repeat == "off":
            btn_rp.remove_class("active")
        else:
            btn_rp.add_class("active")

        # Sync reactive state
        self.is_playing  = playing
        self.shuffle_on  = shuffle
        self.repeat_mode = repeat
        self.volume      = vol

    # ── Art + ambient background ──────────────────────────────────────────────

    @work(thread=True)
    def _worker_fetch_art(self, url: str) -> None:
        art_str = render_album_art(url, cols=self._art_cols)
        r, g, b = get_ambient_color(url)
        self.call_from_thread(self._apply_art_and_ambient, art_str, r, g, b)

    def _apply_art_and_ambient(self, art_str: str, r: int, g: int, b: int) -> None:
        self.query_one("#album-art", Static).update(art_str)

        # Three-level gradient: art side bright → info → queue dark
        # r/g/b are already darkened (~28% of original); scale further
        def c(factor: float) -> Color:
            return Color(int(r * factor), int(g * factor), int(b * factor))

        self.query_one("#now-playing").styles.background  = c(1.0)   # base
        self.query_one("#art-col").styles.background      = c(1.6)   # brighter near art
        self.query_one("#info-col").styles.background     = c(0.7)   # mid
        try:
            self.query_one("#queue-col").styles.background = c(0.45) # darkest
        except Exception:
            pass

    # ── Queue ─────────────────────────────────────────────────────────────────

    @work(thread=True)
    def _worker_fetch_queue(self) -> None:
        if not self._sp:
            return
        tracks = self._sp.get_queue()
        self.call_from_thread(self._apply_queue, tracks)

    def _apply_queue(self, tracks: list[dict]) -> None:
        for i in range(5):
            widget = self.query_one(f"#queue-{i}", Static)
            if i < len(tracks):
                t = tracks[i]
                name    = (t.get("name") or "")[:28]
                artists = ", ".join(a["name"] for a in t.get("artists", []))[:22]
                widget.update(f"[dim]{i+1}.[/] {name}\n  [dim]{artists}[/]")
            else:
                widget.update("")

    # ── Playlists ─────────────────────────────────────────────────────────────

    def _worker_load_playlists(self) -> None:
        self._worker_fetch_playlists()

    @work(thread=True)
    def _worker_fetch_playlists(self) -> None:
        if not self._sp:
            return
        pls = self._sp.get_playlists()
        self.call_from_thread(self._apply_playlists, pls)

    def _apply_playlists(self, pls: list[dict]) -> None:
        self._playlists = pls
        lv = self.query_one("#playlist-list", ListView)
        for pl in pls:
            name  = pl.get("name", "Playlist")
            count = pl.get("tracks", {}).get("total", 0)
            lv.append(ListItem(Label(f"{name} [dim]({count})[/]"), id=f"pl-{pl['id']}"))

    @on(ListView.Selected, "#playlist-list")
    def on_playlist_selected(self, event: ListView.Selected) -> None:
        item_id = event.item.id or ""
        if item_id == "liked":
            self._current_context      = "liked"
            self._current_playlist_uri = None
            self._liked_offset         = 0
            self._liked_total          = 0
            self._tracks               = []
            self.query_one("#track-list", ListView).clear()
            self._worker_fetch_liked(offset=0, append=False)
        elif item_id == "liked-more":
            self._worker_fetch_liked(offset=self._liked_offset, append=True)
        elif item_id.startswith("pl-"):
            pl_id = item_id[3:]
            self._current_context = pl_id
            for pl in self._playlists:
                if pl["id"] == pl_id:
                    self._current_playlist_uri = pl.get("uri")
                    break
            self._worker_fetch_playlist_tracks(pl_id)

    @work(thread=True)
    def _worker_fetch_liked(self, offset: int = 0, append: bool = False) -> None:
        if not self._sp:
            return
        try:
            tracks, total = self._sp.get_liked_songs(limit=50, offset=offset)
        except Exception as e:
            self.call_from_thread(self.notify, str(e), severity="error", timeout=6)
            return
        self.call_from_thread(self._apply_liked_tracks, tracks, total, offset, append)

    def _apply_liked_tracks(
        self, tracks: list[dict], total: int, offset: int, append: bool
    ) -> None:
        self._liked_total  = total
        self._liked_offset = offset + len(tracks)

        lv = self.query_one("#track-list", ListView)

        if append:
            # Remove the "load more" item before appending
            try:
                lv.query_one("#liked-more").remove()
            except Exception:
                pass
        else:
            lv.clear()
            self._tracks = []

        for track in tracks:
            if track:
                self._tracks.append(track)
                self._add_track_item(lv, track)

        # Add "load more" if there are still songs left
        if self._liked_offset < total:
            remaining = total - self._liked_offset
            lv.append(ListItem(
                Label(f"[dim]▼  load {min(50, remaining)} more  ({remaining} remaining)[/]"),
                id="liked-more",
            ))

    @work(thread=True)
    def _worker_fetch_playlist_tracks(self, pl_id: str) -> None:
        if not self._sp:
            return
        try:
            tracks = self._sp.get_playlist_tracks(pl_id)
        except Exception as e:
            self.call_from_thread(self.notify, f"Error cargando playlist: {e}",
                                  severity="error", timeout=7)
            return
        self.call_from_thread(self._apply_tracks, tracks)

    def _add_track_item(self, lv: ListView, track: dict) -> None:
        name    = track.get("name", "")
        artists = ", ".join(a["name"] for a in track.get("artists", []))
        dur     = ms_to_mmss(track.get("duration_ms", 0))
        lv.append(ListItem(Label(f"[bold]{name}[/]  [dim]{artists}   {dur}[/]")))

    def _apply_tracks(self, tracks: list[dict]) -> None:
        self._tracks = [t for t in tracks if t]
        lv = self.query_one("#track-list", ListView)
        lv.clear()
        for track in self._tracks:
            self._add_track_item(lv, track)

    @on(ListView.Selected, "#track-list")
    def on_track_selected(self, event: ListView.Selected) -> None:
        idx = event.list_view.index
        if idx is None or idx >= len(self._tracks):
            return
        track = self._tracks[idx]
        uri = track.get("uri")
        if not uri:
            return
        if self._current_context == "liked":
            # Pass all loaded URIs so Spotify queues them in order
            all_uris = [t["uri"] for t in self._tracks if t.get("uri")]
            self._worker_play(uri, context_uri=None, uris_context=all_uris)
        else:
            self._worker_play(uri, context_uri=self._current_playlist_uri)

    @work(thread=True)
    def _worker_play(
        self,
        uri: str,
        context_uri: Optional[str] = None,
        uris_context: Optional[list[str]] = None,
    ) -> None:
        if not self._sp:
            return
        devices = self._sp.get_devices()
        if not devices:
            self.call_from_thread(
                self.notify,
                "Sin dispositivos Spotify. Abre la app y reproduce algo primero.",
                severity="error", timeout=7,
            )
            return
        try:
            device_id = self._sp.pick_device()
            if uris_context:
                # Liked songs: use full URIs list so next/prev works in order
                self._sp.sp.start_playback(
                    device_id=device_id,
                    uris=uris_context,
                    offset={"uri": uri},
                )
            else:
                self._sp.play_track(uri, context_uri)
        except spotipy.exceptions.SpotifyException as e:
            msg = {
                404: f"Sin dispositivo activo. Encontrados: {[d['name'] for d in devices]}",
                403: "Se requiere cuenta Spotify Premium.",
                401: "Token expirado — reinicia la app.",
            }.get(e.http_status, f"Error Spotify {e.http_status}: {e.msg}")
            self.call_from_thread(self.notify, msg, severity="error", timeout=6)
            return
        except Exception as e:
            self.call_from_thread(self.notify, str(e), severity="error", timeout=6)
            return
        time.sleep(0.4)
        pb = self._sp.get_playback()
        if pb:
            self.call_from_thread(self._apply_playback, pb)

    # ── Button events ─────────────────────────────────────────────────────────

    @on(Button.Pressed, "#btn-play")
    def _on_play(self, _):      self.action_toggle_play()
    @on(Button.Pressed, "#btn-prev")
    def _on_prev(self, _):      self.action_previous_track()
    @on(Button.Pressed, "#btn-next")
    def _on_next(self, _):      self.action_next_track()
    @on(Button.Pressed, "#btn-shuffle")
    def _on_shuffle(self, _):   self.action_toggle_shuffle()
    @on(Button.Pressed, "#btn-repeat")
    def _on_repeat(self, _):    self.action_cycle_repeat()
    @on(Button.Pressed, "#vol-down")
    def _on_vol_down(self, _):  self.action_volume_down()
    @on(Button.Pressed, "#vol-up")
    def _on_vol_up(self, _):    self.action_volume_up()

    @on(VolumeBar.Changed)
    def _on_vol_bar_changed(self, event: VolumeBar.Changed) -> None:
        self.volume = event.volume
        self.query_one("#vol-pct", Static).update(f"[dim]{event.volume}%[/]")
        self._sp_call(lambda: self._sp.set_volume(event.volume))

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_toggle_play(self) -> None:
        if not self._sp:
            return
        if self.is_playing:
            self._sp.pause()
        else:
            self._sp.resume()
        self.is_playing = not self.is_playing
        self.query_one("#btn-play", Button).label = "||" if self.is_playing else " >"
        self.query_one("#spinner", Spinner).set_playing(self.is_playing)

    def action_next_track(self) -> None:
        self._sp_call(lambda: self._sp.next_track())

    def action_previous_track(self) -> None:
        self._sp_call(lambda: self._sp.previous_track())

    def action_toggle_shuffle(self) -> None:
        if not self._sp:
            return
        new = not self.shuffle_on
        self.shuffle_on = new
        btn = self.query_one("#btn-shuffle", Button)
        if new:
            btn.add_class("active")
        else:
            btn.remove_class("active")
        self._sp_call(lambda: self._sp.toggle_shuffle(new))

    def action_cycle_repeat(self) -> None:
        if not self._sp:
            return
        modes    = ["off", "context", "track"]
        idx      = modes.index(self.repeat_mode) if self.repeat_mode in modes else 0
        new_mode = modes[(idx + 1) % len(modes)]
        self.repeat_mode = new_mode
        labels   = {"off": "<>", "context": "<->", "track": "<1>"}
        btn = self.query_one("#btn-repeat", Button)
        btn.label = labels[new_mode]
        if new_mode == "off":
            btn.remove_class("active")
        else:
            btn.add_class("active")
        self._sp_call(lambda: self._sp.set_repeat(new_mode))

    def action_volume_up(self) -> None:
        new = min(100, self.volume + 10)
        self._set_volume(new)

    def action_volume_down(self) -> None:
        new = max(0, self.volume - 10)
        self._set_volume(new)

    def _set_volume(self, vol: int) -> None:
        self.volume = vol
        self.query_one("#vol-bar", VolumeBar).set_vol(vol)
        self.query_one("#vol-pct", Static).update(f"[dim]{vol}%[/]")
        self._sp_call(lambda: self._sp.set_volume(vol))

    @work(thread=True)
    def _sp_call(self, fn) -> None:
        try:
            fn()
        except spotipy.exceptions.SpotifyException as e:
            msg = {
                404: "Sin dispositivo activo — abre Spotify en tu celular o PC primero.",
                403: "Se requiere cuenta Spotify Premium.",
            }.get(e.http_status, f"Error {e.http_status}: {e.msg}")
            self.call_from_thread(self.notify, msg, severity="error", timeout=5)
            return
        except Exception as e:
            self.call_from_thread(self.notify, str(e), severity="error", timeout=5)
            return
        time.sleep(0.35)
        if self._sp:
            pb = self._sp.get_playback()
            if pb:
                self.call_from_thread(self._apply_playback, pb)


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    missing = [k for k in ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET") if not os.getenv(k)]
    if missing:
        print(f"\nFaltan variables de entorno: {', '.join(missing)}")
        print("Crea un archivo .env basado en .env.example\n")
        sys.exit(1)
    SpotifyApp().run()


if __name__ == "__main__":
    main()
