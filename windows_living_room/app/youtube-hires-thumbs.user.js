// ==UserScript==
// @name         YouTube TV High-Res Thumbnails
// @match        https://www.youtube.com/tv*
// @run-at       document-end
// @grant        none
// ==/UserScript==

(function () {
    'use strict';

    // 'hq720' (1280x720) exists for almost every video.
    // 'maxresdefault' is sharper for some, but missing for many older videos.
    const TARGET = 'hq720';

    // Only low-resolution thumbnails are upgraded, e.g.
    //   https://i.ytimg.com/vi/VIDEOID/mqdefault.jpg?sqp=...
    //   https://i.ytimg.com/vi_webp/VIDEOID/hqdefault.webp
    const LOW = /^\/vi(?:_webp)?\/([\w-]{11})\/(?:default|mqdefault|hqdefault|sddefault|[0-3])\.(?:jpg|webp)$/;
    const CSS_URL = /url\((['"]?)([^'")]+)\1\)/;

    function better(src) {
        try {
            const url = new URL(src, location.href);
            if (!url.hostname.endsWith('ytimg.com')) return null;
            const match = LOW.exec(url.pathname);
            // The signed ?sqp=&rs= parameters belong to the old file name, so drop them.
            return match ? url.origin + '/vi/' + match[1] + '/' + TARGET + '.jpg' : null;
        } catch (_) {
            return null;
        }
    }

    // Test each new image once before using it, so a missing file never
    // replaces a working thumbnail with a blank one.
    const known = new Map();     // url -> true / false
    const waiting = new Map();   // url -> callbacks

    function whenAvailable(url, callback) {
        if (known.has(url)) {
            if (known.get(url)) callback();
            return;
        }
        if (waiting.has(url)) {
            waiting.get(url).push(callback);
            return;
        }

        waiting.set(url, [callback]);

        const probe = new Image();
        const finish = good => {
            known.set(url, good);
            const callbacks = waiting.get(url) || [];
            waiting.delete(url);
            if (good) callbacks.forEach(run => run());
        };

        probe.onload = () => finish(probe.naturalWidth > 320);
        probe.onerror = () => finish(false);
        probe.src = url;
    }

    function fixImage(img) {
        const original = img.src;
        if (img.dataset.wlrDone === original) return;

        const next = better(original);
        if (!next) return;

        img.dataset.wlrDone = original;

        whenAvailable(next, () => {
            // YouTube recycles elements: only swap if it still shows the same picture.
            if (img.src === original) {
                img.dataset.wlrDone = next;
                img.src = next;
            }
        });
    }

    function fixBackground(el) {
        const match = CSS_URL.exec(el.style.backgroundImage || '');
        if (!match || el.dataset.wlrDone === match[2]) return;

        const original = match[2];
        const next = better(original);
        if (!next) return;

        el.dataset.wlrDone = original;

        whenAvailable(next, () => {
            const now = CSS_URL.exec(el.style.backgroundImage || '');
            if (now && now[2] === original) {
                el.dataset.wlrDone = next;
                el.style.backgroundImage = el.style.backgroundImage.replace(original, next);
            }
        });
    }

    function scan() {
        document.querySelectorAll('img[src*="ytimg.com"]').forEach(fixImage);
        document.querySelectorAll('[style*="ytimg.com"]').forEach(fixBackground);
    }

    // YouTube TV changes the page constantly (focus animations), so scan
    // at most once every 400 ms instead of on every single change.
    let queued = false;

    function schedule() {
        if (queued) return;
        queued = true;
        setTimeout(() => {
            queued = false;
            scan();
        }, 400);
    }

    new MutationObserver(schedule).observe(document.documentElement, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['src', 'style'],
    });

    schedule();
})();