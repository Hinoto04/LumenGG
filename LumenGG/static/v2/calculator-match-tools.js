// 계산기 가운데 아래쪽 도구: 스톱워치와 첫 우선권 뽑기(앱 mobile/src/calculator-match-tools.ts와 같은 규칙).
// 서버 상태가 아니라 이 기기에만 저장하며, 새로고침해도 이어진다. 새 계산기는 주소가 달라 처음부터 시작한다.
(() => {
    const root = document.querySelector('[data-match-tools]');
    if (!root) return;
    const storageKey = 'lumen:calculator-match-tools';
    const time = root.querySelector('[data-watch-time]');
    const toggle = root.querySelector('[data-watch-toggle]');
    const roll = root.querySelector('[data-first-roll]');
    const result = root.querySelector('[data-first-result]');
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    // elapsed: 멈춘 동안까지 쌓인 시간(ms), startedAt: 흐르는 중이면 시작 시각
    let state = {key: root.dataset.key, elapsed: 0, startedAt: null, first: null};
    let rolling = false;
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey));
        if (saved && saved.key === root.dataset.key) state = {...state, ...saved};
    } catch (_) { /* 저장소를 쓸 수 없으면 이번 화면에서만 동작한다. */ }

    function save() {
        try { localStorage.setItem(storageKey, JSON.stringify(state)); } catch (_) { /* 위와 같다. */ }
    }
    const elapsed = () => state.elapsed + (state.startedAt ? Math.max(0, Date.now() - state.startedAt) : 0);
    function format(ms) {
        const total = Math.floor(ms / 1000);
        const two = (value) => String(value).padStart(2, '0');
        const hours = Math.floor(total / 3600);
        return `${hours ? `${hours}:` : ''}${two(Math.floor(total / 60) % 60)}:${two(total % 60)}`;
    }
    function renderWatch() {
        time.textContent = format(elapsed());
        root.classList.toggle('is-running', !!state.startedAt);
        toggle.setAttribute('aria-label', `${state.startedAt ? root.dataset.labelPause : root.dataset.labelStart} · ${time.textContent}`);
    }
    function renderFirst(target) {
        roll.classList.toggle('is-p1', target === 'p1');
        roll.classList.toggle('is-p2', target === 'p2');
        // 화살표는 그 플레이어 칸이 있는 쪽을 가리킨다.
        result.textContent = target === 'p1' ? '◀ 1P' : target === 'p2' ? '2P ▶' : root.dataset.labelFirst;
    }

    toggle.addEventListener('click', () => {
        if (state.startedAt) { state.elapsed = elapsed(); state.startedAt = null; }
        else state.startedAt = Date.now();
        save();
        renderWatch();
    });
    root.querySelector('[data-watch-reset]').addEventListener('click', () => {
        state.elapsed = 0;
        state.startedAt = null;
        save();
        renderWatch();
    });
    roll.addEventListener('click', () => {
        if (rolling) return;
        const winner = Math.random() < 0.5 ? 'p1' : 'p2';
        const finish = () => {
            rolling = false;
            roll.classList.remove('is-rolling');
            result.setAttribute('aria-live', 'polite');
            state.first = winner;
            save();
            renderFirst(winner);
        };
        if (reduced.matches) { finish(); return; }
        // 1P와 2P를 번갈아 보여 주다가 점점 느려지며 멈춘다.
        rolling = true;
        roll.classList.add('is-rolling');
        result.setAttribute('aria-live', 'off');
        let step = 0;
        const spin = () => {
            if (step === 10) { finish(); return; }
            renderFirst(step % 2 ? 'p2' : 'p1');
            step += 1;
            window.setTimeout(spin, 50 + step * 12);
        };
        spin();
    });

    renderWatch();
    renderFirst(state.first);
    window.setInterval(() => { if (state.startedAt) renderWatch(); }, 250);
})();
