"""Embedded web apps with a dedicated LG webOS 26-style YouTube profile.

The YouTube profile presents LG's documented webOS 26 browser identity and
consistent Smart-TV navigator properties. Chromium's real graphics, codec,
and hardware capabilities are deliberately left intact.
Hardware diagnostics are collected inside Chromium and printed to the terminal.
"""

import json
import os

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    qWebEngineChromiumVersion,
    qWebEngineVersion,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import config, userscripts
from .appicons import icons
from .intro import Curtain


# ------------------------------------------------------------
# Browser identities
# ------------------------------------------------------------

# LG's official webOS TV 26 browser identity (Chromium 132).
# Source: LG webOS TV Developer > Web API and Web Engine.
YOUTUBE_USER_AGENT = (
    "Mozilla/5.0 (Web0S; Linux/SmartTV) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.6834.207 Safari/537.36 WebAppManager"
)

DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

TV_URL = "https://www.youtube.com/tv"

YOUTUBE_HOSTS = (
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
)

DESKTOP_PATHS = (
    "/watch",
    "/results",
    "/feed",
    "/shorts",
    "/channel",
    "/@",
)
# Inject before YouTube's own scripts execute. This complements the HTTP
# User-Agent set on QWebEngineProfile; it is not merely a cosmetic UA change.
# Hardware/codec/WebGL APIs are not falsified: YouTube must see real capabilities.
WEBOS_BROWSER_IDENTITY = r"""
(() => {
    const ua = "Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 " +
        "(KHTML, like Gecko) Chrome/132.0.6834.207 Safari/537.36 WebAppManager";
    const appVersion = ua.replace(/^Mozilla\//, "");

    const values = {
        userAgent: ua,
        appVersion,
        platform: "Linux armv7l",
        vendor: "Google Inc.",
        appName: "Netscape",
        appCodeName: "Mozilla",
        product: "Gecko",
        productSub: "20030107",
        maxTouchPoints: 0
    };

    for (const [property, value] of Object.entries(values)) {
        try {
            Object.defineProperty(Navigator.prototype, property, {
                get: () => value,
                configurable: true
            });
        } catch (_) {}
    }

    // LG's documented webOS browser identity does not advertise Chromium
    // User-Agent Client Hints. Disable the API rather than exposing Windows
    // platform/version hints that contradict the Smart-TV User-Agent.
    try {
        Object.defineProperty(Navigator.prototype, "userAgentData", {
            get: () => undefined,
            configurable: true
        });
    } catch (_) {}

    // Keep the environment TV-like without inventing a fake GPU or codecs.
    try {
        Object.defineProperty(Navigator.prototype, "webdriver", {
            get: () => false,
            configurable: true
        });
    } catch (_) {}
})();
"""


def is_desktop_page(host: str, path: str) -> bool:
    return (
        host in YOUTUBE_HOSTS
        and (
            path in ("", "/")
            or path.startswith(DESKTOP_PATHS)
        )
    )


# ------------------------------------------------------------
# Chromium hardware diagnostics
# ------------------------------------------------------------

HARDWARE_DIAGNOSTICS = r"""
(() => {
    const report = {
        browser: {},
        hardware: {},
        display: {},
        network: {},
        graphics: {},
        codecs: {},
        mediaCapabilities: {},
        page: {},
        images: []
    };

    // Browser information
    report.browser = {
        userAgent: navigator.userAgent,
        appVersion: navigator.appVersion,
        platform: navigator.platform,
        vendor: navigator.vendor,
        appName: navigator.appName,
        product: navigator.product,
        userAgentData: typeof navigator.userAgentData,
        language: navigator.language,
        languages: navigator.languages,
        online: navigator.onLine,
        cookieEnabled: navigator.cookieEnabled,
        userAgentDataHidden:
            typeof navigator.userAgentData === "undefined"
    };

    // Hardware information exposed by Chromium
    report.hardware = {
        deviceMemoryGB: navigator.deviceMemory ?? null,
        logicalProcessors: navigator.hardwareConcurrency ?? null,
        maxTouchPoints: navigator.maxTouchPoints ?? null
    };

    // Display and viewport
    report.display = {
        screenWidth: screen.width,
        screenHeight: screen.height,
        availableWidth: screen.availWidth,
        availableHeight: screen.availHeight,
        devicePixelRatio: window.devicePixelRatio,
        innerWidth: window.innerWidth,
        innerHeight: window.innerHeight,
        outerWidth: window.outerWidth,
        outerHeight: window.outerHeight,
        viewportWidth:
            document.documentElement.clientWidth,
        viewportHeight:
            document.documentElement.clientHeight
    };

    // Network information, if exposed
    const connection =
        navigator.connection ||
        navigator.mozConnection ||
        navigator.webkitConnection;

    if (connection) {
        report.network = {
            effectiveType: connection.effectiveType ?? null,
            downlinkMbps: connection.downlink ?? null,
            rttMs: connection.rtt ?? null,
            saveData: connection.saveData ?? null
        };
    } else {
        report.network = {
            available: false
        };
    }

    // WebGL renderer and graphics capabilities
    let gl = null;
    let webglVersion = null;

    try {
        const canvas = document.createElement("canvas");

        gl =
            canvas.getContext("webgl2") ||
            canvas.getContext("webgl");

        if (gl) {
            webglVersion =
                gl instanceof WebGL2RenderingContext
                    ? "WebGL 2"
                    : "WebGL 1";

            const debugInfo =
                gl.getExtension("WEBGL_debug_renderer_info");

            const attributes = gl.getContextAttributes();

            report.graphics = {
                available: true,
                version: webglVersion,
                vendor: gl.getParameter(gl.VENDOR),
                renderer: gl.getParameter(gl.RENDERER),
                unmaskedVendor: debugInfo
                    ? gl.getParameter(
                        debugInfo.UNMASKED_VENDOR_WEBGL
                    )
                    : null,
                unmaskedRenderer: debugInfo
                    ? gl.getParameter(
                        debugInfo.UNMASKED_RENDERER_WEBGL
                    )
                    : null,
                maxTextureSize:
                    gl.getParameter(gl.MAX_TEXTURE_SIZE),
                maxViewportDimensions:
                    gl.getParameter(gl.MAX_VIEWPORT_DIMS),
                contextAttributes: attributes
            };

            const loseContext =
                gl.getExtension("WEBGL_lose_context");

            if (loseContext) {
                loseContext.loseContext();
            }
        } else {
            report.graphics = {
                available: false,
                reason: "WebGL context unavailable"
            };
        }
    } catch (error) {
        report.graphics = {
            available: false,
            error: String(error)
        };
    }

    // Video codec support
    const video = document.createElement("video");

    const codecTests = {
        h264: 'video/mp4; codecs="avc1.640028"',
        vp9: 'video/webm; codecs="vp09.00.10.08"',
        vp9Profile2: 'video/webm; codecs="vp09.02.10.10"',
        av1: 'video/mp4; codecs="av01.0.08M.08"',
        hevc: 'video/mp4; codecs="hvc1.1.6.L93.B0"'
    };

    for (const [name, codec] of Object.entries(codecTests)) {
        let mediaSourceSupported = false;

        try {
            mediaSourceSupported =
                typeof MediaSource !== "undefined" &&
                MediaSource.isTypeSupported(codec);
        } catch (error) {
            mediaSourceSupported = false;
        }

        report.codecs[name] = {
            canPlayType: video.canPlayType(codec),
            mediaSourceSupported: mediaSourceSupported
        };
    }

    // MediaCapabilities API.
    // These checks are asynchronous, so the completed report is
    // saved globally and retrieved separately by PySide6.
    const mediaCapabilityTests = [
        {
            name: "h264_1080p30",
            contentType: 'video/mp4; codecs="avc1.640028"',
            width: 1920,
            height: 1080,
            bitrate: 5000000,
            framerate: 30
        },
        {
            name: "h264_1080p60",
            contentType: 'video/mp4; codecs="avc1.640028"',
            width: 1920,
            height: 1080,
            bitrate: 8000000,
            framerate: 60
        },
        {
            name: "vp9_1080p30",
            contentType: 'video/webm; codecs="vp09.00.10.08"',
            width: 1920,
            height: 1080,
            bitrate: 5000000,
            framerate: 30
        },
        {
            name: "vp9_1080p60",
            contentType: 'video/webm; codecs="vp09.00.10.08"',
            width: 1920,
            height: 1080,
            bitrate: 8000000,
            framerate: 60
        },
        {
            name: "av1_1080p30",
            contentType: 'video/mp4; codecs="av01.0.08M.08"',
            width: 1920,
            height: 1080,
            bitrate: 5000000,
            framerate: 30
        },
        {
            name: "av1_1080p60",
            contentType: 'video/mp4; codecs="av01.0.08M.08"',
            width: 1920,
            height: 1080,
            bitrate: 8000000,
            framerate: 60
        }
    ];

    const capabilityPromises = mediaCapabilityTests.map(test => {
        if (
            !navigator.mediaCapabilities ||
            !navigator.mediaCapabilities.decodingInfo
        ) {
            return Promise.resolve({
                name: test.name,
                available: false
            });
        }

        return navigator.mediaCapabilities.decodingInfo({
            type: "media-source",
            video: {
                contentType: test.contentType,
                width: test.width,
                height: test.height,
                bitrate: test.bitrate,
                framerate: test.framerate
            }
        }).then(result => ({
            name: test.name,
            available: true,
            supported: result.supported,
            smooth: result.smooth,
            powerEfficient: result.powerEfficient
        })).catch(error => ({
            name: test.name,
            available: false,
            error: String(error)
        }));
    });

    // Page information
    report.page = {
        url: location.origin + location.pathname,
        title: document.title,
        readyState: document.readyState,
        imageCount: document.images.length,
        videoCount: document.querySelectorAll("video").length,
        documentWidth:
            document.documentElement.scrollWidth,
        documentHeight:
            document.documentElement.scrollHeight
    };

    // Inspect visible images to understand thumbnail delivery.
    const images = Array.from(document.images)
        .filter(image => {
            const rect = image.getBoundingClientRect();

            return (
                image.complete &&
                image.naturalWidth > 0 &&
                rect.width > 0 &&
                rect.height > 0
            );
        })
        .slice(0, 30);

    report.images = images.map(image => {
        let source = null;

        try {
            const url = new URL(image.currentSrc || image.src);
            source = url.hostname + url.pathname;
        } catch (error) {
            source = "unavailable";
        }

        const rect = image.getBoundingClientRect();

        return {
            source: source,
            naturalWidth: image.naturalWidth,
            naturalHeight: image.naturalHeight,
            displayedWidth: Math.round(rect.width),
            displayedHeight: Math.round(rect.height),
            hasSrcset: Boolean(image.srcset),
            loading: image.loading,
            complete: image.complete
        };
    });

    Promise.all(capabilityPromises).then(results => {
        for (const result of results) {
            report.mediaCapabilities[result.name] = result;
        }

        window.__WLR_HARDWARE_REPORT__ =
            JSON.stringify(report);
    }).catch(error => {
        report.mediaCapabilities.error = String(error);

        window.__WLR_HARDWARE_REPORT__ =
            JSON.stringify(report);
    });

    return "diagnostics_started";
})();
"""


# ------------------------------------------------------------
# Embedded web application
# ------------------------------------------------------------

class WebApp(QWidget):
    closed = Signal()

    def __init__(
        self,
        name: str,
        url: str,
        user_agent: str = "",
        parent=None,
        title: str = "",
        domain: str = "",
    ):
        super().__init__(parent)

        self._title = title or name
        self._domain = domain

        self._shutdown = False
        self._redirects = 0
        self._was_fullscreen = True
        self._loaded = False

        self._diagnostic_attempts = 0
        self._diagnostics_started = False

        self.youtube = "youtube.com/tv" in url

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Dedicated persistent browser profile. The new webOS directory keeps
        # old Tizen/PS5 cookies and cached YouTube classification separate.
        folder = f"{name}-webos26-tv" if self.youtube else name

        store = config.DIR / "web" / folder
        store.mkdir(parents=True, exist_ok=True)

        # The profile is parented to this widget.
        # Qt will destroy the page before destroying its profile.
        self.profile = QWebEngineProfile(folder, self)

        self.profile.setPersistentStoragePath(
            str(store / "storage")
        )
        self.profile.setCachePath(
            str(store / "cache")
        )
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy
            .ForcePersistentCookies
        )

        if self.youtube:
            user_agent = YOUTUBE_USER_AGENT
            self._install_webos_identity()
        else:
            user_agent = user_agent or DESKTOP_USER_AGENT

        self.profile.setHttpUserAgent(user_agent)

        if self.youtube:
            # Tampermonkey-style scripts from ~/.windows_living_room/userscripts
            userscripts.install(self.profile)

        if self.youtube:
            # webOS profile uses a normal English TV locale. This affects the
            # HTTP Accept-Language header, not the machine's Windows locale.
            self.profile.setHttpAcceptLanguage("en-US,en;q=0.9")

        # Browser page.
        self.page = QWebEnginePage(self.profile, self)
        self.page.setBackgroundColor(QColor(15, 15, 15))

        settings = self.page.settings()

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,
            False,
        )

        settings.setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,
            True,
        )

        self.page.fullScreenRequested.connect(
            self._handle_fullscreen_request
        )

        # Browser view.
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)

        layout.addWidget(self.view)

        # Loading animation.
        store_icons = icons()
        store_icons.ready.connect(self._on_icon)

        self.loading = Curtain(
            self,
            "YOUTUBE" if self.youtube else name.upper(),
            accent=QColor(255, 0, 51) if self.youtube else None,
            min_ms=1600,
            snapshot=False,
            icon=store_icons.get(self._title, self._domain),
        )

        # Browser events.
        self.page.urlChanged.connect(
            self._keep_tv_interface
        )

        self.view.loadStarted.connect(
            self._apply_zoom
        )

        self.view.loadFinished.connect(
            self._on_load_finished
        )

        # Keyboard shortcuts.
        self.shortcuts = []

        for sequence in ("F1", "Ctrl+W"):
            shortcut = QShortcut(
                QKeySequence(sequence),
                self,
            )

            shortcut.setContext(
                Qt.ShortcutContext.WidgetWithChildrenShortcut
            )

            shortcut.activated.connect(
                self.closed.emit
            )

            self.shortcuts.append(shortcut)

        # Loading timeout.
        QTimer.singleShot(
            20_000,
            self._timeout,
        )

        self.view.load(QUrl(url))

    # --------------------------------------------------------
    # Browser identity
    # --------------------------------------------------------

    def _install_webos_identity(self):
        hints = getattr(
            self.profile,
            "clientHints",
            None,
        )

        if hints is not None:
            hints().setAllClientHintsEnabled(False)

        script = QWebEngineScript()

        script.setName("lg-webos-26-browser-identity")
        script.setSourceCode(WEBOS_BROWSER_IDENTITY)

        script.setInjectionPoint(
            QWebEngineScript.InjectionPoint.DocumentCreation
        )

        script.setWorldId(
            QWebEngineScript.ScriptWorldId.MainWorld
        )

        script.setRunsOnSubFrames(True)

        self.profile.scripts().insert(script)

    def _keep_tv_interface(self, url):
        if (
            self.youtube
            and self._redirects < 3
            and is_desktop_page(
                url.host(),
                url.path(),
            )
        ):
            self._redirects += 1

            print(
                f"Desktop page opened ({url.toString()}), "
                "returning to YouTube TV"
            )

            QTimer.singleShot(
                0,
                lambda: self.view.load(QUrl(TV_URL)),
            )

    # --------------------------------------------------------
    # Display scaling
    # --------------------------------------------------------

    def _apply_zoom(self):
        """Compensate for Windows display scaling."""

        if self.youtube:
            ratio = self.devicePixelRatioF()

            self.view.setZoomFactor(
                max(0.25, 1.0 / ratio)
            )

    def showEvent(self, event):
        super().showEvent(event)

        window = self.window()

        if self.youtube and not window.isFullScreen():
            self._was_fullscreen = False
            window.showFullScreen()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_zoom()

    # --------------------------------------------------------
    # Loading
    # --------------------------------------------------------

    def _on_load_finished(self, success: bool):
        self._apply_zoom()

        if not success:
            self.loading.fail(
                "COULD NOT LOAD. CHECK YOUR INTERNET, "
                "THEN PRESS START OR ESC"
            )
            return

        self._loaded = True

        self.loading.recover()

        QTimer.singleShot(
            1200,
            self._open_curtain,
        )

        if self.youtube:
            # Basic initial browser check.
            self.page.runJavaScript(
                """
                JSON.stringify({
                    width: innerWidth,
                    height: innerHeight,
                    dpr: devicePixelRatio,
                    userAgent: navigator.userAgent,
                    platform: navigator.platform,
                    vendor: navigator.vendor,
                    appVersion: navigator.appVersion,
                    userAgentData: typeof navigator.userAgentData,
                    vp9: MediaSource.isTypeSupported(
                        'video/webm; codecs="vp09.00.10.08"'
                    ),
                    av1: MediaSource.isTypeSupported(
                        'video/mp4; codecs="av01.0.08M.08"'
                    )
                })
                """,
                lambda info: print(
                    "YOUTUBE CHECK:",
                    info,
                ),
            )

            # Give YouTube time to render its interface.
            QTimer.singleShot(
                10_000,
                self._run_youtube_diagnostics,
            )

    def _open_curtain(self):
        if not self._shutdown:
            self.loading.finish()

    def _timeout(self):
        if not self._shutdown and not self._loaded:
            self.loading.fail(
                "TAKING TOO LONG. PRESS START OR ESC"
            )

    def _on_icon(self, name: str):
        if name != self._title or self._shutdown:
            return

        try:
            self.loading.set_icon(
                icons().get(name)
            )
        except RuntimeError:
            pass

    # --------------------------------------------------------
    # Hardware diagnostics
    # --------------------------------------------------------

    def _run_youtube_diagnostics(self):
        if self._shutdown or not self.youtube:
            return

        if self._diagnostics_started:
            return

        self._diagnostics_started = True
        self._diagnostic_attempts = 0

        print("\n" + "=" * 65)
        print("WINDOWS LIVING ROOM — YOUTUBE HARDWARE REPORT")
        print("=" * 65)

        print(
            f"Qt WebEngine: {qWebEngineVersion()}"
        )

        print(
            f"Chromium: {qWebEngineChromiumVersion()}"
        )

        print(
            "Configured LG webOS 26 User Agent:",
            self.profile.httpUserAgent(),
        )

        print("\n--- PYTHON / GRAPHICS CONFIGURATION ---")

        for key in (
            "QTWEBENGINE_CHROMIUM_FLAGS",
            "QT_OPENGL",
            "QT_QUICK_BACKEND",
            "QSG_RHI_BACKEND",
        ):
            print(
                f"{key}: "
                f"{os.environ.get(key, 'Not explicitly set')}"
            )

        print("\nCollecting browser hardware information...")

        self.page.runJavaScript(
            HARDWARE_DIAGNOSTICS,
            self._on_diagnostics_started,
        )

    def _on_diagnostics_started(self, result):
        if self._shutdown:
            return

        if result != "diagnostics_started":
            print(
                "Could not start JavaScript diagnostics:",
                result,
            )
            return

        # JavaScript Promise results cannot be returned directly
        # through runJavaScript. Poll the global result instead.
        QTimer.singleShot(
            500,
            self._read_diagnostic_report,
        )

    def _read_diagnostic_report(self):
        if self._shutdown:
            return

        self._diagnostic_attempts += 1

        self.page.runJavaScript(
            "window.__WLR_HARDWARE_REPORT__ || ''",
            self._handle_diagnostic_report,
        )

    def _handle_diagnostic_report(self, result):
        if self._shutdown:
            return

        if not result:
            if self._diagnostic_attempts < 30:
                QTimer.singleShot(
                    500,
                    self._read_diagnostic_report,
                )
            else:
                print(
                    "\nDiagnostic timed out. "
                    "Chromium did not return a completed report."
                )

            return

        print("\n--- JAVASCRIPT HARDWARE REPORT ---")

        try:
            report = (
                json.loads(result)
                if isinstance(result, str)
                else result
            )

            print(
                json.dumps(
                    report,
                    indent=2,
                    ensure_ascii=False,
                )
            )

        except (TypeError, ValueError) as error:
            print(
                "Could not decode diagnostic result:",
                error,
            )

            print(
                "Raw result:",
                repr(result),
            )

        print("\n" + "=" * 65)

    # --------------------------------------------------------
    # Fullscreen
    # --------------------------------------------------------

    def _handle_fullscreen_request(self, request):
        request.accept()

    # --------------------------------------------------------
    # Focus
    # --------------------------------------------------------

    def focus_in(self) -> None:
        if not self._shutdown:
            self.view.setFocus()

    def focus_out(self) -> None:
        self.clearFocus()

    # --------------------------------------------------------
    # Cleanup
    # --------------------------------------------------------

    def shutdown(self) -> None:
        if self._shutdown:
            return

        self._shutdown = True

        try:
            self.page.triggerAction(
                QWebEnginePage.WebAction.ExitFullScreen
            )
        except RuntimeError:
            pass

        if not self._was_fullscreen:
            self.window().showNormal()

        self.view.stop()
        self.page.setAudioMuted(True)
        self.view.setPage(None)

        self.view.deleteLater()
        self.page.deleteLater()
        self.profile.deleteLater()