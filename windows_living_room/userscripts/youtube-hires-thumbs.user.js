
// ==UserScript==
// @name         WLR YouTube TV High-Resolution Thumbnails
// @match        https://www.youtube.com/tv*
// @run-at       document-start
// @grant        none
// ==/UserScript==

(() => {
    'use strict';

    const TAG = '[WLR Thumbnails]';
    const TARGET = 'hq720';
    const MIN_WIDTH = 320;

    const tested = new Map();
    const pending = new Map();

    let observer = null;
    let scanQueued = false;
    let detected = 0;
    let upgraded = 0;

    console.log(TAG, 'Script started:', location.href);

    // Convert supported YouTube thumbnail URLs to hq720.
    function getUpgradeUrl(source) {
        try {
            const url = new URL(source, location.href);

            if (!/(^|\.)ytimg\.com$/i.test(url.hostname)) {
                return null;
            }

            const match = url.pathname.match(
                /^\/vi(?:_webp)?\/([\w-]{11})\/([^/]+)\.(?:jpg|jpeg|webp)$/i
            );

            if (!match) return null;

            const videoId = match[1];
            const filename = match[2].toLowerCase();

            // Do not repeatedly process already high-resolution images.
            if (
                filename === 'hq720' ||
                filename === 'maxresdefault'
            ) {
                return null;
            }

            return 'https://i.ytimg.com/vi/' +
                videoId + '/' + TARGET + '.jpg';

        } catch (_) {
            return null;
        }
    }

    // Verify that the replacement image actually exists.
    function verifyImage(url, callback) {
        if (tested.has(url)) {
            if (tested.get(url)) callback();
            return;
        }

        if (pending.has(url)) {
            pending.get(url).push(callback);
            return;
        }

        pending.set(url, [callback]);

        const probe = new Image();

        const finish = success => {
            tested.set(url, success);

            const callbacks = pending.get(url) || [];
            pending.delete(url);

            if (success) {
                callbacks.forEach(fn => fn());
            }
        };

        probe.onload = () => {
            finish(probe.naturalWidth >= MIN_WIDTH);
        };

        probe.onerror = () => finish(false);

        probe.src = url;
    }

    function upgradeImage(img) {
        if (!(img instanceof HTMLImageElement)) return;

        const original = img.currentSrc || img.src;
        if (!original) return;

        const replacement = getUpgradeUrl(original);
        if (!replacement) return;

        if (img.dataset.wlrProcessing === original) return;
        if (img.dataset.wlrUpgraded === replacement) return;

        img.dataset.wlrProcessing = original;
        detected++;

        verifyImage(replacement, () => {
            // YouTube frequently recycles image elements.
            const current = img.currentSrc || img.src;

            if (current !== original) return;

            img.src = replacement;
            img.dataset.wlrUpgraded = replacement;
            img.dataset.wlrProcessing = '';
            upgraded++;

            console.debug(TAG, 'Upgraded:', replacement);
        });

    }

    function upgradeSrcset(img) {
        if (!(img instanceof HTMLImageElement)) return;

        const srcset = img.getAttribute('srcset');
        if (!srcset || img.dataset.wlrSrcsetDone === srcset) return;

        const entries = srcset.split(',').map(entry => {
            const parts = entry.trim().split(/\s+/);
            if (!parts[0]) return entry;

            const replacement = getUpgradeUrl(parts[0]);

            return replacement
                ? [replacement, ...parts.slice(1)].join(' ')
                : entry;
        });

        const updated = entries.join(', ');

        if (updated !== srcset) {
            img.dataset.wlrSrcsetDone = srcset;
            img.setAttribute('srcset', updated);
        }
    }

    function upgradeBackground(element) {
        const background = element.style.backgroundImage;
        if (!background || !background.includes('ytimg.com')) return;

        const matches = [...background.matchAll(
            /url\((['"]?)(.*?)\1\)/g
        )];

        for (const match of matches) {
            const original = match[2];
            const replacement = getUpgradeUrl(original);

            if (!replacement) continue;

            const marker = original + '|' + replacement;
            if (element.dataset.wlrBackgroundDone === marker) continue;

            element.dataset.wlrBackgroundDone = marker;

            verifyImage(replacement, () => {
                const current = element.style.backgroundImage;

                if (current.includes(original)) {
                    element.style.backgroundImage =
                        current.replace(original, replacement);

                    upgraded++;
                    console.debug(TAG, 'Background upgraded:', replacement);
                }
            });
        }
    }

    function scanElement(element) {
        if (!(element instanceof Element)) return;

        if (element.matches('img')) {
            upgradeImage(element);
            upgradeSrcset(element);
        }

        upgradeBackground(element);

        element.querySelectorAll('img').forEach(img => {
            upgradeImage(img);
            upgradeSrcset(img);
        });

        element.querySelectorAll('[style*="ytimg.com"]').forEach(
            upgradeBackground
        );
    }

    function scan() {
        scanQueued = false;

        if (!document.documentElement) return;

        document.querySelectorAll('img').forEach(img => {
            upgradeImage(img);
            upgradeSrcset(img);
        });

        document.querySelectorAll('[style*="ytimg.com"]').forEach(
            upgradeBackground
        );
    }

    function scheduleScan() {
        if (scanQueued) return;

        scanQueued = true;

        requestAnimationFrame(() => {
            scan();
        });
    }

    function startObserver() {
        if (observer || !document.documentElement) return;

        observer = new MutationObserver(records => {
            for (const record of records) {
                if (record.type === 'childList') {
                    record.addedNodes.forEach(node => {
                        if (node instanceof Element) {
                            scanElement(node);
                        }
                    });
                }

                if (record.type === 'attributes') {
                    const element = record.target;

                    if (element instanceof HTMLImageElement) {
                        upgradeImage(element);
                        upgradeSrcset(element);
                    }

                    if (element instanceof Element) {
                        upgradeBackground(element);
                    }
                }
            }

            scheduleScan();
        });

        observer.observe(document.documentElement, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ['src', 'srcset', 'style']
        });

        scan();
        console.log(TAG, 'Observer active.');
    }

    // document-start can execute before the document root exists.
    if (document.documentElement) {
        startObserver();
    } else {
        const rootObserver = new MutationObserver(() => {
            if (document.documentElement) {
                rootObserver.disconnect();
                startObserver();
            }
        });

        rootObserver.observe(document, {
            childList: true,
            subtree: true
        });
    }

    // Periodic fallback for YouTube's recycled TV interface elements.
    setInterval(scan, 2000);

    // Diagnostic summary.
    setInterval(() => {
        console.log(TAG, {
            imagesDetected: detected,
            imagesUpgraded: upgraded,
            verifiedImages: tested.size
        });
    }, 15000);

})();
