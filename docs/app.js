/* ============================================
   Дима Билайн — Full-Track Music TMA Logic
   ============================================ */

(function () {
    'use strict';

    const tg = window.Telegram?.WebApp;
    const urlParams = new URLSearchParams(window.location.search);
    const botUsername = urlParams.get('bot') || 'dimaiblan_bot';
    const supportsInline = urlParams.get('inline') === '1';
    const gistId = urlParams.get('gist') || '22f0881682cc5086b7fc4efa9170a863';
    let apiBase = (urlParams.get('api') || '').replace(/\/+$/, '');

    if (tg) {
        tg.ready();
        tg.expand();
        try {
            tg.setHeaderColor?.('#09090b');
            tg.setBackgroundColor?.('#09090b');
        } catch (_) {}
    }

    const $ = (sel) => document.querySelector(sel);
    const brandBadge = $('#brand-badge');
    const modePill = $('#mode-pill');
    const modeLabel = $('#mode-label');
    const searchInput = $('#search-input');
    const clearBtn = $('#clear-btn');
    const filterStrip = $('#filter-strip');
    const mainEl = $('#main');

    const stateLoading = $('#state-loading');
    const loadingLabel = $('#loading-label');
    const stateResults = $('#state-results');
    const stateEmpty = $('#state-empty');
    const stateError = $('#state-error');
    const sectionTitle = $('#section-title');
    const resultsList = $('#results-list');
    const resultsCount = $('#results-count');
    const retryBtn = $('#retry-btn');
    const emptyResetBtn = $('#empty-reset-btn');

    const miniPlayer = $('#mini-player');
    const miniOpenTrigger = $('#mini-open-trigger');
    const miniCover = $('#mini-cover');
    const miniTitle = $('#mini-title');
    const miniArtist = $('#mini-artist');
    const miniPlayBtn = $('#mini-play-btn');
    const miniSendBtn = $('#mini-send-btn');
    const miniProgress = $('#mini-progress');

    const playerSheet = $('#player-sheet');
    const sheetContent = $('#sheet-content');
    const sheetCloseBtn = $('#sheet-close-btn');
    const sheetShareBtn = $('#sheet-share-btn');
    const sheetCover = $('#sheet-cover');
    const sheetTitle = $('#sheet-title');
    const sheetArtist = $('#sheet-artist');
    const sheetScrubber = $('#sheet-scrubber');
    const sheetProgress = $('#sheet-progress');
    const sheetThumb = $('#sheet-thumb');
    const sheetTimeCur = $('#sheet-time-cur');
    const sheetTimeDur = $('#sheet-time-dur');
    const sheetPrevBtn = $('#sheet-prev-btn');
    const sheetPlayBtn = $('#sheet-play-btn');
    const sheetNextBtn = $('#sheet-next-btn');
    const sheetSendBtn = $('#sheet-send-btn');
    const sheetSendLabel = $('#sheet-send-label');
    const toastEl = $('#toast');

    const FALLBACK_ART =
        "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect fill='%2318181b' width='64' height='64'/%3E%3Cpath d='M25 40V20l16-3v17' stroke='%23f5b800' stroke-width='2.4' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3Ccircle cx='21' cy='40' r='4' stroke='%23f5b800' stroke-width='2.4' fill='none'/%3E%3Ccircle cx='37' cy='36' r='4' stroke='%23f5b800' stroke-width='2.4' fill='none'/%3E%3C/svg%3E";

    const PRESET_QUERIES = {
        chart: { label: 'Топ Чарт РФ', fallbackQuery: 'хиты' },
        bilan: { label: 'Дима Билан', fallbackQuery: 'Дима Билан' },
        rap: { label: 'Русский рэп', fallbackQuery: 'MACAN' },
        phonk: { label: 'Фонк', fallbackQuery: 'phonk' },
        trap: { label: 'Трэп / Хип-хоп', fallbackQuery: 'trap' },
        electro: { label: 'Электроника', fallbackQuery: 'electronic house' },
        rock: { label: 'Альтернатива', fallbackQuery: 'rock' },
    };

    let backendOnline = Boolean(apiBase || gistId);
    let tracksCache = [];
    let currentIndex = -1;
    let currentTrack = null;
    let currentAudio = null;
    let isPlaying = false;
    let isBuffering = false;
    let searchTimer = null;
    let reqCounter = 0;
    let lastAction = { type: 'preset', preset: 'chart', label: 'Топ Чарт РФ' };

    function setModeUI(isFullBackend) {
        backendOnline = isFullBackend;
        modePill.classList.toggle('is-fallback', !isFullBackend);
        modeLabel.textContent = isFullBackend ? 'Full MP3' : 'Preview';
    }
    setModeUI(Boolean(apiBase));

    // ---- API & Tunnel Discovery ----
    async function refreshApiBaseFromGist() {
        if (!gistId) return '';
        try {
            const resp = await fetch(`https://api.github.com/gists/${encodeURIComponent(gistId)}`, {
                cache: 'no-store',
            });
            if (!resp.ok) return '';
            const gist = await resp.json();
            const raw = gist?.files?.['dimabilain-api.json']?.content;
            if (!raw) return '';
            const parsed = JSON.parse(raw);
            const nextUrl = (parsed?.api || '').replace(/\/+$/, '');
            if (nextUrl) {
                apiBase = nextUrl;
                setModeUI(true);
            }
            return nextUrl;
        } catch (_) {
            return '';
        }
    }

    async function apiFetchJson(path, allowRefresh = true) {
        if (!apiBase && gistId) {
            await refreshApiBaseFromGist();
        }
        if (!apiBase) throw new Error('no_api');

        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 14000);
        try {
            const resp = await fetch(`${apiBase}${path}`, { signal: ctrl.signal });
            if (!resp.ok) throw new Error(`http_${resp.status}`);
            setModeUI(true);
            return await resp.json();
        } catch (err) {
            if (allowRefresh && gistId) {
                const prev = apiBase;
                const next = await refreshApiBaseFromGist();
                if (next && next !== prev) {
                    return await apiFetchJson(path, false);
                }
            }
            throw err;
        } finally {
            clearTimeout(timer);
        }
    }

    function deezerJSONP(endpoint) {
        return new Promise((resolve, reject) => {
            const cb = '_dz_' + Date.now() + '_' + Math.random().toString(36).slice(2, 7);
            const script = document.createElement('script');
            const timer = setTimeout(() => { cleanup(); reject(new Error('timeout')); }, 10000);
            function cleanup() {
                clearTimeout(timer);
                delete window[cb];
                script.parentNode?.removeChild(script);
            }
            window[cb] = (data) => { cleanup(); resolve(data); };
            const sep = endpoint.includes('?') ? '&' : '?';
            script.src = `https://api.deezer.com${endpoint}${sep}output=jsonp&callback=${cb}`;
            script.onerror = () => { cleanup(); reject(new Error('network')); };
            document.head.appendChild(script);
        });
    }

    async function fallbackCatalog(type, queryOrPreset) {
        const endpoint = type === 'preset' && queryOrPreset === 'chart'
            ? '/chart/0/tracks?limit=25'
            : `/search?q=${encodeURIComponent(PRESET_QUERIES[queryOrPreset]?.fallbackQuery || queryOrPreset)}&limit=25`;

        const payload = await deezerJSONP(endpoint);
        return (payload?.data || []).map((t) => ({
            id: '',
            query: `${t.artist?.name || ''} - ${t.title || ''}`.trim(),
            title: t.title || 'Без названия',
            artist: t.artist?.name || 'Неизвестный артист',
            album: t.album?.title || '',
            duration: Number(t.duration || 0),
            durationText: formatDuration(t.duration),
            cover: t.album?.cover_big || t.album?.cover_medium || '',
            preview: t.preview || '',
            link: t.link || '',
            source: 'deezer',
        }));
    }

    async function loadTracks(action) {
        const id = ++reqCounter;
        lastAction = action;
        loadingLabel.textContent = action.type === 'search' ? `Ищем «${action.query}»...` : `Загружаем ${action.label}...`;
        showState('loading');

        try {
            let tracks = [];
            let label = action.label || 'Результаты';

            if (backendOnline || apiBase || gistId) {
                try {
                    const data = action.type === 'preset'
                        ? await apiFetchJson(`/api/chart?preset=${encodeURIComponent(action.preset)}`)
                        : await apiFetchJson(`/api/search?q=${encodeURIComponent(action.query)}`);
                    tracks = data.tracks || [];
                    if (data.label) label = data.label;
                } catch (err) {
                    console.warn('Backend unavailable, switching to fallback:', err);
                    setModeUI(false);
                    tracks = await fallbackCatalog(action.type, action.type === 'preset' ? action.preset : action.query);
                }
            } else {
                tracks = await fallbackCatalog(action.type, action.type === 'preset' ? action.preset : action.query);
            }

            if (id !== reqCounter) return;
            if (!tracks.length) {
                showState('empty');
                return;
            }

            tracksCache = tracks;
            sectionTitle.textContent = label;
            renderTracks(tracks);
            showState('results');
        } catch (err) {
            if (id !== reqCounter) return;
            console.error(err);
            showState('error');
        }
    }

    // ---- Search & Preset Chips ----
    function setActiveChip(target) {
        filterStrip.querySelectorAll('.filter-chip').forEach((c) => {
            c.classList.toggle('is-active', c === target);
        });
    }

    function openPreset(presetKey) {
        const chip = filterStrip.querySelector(`[data-preset="${presetKey}"]`);
        setActiveChip(chip);
        const info = PRESET_QUERIES[presetKey] || PRESET_QUERIES.chart;
        loadTracks({ type: 'preset', preset: presetKey, label: info.label });
    }

    searchInput.addEventListener('input', (e) => {
        const q = e.target.value.trim();
        clearBtn.classList.toggle('hidden', !q);
        clearTimeout(searchTimer);

        if (!q) {
            openPreset('chart');
            return;
        }
        setActiveChip(null);
        searchTimer = setTimeout(() => {
            loadTracks({ type: 'search', query: q, label: `Поиск: ${q}` });
        }, 420);
    });

    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            clearTimeout(searchTimer);
            const q = searchInput.value.trim();
            if (q) {
                setActiveChip(null);
                loadTracks({ type: 'search', query: q, label: `Поиск: ${q}` });
            }
            searchInput.blur();
        }
    });

    clearBtn.addEventListener('click', () => {
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        openPreset('chart');
        searchInput.focus();
        haptic('impact', 'light');
    });

    filterStrip.addEventListener('click', (e) => {
        const chip = e.target.closest('.filter-chip');
        if (!chip) return;
        haptic('impact', 'light');
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        openPreset(chip.dataset.preset);
    });

    retryBtn.addEventListener('click', () => loadTracks(lastAction));
    emptyResetBtn.addEventListener('click', () => {
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        openPreset('chart');
    });

    // ---- Render Track Cards ----
    function isSameTrack(a, b) {
        if (!a || !b) return false;
        if (a.id && b.id) return a.id === b.id;
        return a.title === b.title && a.artist === b.artist;
    }

    function renderTracks(tracks) {
        resultsCount.textContent = `${tracks.length} ${pluralize(tracks.length, 'трек', 'трека', 'треков')}`;
        resultsList.innerHTML = tracks.map((t, idx) => {
            const active = isSameTrack(t, currentTrack);
            const playing = active && isPlaying;
            const sub = t.album && t.album !== t.title ? `${t.artist} · ${t.album}` : t.artist;
            const dur = t.durationText || (t.duration ? formatDuration(t.duration) : '');
            const delay = idx < 10 ? idx * 32 : 0;

            return `
                <div class="track-row ${active ? 'is-active' : ''} ${playing ? 'is-playing' : ''}" data-index="${idx}" style="animation-delay:${delay}ms" role="listitem">
                    <div class="track-art-wrap">
                        <img class="track-art" src="${escapeAttr(t.cover || FALLBACK_ART)}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${FALLBACK_ART}'">
                        <div class="track-art-overlay" aria-hidden="true">
                            ${active ? eqHTML() : playSvg(16)}
                        </div>
                    </div>
                    <div class="track-meta">
                        <div class="track-title">${escapeHTML(t.title)}</div>
                        <div class="track-sub">${escapeHTML(sub)}</div>
                    </div>
                    <div class="track-dur">${escapeHTML(dur)}</div>
                    <button class="track-send" type="button" data-action="send" aria-label="Отправить MP3 в чат">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7Z"/></svg>
                    </button>
                </div>
            `;
        }).join('');
    }

    resultsList.addEventListener('click', (e) => {
        const row = e.target.closest('.track-row');
        if (!row) return;
        const idx = Number(row.dataset.index);
        const track = tracksCache[idx];
        if (!track) return;

        if (e.target.closest('[data-action="send"]')) {
            e.stopPropagation();
            sendTrackToChat(track, e.target.closest('.track-send'));
            return;
        }
        playTrackAt(idx);
    });

    // ---- Dynamic Ambient Color Extraction ----
    function updateAmbientFromCover(coverUrl) {
        const root = document.documentElement;
        if (!coverUrl) {
            root.style.setProperty('--ambient-1', 'rgba(245, 184, 0, 0.2)');
            root.style.setProperty('--ambient-2', 'rgba(99, 102, 241, 0.16)');
            return;
        }
        const img = new Image();
        img.crossOrigin = 'anonymous';
        img.onload = () => {
            try {
                const canvas = document.createElement('canvas');
                canvas.width = 16;
                canvas.height = 16;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(img, 0, 0, 16, 16);
                const data = ctx.getImageData(0, 0, 16, 16).data;
                let r = 0, g = 0, b = 0, count = 0;
                for (let i = 0; i < data.length; i += 4) {
                    const br = data[i] + data[i + 1] + data[i + 2];
                    if (br > 70 && br < 700) {
                        r += data[i]; g += data[i + 1]; b += data[i + 2]; count++;
                    }
                }
                if (count > 0) {
                    r = Math.round(r / count);
                    g = Math.round(g / count);
                    b = Math.round(b / count);
                    root.style.setProperty('--ambient-1', `rgba(${r}, ${g}, ${b}, 0.34)`);
                    root.style.setProperty('--ambient-2', `rgba(${Math.min(255, r + 40)}, ${Math.max(40, g - 20)}, ${Math.min(255, b + 50)}, 0.22)`);
                }
            } catch (_) {
                /* CORS canvas blocked -> keep curated glow */
            }
        };
        img.src = coverUrl;
    }

    // ---- Audio Playback ----
    function resolveAudioSrc(track) {
        if (backendOnline && apiBase) {
            const params = new URLSearchParams();
            if (track.id) params.set('id', track.id);
            params.set('q', track.query || `${track.artist} - ${track.title}`);
            return `${apiBase}/api/stream?${params.toString()}`;
        }
        return track.preview || '';
    }

    function playTrackAt(idx) {
        const track = tracksCache[idx];
        if (!track) return;

        if (isSameTrack(track, currentTrack) && currentAudio) {
            togglePlayPause();
            return;
        }

        const audioSrc = resolveAudioSrc(track);
        if (!audioSrc) {
            showToast('Подключи бота, чтобы слушать полные треки');
            return;
        }

        if (currentAudio) {
            currentAudio.pause();
            currentAudio.src = '';
            currentAudio = null;
        }

        currentIndex = idx;
        currentTrack = track;
        isPlaying = false;
        isBuffering = true;

        updatePlayerMeta(track);
        showMiniPlayer();
        syncPlayingUI();
        updateAmbientFromCover(track.cover);

        const audio = new Audio();
        audio.preload = 'auto';
        audio.src = audioSrc;
        currentAudio = audio;

        audio.addEventListener('canplay', () => {
            if (currentAudio !== audio) return;
            isBuffering = false;
            syncPlayingUI();
        });

        audio.addEventListener('waiting', () => {
            if (currentAudio !== audio) return;
            isBuffering = true;
            syncPlayingUI();
        });

        audio.addEventListener('playing', () => {
            if (currentAudio !== audio) return;
            isBuffering = false;
            isPlaying = true;
            syncPlayingUI();
        });

        audio.addEventListener('pause', () => {
            if (currentAudio !== audio) return;
            isPlaying = false;
            syncPlayingUI();
        });

        audio.addEventListener('timeupdate', updateProgressUI);

        audio.addEventListener('ended', () => {
            if (currentAudio !== audio) return;
            if (currentIndex + 1 < tracksCache.length) {
                playTrackAt(currentIndex + 1);
            } else {
                isPlaying = false;
                syncPlayingUI();
            }
        });

        let retriedTunnel = false;
        audio.addEventListener('error', async () => {
            if (currentAudio !== audio) return;
            if (!retriedTunnel && backendOnline && gistId) {
                retriedTunnel = true;
                const resumeAt = audio.currentTime || 0;
                const prevBase = apiBase;
                const nextBase = await refreshApiBaseFromGist();
                if (currentAudio !== audio) return;
                if (nextBase && nextBase !== prevBase) {
                    audio.src = resolveAudioSrc(track);
                    audio.addEventListener('loadedmetadata', () => {
                        if (resumeAt > 1 && Number.isFinite(audio.duration) && resumeAt < audio.duration) {
                            audio.currentTime = resumeAt;
                        }
                    }, { once: true });
                    audio.play().catch(() => {});
                    return;
                }
            }
            isBuffering = false;
            isPlaying = false;
            syncPlayingUI();
            showToast('Не удалось загрузить аудиопоток');
        });

        audio.play().then(() => {
            haptic('impact', 'light');
        }).catch(() => {
            isBuffering = false;
            isPlaying = false;
            syncPlayingUI();
        });
    }

    function togglePlayPause() {
        if (!currentAudio) return;
        haptic('impact', 'light');
        if (currentAudio.paused) {
            currentAudio.play().catch(() => showToast('Нажми ещё раз для старта'));
        } else {
            currentAudio.pause();
        }
    }

    function updatePlayerMeta(track) {
        const art = track.cover || FALLBACK_ART;
        miniCover.src = art;
        miniCover.onerror = () => { miniCover.src = FALLBACK_ART; };
        sheetCover.src = art;
        sheetCover.onerror = () => { sheetCover.src = FALLBACK_ART; };

        miniTitle.textContent = track.title;
        miniArtist.textContent = track.artist;
        sheetTitle.textContent = track.title;
        sheetArtist.textContent = track.artist;

        miniProgress.style.width = '0%';
        sheetProgress.style.width = '0%';
        sheetThumb.style.left = '0%';
        sheetTimeCur.textContent = '0:00';
        sheetTimeDur.textContent = track.duration ? formatDuration(track.duration) : '0:00';

        sheetSendBtn.classList.remove('is-done');
        sheetSendLabel.textContent = backendOnline ? 'Отправить полный MP3 в чат' : 'Отправить в чат';
    }

    function updateProgressUI() {
        if (!currentAudio) return;
        const cur = currentAudio.currentTime || 0;
        const dur = (Number.isFinite(currentAudio.duration) && currentAudio.duration > 0)
            ? currentAudio.duration
            : (currentTrack?.duration || 0);

        sheetTimeCur.textContent = formatDuration(Math.floor(cur));
        if (dur > 0) {
            sheetTimeDur.textContent = formatDuration(Math.floor(dur));
            const pct = Math.min(100, Math.max(0, (cur / dur) * 100));
            miniProgress.style.width = `${pct}%`;
            sheetProgress.style.width = `${pct}%`;
            sheetThumb.style.left = `${pct}%`;
            sheetScrubber.setAttribute('aria-valuenow', String(Math.round(pct)));
        }
    }

    function updatePlayBtnState(btn) {
        btn.querySelector('.icon-play').classList.toggle('hidden', isPlaying || isBuffering);
        btn.querySelector('.icon-pause').classList.toggle('hidden', !isPlaying || isBuffering);
        btn.querySelector('.btn-spinner').classList.toggle('hidden', !isBuffering);
    }

    function syncPlayingUI() {
        updatePlayBtnState(miniPlayBtn);
        updatePlayBtnState(sheetPlayBtn);
        brandBadge.classList.toggle('is-live', isPlaying);
        playerSheet.classList.toggle('is-playing', isPlaying);

        resultsList.querySelectorAll('.track-row').forEach((row) => {
            const t = tracksCache[Number(row.dataset.index)];
            const active = isSameTrack(t, currentTrack);
            const playing = active && isPlaying;
            row.classList.toggle('is-active', active);
            row.classList.toggle('is-playing', playing);
            const overlay = row.querySelector('.track-art-overlay');
            if (overlay) {
                overlay.innerHTML = active ? eqHTML() : playSvg(16);
            }
        });
    }

    function showMiniPlayer() {
        miniPlayer.classList.remove('hidden');
        mainEl.classList.add('has-player');
        requestAnimationFrame(() => miniPlayer.classList.add('visible'));
    }

    // ---- Expandable Fullscreen Sheet + Drag Gesture ----
    function openSheet() {
        if (!currentTrack) return;
        playerSheet.classList.remove('hidden');
        playerSheet.setAttribute('aria-hidden', 'false');
        requestAnimationFrame(() => playerSheet.classList.add('is-open'));
        haptic('impact', 'light');
    }

    function closeSheet() {
        playerSheet.classList.remove('is-open');
        playerSheet.setAttribute('aria-hidden', 'true');
        sheetContent.style.transform = '';
        setTimeout(() => {
            if (!playerSheet.classList.contains('is-open')) {
                playerSheet.classList.add('hidden');
            }
        }, 420);
    }

    miniOpenTrigger.addEventListener('click', (e) => {
        if (e.target.closest('button')) return;
        openSheet();
    });
    sheetCloseBtn.addEventListener('click', closeSheet);

    let dragStartY = 0;
    let dragDelta = 0;
    sheetContent.addEventListener('touchstart', (e) => {
        if (e.target.closest('#sheet-scrubber')) return;
        dragStartY = e.touches[0].clientY;
        dragDelta = 0;
    }, { passive: true });

    sheetContent.addEventListener('touchmove', (e) => {
        if (!dragStartY) return;
        const diff = e.touches[0].clientY - dragStartY;
        if (diff > 0) {
            dragDelta = diff;
            sheetContent.style.transition = 'none';
            sheetContent.style.transform = `translateY(${diff * 0.8}px)`;
        }
    }, { passive: true });

    sheetContent.addEventListener('touchend', () => {
        sheetContent.style.transition = '';
        if (dragDelta > 110) {
            closeSheet();
        } else {
            sheetContent.style.transform = '';
        }
        dragStartY = 0;
        dragDelta = 0;
    });

    // Scrubber seek
    function seekAtClientX(clientX) {
        if (!currentAudio) return;
        const dur = (Number.isFinite(currentAudio.duration) && currentAudio.duration > 0)
            ? currentAudio.duration
            : (currentTrack?.duration || 0);
        if (!dur) return;
        const rect = sheetScrubber.getBoundingClientRect();
        const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
        currentAudio.currentTime = ratio * dur;
        updateProgressUI();
    }

    let isDraggingScrubber = false;
    sheetScrubber.addEventListener('pointerdown', (e) => {
        isDraggingScrubber = true;
        sheetScrubber.setPointerCapture?.(e.pointerId);
        seekAtClientX(e.clientX);
    });
    sheetScrubber.addEventListener('pointermove', (e) => {
        if (isDraggingScrubber) seekAtClientX(e.clientX);
    });
    sheetScrubber.addEventListener('pointerup', () => { isDraggingScrubber = false; });
    sheetScrubber.addEventListener('pointercancel', () => { isDraggingScrubber = false; });

    miniPlayBtn.addEventListener('click', togglePlayPause);
    sheetPlayBtn.addEventListener('click', togglePlayPause);
    sheetPrevBtn.addEventListener('click', () => {
        if (tracksCache.length) {
            playTrackAt((currentIndex - 1 + tracksCache.length) % tracksCache.length);
        }
    });
    sheetNextBtn.addEventListener('click', () => {
        if (tracksCache.length) {
            playTrackAt((currentIndex + 1) % tracksCache.length);
        }
    });

    miniSendBtn.addEventListener('click', () => {
        if (currentTrack) sendTrackToChat(currentTrack, miniSendBtn);
    });
    sheetSendBtn.addEventListener('click', () => {
        if (currentTrack) sendTrackToChat(currentTrack, sheetSendBtn, true);
    });
    sheetShareBtn.addEventListener('click', () => {
        if (currentTrack) shareTrack(currentTrack);
    });

    // ---- Send Full MP3 to Chat & Share ----
    async function sendTrackToChat(track, triggerBtn, isSheetCta = false) {
        if (!tg) {
            showToast('Открой Mini App внутри Telegram');
            return;
        }

        const payloadObj = {
            type: 'track',
            id: track.id || '',
            query: track.query || `${track.artist} - ${track.title}`,
            title: track.title,
            artist: track.artist,
            album: track.album || '',
            cover: track.cover || '',
            duration: track.duration || 0,
        };

        // 1. ReplyKeyboard launch: tg.sendData closes TMA & bot receives web_app_data
        if (!tg.initData && tg.platform && tg.platform !== 'unknown') {
            try {
                tg.sendData(JSON.stringify(payloadObj));
                haptic('notification', 'success');
                return;
            } catch (err) {
                console.error(err);
            }
        }

        // 2. MenuButton / InlineButton launch with live backend: send MP3 directly in background!
        if (backendOnline && apiBase && tg.initData) {
            const prevHtml = triggerBtn ? triggerBtn.innerHTML : '';
            if (isSheetCta) {
                sheetSendLabel.textContent = 'Отправляю полный MP3...';
            } else if (triggerBtn) {
                triggerBtn.innerHTML = `<span class="btn-spinner"></span>`;
            }

            try {
                const resp = await fetch(`${apiBase}/api/send`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ initData: tg.initData, ...payloadObj }),
                });
                const data = await resp.json();
                if (data.ok) {
                    haptic('notification', 'success');
                    showToast('Полный MP3 отправлен в чат');
                    if (isSheetCta) {
                        sheetSendBtn.classList.add('is-done');
                        sheetSendLabel.textContent = 'Отправлено в чат!';
                    }
                    return;
                }
            } catch (err) {
                console.warn('Direct /api/send failed, falling back to deep link:', err);
            } finally {
                if (!isSheetCta && triggerBtn) {
                    triggerBtn.innerHTML = prevHtml;
                }
            }
        }

        // 3. Fallback: deep-link when track.id exists
        if (track.id && botUsername) {
            haptic('notification', 'success');
            tg.openTelegramLink(`https://t.me/${encodeURIComponent(botUsername)}?start=vid_${encodeURIComponent(track.id)}`);
            return;
        }

        showToast('Открой Mini App через /start в боте');
    }

    function shareTrack(track) {
        const text = `${track.artist} — ${track.title}`;
        if (tg && supportsInline && typeof tg.switchInlineQuery === 'function') {
            try {
                tg.switchInlineQuery(text, ['users', 'groups', 'channels']);
                return;
            } catch (_) {}
        }
        const url = track.link || (track.id ? `https://t.me/${encodeURIComponent(botUsername)}?start=vid_${encodeURIComponent(track.id)}` : `https://t.me/${encodeURIComponent(botUsername)}`);
        const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
        if (tg?.openTelegramLink) {
            tg.openTelegramLink(shareUrl);
        } else {
            navigator.clipboard?.writeText(`${text} ${url}`);
            showToast('Ссылка скопирована');
        }
    }

    // ---- Helpers ----
    function showState(name) {
        const map = { loading: stateLoading, results: stateResults, empty: stateEmpty, error: stateError };
        Object.entries(map).forEach(([k, el]) => el.classList.toggle('hidden', k !== name));
    }

    function haptic(type, style) {
        try {
            if (type === 'impact') tg?.HapticFeedback?.impactOccurred?.(style || 'light');
            else if (type === 'notification') tg?.HapticFeedback?.notificationOccurred?.(style || 'success');
        } catch (_) {}
    }

    let toastTimer = null;
    function showToast(msg) {
        toastEl.textContent = msg;
        toastEl.classList.add('show');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => toastEl.classList.remove('show'), 2500);
    }

    function formatDuration(sec) {
        if (!sec || Number.isNaN(sec)) return '0:00';
        const s = Math.floor(sec);
        const m = Math.floor(s / 60);
        const rem = s % 60;
        return `${m}:${String(rem).padStart(2, '0')}`;
    }

    function pluralize(n, one, few, many) {
        const m10 = n % 10;
        const m100 = n % 100;
        if (m10 === 1 && m100 !== 11) return one;
        if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
        return many;
    }

    function escapeHTML(str) {
        const div = document.createElement('div');
        div.textContent = str || '';
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return String(str || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function playSvg(size = 16) {
        return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="currentColor"><path d="M7.5 5.2v13.6a1 1 0 0 0 1.52.85l10.6-6.8a1 1 0 0 0 0-1.7L9.02 4.35A1 1 0 0 0 7.5 5.2Z"/></svg>`;
    }

    function eqHTML() {
        return `<div class="eq-bars"><span></span><span></span><span></span><span></span></div>`;
    }

    // Boot
    openPreset('chart');
})();
