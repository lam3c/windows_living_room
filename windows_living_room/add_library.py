from pathlib import Path

path = Path("app/main_window.py")
raw = path.read_bytes()
s = raw.decode("utf-8").replace("\r\n", "\n")

if "LibraryPage" in s:
    raise SystemExit("main_window.py already has Library code. Nothing changed.")


def rep(a, b):
    global s
    if s.count(a) != 1:
        raise SystemExit("Nothing changed. Could not find:\n" + a)
    s = s.replace(a, b)


rep('from .home import HomeScreen\n',
    'from .home import HomeScreen\nfrom .local_library import LibraryPage, VideoScreen\n')

rep('        self.music = MusicPage(self.player)\n', '''        self.music = MusicPage(self.player)

        self.library = LibraryPage(self.music)
        self.library.video_chosen.connect(self._play_video)
        self.library.album_chosen.connect(self._play_album)
''')

rep('            Placeholder("Library"),\n', '            self.library,\n')

rep('''            self.stack.addWidget(page)
''', '''            self.stack.addWidget(page)

        # Videos use their own player, so your music is not replaced.
        self.video = VideoScreen(MediaPlayer(self))
        self.video.closed.connect(self._close_video)
        self.stack.addWidget(self.video)
        self._resume_music = False
''')

rep('if key == K.Key_Escape and self.isFullScreen():',
    'if key == K.Key_Escape and self.isFullScreen() and not self.video.active:')

rep('''    def keyPressEvent(self, event):
        key = event.key()
''', '''    def keyPressEvent(self, event):
        key = event.key()

        if self.video.active:
            self.video.handle_key(key)
            return
''')

rep('''    # ---------------------------------------------------------
    # Keyboard navigation
''', '''    # ---------------------------------------------------------
    # Local video and music from the Library

    def _play_video(self, path):
        self._resume_music = self.player.is_playing()
        self.player.pause()
        self.page.focus_out()
        self.nav.hide()
        self.stack.setCurrentWidget(self.video)
        self.setFocus()
        self.video.player.set_volume(self.player.volume())
        self.video.start(path)

    def _close_video(self):
        self.stack.setCurrentIndex(self.nav.selected)
        self.nav.show()
        self.setFocus()
        self._focus_page()
        if self._resume_music:
            self.player.resume()

    def _play_album(self, songs):
        self.music.queue.set_tracks(songs, 0)
        self.music._start(self.music.queue.current)
        self.show_toast(f"Playing: {songs[0].title}")

    # ---------------------------------------------------------
    # Keyboard navigation
''')

compile(s, str(path), "exec")
Path("app/main_window.backup").write_bytes(raw)
newline = "\r\n" if b"\r\n" in raw else "\n"
path.write_bytes(s.replace("\n", newline).encode("utf-8"))
print("Library added. Now run: python main.py")