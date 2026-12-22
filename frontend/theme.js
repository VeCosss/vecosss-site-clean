/* ============================================================
   theme.js — переключение ТЕМЫ ИНТЕРФЕЙСА + cookie
   Подключать после script.js
   ============================================================ */

(function () {
    'use strict';

    /* ---------- Cookie ---------- */
    const Cookie = {
        set(name, value, days = 365) {
            const expires = new Date(Date.now() + days * 864e5).toUTCString();
            document.cookie = `${encodeURIComponent(name)}=${encodeURIComponent(value)}; expires=${expires}; path=/; SameSite=Lax`;
        },
        get(name) {
            return document.cookie.split('; ').reduce((acc, part) => {
                const [k, ...v] = part.split('=');
                return decodeURIComponent(k) === name ? decodeURIComponent(v.join('=')) : acc;
            }, null);
        },
        remove(name) {
            document.cookie = `${encodeURIComponent(name)}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
        }
    };

    /* ---------- Темы ---------- */
    const THEME_COOKIE = 'site_theme';
    const THEMES = ['glass', 'paper'];   // ← два РЕЖИМА интерфейса
    const DEFAULT_THEME = 'glass';

    function applyTheme(theme) {
        if (!THEMES.includes(theme)) theme = DEFAULT_THEME;
        document.documentElement.setAttribute('data-theme', theme);
        Cookie.set(THEME_COOKIE, theme);

        // трей-иконка
        const sun  = document.querySelector('#themeToggle .theme-icon-sun');
        const moon = document.querySelector('#themeToggle .theme-icon-moon');
        if (sun && moon) {
            const isPaper = theme === 'paper';
            sun.style.display  = isPaper ? 'none' : '';
            moon.style.display = isPaper ? '' : 'none';
        }

        // активные кнопки в настройках
        document.querySelectorAll('[data-theme-choice]').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.themeChoice === theme);
        });

        document.dispatchEvent(new CustomEvent('themechange', { detail: { theme } }));
    }

    function getCurrentTheme() {
        return document.documentElement.getAttribute('data-theme') || DEFAULT_THEME;
    }

    function toggleTheme() {
        applyTheme(getCurrentTheme() === 'glass' ? 'paper' : 'glass');
    }

    /* ---------- Старт ---------- */
    document.addEventListener('DOMContentLoaded', () => {
        applyTheme(Cookie.get(THEME_COOKIE) || DEFAULT_THEME);

        const trayBtn = document.getElementById('themeToggle');
        if (trayBtn) trayBtn.addEventListener('click', toggleTheme);

        document.querySelectorAll('[data-theme-choice]').forEach(btn => {
            btn.addEventListener('click', () => applyTheme(btn.dataset.themeChoice));
        });
    });

    /* ============================================================
       COOKIE CONSENT
       ============================================================ */
        const CONSENT_COOKIE = 'cookie_consent';
        const CONSENT_VERSION = '1';   // ↑ увеличивайте, чтобы переспросить

        function hasConsent() {
            return Cookie.get(CONSENT_COOKIE) === CONSENT_VERSION;
        }

        function setConsent(accepted) {
            // accepted=true — разрешены функциональные (тема);
            // accepted=false — только строго необходимые
            Cookie.set(CONSENT_COOKIE, CONSENT_VERSION);
            if (!accepted) {
                // если пользователь отказался — не храним тему
                Cookie.remove(THEME_COOKIE);
            } else {
                // фиксируем текущую тему
                Cookie.set(THEME_COOKIE, getCurrentTheme());
            }
            hideBanner();
        }

        function showBanner() {
            const banner = document.getElementById('cookieBanner');
            if (!banner) return;
            // небольшая задержка, чтобы не мигало при загрузке
            setTimeout(() => banner.classList.add('show'), 400);
        }

        function hideBanner() {
            const banner = document.getElementById('cookieBanner');
            if (!banner) return;
            banner.classList.remove('show');
            setTimeout(() => banner.remove(), 300);
        }

        function initConsent() {
            if (hasConsent()) return;   // уже согласились — не показываем

            showBanner();

            const accept  = document.getElementById('cookieAccept');
            const decline = document.getElementById('cookieDecline');

            if (accept)  accept.addEventListener('click', () => setConsent(true));
            if (decline) decline.addEventListener('click', () => setConsent(false));
        }


        function initSettingsButtons() {
            const clearBtn = document.getElementById('clearCookiesBtn');
            if (clearBtn) clearBtn.addEventListener('click', () => {
                Cookie.remove(THEME_COOKIE);
                applyTheme(DEFAULT_THEME);
            });

            const revokeBtn = document.getElementById('revokeConsentBtn');
            if (revokeBtn) revokeBtn.addEventListener('click', () => {
                Cookie.remove(CONSENT_COOKIE);
                showBanner();
            });
        }
        document.addEventListener('DOMContentLoaded', initSettingsButtons);
        // запускаем после DOMContentLoaded вместе с темой
        document.addEventListener('DOMContentLoaded', initConsent);

    window.SiteTheme = { apply: applyTheme, toggle: toggleTheme, get: getCurrentTheme };
    window.SiteCookie = Cookie;
})();