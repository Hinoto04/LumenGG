/* 관리자 화면 공통: 메뉴 여닫기·찾기, 비워 둘 수 있는 칸의 "비우기" 단추. */
'use strict';
(function () {
    const CLOSED_KEY = 'lumen-admin-nav-closed';
    const narrow = window.matchMedia('(max-width: 900px)');

    function store(key, value) {
        try {
            window.localStorage.setItem(key, value);
        } catch (error) { /* 저장하지 못하면 이번 화면에만 적용된다. */ }
    }

    function setUpMenu() {
        const button = document.getElementById('la-menu-button');
        const nav = document.getElementById('nav-sidebar');
        if (!button || !nav) return;
        let closed = false;
        try {
            closed = window.localStorage.getItem(CLOSED_KEY) === '1';
        } catch (error) { /* 기본은 펼친 메뉴 */ }
        document.body.classList.toggle('la-nav-closed', closed);

        const announce = () => {
            const shown = narrow.matches ? document.body.classList.contains('la-nav-open') : !document.body.classList.contains('la-nav-closed');
            button.setAttribute('aria-expanded', String(shown));
        };
        button.addEventListener('click', () => {
            if (narrow.matches) {
                document.body.classList.toggle('la-nav-open');
            } else {
                store(CLOSED_KEY, document.body.classList.toggle('la-nav-closed') ? '1' : '0');
            }
            announce();
        });
        const close = () => {
            document.body.classList.remove('la-nav-open');
            announce();
        };
        document.getElementById('la-nav-shade').addEventListener('click', close);
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && document.body.classList.contains('la-nav-open')) {
                close();
                button.focus();
            }
        });
        narrow.addEventListener('change', announce);
        announce();

        const filter = document.getElementById('nav-filter');
        const empty = nav.querySelector('.la-nav-empty');
        const search = () => {
            const text = filter.value.trim().toLowerCase();
            let found = 0;
            nav.querySelectorAll('.la-nav-group').forEach((group) => {
                const title = (group.querySelector('h2') || { textContent: '' }).textContent.toLowerCase();
                let shown = 0;
                group.querySelectorAll('li').forEach((item) => {
                    const match = !text || title.includes(text) || item.textContent.toLowerCase().includes(text);
                    item.hidden = !match;
                    item.style.display = match ? '' : 'none';
                    shown += match;
                });
                group.style.display = shown ? '' : 'none';
                found += shown;
            });
            empty.hidden = found > 0;
        };
        filter.addEventListener('input', search);
        filter.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') {
                filter.value = '';
                search();
            }
        });
        search();

        const current = nav.querySelector('li.current');
        if (current && current.offsetTop > nav.clientHeight - 80) nav.scrollTop = current.offsetTop - nav.clientHeight / 2;
    }

    // ---------------------------------------------------------------- 비우기

    function isEmpty(field) {
        const value = field.value.trim();
        return value === '' || (field.tagName === 'TEXTAREA' && value === 'null');
    }

    function addClearButton(fields, after) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'la-clear';
        const update = () => {
            const empty = fields.every(isEmpty);
            button.disabled = empty;
            button.textContent = empty ? 'None' : '비우기';
            button.title = empty ? '값이 없는 상태(None)로 저장됩니다.' : '값을 지우고 None으로 저장합니다.';
        };
        button.addEventListener('click', () => {
            fields.forEach((field) => {
                field.value = '';
                field.dispatchEvent(new Event('input', { bubbles: true }));
                field.dispatchEvent(new Event('change', { bubbles: true }));
            });
            update();
            fields[0].focus();
        });
        fields.forEach((field) => {
            field.addEventListener('input', update);
            field.addEventListener('change', update);
            // 달력·"오늘" 단추는 이벤트 없이 값을 넣는다.
            field.addEventListener('focus', update);
        });
        after.insertAdjacentElement('afterend', button);
        update();
    }

    function setUpNullable(root) {
        const done = new Set();
        root.querySelectorAll('[data-nullable]').forEach((field) => {
            // 검색해서 고르는 칸에는 지우기(×)가 이미 있다. 목록에서 바로 고치는 칸과 빈 견본 줄에는 달지 않는다.
            if (done.has(field) || field.closest('#changelist, .empty-form') || field.matches('.admin-autocomplete, [type=checkbox], [type=file], [type=hidden]')) return;
            if (field.dataset.clearReady) return;
            const group = field.closest('.datetime');
            const fields = group ? [...group.querySelectorAll('[data-nullable]')] : [field];
            fields.forEach((item) => {
                done.add(item);
                item.dataset.clearReady = '1';
            });
            addClearButton(fields, group || field.closest('.related-widget-wrapper') || field);
        });
    }

    function start() {
        setUpMenu();
        setUpNullable(document);
        document.addEventListener('formset:added', (event) => setUpNullable(event.target));
        document.addEventListener('click', (event) => {
            document.querySelectorAll('.la-account[open]').forEach((menu) => {
                if (!menu.contains(event.target)) menu.open = false;
            });
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
}());
