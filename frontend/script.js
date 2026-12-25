function icon(name, cls = '') {
    return `<svg class="icon-svg ${cls}"><use href="#i-${name}"/></svg>`;
}

// ===== ЧАСЫ =====
function updateClock() {
    const now = new Date();
    const time = now.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
    const date = now.toLocaleDateString('ru-RU');
    const el = document.getElementById('clock');
    if (el) el.innerHTML = `${time}<br><span>${date}</span>`;
}
setInterval(updateClock, 1000);
updateClock();

// ===== CONFIG =====
function applyConfig() {
    if (typeof CONFIG === 'undefined') return;
    const set = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
    };
    set('startName', CONFIG.name);
    set('startRole', CONFIG.role);
    set('aboutName', CONFIG.name);
    set('aboutRole', CONFIG.role);
    set('aboutText', CONFIG.about);
    set('aboutLocation', CONFIG.location);
    set('aboutGithub', (CONFIG.github || '').replace('https://github.com/', '@'));
    set('aboutEmail', CONFIG.email);
}

// ===== РЕЕСТР ОКОН =====
const WINDOWS = {
    projects: { title: 'Проекты',  icon: 'folder', tpl: 'tpl-projects', size: { w: 760, h: 540 } },
    about:    { title: 'Обо мне',  icon: 'user',   tpl: 'tpl-about',    size: { w: 460, h: 480 } },
    skills:   { title: 'Навыки',   icon: 'zap',    tpl: 'tpl-skills',   size: { w: 420, h: 460 } },
    contact:  { title: 'Контакты', icon: 'mail',   tpl: 'tpl-contact',  size: { w: 420, h: 380 } },
};

const openWindows = {};
let zCounter = 100;

// ===== ОТКРЫТЬ ОКНО =====
function openApp(appId) {
    if (openWindows[appId]) {
        const w = openWindows[appId];
        if (w.minimized) { w.el.classList.remove('minimized'); w.minimized = false; }
        focusWindow(appId);
        return;
    }
    const cfg = WINDOWS[appId];
    if (!cfg) return;

    const count = Object.keys(openWindows).length;
    const el = document.createElement('div');
    el.className = 'win';
    el.style.width = cfg.size.w + 'px';
    el.style.height = cfg.size.h + 'px';
    el.style.left = (140 + count * 30) + 'px';
    el.style.top  = (80  + count * 30) + 'px';

    el.innerHTML = `
        <div class="win-titlebar">
            <div class="win-title">${icon(cfg.icon)} ${cfg.title}</div>
            <div class="win-controls">
                <button class="win-btn min" title="Свернуть">—</button>
                <button class="win-btn close" title="Закрыть">✕</button>
            </div>
        </div>
        <div class="win-body"></div>
    `;

    const body = el.querySelector('.win-body');
    const tpl = document.getElementById(cfg.tpl);
    if (tpl) body.appendChild(tpl.content.cloneNode(true));

    document.getElementById('windowsLayer').appendChild(el);
    openWindows[appId] = { el, minimized: false, title: cfg.title, icon: cfg.icon };

    el.querySelector('.win-btn.min').onclick = (e) => {
        e.stopPropagation();
        el.classList.add('minimized');
        openWindows[appId].minimized = true;
        updateTaskbar();
    };
    el.querySelector('.win-btn.close').onclick = (e) => {
        e.stopPropagation();
        closeApp(appId);
    };

    el.addEventListener('mousedown', () => focusWindow(appId));
    makeDraggable(el, el.querySelector('.win-titlebar'));
    makeResizable(el);

    if (appId === 'projects') loadProjectsInto(el);
    if (appId === 'skills')   renderSkills(el);
    if (appId === 'contact')  renderContacts(el);

    focusWindow(appId);
    updateTaskbar();
}

// ===== ЗАКРЫТЬ =====
function closeApp(appId) {
    const w = openWindows[appId];
    if (!w) return;
    w.el.remove();
    delete openWindows[appId];
    updateTaskbar();
}

// ===== ФОКУС =====
function focusWindow(appId) {
    const w = openWindows[appId];
    if (!w) return;
    Object.entries(openWindows).forEach(([id, win]) => {
        win.el.classList.toggle('active', id === appId);
    });
    w.el.style.zIndex = ++zCounter;
    updateTaskbar();
}

// ===== ПЕРЕТАСКИВАНИЕ ОКОН =====
function makeDraggable(el, handle) {
    let startX = 0, startY = 0, startLeft = 0, startTop = 0, dragging = false;
    handle.addEventListener('mousedown', (e) => {
        if (e.target.closest('.win-btn')) return;
        dragging = true;
        startX = e.clientX;
        startY = e.clientY;
        startLeft = el.offsetLeft;
        startTop = el.offsetTop;
        e.preventDefault();
    });
    document.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const maxLeft = window.innerWidth - el.offsetWidth;
        const maxTop  = window.innerHeight - 48 - el.offsetHeight;
        el.style.left = Math.max(0, Math.min(maxLeft, e.clientX - startX + startLeft)) + 'px';
        el.style.top  = Math.max(0, Math.min(maxTop,  e.clientY - startY + startTop))  + 'px';
    });
    document.addEventListener('mouseup', () => { dragging = false; });
}

// ===== РЕСАЙЗ ОКОН =====
function makeResizable(el) {
    const handle = document.createElement('div');
    handle.className = 'win-resize-handle';
    el.appendChild(handle);
    let resizing = false, startX = 0, startY = 0, startW = 0, startH = 0;
    handle.addEventListener('mousedown', (e) => {
        resizing = true;
        startX = e.clientX; startY = e.clientY;
        startW = el.offsetWidth; startH = el.offsetHeight;
        e.preventDefault(); e.stopPropagation();
    });
    document.addEventListener('mousemove', (e) => {
        if (!resizing) return;
        el.style.width  = Math.max(320, startW + (e.clientX - startX)) + 'px';
        el.style.height = Math.max(200, startH + (e.clientY - startY)) + 'px';
    });
    document.addEventListener('mouseup', () => { resizing = false; });
}

// ===== ПАНЕЛЬ ЗАДАЧ + DRAG&DROP КНОПОК =====
let dragTaskbarId = null;

function updateTaskbar() {
    const bar = document.getElementById('taskbarApps');
    if (!bar) return;
    bar.innerHTML = '';
    Object.entries(openWindows).forEach(([appId, w], idx) => {
        const isActive = w.el.classList.contains('active') && !w.minimized;
        const btn = document.createElement('button');
        btn.className = 'taskbar-app' + (isActive ? ' active' : '');
        btn.dataset.appId = appId;
        btn.draggable = true;
        btn.style.animation = `taskbarIn 0.15s ease ${idx * 0.02}s both`;
        btn.innerHTML = `${icon(w.icon)} <span>${w.title}</span>`;

        btn.onclick = () => {
            if (w.minimized) {
                w.el.classList.remove('minimized');
                w.minimized = false;
                focusWindow(appId);
            } else if (w.el.classList.contains('active')) {
                w.el.classList.add('minimized');
                w.minimized = true;
                updateTaskbar();
            } else {
                focusWindow(appId);
            }
        };

        // Drag&drop кнопок в панели задач
        btn.addEventListener('dragstart', (e) => {
            dragTaskbarId = appId;
            btn.classList.add('dragging');
            e.dataTransfer.effectAllowed = 'move';
        });
        btn.addEventListener('dragend', () => {
            btn.classList.remove('dragging');
            dragTaskbarId = null;
            bar.querySelectorAll('.taskbar-app').forEach((b) => b.classList.remove('drag-over'));
        });
        btn.addEventListener('dragover', (e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = 'move';
        });
        btn.addEventListener('dragenter', () => btn.classList.add('drag-over'));
        btn.addEventListener('dragleave', () => btn.classList.remove('drag-over'));
        btn.addEventListener('drop', (e) => {
            e.preventDefault();
            btn.classList.remove('drag-over');
            if (!dragTaskbarId || dragTaskbarId === appId) return;

            const entries = Object.entries(openWindows);
            const fromIdx = entries.findIndex(([id]) => id === dragTaskbarId);
            const toIdx = entries.findIndex(([id]) => id === appId);
            if (fromIdx < 0 || toIdx < 0) return;

            const [moved] = entries.splice(fromIdx, 1);
            entries.splice(toIdx, 0, moved);

            Object.keys(openWindows).forEach((k) => delete openWindows[k]);
            entries.forEach(([k, v]) => { openWindows[k] = v; });

            updateTaskbar();
        });

        bar.appendChild(btn);
    });
}

// ===== ПРОЕКТЫ В ОКНЕ =====
let allProjects = [];
let projectFilter = 'all';
let projectQuery = '';

async function loadProjectsInto(winEl) {
    const list = winEl.querySelector('#projectsList');
    if (!list) return;
    try {
        const res = await fetch('/api/projects');
        allProjects = await res.json();
        renderProjects(list, winEl);
    } catch (e) {
        list.innerHTML = '<div class="loading">Ошибка загрузки</div>';
    }
}

function renderProjects(list, winEl) {
    const q = projectQuery.toLowerCase();
    const filtered = allProjects.filter((p) => {
        const matchFilter = projectFilter === 'all' || p.lang === projectFilter;
        const matchQuery = !q
            || (p.title || '').toLowerCase().includes(q)
            || (p.description || '').toLowerCase().includes(q)
            || (p.tags || []).join(' ').toLowerCase().includes(q);
        return matchFilter && matchQuery;
    });

    if (!filtered.length) {
        list.innerHTML = '<div class="loading">Ничего не найдено</div>';
        return;
    }

    list.innerHTML = filtered.map((p) => {
        const iconName = /^[a-z-]+$/.test(p.icon || '') ? p.icon : 'folder';
        return `
            <a href="/project/${p.slug}" class="project-tile">
                <div class="project-tile-icon">${icon(iconName)}</div>
                <div class="project-tile-title">${p.title}</div>
            </a>
        `;
    }).join('');

    const search = winEl.querySelector('#projectsSearch');
    if (search && !search.dataset.bound) {
        search.dataset.bound = '1';
        search.addEventListener('input', (e) => {
            projectQuery = e.target.value;
            renderProjects(list, winEl);
        });
    }

    winEl.querySelectorAll('.filter-btn').forEach((btn) => {
        btn.onclick = () => {
            winEl.querySelectorAll('.filter-btn').forEach((b) => b.classList.remove('active'));
            btn.classList.add('active');
            projectFilter = btn.dataset.filter;
            renderProjects(list, winEl);
        };
    });
}

// ===== НАВЫКИ =====
function renderSkills(winEl) {
    const list = winEl.querySelector('#skillsList');
    if (!list) return;
    if (typeof CONFIG === 'undefined' || !CONFIG.skills) return;
    list.innerHTML = CONFIG.skills.map((s) => `
        <div class="skill-item">
            <div class="skill-head">
                <span>${s.name}</span>
                <span style="color:var(--text-muted)">${s.level}%</span>
            </div>
            <div class="skill-bar">
                <div class="skill-fill" style="width:0%;background:${s.color}" data-w="${s.level}%"></div>
            </div>
        </div>
    `).join('');
    setTimeout(() => {
        list.querySelectorAll('.skill-fill').forEach((f) => { f.style.width = f.dataset.w; });
    }, 100);
}

// ===== КОНТАКТЫ =====
function renderContacts(winEl) {
    const box = winEl.querySelector('#contactLinks');
    if (!box) return;
    if (typeof CONFIG === 'undefined' || !CONFIG.socials) return;
    box.innerHTML = CONFIG.socials.map((s) => `
        <a class="contact-link" href="${s.url}" target="_blank">
            <span class="contact-icon">${icon(s.icon)}</span>
            <span class="label">${s.label}</span>
        </a>
    `).join('');
}

// ===== ИКОНКИ НА СТОЛЕ — КЛИКИ =====
document.querySelectorAll('.desktop-icon[data-app]').forEach((ic) => {
    ic.addEventListener('click', (e) => {
        e.stopPropagation();
        document.querySelectorAll('.desktop-icon').forEach((i) => i.classList.remove('selected'));
        ic.classList.add('selected');
        if (window.matchMedia('(hover: none)').matches) openApp(ic.dataset.app);
    });
    ic.addEventListener('dblclick', () => openApp(ic.dataset.app));
});

document.getElementById('desktop').addEventListener('click', (e) => {
    if (e.target.id === 'desktop' || e.target.classList.contains('desktop-icons')) {
        document.querySelectorAll('.desktop-icon').forEach((i) => i.classList.remove('selected'));
    }
});

// ===== ПЕРЕМЕЩЕНИЕ ИКОНОК ПО СТОЛУ =====
const ICON_POS_KEY = 'vecosss_icon_positions';

function initIconDragging() {
    const icons = document.querySelectorAll('.desktop-icon');
    const saved = JSON.parse(localStorage.getItem(ICON_POS_KEY) || '{}');

    icons.forEach((ic, idx) => {
        const key = ic.dataset.app || ic.getAttribute('href') || ('icon-' + idx);
        ic.dataset.posKey = key;

        if (saved[key]) {
            ic.style.position = 'absolute';
            ic.style.left = saved[key].x + 'px';
            ic.style.top = saved[key].y + 'px';
        }

        let blockNextClick = false;

        ic.addEventListener('click', (e) => {
            if (blockNextClick) {
                e.preventDefault();
                e.stopPropagation();
                blockNextClick = false;
            }
        }, true);

        ic.addEventListener('mousedown', (e) => {
            if (e.button !== 0) return;
            const startX = e.clientX, startY = e.clientY;
            const rect = ic.getBoundingClientRect();
            const startLeft = rect.left, startTop = rect.top;
            let moved = false;

            const onMove = (ev) => {
                const dx = ev.clientX - startX;
                const dy = ev.clientY - startY;
                if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
                if (!moved) return;
                ic.style.position = 'absolute';
                ic.style.left = Math.max(0, startLeft + dx) + 'px';
                ic.style.top = Math.max(0, startTop + dy) + 'px';
            };

            const onUp = () => {
                document.removeEventListener('mousemove', onMove);
                document.removeEventListener('mouseup', onUp);
                if (moved) {
                    blockNextClick = true;
                    const positions = JSON.parse(localStorage.getItem(ICON_POS_KEY) || '{}');
                    positions[key] = { x: parseInt(ic.style.left), y: parseInt(ic.style.top) };
                    localStorage.setItem(ICON_POS_KEY, JSON.stringify(positions));
                }
            };

            document.addEventListener('mousemove', onMove);
            document.addEventListener('mouseup', onUp);
        });
    });
}

// ===== СБРОС ПОЗИЦИЙ ИКОНОК =====
document.getElementById('desktop').addEventListener('dblclick', (e) => {
    if (e.target.id === 'desktop' || e.target.classList.contains('desktop-icons')) {
        localStorage.removeItem(ICON_POS_KEY);
        document.querySelectorAll('.desktop-icon').forEach((ic) => {
            ic.style.position = '';
            ic.style.left = '';
            ic.style.top = '';
        });
    }
});

// ===== ПУСК =====
const startBtn = document.getElementById('startBtn');
const startMenu = document.getElementById('startMenu');
if (startBtn && startMenu) {
    startBtn.onclick = (e) => {
        e.stopPropagation();
        startMenu.classList.toggle('open');
        startBtn.classList.toggle('active');
    };
    document.querySelectorAll('.start-item[data-app]').forEach((item) => {
        item.onclick = () => {
            openApp(item.dataset.app);
            startMenu.classList.remove('open');
            startBtn.classList.remove('active');
        };
    });
    document.addEventListener('click', (e) => {
        if (!startMenu.contains(e.target) && e.target !== startBtn) {
            startMenu.classList.remove('open');
            startBtn.classList.remove('active');
        }
    });
}

// ===== ЗВУК =====
const volumeTray = document.getElementById('volumeTray');
if (volumeTray) {
    let volumeLevel = 0.5;
    let audioCtx = null;
    function ensureCtx() {
        if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        if (audioCtx.state === 'suspended') audioCtx.resume();
    }
    volumeTray.addEventListener('click', () => {
        ensureCtx();
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.frequency.value = 660;
        osc.type = 'sine';
        gain.gain.value = volumeLevel * 0.15;
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start();
        osc.stop(audioCtx.currentTime + 0.12);
        showVolumeToast(Math.round(volumeLevel * 100));
    });
    volumeTray.addEventListener('wheel', (e) => {
        e.preventDefault();
        ensureCtx();
        volumeLevel = Math.max(0, Math.min(1, volumeLevel + (e.deltaY > 0 ? -0.1 : 0.1)));
        showVolumeToast(Math.round(volumeLevel * 100));
    }, { passive: false });
}

function showVolumeToast(pct) {
    let t = document.getElementById('volToast');
    if (!t) {
        t = document.createElement('div');
        t.id = 'volToast';
        t.className = 'vol-toast';
        document.body.appendChild(t);
    }
    t.innerHTML = `
        ${icon('volume')}
        <div class="vol-bar"><div class="vol-fill" style="width:${pct}%"></div></div>
        <span>${pct}%</span>
    `;
    t.classList.add('show');
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.remove('show'), 1500);
}

// ===== ПАСХАЛКА =====
const wifiEaster = document.getElementById('wifiEaster');
if (wifiEaster) {
    wifiEaster.addEventListener('click', () => {
        const egg = document.createElement('div');
        egg.className = 'easter-egg';
        egg.innerHTML = `<div>#L.Marboro</div><div>#1337</div>`;
        document.body.appendChild(egg);
        setTimeout(() => egg.classList.add('show'), 10);
        setTimeout(() => {
            egg.classList.remove('show');
            setTimeout(() => egg.remove(), 300);
        }, 3000);
    });
}

// ===== КАЛЕНДАРЬ =====
const clockEl = document.getElementById('clock');
if (clockEl) clockEl.addEventListener('click', () => openCalendar());

function openCalendar() {
    let win = document.getElementById('calendarWin');
    if (win) { win.remove(); return; }
    win = document.createElement('div');
    win.id = 'calendarWin';
    win.className = 'calendar-win';
    win.innerHTML = `
        <div class="calendar-head">
            <span>Календарь</span>
            <button class="calendar-close">✕</button>
        </div>
        <div class="calendar-content">
            <div class="calendar-time" id="calTime">00:00:00</div>
            <div class="calendar-date" id="calDate"></div>
            <div class="calendar-month" id="calMonth"></div>
        </div>
    `;
    document.body.appendChild(win);
    win.querySelector('.calendar-close').onclick = () => win.remove();
    updateCalendar();
}

function updateCalendar() {
    const win = document.getElementById('calendarWin');
    if (!win) return;
    const now = new Date();
    document.getElementById('calTime').textContent = now.toLocaleTimeString('ru-RU', { hour12: false });
    document.getElementById('calDate').textContent = now.toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    document.getElementById('calMonth').innerHTML = renderMonth(now);
}
setInterval(() => { if (document.getElementById('calendarWin')) updateCalendar(); }, 1000);

function renderMonth(now) {
    const year = now.getFullYear();
    const month = now.getMonth();
    const today = now.getDate();
    const first = new Date(year, month, 1);
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const startDay = (first.getDay() + 6) % 7;
    const names = ['Январь','Февраль','Март','Апрель','Май','Июнь','Июль','Август','Сентябрь','Октябрь','Ноябрь','Декабрь'];
    let html = `<div class="cal-header">${names[month]} ${year}</div><div class="cal-grid">`;
    ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'].forEach((d) => html += `<div class="cal-dow">${d}</div>`);
    for (let i = 0; i < startDay; i++) html += `<div></div>`;
    for (let d = 1; d <= daysInMonth; d++) {
        html += `<div class="cal-day${d === today ? ' today' : ''}">${d}</div>`;
    }
    html += '</div>';
    return html;
}

// ===== INIT =====
applyConfig();
initIconDragging();


// ===== ТЕМА =====
const THEME_KEY = 'vecosss_theme';

function applyTheme(theme) {
    const root = document.documentElement;
    if (theme === 'light') {
        root.setAttribute('data-theme', 'light');
    } else {
        root.removeAttribute('data-theme');
    }
    // иконки
    const sun = document.querySelector('#themeToggle .theme-icon-sun');
    const moon = document.querySelector('#themeToggle .theme-icon-moon');
    if (sun && moon) {
        sun.style.display = theme === 'light' ? 'none' : 'block';
        moon.style.display = theme === 'light' ? 'block' : 'none';
    }
    localStorage.setItem(THEME_KEY, theme);
}

const themeToggle = document.getElementById('themeToggle');
if (themeToggle) {
    themeToggle.addEventListener('click', () => {
        const current = document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
        applyTheme(current === 'light' ? 'dark' : 'light');
    });
}

// применить сохранённую при загрузке
applyTheme(localStorage.getItem(THEME_KEY) || 'dark');


document.querySelectorAll('.desktop-icon[data-app="felix"]').forEach(ic => {
    ic.addEventListener('dblclick', () => window.location.href = '/felix.html');
    ic.addEventListener('click', () => {
        if (window.matchMedia('(hover: none)').matches) window.location.href = '/felix.html';
    });
});

document.querySelectorAll('.desktop-icon[data-app="android"]').forEach(ic => {
    ic.addEventListener('dblclick', () => window.location.href = '/android');
    ic.addEventListener('click', () => {
        if (window.matchMedia('(hover: none)').matches) window.location.href = '/android';
    });
});