/*
 * 관리자 통계 화면: 그래프, 표 정렬·찾기, 조건 바로 적용.
 *
 * 그래프 자료는 json_script로 온다.
 *   {type: 'columns'|'lines', labels: ['2026-12-01', …], weekly, series: [{name, values, counts?, slot?}],
 *    format?: 'percent', unit?: '판', reference?: 0.5, reference_name?}
 * 이름은 회원·덱 이름일 수 있으므로 언제나 textContent로 넣는다.
 */
'use strict';
(function () {
    const SVG = 'http://www.w3.org/2000/svg';
    const HEIGHT = 240;
    const PAD = { top: 14, right: 16, bottom: 26, left: 44 };

    function make(name, attributes, parent) {
        const node = document.createElementNS(SVG, name);
        Object.entries(attributes || {}).forEach(([key, value]) => node.setAttribute(key, value));
        if (parent) parent.appendChild(node);
        return node;
    }

    function html(name, className, text) {
        const node = document.createElement(name);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    const color = (series, index) => `var(--viz-${series.slot || index + 1})`;

    function dayText(iso, weekly) {
        const [, month, day] = iso.split('-');
        return `${Number(month)}/${Number(day)}${weekly ? '~' : ''}`;
    }

    function valueText(data, value) {
        if (value === null || value === undefined) return '없음';
        return data.format === 'percent' ? `${(value * 100).toFixed(1)}%` : `${value.toLocaleString()}${data.unit || ''}`;
    }

    /* 0부터 most를 덮는 깔끔한 눈금 */
    function ticks(most) {
        const rough = Math.max(most, 1) / 4;
        const power = 10 ** Math.floor(Math.log10(rough));
        const step = Math.max(1, [1, 2, 5, 10].map((unit) => unit * power).find((unit) => unit >= rough));
        const marks = [];
        for (let value = 0; value < most + step; value += step) marks.push(value);
        return marks;
    }

    function drawFrame(svg, data, width, scale, marks) {
        marks.forEach((mark) => {
            const y = scale(mark);
            make('line', { x1: PAD.left, x2: width - PAD.right, y1: y, y2: y, class: mark === 0 ? 'axis' : 'grid' }, svg);
            const label = make('text', { x: PAD.left - 8, y: y + 4, 'text-anchor': 'end' }, svg);
            label.textContent = data.format === 'percent' ? `${Math.round(mark * 100)}%` : mark.toLocaleString();
        });
    }

    function drawDays(svg, data, x, width) {
        const room = Math.max(1, Math.ceil((data.labels.length * 46) / (width - PAD.left - PAD.right)));
        data.labels.forEach((label, index) => {
            if ((data.labels.length - 1 - index) % room) return;
            const text = make('text', { x: x(index), y: HEIGHT - 6, 'text-anchor': 'middle' }, svg);
            text.textContent = dayText(label, false);
        });
    }

    /* 위쪽만 둥근 막대 */
    function column(x, y, width, height, round) {
        const r = round ? Math.min(4, width / 2, height) : 0;
        return `M${x},${y + height}V${y + r}Q${x},${y} ${x + r},${y}H${x + width - r}Q${x + width},${y} ${x + width},${y + r}V${y + height}Z`;
    }

    function drawColumns(svg, data, width) {
        const totals = data.labels.map((_label, index) => data.series.reduce((sum, series) => sum + series.values[index], 0));
        const marks = ticks(Math.max(...totals));
        const top = marks[marks.length - 1];
        const scale = (value) => HEIGHT - PAD.bottom - (value / top) * (HEIGHT - PAD.top - PAD.bottom);
        const band = (width - PAD.left - PAD.right) / data.labels.length;
        const thick = Math.min(24, Math.max(2, band * 0.66));
        const x = (index) => PAD.left + band * (index + 0.5);
        drawFrame(svg, data, width, scale, marks);
        const groups = data.labels.map((_label, index) => {
            const group = make('g', {}, svg);
            let base = 0;
            const last = data.series.reduce((found, series, at) => (series.values[index] ? at : found), -1);
            data.series.forEach((series, at) => {
                const value = series.values[index];
                if (!value) return;
                const y = scale(base + value);
                const gap = base ? 2 : 0;
                const height = Math.max(1, scale(base) - y - gap);
                make('path', { d: column(x(index) - thick / 2, y, thick, height, at === last), style: `fill: ${color(series, at)}` }, group);
                base += value;
            });
            return group;
        });
        drawDays(svg, data, x, width);
        return {
            x,
            focus(index) { groups.forEach((group, at) => group.classList.toggle('dim', index !== null && at !== index)); },
        };
    }

    function drawLines(svg, data, width) {
        const values = data.series.flatMap((series) => series.values.filter((value) => value !== null));
        // 승률은 0~100%를 다 보인다. 채용률처럼 작은 값뿐이면 위를 줄인다.
        const most = data.reference ? 1 : Math.max(0.05, ...values);
        const step = most > 0.5 ? 0.25 : most > 0.2 ? 0.1 : most > 0.1 ? 0.05 : 0.025;
        const marks = [];
        for (let mark = 0; mark < most + step - 1e-9; mark += step) marks.push(Math.round(mark * 1000) / 1000);
        const top = marks[marks.length - 1];
        const scale = (value) => HEIGHT - PAD.bottom - (value / top) * (HEIGHT - PAD.top - PAD.bottom);
        // 기준선의 이름은 선과 겹치지 않게 그래프 오른쪽 밖에 적는다.
        const right = PAD.right + (data.reference ? 58 : 0);
        const inner = width - PAD.left - right - 12;
        const x = (index) => (data.labels.length === 1 ? PAD.left + inner / 2 : PAD.left + 6 + (inner * index) / (data.labels.length - 1));
        drawFrame(svg, data, width - right + PAD.right, scale, marks);
        if (data.reference) {
            const y = scale(data.reference);
            make('line', { x1: PAD.left, x2: width - right, y1: y, y2: y, class: 'reference' }, svg);
            const name = make('text', { x: width - right + 6, y: y + 4 }, svg);
            name.textContent = data.reference_name || '';
        }
        const cross = make('line', { y1: PAD.top, y2: HEIGHT - PAD.bottom, class: 'cross', visibility: 'hidden' }, svg);
        const dots = [];
        data.series.forEach((series, at) => {
            let path = '';
            let open = false;
            series.values.forEach((value, index) => {
                if (value === null) return;
                // 판이 없는 날은 건너뛰어 잇는다. 점이 있는 곳만 실제 값이다.
                path += `${open ? 'L' : 'M'}${x(index)},${scale(value)}`;
                open = true;
            });
            make('path', { d: path || 'M0,0', class: 'line', style: `stroke: ${color(series, at)}` }, svg);
            series.values.forEach((value, index) => {
                if (value === null) return;
                const few = series.counts && series.counts[index] < 5;
                const dot = make('circle', { cx: x(index), cy: scale(value), r: 4, class: few ? 'dot dim' : 'dot', style: `fill: ${color(series, at)}` }, svg);
                dots.push([index, dot]);
            });
        });
        drawDays(svg, data, x, width);
        return {
            x,
            focus(index) {
                cross.setAttribute('visibility', index === null ? 'hidden' : 'visible');
                if (index !== null) {
                    cross.setAttribute('x1', x(index));
                    cross.setAttribute('x2', x(index));
                }
                dots.forEach(([at, dot]) => dot.setAttribute('r', at === index ? 5.5 : 4));
            },
        };
    }

    function legend(data) {
        const list = html('ul', 'la-legend');
        data.series.forEach((series, index) => {
            const item = html('li');
            const key = html('i', data.type === 'lines' ? 'is-line' : '');
            key.style.background = color(series, index);
            item.append(key, html('span', '', series.name));
            list.appendChild(item);
        });
        return list;
    }

    function fillTip(tip, data, index) {
        tip.replaceChildren(html('p', '', data.weekly ? `${dayText(data.labels[index], true)} 한 주` : dayText(data.labels[index])));
        data.series.forEach((series, at) => {
            const row = html('div');
            const key = html('i');
            key.style.background = color(series, at);
            row.append(key, html('b', '', valueText(data, series.values[index])), html('span', '', series.name));
            if (series.counts) row.append(html('span', '', `(${series.counts[index]}${data.count_name || '판'})`));
            tip.appendChild(row);
        });
    }

    function table(data) {
        const box = html('details', 'la-chart-table');
        box.appendChild(html('summary', '', '표로 보기'));
        const wrap = html('div');
        const node = html('table', 'la-table');
        const head = html('tr');
        head.appendChild(html('th', '', data.weekly ? '주(월요일)' : '날짜'));
        data.series.forEach((series) => head.appendChild(html('th', 'num', series.name)));
        node.appendChild(html('thead')).appendChild(head);
        const body = node.appendChild(html('tbody'));
        data.labels.map((label, index) => [label, index]).reverse().forEach(([label, index]) => {
            const row = html('tr');
            row.appendChild(html('td', '', label));
            data.series.forEach((series) => {
                const count = series.counts ? ` (${series.counts[index]}${data.count_name || '판'})` : '';
                row.appendChild(html('td', 'num', valueText(data, series.values[index]) + count));
            });
            body.appendChild(row);
        });
        wrap.appendChild(node);
        box.appendChild(wrap);
        return box;
    }

    function setUpChart(box) {
        const source = document.getElementById(box.dataset.chart);
        const data = source && JSON.parse(source.textContent);
        if (!data || !data.labels.length || !data.series.length) {
            box.appendChild(html('p', 'la-muted', '그릴 기록이 없습니다.'));
            return;
        }
        if (data.series.length > 1) box.appendChild(legend(data));
        const plot = box.appendChild(html('div'));
        plot.style.position = 'relative';
        const tip = html('div', 'la-tip');
        tip.hidden = true;
        let drawn = null;
        let at = null;

        const show = (index) => {
            at = index;
            drawn.focus(index);
            tip.hidden = index === null;
            if (index === null) return;
            fillTip(tip, data, index);
            const x = drawn.x(index);
            const left = x + 14 + tip.offsetWidth > plot.clientWidth ? x - 14 - tip.offsetWidth : x + 14;
            tip.style.transform = `translate(${Math.max(0, left)}px, 8px)`;
        };
        const draw = () => {
            const width = Math.max(260, plot.clientWidth);
            const svg = make('svg', { viewBox: `0 0 ${width} ${HEIGHT}`, height: HEIGHT, role: 'img', tabindex: '0' });
            svg.setAttribute('aria-label', `${data.series.map((series) => series.name).join(', ')} 그래프. 좌우 화살표로 날짜를 옮깁니다.`);
            drawn = (data.type === 'lines' ? drawLines : drawColumns)(svg, data, width);
            const nearest = (event) => {
                const place = ((event.clientX - svg.getBoundingClientRect().left) / svg.clientWidth) * width;
                return data.labels.reduce((best, _label, index) => (Math.abs(drawn.x(index) - place) < Math.abs(drawn.x(best) - place) ? index : best), 0);
            };
            svg.addEventListener('pointermove', (event) => show(nearest(event)));
            svg.addEventListener('pointerleave', () => show(null));
            svg.addEventListener('focus', () => { if (at === null) show(data.labels.length - 1); });
            svg.addEventListener('blur', () => show(null));
            svg.addEventListener('keydown', (event) => {
                const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
                if (!move) return;
                event.preventDefault();
                show(Math.min(data.labels.length - 1, Math.max(0, (at === null ? data.labels.length - 1 : at) + move)));
            });
            plot.replaceChildren(svg, tip);
            tip.hidden = true;
            at = null;
        };
        draw();
        let last = plot.clientWidth;
        new ResizeObserver(() => {
            if (plot.clientWidth === last) return;
            last = plot.clientWidth;
            draw();
        }).observe(plot);
        box.appendChild(table(data));
    }

    // ---------------------------------------------------------------- 표

    function cellValue(row, index) {
        const cell = row.cells[index];
        if (!cell) return -Infinity;
        const text = cell.textContent.trim();
        // 값이 없는 칸은 언제나 가장 작게 본다.
        if (text === '–' || text === '') return -Infinity;
        const raw = cell.dataset.value || text;
        return /^[+-]?[\d.,]+(%|%p)?$/.test(raw) ? parseFloat(raw.replace(/,/g, '')) : raw;
    }

    function setUpSort(node) {
        const head = node.tHead && node.tHead.rows[0];
        const body = node.tBodies[0];
        if (!head || !body || body.rows.length < 2) return;
        [...head.cells].forEach((cell, index) => {
            const button = html('button');
            button.type = 'button';
            button.append(...cell.childNodes);
            cell.replaceChildren(button);
            button.addEventListener('click', () => {
                const rows = [...body.rows];
                const words = rows.some((row) => typeof cellValue(row, index) === 'string');
                const now = cell.getAttribute('aria-sort');
                const descending = now ? now === 'ascending' : !words;
                [...head.cells].forEach((other) => other.removeAttribute('aria-sort'));
                cell.setAttribute('aria-sort', descending ? 'descending' : 'ascending');
                rows.sort((a, b) => {
                    const [first, second] = [cellValue(a, index), cellValue(b, index)];
                    const order = words ? String(first).localeCompare(String(second), 'ko') : first === second ? 0 : first < second ? -1 : 1;
                    return descending ? -order : order;
                });
                body.append(...rows);
            });
        });
    }

    function setUpTableSearch() {
        document.querySelectorAll('[data-table-search]').forEach((input) => {
            const node = document.getElementById(input.dataset.tableSearch);
            const kinds = document.querySelector(`[data-table-kinds="${input.dataset.tableSearch}"]`);
            if (!node) return;
            const apply = () => {
                const text = input.value.trim().toLowerCase();
                const picked = kinds && kinds.querySelector('input:checked');
                const kind = picked ? picked.value : '';
                [...node.tBodies[0].rows].forEach((row) => {
                    row.hidden = Boolean((kind && row.dataset.kind !== kind) || (text && !row.cells[0].textContent.toLowerCase().includes(text)));
                });
            };
            input.addEventListener('input', apply);
            if (kinds) kinds.addEventListener('change', apply);
        });
    }

    // ---------------------------------------------------------------- 조건

    function setUpFilters(form) {
        const dates = form.querySelector('[data-custom-dates]');
        const search = form.querySelector('[data-card-search]');
        const card = form.elements.card;
        const apply = () => {
            // 빈 조건은 주소에 남기지 않는다.
            [...form.elements].forEach((field) => { if (field.name && !field.value) field.disabled = true; });
            form.submit();
        };
        const pickCard = () => {
            const text = search.value.trim();
            const option = [...form.querySelectorAll('#la-card-names option')].find((item) => item.value === text);
            card.value = option ? option.dataset.id : '';
            search.setCustomValidity(text && !option ? '목록에 있는 카드 이름을 골라 주세요.' : '');
            return !text || Boolean(option);
        };
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            if (search && !pickCard()) {
                search.reportValidity();
                return;
            }
            apply();
        });
        form.addEventListener('change', (event) => {
            const field = event.target;
            if (field.name === 'period' && field.value === 'custom') {
                dates.hidden = false;
                dates.querySelectorAll('input').forEach((input) => { input.disabled = false; });
                dates.querySelector('input').focus();
                return;
            }
            if (field.type === 'date') return; // 두 날짜를 다 고른 뒤 "적용"을 누른다.
            if (field.name === 'period') dates.querySelectorAll('input').forEach((input) => { input.disabled = true; });
            if (field === search && !pickCard()) return;
            apply();
        });
        if (search) search.addEventListener('input', () => search.setCustomValidity(''));
        // 뒤로 가기로 돌아오면 비활성으로 남은 칸을 되살린다.
        window.addEventListener('pageshow', (event) => { if (event.persisted) window.location.reload(); });
    }

    function start() {
        document.querySelectorAll('[data-chart]').forEach(setUpChart);
        document.querySelectorAll('table[data-sortable]').forEach(setUpSort);
        setUpTableSearch();
        document.querySelectorAll('form[data-filters]').forEach(setUpFilters);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
}());
