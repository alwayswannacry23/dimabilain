/* ============================================
   MUSIC SEARCH TMA — Application Logic
   ============================================ */

(function () {
    'use strict';

    // ---- Telegram WebApp Init ----
    const tg = window.Telegram?.WebApp;
    if (tg) {
        tg.ready();
        tg.expand();
        tg.enableClosingConfirmation();

        // Apply Telegram theme
        const tp = tg.themeParams;
        if (tp) {
            const root = document.documentElement;
            if (tp.bg_color) root.style.setProperty('--bg-primary', tp.bg_color);
            if (tp.secondary_bg_color) root.style.setProperty('--bg-secondary', tp.secondary_bg_color);
            if (tp.text_color) root.style.setProperty('--text-primary', tp.text_color);
            if (tp.hint_color) root.style.setProperty('--text-secondary', tp.hint_color);
            if (tp.button_color) {
                root.style.setProperty('--accent', tp.button_color);
                root.style.setProperty('--accent-gradient', `linear-gradient(135deg, ${tp.button_color}, ${tp.button_color})`);
            }

            // Detect light theme
            if (tg.colorScheme === 'light') {
                document.body.classList.add('tg-light');
            }
        }
    }

    // ---- DOM Elements ----
    const $ = (sel) => document.querySelector(sel);
    const searchInput = $('#search-input');
    const clearBtn = $('#clear-btn');
    const stateWelcome = $('#state-welcome');
    const stateLoading = $('#state-loading');
    const stateResults = $('#state-results');
    const stateEmpty = $('#state-empty');
    const stateError = $('#state-error');
    const resultsList = $('#results-list');
    const resultsCount = $('#results-count');
    const retryBtn = $('#retry-btn');
    const player = $('#player');
    const playerCover = $('#player-cover');
    const playerTitle = $('#player-title');
    const playerArtist = $('#player-artist');
    const progressBar = $('#progress-bar');
    const progressContainer = $('#progress-container');
    const btnPlayPause = $('#btn-play-pause');
    const btnSend = $('#btn-send');
    const mainEl = $('#main');

    // ---- State ----
    let currentAudio = null;
    let currentTrackData = null;
    let currentPlayingId = null;
    let searchTimeout = null;
    let lastQuery = '';

    // ---- Search ----
    searchInput.addEventListener('input', (e) => {
        const query = e.target.value.trim();
        clearBtn.classList.toggle('hidden', !query);

        clearTimeout(searchTimeout);

        if (!query) {
            showState('welcome');
            lastQuery = '';
            return;
        }

        searchTimeout = setTimeout(() => {
            if (query !== lastQuery) {
                lastQuery = query;
                performSearch(query);
            }
        }, 400);
    });

    clearBtn.addEventListener('click', () => {
        searchInput.value = '';
        clearBtn.classList.add('hidden');
        searchInput.focus();
        showState('welcome');
        lastQuery = '';
        haptic('impact', 'light');
    });

    // Quick tags
    document.querySelectorAll('.quick-tag').forEach(tag => {
        tag.addEventListener('click', () => {
            const query = tag.dataset.query;
            searchInput.value = query;
            clearBtn.classList.remove('hidden');
            lastQuery = query;
            performSearch(query);
            haptic('impact', 'medium');
        });
    });

    // Retry
    retryBtn?.addEventListener('click', () => {
        if (lastQuery) performSearch(lastQuery);
    });

    // ---- Deezer API via JSONP ----
    function searchDeezer(query) {
        return new Promise((resolve, reject) => {
            const cbName = '_dz_' + Date.now() + '_' + Math.random().toString(36).substr(2, 6);

            const timeout = setTimeout(() => {
                cleanup();
                reject(new Error('timeout'));
            }, 12000);

            function cleanup() {
                clearTimeout(timeout);
                delete window[cbName];
                if (script.parentNode) script.parentNode.removeChild(script);
            }

            window[cbName] = (data) => {
                cleanup();
                resolve(data);
            };

            const script = document.createElement('script');
            script.src = `https://api.deezer.com/search?q=${encodeURIComponent(query)}&output=jsonp&callback=${cbName}&limit=30`;
            script.onerror = () => {
                cleanup();
                reject(new Error('network'));
            };
            document.head.appendChild(script);
        });
    }

    async function performSearch(query) {
        showState('loading');

        try {
            const data = await searchDeezer(query);
            const tracks = data?.data || [];

            if (tracks.length === 0) {
                showState('empty');
                return;
            }

            renderResults(tracks);
            showState('results');
        } catch (err) {
            console.error('Search error:', err);
            showState('error');
        }
    }

    // ---- Render ----
    function renderResults(tracks) {
        resultsCount.textContent = `${tracks.length} ${pluralize(tracks.length, 'трек', 'трека', 'треков')}`;

        resultsList.innerHTML = tracks.map((track, i) => {
            const duration = formatDuration(track.duration);
            const isPlaying = currentPlayingId === track.id;
            const coverUrl = track.album?.cover_medium || track.album?.cover || '';

            return `
                <div class="track-item ${isPlaying ? 'playing' : ''}" 
                     data-id="${track.id}" 
                     data-preview="${track.preview || ''}"
                     data-title="${escapeAttr(track.title)}"
                     data-artist="${escapeAttr(track.artist?.name || '')}"
                     data-cover="${escapeAttr(coverUrl)}"
                     data-cover-big="${escapeAttr(track.album?.cover_xl || track.album?.cover_big || coverUrl)}"
                     data-link="${escapeAttr(track.link || '')}"
                     data-album="${escapeAttr(track.album?.title || '')}"
                     style="animation-delay: ${Math.min(i * 0.04, 0.5)}s">
                    <div class="track-cover-wrapper">
                        <img class="track-cover" src="${coverUrl}" alt="" loading="lazy" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 56 56%22><rect fill=%22%2316161f%22 width=%2256%22 height=%2256%22/><text x=%2228%22 y=%2232%22 text-anchor=%22middle%22 font-size=%2220%22>🎵</text></svg>'">
                        <div class="track-cover-play">
                            ${isPlaying ? eqHTML() : playSVG()}
                        </div>
                    </div>
                    <div class="track-info">
                        <div class="track-title">${escapeHTML(track.title)}</div>
                        <div class="track-artist">${escapeHTML(track.artist?.name || 'Unknown')}</div>
                        <div class="track-duration">${duration}</div>
                    </div>
                    <button class="track-action" data-action="send" aria-label="Отправить">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                            <path d="M22 2L11 13" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
                            <path d="M22 2L15 22l-4-9-9-4L22 2z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                        </svg>
                    </button>
                </div>`;
        }).join('');

        // Event delegation
        resultsList.onclick = (e) => {
            const sendBtn = e.target.closest('[data-action="send"]');
            const trackEl = e.target.closest('.track-item');
            if (!trackEl) return;

            const trackData = extractTrackData(trackEl);

            if (sendBtn) {
                e.stopPropagation();
                sendTrackToChat(trackData);
                return;
            }

            if (trackData.preview) {
                playTrack(trackData);
            }
        };
    }

    function extractTrackData(el) {
        return {
            id: el.dataset.id,
            preview: el.dataset.preview,
            title: el.dataset.title,
            artist: el.dataset.artist,
            cover: el.dataset.cover,
            coverBig: el.dataset.coverBig,
            link: el.dataset.link,
            album: el.dataset.album,
        };
    }

    // ---- Audio Player ----
    function playTrack(track) {
        // If same track — toggle
        if (currentPlayingId === track.id && currentAudio) {
            if (currentAudio.paused) {
                currentAudio.play();
                setPlayingState(true);
            } else {
                currentAudio.pause();
                setPlayingState(false);
            }
            return;
        }

        // Stop previous
        if (currentAudio) {
            currentAudio.pause();
            currentAudio.removeEventListener('timeupdate', onTimeUpdate);
            currentAudio.removeEventListener('ended', onTrackEnd);
            currentAudio = null;
        }

        if (!track.preview) {
            showToast('Превью недоступно');
            return;
        }

        currentTrackData = track;
        currentPlayingId = track.id;
        currentAudio = new Audio(track.preview);
        currentAudio.volume = 1;

        currentAudio.addEventListener('timeupdate', onTimeUpdate);
        currentAudio.addEventListener('ended', onTrackEnd);
        currentAudio.addEventListener('error', () => {
            showToast('Ошибка воспроизведения');
            hidePlayer();
        });

        currentAudio.play().then(() => {
            showPlayer(track);
            setPlayingState(true);
            updateTrackHighlight(track.id);
            haptic('impact', 'light');
        }).catch(() => {
            showToast('Не удалось воспроизвести');
        });
    }

    function onTimeUpdate() {
        if (!currentAudio || !currentAudio.duration) return;
        const progress = (currentAudio.currentTime / currentAudio.duration) * 100;
        progressBar.style.width = progress + '%';
    }

    function onTrackEnd() {
        setPlayingState(false);
        progressBar.style.width = '0%';
        currentPlayingId = null;
        updateTrackHighlight(null);
    }

    function setPlayingState(playing) {
        const iconPlay = btnPlayPause.querySelector('.icon-play');
        const iconPause = btnPlayPause.querySelector('.icon-pause');
        iconPlay.classList.toggle('hidden', playing);
        iconPause.classList.toggle('hidden', !playing);
    }

    function showPlayer(track) {
        playerCover.src = track.cover;
        playerTitle.textContent = track.title;
        playerArtist.textContent = track.artist;
        player.classList.remove('hidden');
        mainEl.classList.add('player-visible');

        requestAnimationFrame(() => {
            player.classList.add('visible');
        });
    }

    function hidePlayer() {
        player.classList.remove('visible');
        mainEl.classList.remove('player-visible');
        setTimeout(() => {
            if (!player.classList.contains('visible')) {
                player.classList.add('hidden');
            }
        }, 500);

        if (currentAudio) {
            currentAudio.pause();
            currentAudio = null;
        }
        currentPlayingId = null;
        currentTrackData = null;
        progressBar.style.width = '0%';
        updateTrackHighlight(null);
    }

    function updateTrackHighlight(activeId) {
        document.querySelectorAll('.track-item').forEach(el => {
            const isActive = el.dataset.id === String(activeId);
            el.classList.toggle('playing', isActive);
            const overlay = el.querySelector('.track-cover-play');
            if (overlay) {
                overlay.innerHTML = isActive ? eqHTML() : playSVG();
            }
        });
    }

    // Player controls
    btnPlayPause.addEventListener('click', () => {
        if (!currentAudio) return;
        if (currentAudio.paused) {
            currentAudio.play();
            setPlayingState(true);
        } else {
            currentAudio.pause();
            setPlayingState(false);
        }
        haptic('impact', 'light');
    });

    btnSend.addEventListener('click', () => {
        if (currentTrackData) {
            sendTrackToChat(currentTrackData);
        }
    });

    // Progress seek
    progressContainer.addEventListener('click', (e) => {
        if (!currentAudio || !currentAudio.duration) return;
        const rect = progressContainer.getBoundingClientRect();
        const ratio = (e.clientX - rect.left) / rect.width;
        currentAudio.currentTime = ratio * currentAudio.duration;
    });

    // ---- Send to Chat ----
    const urlParams = new URLSearchParams(window.location.search);
    const botUsername = urlParams.get('bot') || 'dimaiblan_bot';

    function sendTrackToChat(track) {
        if (!tg) {
            if (track.link) {
                navigator.clipboard?.writeText(track.link).then(() => {
                    showToast('Ссылка скопирована');
                }).catch(() => {
                    showToast('Откройте в Telegram');
                });
            } else {
                showToast('Откройте в Telegram');
            }
            return;
        }

        const data = JSON.stringify({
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
            // tg.sendData only works when launched from a ReplyKeyboardMarkup button (where initData is empty).
            if (!tg.initData && tg.platform && tg.platform !== 'unknown') {
                tg.sendData(data);
                haptic('notification', 'success');
                return;
            }

            // When launched from MenuButton or InlineButton, trigger deep link in the bot chat.
            if (track.id && botUsername) {
                haptic('notification', 'success');
                tg.openTelegramLink(`https://t.me/${encodeURIComponent(botUsername)}?start=track_${encodeURIComponent(track.id)}`);
                return;
            }
        } catch (err) {
            console.error('Send error:', err);
        }

        // Fallback: copy link
        if (track.link) {
            navigator.clipboard?.writeText(track.link).then(() => {
                showToast('Ссылка скопирована');
            }).catch(() => {
                showToast('Не удалось отправить');
            });
        }
    }

    // ---- State Management ----
    function showState(state) {
        [stateWelcome, stateLoading, stateResults, stateEmpty, stateError].forEach(el => {
            el.classList.add('hidden');
        });

        const map = {
            welcome: stateWelcome,
            loading: stateLoading,
            results: stateResults,
            empty: stateEmpty,
            error: stateError,
        };

        const target = map[state];
        if (target) {
            target.classList.remove('hidden');
        }
    }

    // ---- Haptics ----
    function haptic(type, style) {
        if (!tg?.HapticFeedback) return;
        try {
            if (type === 'impact') {
                tg.HapticFeedback.impactOccurred(style || 'light');
            } else if (type === 'notification') {
                tg.HapticFeedback.notificationOccurred(style || 'success');
            }
        } catch (e) { /* ignore */ }
    }

    // ---- Toast ----
    function showToast(message) {
        let toast = document.querySelector('.toast');
        if (!toast) {
            toast = document.createElement('div');
            toast.className = 'toast';
            document.body.appendChild(toast);
        }

        toast.textContent = message;
        toast.classList.remove('show');
        void toast.offsetWidth; // Force reflow
        toast.classList.add('show');

        setTimeout(() => toast.classList.remove('show'), 2500);
    }

    // ---- Helpers ----
    function formatDuration(seconds) {
        if (!seconds) return '';
        const m = Math.floor(seconds / 60);
        const s = seconds % 60;
        return `${m}:${s.toString().padStart(2, '0')}`;
    }

    function pluralize(n, one, few, many) {
        const mod10 = n % 10;
        const mod100 = n % 100;
        if (mod10 === 1 && mod100 !== 11) return `${n} ${one}`;
        if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return `${n} ${few}`;
        return `${n} ${many}`;
    }

    function escapeHTML(str) {
        const div = document.createElement('div');
        div.textContent = str || '';
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return (str || '').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function playSVG() {
        return `<svg width="20" height="20" viewBox="0 0 24 24" fill="white"><path d="M8 5.14v14.72a1 1 0 001.5.86l11-7.36a1 1 0 000-1.72l-11-7.36A1 1 0 008 5.14z"/></svg>`;
    }

    function eqHTML() {
        return `<div class="equalizer"><div class="eq-bar"></div><div class="eq-bar"></div><div class="eq-bar"></div><div class="eq-bar"></div></div>`;
    }

    // ---- Keyboard handling ----
    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            searchInput.blur();
        }
    });

    // ---- Focus search on load ----
    setTimeout(() => {
        searchInput.focus();
    }, 300);

})();
