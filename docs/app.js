/* ============================================
   Дима Билайн — Music Search TMA Logic
   ============================================ */

(function () {
    'use strict';

    // ---- Telegram WebApp Init ----
    const tg = window.Telegram?.WebApp;
    const urlParams = new URLSearchParams(window.location.search);
    const botUsername = urlParams.get('bot') || 'dimaiblan_bot';
    const supportsInline = urlParams.get('inline') === '1';

    function applyTheme() {
        const isLight = tg?.colorScheme === 'light' ||
            (!tg && window.matchMedia?.('(prefers-color-scheme: light)').matches);

        document.body.classList.toggle('tg-light', Boolean(isLight));

        const headerBg = isLight ? '#efe9df' : '#12110f';
        const pageBg = isLight ? '#f7f4ee' : '#161513';
        try {
            tg?.setHeaderColor?.(headerBg);
            tg?.setBackgroundColor?.(pageBg);
        } catch (_) { /* older Telegram clients */ }
    }

    if (tg) {
        tg.ready();
        tg.expand();
        tg.onEvent?.('themeChanged', applyTheme);
    }
    applyTheme();

    // ---- DOM Elements ----
    const $ = (sel) => document.querySelector(sel);
    const searchInput = $('#search-input');
    const clearBtn = $('#clear-btn');
    const filterStrip = $('#filter-strip');
    const stateLoading = $('#state-loading');
    const stateResults = $('#state-results');
    const stateEmpty = $('#state-empty');
    const stateError = $('#state-error');
    const sectionTitle = $('#section-title');
    const resultsList = $('#results-list');
    const resultsCount = $('#results-count');
    const retryBtn = $('#retry-btn');
    const emptyResetBtn = $('#empty-reset-btn');
    const mainEl = $('#main');

    const player = $('#player');
    const playerCover = $('#player-cover');
    const playerTitle = $('#player-title');
    const playerArtist = $('#player-artist');
    const playerTime = $('#player-time');
    const progressBar = $('#progress-bar');
    const progressContainer = $('#progress-container');
    const btnPlayPause = $('#btn-play-pause');
    const btnSend = $('#btn-send');
    const btnShare = $('#btn-share');
    const toastEl = $('#toast');

    const FALLBACK_ART =
        "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 48 48'%3E%3Crect fill='%23262421' width='48' height='48'/%3E%3Cpath d='M20 30V15l12-2v13' stroke='%238a847a' stroke-width='1.5' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3Ccircle cx='17.5' cy='30' r='2.5' stroke='%238a847a' stroke-width='1.5' fill='none'/%3E%3Ccircle cx='29.5' cy='28' r='2.5' stroke='%238a847a' stroke-width='1.5' fill='none'/%3E%3C/svg%3E";

    // ---- State ----
    let currentAudio = null;
    let currentTrack = null;
    let currentPlayingId = null;
    let isAudioPlaying = false;
    let searchTimer = null;
    let requestCounter = 0;
    let lastRequest = { mode: 'chart', query: '', label: 'Популярное сейчас' };

    // ---- JSONP Helper (Deezer API) ----
    function fetchDeezerJSONP(endpointPath) {
        return new Promise((resolve, reject) => {
            const cbName = '_dz_' + Date.now() + '_' + Math.random().toString(36).slice(2, 8);
            const script = document.createElement('script');

            const timer = setTimeout(() => {
                cleanup();
                reject(new Error('timeout'));
            }, 12000);

            function cleanup() {
                clearTimeout(timer);
                delete window[cbName];
                if (script.parentNode) script.parentNode.removeChild(script);
            }

            window[cbName] = (data) => {
                cleanup();
                resolve(data);
            };

            const sep = endpointPath.includes('?') ? '&' : '?';
            script.src = `https://api.deezer.com${endpointPath}${sep}output=jsonp&callback=${cbName}`;
            script.onerror = () => {
                cleanup();
                reject(new Error('network'));
            };
            document.head.appendChild(script);
        });
    }

    async function loadCatalog(opts) {
        const reqId = ++requestCounter;
        lastRequest = opts;
        showState('loading');

        try {
            const endpoint = opts.mode === 'chart'
                ? '/chart/0/tracks?limit=25'
                : `/search?q=${encodeURIComponent(opts.query)}&limit=30`;

            const payload = await fetchDeezerJSONP(endpoint);
            if (reqId !== requestCounter) return;

            const tracks = payload?.data || [];
            if (tracks.length === 0) {
                showState('empty');
                return;
            }

            sectionTitle.textContent = opts.label;
            renderResults(tracks);
            showState('results');
        } catch (err) {
            if (reqId !== requestCounter) return;
            console.error('Deezer request error:', err);
            showState('error');
        }
    }

    // ---- Search & Filters ----
    function setActiveChip(targetChip) {
        filterStrip.querySelectorAll('.filter-chip').forEach((chip) => {
            chip.classList.toggle('is-active', chip === targetChip);
        });
    }

    function openChart() {
        const chartChip = filterStrip.querySelector('[data-mode="chart"]');
        setActiveChip(chartChip);
        loadCatalog({ mode: 'chart', query: '', label: 'Популярное сейчас' });
    }

    searchInput.addEventListener('input', (e) => {
        const query = e.target.value.trim();
        clearBtn.classList.toggle('hidden', !query);
        clearTimeout(searchTimer);

        if (!query) {
            openChart();
            return;
        }

        setActiveChip(null);
        searchTimer = setTimeout(() => {
            loadCatalog({ mode: 'search', query, label: `Поиск: ${query}` });
        }, 380);
    });

    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            clearTimeout(searchTimer);
            const query = searchInput.value.trim();
            if (query) {
                setActiveChip(null);
                loadCatalog({ mode: 'search', query, label: `Поиск: ${query}` });
            }
            searchInput.blur();
        }
    });

    clearBtn.addEventListener('click', () => {
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        openChart();
        searchInput.focus();
        haptic('impact', 'light');
    });

    filterStrip.addEventListener('click', (e) => {
        const chip = e.target.closest('.filter-chip');
        if (!chip) return;

        haptic('impact', 'light');
        setActiveChip(chip);

        if (chip.dataset.mode === 'chart') {
            searchInput.value = '';
            clearBtn.classList.add('hidden');
            loadCatalog({ mode: 'chart', query: '', label: 'Популярное сейчас' });
            return;
        }

        const q = chip.dataset.query || '';
        searchInput.value = q;
        clearBtn.classList.remove('hidden');
        loadCatalog({ mode: 'search', query: q, label: chip.textContent.trim() });
    });

    retryBtn.addEventListener('click', () => loadCatalog(lastRequest));
    emptyResetBtn.addEventListener('click', () => {
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        openChart();
    });

    // Global keyboard shortcuts (desktop)
    document.addEventListener('keydown', (e) => {
        const activeTag = document.activeElement?.tagName;
        if (e.key === '/' && activeTag !== 'INPUT' && activeTag !== 'TEXTAREA') {
            e.preventDefault();
            searchInput.focus();
        } else if (e.code === 'Space' && activeTag !== 'INPUT' && activeTag !== 'BUTTON' && currentAudio) {
            e.preventDefault();
            togglePlayPause();
        }
    });

    // ---- Render Results ----
    function renderResults(tracks) {
        resultsCount.textContent = `${tracks.length} ${pluralizeWord(tracks.length, 'трек', 'трека', 'треков')}`;

        resultsList.innerHTML = tracks.map((track, idx) => {
            const id = String(track.id);
            const isActive = currentPlayingId === id;
            const isPlaying = isActive && isAudioPlaying;
            const cover = track.album?.cover_medium || track.album?.cover || '';
            const coverBig = track.album?.cover_xl || track.album?.cover_big || cover;
            const artist = track.artist?.name || 'Неизвестный артист';
            const album = track.album?.title || '';
            const subtitle = album && album !== track.title ? `${artist} · ${album}` : artist;
            const delayMs = idx < 6 ? idx * 35 : 0;

            return `
                <div
                    class="track-row ${isActive ? 'is-active' : ''} ${isPlaying ? 'is-playing' : ''}"
                    role="listitem"
                    tabindex="0"
                    data-id="${escapeAttr(id)}"
                    data-preview="${escapeAttr(track.preview || '')}"
                    data-title="${escapeAttr(track.title)}"
                    data-artist="${escapeAttr(artist)}"
                    data-album="${escapeAttr(album)}"
                    data-cover="${escapeAttr(cover)}"
                    data-cover-big="${escapeAttr(coverBig)}"
                    data-link="${escapeAttr(track.link || '')}"
                    style="animation-delay: ${delayMs}ms"
                >
                    <div class="track-art-box">
                        <img
                            class="track-art"
                            src="${escapeAttr(cover || FALLBACK_ART)}"
                            alt=""
                            loading="lazy"
                            onerror="this.onerror=null;this.src='${FALLBACK_ART}'"
                        >
                        <div class="track-art-overlay" aria-hidden="true">
                            ${isActive ? meterMarkup() : playIconMarkup()}
                        </div>
                    </div>
                    <div class="track-meta">
                        <div class="track-title">${escapeHTML(track.title)}</div>
                        <div class="track-subtitle">${escapeHTML(subtitle)}</div>
                    </div>
                    <div class="track-duration">${formatDuration(track.duration)}</div>
                    <button
                        class="track-send-btn"
                        type="button"
                        data-action="send"
                        aria-label="Отправить ${escapeAttr(track.title)} в чат"
                    >
                        ${sendIconMarkup()}
                    </button>
                </div>
            `;
        }).join('');
    }

    resultsList.addEventListener('click', (e) => {
        const sendBtn = e.target.closest('[data-action="send"]');
        const row = e.target.closest('.track-row');
        if (!row) return;

        const track = extractTrackData(row);
        if (sendBtn) {
            e.stopPropagation();
            sendTrackToChat(track);
            return;
        }
        playTrack(track);
    });

    resultsList.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            const row = e.target.closest('.track-row');
            if (row && !e.target.closest('button')) {
                playTrack(extractTrackData(row));
            }
        }
    });

    function extractTrackData(el) {
        return {
            id: el.dataset.id,
            preview: el.dataset.preview,
            title: el.dataset.title,
            artist: el.dataset.artist,
            album: el.dataset.album,
            cover: el.dataset.cover,
            coverBig: el.dataset.coverBig,
            link: el.dataset.link,
        };
    }

    // ---- Audio Player ----
    function playTrack(track) {
        if (currentPlayingId === track.id && currentAudio) {
            togglePlayPause();
            return;
        }

        if (!track.preview) {
            showToast('Превью недоступно для этого трека');
            return;
        }

        if (currentAudio) {
            currentAudio.pause();
            currentAudio.removeEventListener('timeupdate', onTimeUpdate);
            currentAudio.removeEventListener('ended', onTrackEnded);
            currentAudio = null;
        }

        currentTrack = track;
        currentPlayingId = track.id;
        isAudioPlaying = false;

        currentAudio = new Audio(track.preview);
        currentAudio.addEventListener('timeupdate', onTimeUpdate);
        currentAudio.addEventListener('ended', onTrackEnded);
        currentAudio.addEventListener('error', () => {
            isAudioPlaying = false;
            updatePlayButtonUI(false);
            syncRowStates();
            showToast('Не удалось загрузить аудиопревью');
        });

        showPlayer(track);
        progressBar.style.width = '0%';
        playerTime.textContent = '0:00 / 0:30';

        currentAudio.play().then(() => {
            isAudioPlaying = true;
            updatePlayButtonUI(true);
            syncRowStates();
            haptic('impact', 'light');
        }).catch(() => {
            isAudioPlaying = false;
            updatePlayButtonUI(false);
            syncRowStates();
            showToast('Нажмите кнопку воспроизведения');
        });
    }

    function togglePlayPause() {
        if (!currentAudio) return;
        if (currentAudio.paused) {
            currentAudio.play().then(() => {
                isAudioPlaying = true;
                updatePlayButtonUI(true);
                syncRowStates();
            }).catch(() => showToast('Не удалось воспроизвести'));
        } else {
            currentAudio.pause();
            isAudioPlaying = false;
            updatePlayButtonUI(false);
            syncRowStates();
        }
        haptic('impact', 'light');
    }

    function onTimeUpdate() {
        if (!currentAudio || !currentAudio.duration) return;
        const cur = currentAudio.currentTime;
        const dur = currentAudio.duration;
        const pct = Math.min(100, Math.max(0, (cur / dur) * 100));
        progressBar.style.width = `${pct}%`;
        playerTime.textContent = `${formatDuration(Math.floor(cur))} / ${formatDuration(Math.round(dur))}`;
        progressContainer.setAttribute('aria-valuenow', String(Math.floor(cur)));
    }

    function onTrackEnded() {
        isAudioPlaying = false;
        progressBar.style.width = '0%';
        playerTime.textContent = '0:00 / 0:30';
        updatePlayButtonUI(false);
        syncRowStates();
    }

    function updatePlayButtonUI(playing) {
        btnPlayPause.querySelector('.icon-play').classList.toggle('hidden', playing);
        btnPlayPause.querySelector('.icon-pause').classList.toggle('hidden', !playing);
    }

    function showPlayer(track) {
        playerCover.src = track.cover || FALLBACK_ART;
        playerCover.onerror = () => { playerCover.src = FALLBACK_ART; };
        playerTitle.textContent = track.title;
        playerArtist.textContent = track.artist;

        player.classList.remove('hidden');
        mainEl.classList.add('player-visible');
        requestAnimationFrame(() => player.classList.add('visible'));
    }

    function syncRowStates() {
        resultsList.querySelectorAll('.track-row').forEach((row) => {
            const isActive = row.dataset.id === currentPlayingId;
            const isPlaying = isActive && isAudioPlaying;
            row.classList.toggle('is-active', isActive);
            row.classList.toggle('is-playing', isPlaying);

            const overlay = row.querySelector('.track-art-overlay');
            if (overlay) {
                overlay.innerHTML = isActive ? meterMarkup() : playIconMarkup();
            }
        });
    }

    btnPlayPause.addEventListener('click', togglePlayPause);
    btnSend.addEventListener('click', () => {
        if (currentTrack) sendTrackToChat(currentTrack);
    });
    btnShare.addEventListener('click', () => {
        if (currentTrack) shareTrackToAnyChat(currentTrack);
    });

    progressContainer.addEventListener('click', (e) => {
        if (!currentAudio || !currentAudio.duration) return;
        const rect = progressContainer.getBoundingClientRect();
        const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
        currentAudio.currentTime = ratio * currentAudio.duration;
    });

    // ---- Send & Share ----
    function sendTrackToChat(track) {
        if (!tg) {
            copyLinkFallback(track, 'Откройте в Telegram (ссылка скопирована)');
            return;
        }

        const payload = JSON.stringify({
            type: 'track',
            id: track.id,
            title: track.title,
            artist: track.artist,
            album: track.album || '',
            cover: track.coverBig || track.cover,
            link: track.link,
            preview: track.preview,
        });

        try {
            // tg.sendData only fires when opened via ReplyKeyboardMarkup (initData is empty).
            if (!tg.initData && tg.platform && tg.platform !== 'unknown') {
                tg.sendData(payload);
                haptic('notification', 'success');
                return;
            }

            if (track.id && botUsername) {
                haptic('notification', 'success');
                tg.openTelegramLink(
                    `https://t.me/${encodeURIComponent(botUsername)}?start=track_${encodeURIComponent(track.id)}`
                );
                return;
            }
        } catch (err) {
            console.error('sendTrackToChat error:', err);
        }

        copyLinkFallback(track, 'Ссылка на трек скопирована');
    }

    function shareTrackToAnyChat(track) {
        const shareQuery = `${track.artist} ${track.title}`.trim();

        if (tg && supportsInline && typeof tg.switchInlineQuery === 'function') {
            try {
                tg.switchInlineQuery(shareQuery, ['users', 'groups', 'channels']);
                haptic('impact', 'light');
                return;
            } catch (_) { /* fall back to t.me/share */ }
        }

        const targetUrl = track.link || `https://t.me/${encodeURIComponent(botUsername)}?start=track_${encodeURIComponent(track.id)}`;
        const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(targetUrl)}&text=${encodeURIComponent(`${track.artist} — ${track.title}`)}`;

        if (tg && typeof tg.openTelegramLink === 'function') {
            tg.openTelegramLink(shareUrl);
            haptic('impact', 'light');
            return;
        }

        copyLinkFallback(track, 'Ссылка скопирована');
    }

    function copyLinkFallback(track, successMsg) {
        if (track.link && navigator.clipboard) {
            navigator.clipboard.writeText(track.link)
                .then(() => showToast(successMsg))
                .catch(() => showToast('Не удалось скопировать ссылку'));
        } else {
            showToast('Откройте в Telegram');
        }
    }

    // ---- State & Helpers ----
    function showState(name) {
        const map = {
            loading: stateLoading,
            results: stateResults,
            empty: stateEmpty,
            error: stateError,
        };
        Object.entries(map).forEach(([key, el]) => {
            el.classList.toggle('hidden', key !== name);
        });
    }

    function haptic(type, style) {
        try {
            if (type === 'impact') tg?.HapticFeedback?.impactOccurred?.(style || 'light');
            else if (type === 'notification') tg?.HapticFeedback?.notificationOccurred?.(style || 'success');
        } catch (_) { /* ignore */ }
    }

    let toastTimer = null;
    function showToast(msg) {
        toastEl.textContent = msg;
        toastEl.classList.add('show');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2400);
    }

    function formatDuration(seconds) {
        if (!seconds || Number.isNaN(seconds)) return '0:00';
        const m = Math.floor(seconds / 60);
        const s = Math.floor(seconds % 60);
        return `${m}:${String(s).padStart(2, '0')}`;
    }

    function pluralizeWord(n, one, few, many) {
        const mod10 = n % 10;
        const mod100 = n % 100;
        if (mod10 === 1 && mod100 !== 11) return one;
        if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return few;
        return many;
    }

    function escapeHTML(str) {
        const div = document.createElement('div');
        div.textContent = str || '';
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    function playIconMarkup() {
        return `<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 5.5v13l11-6.5-11-6.5Z"/></svg>`;
    }

    function sendIconMarkup() {
        return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7Z"/></svg>`;
    }

    function meterMarkup() {
        return `<div class="signal-meter"><span class="signal-bar"></span><span class="signal-bar"></span><span class="signal-bar"></span></div>`;
    }

    // ---- Initial Load: Live Top Chart ----
    openChart();
})();
