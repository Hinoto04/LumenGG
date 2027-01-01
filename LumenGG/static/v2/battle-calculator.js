(function () {
    const stateNode = document.getElementById("battle-initial-state");
    const optionsNode = document.getElementById("battle-character-options");
    const i18nNode = document.getElementById("battle-i18n");
    const config = window.v2BattleConfig || {};
    if (!stateNode || !optionsNode || !config.stateUrl) return;

    let state = JSON.parse(stateNode.textContent);
    const characterOptions = JSON.parse(optionsNode.textContent);
    const i18n = i18nNode ? JSON.parse(i18nNode.textContent) : {};
    const translations = i18n.translations || {};
    const translationKeys = Object.keys(translations).sort((a, b) => b.length - a.length);
    const ACTION_BATCH_DELAY_MS = 900;
    const SOCKET_ACTION_TIMEOUT_MS = 15000;
    const POLLING_INITIAL_DELAY_MS = 10000;
    const POLLING_MAX_DELAY_MS = 30000;
    let historyFilter = "all";
    let historyOpen = false;
    let shareOpen = false;
    let historyLoaded = Array.isArray(state.events);
    if (!state.events) state.events = [];
    const pendingHp = new Map();
    const pendingFp = new Map();
    const pendingShield = new Map();
    const shields = window.CalculatorShieldModel;
    const passiveInputs = window.CalculatorPassiveInputModel;
    const pendingSocketActions = new Map();
    const lastRenderedHp = new Map();
    const lastRenderedShield = new Map();
    const characterPassiveFrames = new Map();
    let socket = null;
    let socketReady = false;
    let reconnectAttempts = 0;
    let reconnectTimer = null;
    let pollingTimer = null;
    let pollingActive = false;
    let pollingDelayMs = POLLING_INITIAL_DELAY_MS;
    let nextRequestId = 1;
    let activeTimerSourceKey = null;
    let actionBatchTimer = null;
    let queuedActionBatch = [];
    let queuedActionRollbackState = null;
    let realtimeToastTimer = null;
    let realtimeToastMessage = "";
    let realtimeToastCount = 0;

    function t(value) {
        if (value === null || value === undefined) return "";
        const raw = String(value);
        if (!raw) return raw;
        if (translations[raw]) return translations[raw];
        return translationKeys.reduce((output, key) => output.replaceAll(key, translations[key]), raw);
    }

    function showRealtimeToast(message) {
        const text = message || t("네트워크 오류가 발생했습니다.");
        let toast = document.querySelector("[data-realtime-toast]");
        if (!toast) {
            toast = document.createElement("div");
            toast.className = "v2-realtime-toast";
            toast.dataset.realtimeToast = "true";
            toast.setAttribute("role", "status");
            document.body.appendChild(toast);
        }
        if (realtimeToastMessage === text) {
            realtimeToastCount += 1;
        } else {
            realtimeToastMessage = text;
            realtimeToastCount = 1;
        }
        toast.textContent = realtimeToastCount > 1 ? `${text} (${realtimeToastCount})` : text;
        toast.classList.add("is-visible");
        window.clearTimeout(realtimeToastTimer);
        realtimeToastTimer = window.setTimeout(() => {
            toast.classList.remove("is-visible");
            realtimeToastMessage = "";
            realtimeToastCount = 0;
        }, 3600);
    }

    function buildWebSocketUrl(path) {
        const url = new URL(path, window.location.href);
        url.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        if (config.controlToken) url.searchParams.set("control_token", config.controlToken);
        if (config.language) url.searchParams.set("language", config.language);
        return url.toString();
    }

    function formatSeconds(value) {
        if (value === null || value === undefined) return "--:--";
        const seconds = Math.max(0, Number(value) || 0);
        const minutes = Math.floor(seconds / 60);
        const rest = seconds % 60;
        return `${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
    }

    function playerLabel(target) {
        return target === "p1" ? "P1" : target === "p2" ? "P2" : t("공통");
    }

    function setPrefix(setNumber) {
        if (!setNumber) return "";
        if (i18n.language === "en") return `Set ${setNumber} `;
        return `${setNumber}${t("세트")} `;
    }

    function cloneState() {
        return JSON.parse(JSON.stringify(state));
    }

    function stateVersion(source) {
        const version = Number(source && source.version);
        return Number.isFinite(version) ? version : 0;
    }

    function bumpLocalVersion() {
        state.version = stateVersion(state) + 1;
    }

    function keepEventsAndApplyState(nextState, options) {
        const incomingVersion = stateVersion(nextState);
        const currentVersion = stateVersion(state);
        if (!(options && options.force) && incomingVersion && currentVersion && incomingVersion <= currentVersion) {
            return false;
        }
        const previousEvents = state.events || [];
        applyLocalTimerBaseline(nextState);
        state = queuedActionBatch.length
            ? passiveInputs.projectPassiveInputs(nextState, queuedActionBatch.flatMap(item => passiveInputs.flattenActions(item.payload)))
            : nextState;
        if (!state.events) state.events = previousEvents;
        return true;
    }

    function timerRemainingSeconds(timerOverride) {
        const timer = timerOverride || state.timer || {};
        const duration = Number(timer.duration_seconds || 10);
        if (timer.is_running && timer.ends_at) {
            const endsAt = new Date(timer.ends_at).getTime();
            if (!Number.isNaN(endsAt)) {
                return Math.max(0, Math.min(duration, Math.ceil((endsAt - Date.now()) / 1000)));
            }
        }
        return Math.max(0, Math.min(duration, Number(timer.remaining_seconds ?? duration) || 0));
    }

    function applyLocalTimerBaseline(nextState) {
        const nextTimer = nextState && nextState.timer;
        if (!nextTimer) return;
        if (!nextTimer.is_running) {
            activeTimerSourceKey = null;
            return;
        }

        const sourceKey = nextTimer.started_at || nextTimer.ends_at || "running";
        const currentTimer = state.timer || {};
        const canKeepLocalTimer = (
            currentTimer.is_running
            && currentTimer.ends_at
            && (activeTimerSourceKey === sourceKey || activeTimerSourceKey === "local-pending")
        );

        if (canKeepLocalTimer) {
            nextTimer.started_at = currentTimer.started_at;
            nextTimer.ends_at = currentTimer.ends_at;
            nextTimer.remaining_seconds = timerRemainingSeconds(currentTimer);
            activeTimerSourceKey = sourceKey;
            return;
        }

        const duration = Number(nextTimer.duration_seconds || 10);
        const startedAt = new Date();
        const endsAt = new Date(startedAt.getTime() + duration * 1000);
        nextTimer.started_at = startedAt.toISOString();
        nextTimer.ends_at = endsAt.toISOString();
        nextTimer.remaining_seconds = duration;
        activeTimerSourceKey = sourceKey;
    }

    function setShortTimerDisplay() {
        const timer = state.timer || {};
        const duration = Number(timer.duration_seconds || 10);
        const remaining = timerRemainingSeconds();
        const shortTimer = document.querySelector("[data-battle-short-timer]");
        const timerButton = document.querySelector("[data-battle-action='timer']");
        const dangerRatio = timer.is_running ? Math.max(0, Math.min(1, 1 - (remaining / duration))) : 0;
        const dangerAlpha = (dangerRatio * 0.48).toFixed(3);
        if (shortTimer) {
            shortTimer.textContent = String(remaining);
            shortTimer.classList.toggle("is-danger", timer.is_running && remaining <= 3);
        }
        if (timerButton) {
            timerButton.classList.toggle("is-active", !!timer.is_running);
            timerButton.style.setProperty("--battle-timer-danger-color", `rgba(217, 105, 105, ${dangerAlpha})`);
        }
    }

    function actionLabel(event) {
        if (event.type === "hp") {
            const amount = Number(event.amount || 0);
            const sign = amount > 0 ? "+" : "";
            const absorbed = event.payload?.shield_absorbed;
            return `${playerLabel(event.target)} HP ${sign}${amount} → ${event.hp_after}` + (absorbed ? ` / ${t('보호막 흡수')} ${absorbed}` : '');
        }
        if (event.type === "fp") {
            const amount = Number(event.amount || 0);
            const sign = amount > 0 ? "+" : "";
            const after = event.payload && event.payload.after !== undefined ? event.payload.after : "";
            return event.payload && event.payload.reset
                ? `${playerLabel(event.target)} FP 초기화`
                : `${playerLabel(event.target)} FP ${sign}${amount} → ${after}`;
        }
        if (event.type === "undo") return `${playerLabel(event.target)} 체력 변경 되돌림` + (event.payload?.shield_restored ? ` / ${t('보호막 복원')} ${event.payload.shield_restored}` : '');
        if (event.type === "timer") return event.payload && event.payload.running ? "10초 타이머 시작" : "10초 타이머 정지";
        if (event.type === "sudden_death") {
            if (event.payload && event.payload.turn_advanced) {
                return `서든 데스 추가 턴 종료 / 남은 턴 ${event.payload.turns_remaining}`;
            }
            return event.payload && event.payload.enabled ? "서든 데스 진입" : "서든 데스 해제";
        }
        if (event.type === "set_report") {
            if (event.payload && event.payload.confirmed) {
                return `${playerLabel(event.target)} 세트 결과 확인`;
            }
            const setNumber = event.payload && event.payload.set_number ? setPrefix(event.payload.set_number) : "";
            return `${setNumber}${playerLabel(event.target)} ${t("승")}`;
        }
        if (event.type === "set_start") {
            return `${setPrefix(event.payload && event.payload.set_number ? event.payload.set_number : "")}${t("시작")}`;
        }
        if (event.type === "extra_time") {
            return `추가 시간 ${formatSeconds(event.amount || 0)}`;
        }
        if (event.type === "character") {
            return `${playerLabel(event.target)} 캐릭터 ${event.payload.character || "선택"}`;
        }
        if (event.type === "passive") {
            const label = event.payload && event.payload.label ? event.payload.label : "패시브";
            const note = event.payload && event.payload.note ? ` / ${event.payload.note}` : "";
            let valueText = "";
            if (event.payload && event.payload.value !== null && event.payload.value !== undefined) {
                const rawValue = event.payload.value;
                const displayValue = typeof rawValue === "boolean" ? (rawValue ? "ON" : "OFF") : rawValue;
                valueText = ` = ${displayValue}`;
            }
            const amount = event.amount ? ` ${event.amount > 0 ? "+" : ""}${event.amount}` : "";
            return `${playerLabel(event.target)} ${label}${amount}${valueText}${note}`;
        }
        return event.type;
    }

    function setControlDisabled() {
        document.querySelectorAll('[data-player-passives]').forEach((holder) => {
            if (state.party) holder.inert = !state.can_control || partyExchangeBusy;
        });
        document.querySelectorAll("[data-hp-target], [data-fp-target], [data-fp-reset], [data-shield-target], [data-shield-reset], [data-pad-target]").forEach((button) => {
            const target = button.dataset.padTarget || button.dataset.hpTarget || button.dataset.fpTarget || button.dataset.fpReset || button.dataset.shieldTarget || button.dataset.shieldReset;
            const player = target && state.players ? state.players[target] : null;
            button.disabled = !state.can_control || state.is_expired || !player || !player.character || partyExchangeBusy;
        });
        document.querySelectorAll("[data-battle-action='timer'], [data-battle-action='undo'], [data-battle-reset]").forEach((button) => {
            button.disabled = !state.can_control || state.is_expired || partyExchangeBusy;
        });
        const suddenButton = document.querySelector("[data-battle-action='sudden']");
        if (suddenButton) {
            suddenButton.disabled = !state.can_sudden_death || state.is_expired;
            suddenButton.classList.toggle("is-active", state.sudden_death);
            suddenButton.textContent = state.sudden_death ? t("서든 데스 해제") : t("서든 데스");
        }
        document.querySelectorAll("[data-report-set]").forEach((button) => {
            const setState = state.set || {};
            const alreadyReported = (
                (setState.report_side === "p1" && setState.player1_confirmed)
                || (setState.report_side === "p2" && setState.player2_confirmed)
            );
            button.disabled = state.sudden_death || !setState.can_report || !setState.winner_candidate || setState.ambiguous_result || alreadyReported;
            button.hidden = state.type !== "tournament" || state.sudden_death;
            button.textContent = alreadyReported ? t("보고 완료") : t("결과 보고");
        });
        document.querySelectorAll("[data-extra-time]").forEach((button) => {
            button.disabled = !(state.set && state.set.can_add_time);
        });
    }

    function renderCharacter(target) {
        const player = state.players[target];
        const panel = document.querySelector(`[data-player-panel="${target}"]`);
        if (!panel) return;

        if (!player.character || !player.character.img) {
            panel.style.removeProperty("--battle-character-bg");
            panel.classList.remove("has-character-bg");
            return;
        }

        const imageUrl = String(player.character.img).replaceAll('"', "%22");
        panel.style.setProperty("--battle-character-bg", `url("${imageUrl}")`);
        panel.classList.add("has-character-bg");
    }

    function clampRatio(value) {
        return Math.max(0, Math.min(1, Number(value) || 0));
    }

    function updatePlayerHpColor(target, player) {
        const panel = document.querySelector(`[data-player-panel="${target}"]`);
        if (!panel) return;
        const rawInitialHp = Number(player.initial_hp || 0);
        const ratio = rawInitialHp > 0 ? clampRatio(Number(player.hp || 0) / rawInitialHp) : 0.5;
        const hue = Math.round(4 + (ratio * 136));
        panel.style.setProperty("--battle-hp-ratio", ratio.toFixed(3));
        panel.style.setProperty("--battle-hp-color", `hsl(${hue} 58% 52%)`);
        panel.style.setProperty("--battle-hp-strong-color", `hsl(${hue} 78% 62%)`);
    }

    function handLimitForPlayer(player) {
        const character = player && player.character;
        if (!character) return null;
        const table = character.hand_table || {};
        const hp = Number(player.hp || 0);
        const thresholds = Object.keys(table)
            .map((key) => Number(key))
            .filter((value) => Number.isFinite(value))
            .sort((a, b) => a - b);
        if (thresholds.length) {
            for (const threshold of thresholds) {
                if (hp <= threshold) return table[String(threshold)] ?? table[threshold];
            }
            const highest = thresholds[thresholds.length - 1];
            return table[String(highest)] ?? table[highest];
        }
        return character.hand_limit;
    }

    function showHpDelta(target, amount) {
        if (!amount) return;
        if (window.calculatorFeedback) return;
        const hpBox = document.querySelector(`[data-player-hp="${target}"]`)?.closest("[data-hp-box]");
        if (!hpBox) return;
        const badge = document.createElement("span");
        badge.className = `v2-battle-hp-delta ${amount > 0 ? "is-heal" : "is-damage"}`;
        badge.textContent = `${amount > 0 ? "+" : ""}${amount}`;
        hpBox.querySelectorAll(".v2-battle-hp-delta").forEach((node) => node.remove());
        hpBox.appendChild(badge);
        window.setTimeout(() => badge.remove(), 1150);
    }

    function makePassiveApi(target, root, options) {
        const player = state.players[target];
        const passiveState = player.passive_state || {};
        return {
            target,
            root,
            options: options || {},
            state,
            player,
            passiveState,
            canControl: state.can_control && !state.is_expired,
            renderShieldControls() { renderShieldControls(target, root); },
            action(payload) {
                const actionPayload = { action: "passive", target, ...(payload || {}) };
                return postAction(actionPayload, optimisticPassive(target, actionPayload));
            },
            increment(key, delta, label) {
                const actionPayload = { action: "passive", target, key, delta: Number(delta || 1), label: label || key };
                return postAction(actionPayload, optimisticPassive(target, actionPayload));
            },
            set(key, value, label) {
                const actionPayload = { action: "passive", target, key, value, label: label || key };
                return postAction(actionPayload, optimisticPassive(target, actionPayload));
            },
            note(key, note, label) {
                const actionPayload = { action: "passive", target, key: key || "memo", note, label: label || key || "메모" };
                return postAction(actionPayload, optimisticPassive(target, actionPayload));
            },
            dispatch(payload) {
                const actions = payload.action === "batch" ? payload.actions || [] : [payload];
                return postAction(payload, (draft) => {
                    actions.forEach((item) => {
                        if (item.action === "passive") optimisticPassive(item.target || target, item)(draft);
                    });
                });
            },
            get(key, fallback) {
                const entry = passiveState[String(key)] || {};
                if (entry.value !== undefined) return entry.value;
                if (entry.count !== undefined) return entry.count;
                return fallback;
            },
        };
    }

    function renderPassives(target) {
        const holder = document.querySelector(`[data-player-passives="${target}"]`);
        if (!holder) return;
        const player = state.players[target];
        holder.classList.toggle('has-shield-controls', shields.supportsShield(player));
        // 상태가 그대로면 다시 그리지 않아 누르는 중인 버튼과 스크롤 위치를 지킨다.
        const frame = JSON.stringify([player.character?.id, player.character?.trait_card_id, player.hp, player.passive_state, state.can_control, state.is_expired, partyExchangeBusy]);
        if (characterPassiveFrames.get(target) === frame) return;
        characterPassiveFrames.set(target, frame);
        if (window.calculatorTray) window.calculatorTray.render(makePassiveApi(target, holder, {}));
        else holder.replaceChildren();
        renderShieldControls(target, holder);
    }

    const stepText = (amount) => window.calculatorDisplay?.label(amount) || (amount > 0 ? '+' : '−') + Math.abs(amount);
    function renderShieldControls(target, passiveHolder) {
        // 보호막 줄은 HP 버튼 아래 자리(data-shield-slot)에 둔다. 자리가 없으면 패시브 칸에 붙인다.
        const holder = document.querySelector(`[data-shield-slot="${target}"]`) || passiveHolder;
        holder.querySelectorAll(':scope > .v2-shield-controls').forEach(column => column.remove());
        if (!shields.supportsShield(state.players[target])) return;
        const column = document.createElement('div');
        column.className = 'v2-shield-controls';
        // 보호막 줄은 파란 버튼 셋으로 −100 · RESET · +100만 적는다(화면 배치는 CSS order).
        for (const [kind, step, text] of [['shield', 100, stepText(100)], ['reset', 0, 'RESET'], ['shield', -100, stepText(-100)]]) {
            const button = document.createElement('button');
            button.type = 'button'; button.className = 'v2-shield-button';
            button.textContent = text; button.dataset.queueLabel = text;
            button.setAttribute('aria-label', playerLabel(target) + ' ' + t('보호막') + ' ' + (step ? (step > 0 ? '+100' : '-100') : t('초기화')));
            if (kind === 'reset') button.dataset.shieldReset = target;
            else { button.dataset.shieldTarget = target; button.dataset.shieldStep = step; }
            column.append(button);
        }
        holder.append(column);
        updateQueuedButtons('shield', target, pendingShield.get(target)?.amount || 0);
    }

    function renderCharacterSelectors() {
        const holder = document.querySelector("[data-character-selectors]");
        if (!holder) return;
        holder.replaceChildren();

        ["p1", "p2"].forEach((target) => {
            const player = state.players[target];
            const options = characterOptions[target] || { can_choose: false, options: [] };
            if (player.character || !state.can_control || !options.can_choose || !options.options.length) return;

            const field = document.createElement("label");
            field.className = "v2-battle-character-select";
            const span = document.createElement("span");
            span.textContent = `${playerLabel(target)} ${t("캐릭터")}`;
            const select = document.createElement("select");
            const empty = document.createElement("option");
            empty.value = "";
            empty.textContent = t("선택");
            select.appendChild(empty);
            options.options.forEach((character) => {
                const option = document.createElement("option");
                option.value = character.id;
                option.textContent = character.name;
                select.appendChild(option);
            });
            select.addEventListener("change", () => {
                if (select.value) {
                    postAction({ action: "character", target, character_id: select.value });
                }
            });
            field.append(span, select);
            holder.appendChild(field);
        });
    }

    function renderHistory() {
        const holder = document.querySelector("[data-battle-history]");
        if (!holder) return;
        holder.replaceChildren();
        document.querySelectorAll("[data-history-target]").forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.historyTarget === historyFilter));
        });
        // 시뮬레이터 기록과 같은 형식: 최신이 위, 플레이어별 색 배경, 오른쪽에 증감치, 전체 사건은 구분선.
        const model = window.CalculatorLog;
        const rows = model
            ? model.calculatorLogRows({ ...state, events: state.events || [] }, t)
            : [];
        const visible = rows.filter((row) => historyFilter === "all" || row.target === historyFilter);
        if (!visible.length) {
            const empty = document.createElement("li");
            empty.className = "lc-log-empty";
            empty.textContent = t("표시할 기록이 없습니다.");
            holder.appendChild(empty);
            return;
        }
        visible.forEach((row) => {
            const item = document.createElement("li");
            if (!row.target) {
                item.className = "lc-log-divider" + (row.undone ? " is-undone" : "");
                const text = document.createElement("span");
                text.textContent = [row.title, row.detail].filter(Boolean).join(" · ");
                item.appendChild(text);
                holder.appendChild(item);
                return;
            }
            item.className = `lc-log is-${row.target}` + (row.undone ? " is-undone" : "");
            const body = document.createElement("span");
            body.className = "lc-log-text";
            const title = document.createElement("strong");
            title.textContent = row.title + (row.undone ? ` · ${t("되돌림")}` : "");
            const meta = document.createElement("small");
            meta.textContent = [state.players?.[row.target]?.name, row.detail, row.time].filter(Boolean).join(" · ");
            body.append(title, meta);
            item.appendChild(body);
            if (row.delta) {
                const delta = document.createElement("b");
                delta.className = "lc-log-delta " + (row.delta.amount > 0 ? "is-plus" : "is-minus");
                delta.textContent = `${row.delta.label} ${row.delta.amount > 0 ? "+" : "−"}${Math.abs(row.delta.amount)}`.trim();
                item.appendChild(delta);
            }
            holder.appendChild(item);
        });
    }

    function renderState() {
        window.dispatchEvent(new CustomEvent("lumen-calculator-state", {detail: state}));
        if (state.party) {
            if (!lastPartyCompleted && state.party.completed && config.controlToken) {
                window.setTimeout(() => location.assign(state.party.return_url), 0);
            }
            lastPartyCompleted = state.party.completed;
            const counter = document.querySelector('[data-party-exchanges]');
            const complete = document.querySelector('[data-party-exchange]');
            const help = document.querySelector('[data-party-calculator-help]');
            if (counter) counter.textContent = `${state.party.exchanges}/2`;
            if (complete) {
                complete.disabled = !state.can_control || state.party.completed || partyExchangeBusy;
                complete.textContent = state.party.completed ? '전투 종료' : `${state.party.exchanges + 1}번째 공방 완료`;
            }
            if (help) help.textContent = state.party.completed ? '전투가 끝났습니다. 참가자 한 명이 파티에서 결과를 제출해주세요.' : 'HP·FP 입력 후 공방 완료를 눌러주세요. 첫 공방에서 기절하면 바로 종료됩니다.';
        }
        document.querySelectorAll("[data-player-name]").forEach((node) => {
            node.textContent = state.players[node.dataset.playerName].name;
        });
        ["p1", "p2"].forEach((target) => {
            const player = state.players[target];
            const hp = document.querySelector(`[data-player-hp="${target}"]`);
            const fp = document.querySelector(`[data-player-fp="${target}"]`);
            const hand = document.querySelector(`[data-player-hand="${target}"]`);
            const previousHp = lastRenderedHp.get(target);
            if (previousHp !== undefined && Number(player.hp) !== Number(previousHp)) {
                showHpDelta(target, Number(player.hp) - Number(previousHp));
            }
            lastRenderedHp.set(target, Number(player.hp));
            const shieldNow = shields.shieldAmount(player);
            const shieldBefore = lastRenderedShield.get(target);
            lastRenderedShield.set(target, shieldNow);
            if (hp) {
                hp.textContent = player.hp;
                const shield = shields.shieldAmount(player);
                hp.classList.toggle('has-shield', shield > 0);
                if (shield) {
                    const badge = document.createElement('span');
                    badge.className = 'v2-battle-shield-value'; badge.textContent = '+' + shield;
                    badge.setAttribute('aria-label', t('보호막') + ' ' + shield);
                    hp.append(badge);
                }
            }
            // 직전 체력에서 줄어드는 연출과 소리(calculator-feedback.js)
            window.calculatorFeedback?.update(target, {hp: Number(player.hp), before: previousHp, initial: Number(player.initial_hp || 0), shield: shieldNow, shieldBefore, sudden: !!state.sudden_death});
            if (fp) {
                const value = document.createElement("strong");
                value.textContent = player.fp > 0 ? `+${player.fp}` : String(player.fp);
                fp.classList.toggle("is-positive", Number(player.fp || 0) > 0);
                fp.classList.toggle("is-negative", Number(player.fp || 0) < 0);
                fp.classList.toggle("is-zero", Number(player.fp || 0) === 0);
                fp.replaceChildren(value);
            }
            if (hand) {
                const limit = handLimitForPlayer(player);
                hand.textContent = limit ? `${t("손패")} ${limit}` : t("손패 -");
            }
            renderCharacter(target);
            updatePlayerHpColor(target, player);
            renderPassives(target);
        });

        const roundTimeLarge = document.querySelector("[data-battle-round-time-large]");
        if (roundTimeLarge) {
            roundTimeLarge.textContent = state.round_timer.ends_at
                ? formatSeconds(state.round_timer.remaining_seconds)
                : "--:--";
            roundTimeLarge.classList.toggle("is-danger", !!state.round_timer.is_over);
        }
        setShortTimerDisplay();
        const setStatus = document.querySelector("[data-battle-set-status]");
        if (setStatus) {
            const setState = state.set || {};
            if (state.sudden_death) {
                setStatus.textContent = `SD ${state.sudden_death_turns_remaining || 0}${t("턴")}`;
            } else {
                setStatus.textContent = state.type === "tournament"
                    ? `${setState.current_number || 1}S ${setState.score ? setState.score.p1 : 0}:${setState.score ? setState.score.p2 : 0}`
                    : t("게임 시간");
            }
        }
        const extraTimePanel = document.querySelector("[data-extra-time-panel]");
        if (extraTimePanel) {
            extraTimePanel.hidden = !(state.set && state.set.can_add_time);
        }
        renderSetPanel();
        renderPresence();

        document.body.classList.toggle("v2-battle-readonly", !state.can_control);
        document.body.classList.toggle("v2-battle-history-open", historyOpen);
        renderCharacterSelectors();
        if (historyOpen) renderHistory();
        setControlDisabled();
    }

    function renderPresence() {
        const holder = document.querySelector("[data-battle-presence]");
        if (!holder) return;
        const presence = state.presence || {};
        holder.innerHTML = `
            <span>${t("조작")} <strong>${Number(presence.control || 0)}</strong></span>
            <span>${t("관전")} <strong>${Number(presence.viewer || 0)}</strong></span>
        `;
    }

    function renderSetPanel() {
        const panel = document.querySelector("[data-battle-set-panel]");
        if (!panel) return;
        panel.replaceChildren();
        panel.hidden = true;
        if (state.type !== "tournament") {
            if (!state.sudden_death) return;
        }
        const setState = state.set || {};
        if (state.sudden_death) {
            panel.hidden = false;
            const title = document.createElement("strong");
            title.textContent = t("서든 데스");
            const note = document.createElement("span");
            const turns = Number(state.sudden_death_turns_remaining || 0);
            note.textContent = turns > 0
                ? `${t("남은 추가 턴")} ${turns}${t("턴")}`
                : t("추가 턴 종료");
            panel.append(title, note);
            if (state.can_control && turns > 0) {
                const actions = document.createElement("div");
                actions.className = "v2-battle-force-actions";
                const button = document.createElement("button");
                button.type = "button";
                button.className = "v2-button v2-button-primary";
                button.textContent = t("추가 턴 종료");
                button.addEventListener("click", () => postAction({ action: "sudden_turn" }));
                actions.appendChild(button);
                panel.appendChild(actions);
            }
            return;
        }
        if (setState.can_force && setState.winner_candidate && !setState.ambiguous_result) {
            panel.hidden = false;
            const actions = document.createElement("div");
            actions.className = "v2-battle-force-actions";
            const button = document.createElement("button");
            button.type = "button";
            button.className = "v2-button v2-button-primary";
            button.textContent = t("결과 확정");
            button.title = `${playerLabel(setState.winner_candidate)} ${t("승으로 확정")}`;
            button.addEventListener("click", () => {
                postAction({ action: "force_set_result", winner: setState.winner_candidate });
            });
            actions.appendChild(button);
            panel.appendChild(actions);
        }
    }

    function setHistoryOpen(nextOpen) {
        historyOpen = nextOpen;
        document.body.classList.toggle("v2-battle-history-open", historyOpen);
        document.querySelectorAll("[data-history-toggle]").forEach((button) => {
            button.setAttribute("aria-expanded", String(historyOpen));
        });
        if (historyOpen) fetchHistory(true);
    }

    function setShareOpen(nextOpen) {
        shareOpen = nextOpen;
        document.body.classList.toggle("v2-battle-share-open", shareOpen);
    }

    function canSendSocketAction() {
        return !!(socketReady && socket && "WebSocket" in window && socket.readyState === WebSocket.OPEN);
    }

    function postSocketAction(payload) {
        if (!canSendSocketAction()) {
            return Promise.reject(new Error(t("실시간 연결이 복구되는 중입니다.")));
        }

        const requestId = String(nextRequestId++);
        return new Promise((resolve, reject) => {
            const timeout = window.setTimeout(() => {
                pendingSocketActions.delete(requestId);
                reject(new Error(t("요청 응답 시간이 초과되었습니다.")));
            }, SOCKET_ACTION_TIMEOUT_MS);
            pendingSocketActions.set(requestId, { resolve, reject, timeout });
            try {
                socket.send(JSON.stringify({
                    type: "action",
                    request_id: requestId,
                    payload: { ...payload, control_token: config.controlToken || "" },
                }));
            } catch (error) {
                window.clearTimeout(timeout);
                pendingSocketActions.delete(requestId);
                reject(error);
            }
        });
    }

    function isBatchableAction(payload) {
        return ["hp", "fp", "fp_reset", "shield", "shield_reset", "passive"].includes(payload && payload.action) || passiveInputs.isPassiveInput(payload);
    }

    function flushActionBatch() {
        if (!queuedActionBatch.length) return Promise.resolve(null);
        if (!canSendSocketAction()) {
            showRealtimeToast(t("실시간 연결이 복구되는 중입니다."));
            return Promise.resolve(null);
        }
        if (actionBatchTimer) {
            window.clearTimeout(actionBatchTimer);
            actionBatchTimer = null;
        }
        const batch = queuedActionBatch;
        const rollbackState = queuedActionRollbackState;
        queuedActionBatch = [];
        queuedActionRollbackState = null;
        return postSocketAction({
            action: "batch",
            actions: passiveInputs.compactPassiveActions(batch.map((item) => item.payload)),
        })
            .then((result) => {
                batch.forEach((item) => item.resolve(result));
                return result;
            })
            .catch((error) => {
                if (rollbackState && error && error.serverRejected) {
                    keepEventsAndApplyState(rollbackState, { force: true });
                    pollState(true);
                    renderState();
                }
                showRealtimeToast(error && error.message ? error.message : t("네트워크 오류가 발생했습니다."));
                batch.forEach((item) => item.resolve(null));
                return null;
            });
    }

    function queueBatchAction(payload, rollbackState) {
        if (!queuedActionRollbackState && rollbackState) {
            queuedActionRollbackState = rollbackState;
        }
        const promise = new Promise((resolve, reject) => {
            queuedActionBatch.push({ payload, resolve, reject });
        });
        if (actionBatchTimer) window.clearTimeout(actionBatchTimer);
        actionBatchTimer = window.setTimeout(flushActionBatch, ACTION_BATCH_DELAY_MS);
        return promise;
    }

    function postAction(payload, optimisticUpdate, rollbackState) {
        const previousState = rollbackState || (optimisticUpdate ? cloneState() : null);
        if (optimisticUpdate) {
            optimisticUpdate(state);
            if (!isBatchableAction(payload) || !queuedActionBatch.length) {
                bumpLocalVersion();
            }
            renderState();
        }
        if (optimisticUpdate && isBatchableAction(payload)) {
            return queueBatchAction(payload, previousState);
        }
        const request = flushActionBatch().then(() => postSocketAction(payload));
        return request.catch((error) => {
            if (previousState && error && error.serverRejected) {
                keepEventsAndApplyState(previousState, { force: true });
                pollState(true);
                renderState();
            }
            showRealtimeToast(error && error.message ? error.message : t("네트워크 오류가 발생했습니다."));
        });
    }

    function optimisticHp(target, amount) {
        return (draft) => {
            if (!draft.players || !draft.players[target]) return;
            const player = draft.players[target];
            shields.applyHealthDelta(player, amount);
            if (player.character) player.character.hand_limit = handLimitForPlayer(player);
            draft.suggested_winner = "";
            if (draft.players.p1.hp <= 0 && draft.players.p2.hp > 0) draft.suggested_winner = "p2";
            if (draft.players.p2.hp <= 0 && draft.players.p1.hp > 0) draft.suggested_winner = "p1";
            if (draft.set) {
                draft.set.winner_candidate = draft.suggested_winner;
                draft.set.ambiguous_result = draft.players.p1.hp <= 0 && draft.players.p2.hp <= 0;
                draft.set.player1_confirmed = false;
                draft.set.player2_confirmed = false;
            }
        };
    }

    function optimisticFp(target, amount) {
        return (draft) => {
            if (!draft.players || !draft.players[target]) return;
            draft.players[target].fp += amount;
        };
    }

    function optimisticShield(target, amount, reset = false) {
        return draft => {
            const player = draft.players?.[target];
            if (player && shields.supportsShield(player)) shields.setShield(player, reset ? 0 : shields.shieldAmount(player) + amount);
        };
    }

    function optimisticFpReset(target) {
        return (draft) => {
            if (!draft.players || !draft.players[target]) return;
            draft.players[target].fp = 0;
        };
    }

    function optimisticTimer() {
        return (draft) => {
            const timer = draft.timer || {};
            const duration = Number(timer.duration_seconds || 10);
            if (timer.is_running) {
                timer.started_at = null;
                timer.ends_at = null;
                timer.remaining_seconds = duration;
                timer.is_running = false;
                activeTimerSourceKey = null;
            } else {
                const startedAt = new Date();
                const endsAt = new Date(startedAt.getTime() + duration * 1000);
                timer.started_at = startedAt.toISOString();
                timer.ends_at = endsAt.toISOString();
                timer.remaining_seconds = duration;
                timer.is_running = true;
                activeTimerSourceKey = "local-pending";
            }
            draft.timer = timer;
        };
    }

    function optimisticSuddenDeath(enabled) {
        return (draft) => {
            draft.sudden_death = !!enabled;
            draft.sudden_death_turns_remaining = enabled ? 3 : 0;
            if (enabled && draft.players) {
                ["p1", "p2"].forEach((target) => {
                    if (!draft.players[target]) return;
                    const player = draft.players[target];
                    player.hp = 1000;
                    player.fp = 0;
                    player.passive_state = {};
                    if (player.character) player.character.hand_limit = handLimitForPlayer(player);
                });
            }
        };
    }

    function optimisticPassive(target, payload) {
        return (draft) => {
            const player = draft.players && draft.players[target];
            if (!player) return;
            const passiveState = player.passive_state || {};
            const key = String(payload.key || "memo").slice(0, 80);
            const current = { ...(passiveState[key] || {}) };
            const delta = Number(payload.delta || 0);
            if (delta) current.count = Math.max(0, Number(current.count || 0) + delta);
            if ("value" in payload) current.value = payload.value;
            if (payload.note) current.last_note = String(payload.note).slice(0, 200);
            if (payload.label) current.label = String(payload.label).slice(0, 80);
            passiveState[key] = current;
            player.passive_state = passiveState;
        };
    }

    function fetchHistory(force) {
        if (!config.eventsUrl || (!force && historyLoaded)) {
            renderHistory();
            return Promise.resolve();
        }
        const url = new URL(config.eventsUrl, window.location.origin);
        if (config.controlToken) url.searchParams.set("control_token", config.controlToken);
        return fetch(url)
            .then((response) => response.json())
            .then((data) => {
                state.events = Array.isArray(data.events) ? data.events : [];
                historyLoaded = true;
                renderHistory();
            })
            .catch(() => {
                historyLoaded = true;
                renderHistory();
            });
    }

    function pollState(forceFull) {
        const url = new URL(config.stateUrl, window.location.origin);
        if (config.controlToken) url.searchParams.set("control_token", config.controlToken);
        if (!forceFull && stateVersion(state)) url.searchParams.set("since_version", stateVersion(state));
        return fetch(url)
            .then((response) => response.json())
            .then((nextState) => {
                pollingDelayMs = POLLING_INITIAL_DELAY_MS;
                if (nextState && nextState.unchanged) {
                    if (nextState.presence) {
                        state.presence = nextState.presence;
                        renderPresence();
                    }
                    return nextState;
                }
                keepEventsAndApplyState(nextState);
                renderState();
                if (historyOpen) fetchHistory(true);
                return nextState;
            })
            .catch(() => {
                pollingDelayMs = Math.min(POLLING_MAX_DELAY_MS, Math.max(POLLING_INITIAL_DELAY_MS, pollingDelayMs * 2));
                return null;
            });
    }

    function schedulePollingFallback(delay) {
        if (!pollingActive) return;
        window.clearTimeout(pollingTimer);
        pollingTimer = window.setTimeout(() => {
            pollState().finally(() => {
                if (pollingActive) schedulePollingFallback(pollingDelayMs);
            });
        }, delay);
    }

    function startPollingFallback() {
        if (pollingActive) return;
        pollingActive = true;
        pollingDelayMs = POLLING_INITIAL_DELAY_MS;
        pollState().finally(() => {
            if (pollingActive) schedulePollingFallback(pollingDelayMs);
        });
    }

    function stopPollingFallback() {
        pollingActive = false;
        if (!pollingTimer) return;
        window.clearTimeout(pollingTimer);
        pollingTimer = null;
    }

    function resolveSocketAction(message) {
        if (!message.request_id) return;
        const pending = pendingSocketActions.get(String(message.request_id));
        if (!pending) return;
        window.clearTimeout(pending.timeout);
        pendingSocketActions.delete(String(message.request_id));
        if (message.type === "error" || message.ok === false) {
            const error = new Error(message.error || t("요청을 처리하지 못했습니다."));
            error.serverRejected = true;
            pending.reject(error);
            return;
        }
        pending.resolve(message);
    }

    function rejectPendingSocketActions(message) {
        pendingSocketActions.forEach((pending) => {
            window.clearTimeout(pending.timeout);
            pending.reject(new Error(message));
        });
        pendingSocketActions.clear();
    }

    function connectSocket() {
        if (!config.wsPath || !("WebSocket" in window)) {
            startPollingFallback();
            return;
        }

        window.clearTimeout(reconnectTimer);
        socket = new WebSocket(buildWebSocketUrl(config.wsPath));

        socket.addEventListener("open", () => {
            window.characterCalculator?.suppressMotion();
            socketReady = true;
            reconnectAttempts = 0;
            stopPollingFallback();
            flushActionBatch();
        });

        socket.addEventListener("message", (event) => {
            let message = null;
            try {
                message = JSON.parse(event.data);
            } catch (error) {
                return;
            }

            if (message.type === "state" && message.state) {
                keepEventsAndApplyState(message.state);
                renderState();
                if (historyOpen) fetchHistory(true);
                return;
            }
            if (message.type === "presence" && message.presence) {
                state.presence = message.presence;
                renderPresence();
                return;
            }
            if (message.type === "warning") {
                showRealtimeToast(message.message || t("요청이 너무 빠르게 반복되고 있습니다."));
                return;
            }
            if (message.type === "action_ack" || message.type === "error") {
                resolveSocketAction(message);
            }
        });

        socket.addEventListener("close", () => {
            socketReady = false;
            rejectPendingSocketActions(t("계산기 연결이 끊겼습니다."));
            if (reconnectAttempts >= 5) {
                startPollingFallback();
                return;
            }
            const delay = Math.min(10000, 1000 * (2 ** reconnectAttempts));
            reconnectAttempts += 1;
            reconnectTimer = window.setTimeout(connectSocket, delay);
        });

        socket.addEventListener("error", () => {
            socketReady = false;
        });
    }

    function formatQueuedAmount(amount) {
        return amount > 0 ? `+${amount}` : String(amount);
    }

    function buttonBaseText(button) {
        if (button.dataset.queueLabel) return button.dataset.queueLabel;
        return Number(button.dataset.hpStep || button.dataset.fpStep || 0) > 0 ? "+" : "-";
    }

    function queuedButtonConfig(kind) {
        if (kind === 'shield') return { targetAttr: 'shieldTarget', stepAttr: 'shieldStep', selector: 'data-shield-target' };
        if (kind === "hp") {
            return { targetAttr: "hpTarget", stepAttr: "hpStep", selector: "data-hp-target" };
        }
        return { targetAttr: "fpTarget", stepAttr: "fpStep", selector: "data-fp-target" };
    }

    function updateQueuedButtons(kind, target, amount) {
        const configForKind = queuedButtonConfig(kind);
        if (kind === "hp") {
            updateQueuedHpBadge(target, amount);
        }
        document.querySelectorAll(`[${configForKind.selector}="${target}"]`).forEach((button) => {
            const step = Number(button.dataset[configForKind.stepAttr] || 0);
            const isActiveDirection = (amount > 0 && step > 0) || (amount < 0 && step < 0);
            button.textContent = kind === 'shield' && isActiveDirection ? buttonBaseText(button) + '\n' + formatQueuedAmount(amount) : kind === "fp" && isActiveDirection ? formatQueuedAmount(amount) : buttonBaseText(button);
        });
    }

    function updateQueuedHpBadge(target, amount) {
        const hpBox = document.querySelector(`[data-player-hp="${target}"]`)?.closest("[data-hp-box]");
        if (!hpBox) return;
        hpBox.querySelectorAll(".v2-battle-hp-pending").forEach((node) => node.remove());
        if (!amount) return;
        const badge = document.createElement("span");
        badge.className = `v2-battle-hp-pending ${amount > 0 ? "is-heal" : "is-damage"}`;
        badge.textContent = formatQueuedAmount(amount);
        hpBox.appendChild(badge);
    }

    function clearQueuedDelta(queue, kind, target) {
        const queued = queue.get(target);
        if (queued && queued.timer) window.clearTimeout(queued.timer);
        queue.delete(target);
        updateQueuedButtons(kind, target, 0);
    }

    function clearPendingLocalAdjustments() {
        Array.from(pendingHp.keys()).forEach((target) => clearQueuedDelta(pendingHp, "hp", target));
        Array.from(pendingFp.keys()).forEach((target) => clearQueuedDelta(pendingFp, "fp", target));
        Array.from(pendingShield.keys()).forEach((target) => clearQueuedDelta(pendingShield, "shield", target));
        if (actionBatchTimer) {
            window.clearTimeout(actionBatchTimer);
            actionBatchTimer = null;
        }
        queuedActionBatch.forEach((item) => item.resolve(null));
        queuedActionBatch = [];
        queuedActionRollbackState = null;
    }

    function queueDelta(queue, kind, target, step, delay, action, optimisticUpdate) {
        if (kind === 'hp' && pendingShield.has(target)) flushResourceDelta(pendingShield, 'shield', target, optimisticShield);
        if (kind === 'shield' && pendingHp.has(target)) flushResourceDelta(pendingHp, 'hp', target, optimisticHp);
        const queued = queue.get(target) || { amount: 0, timer: null };
        // 회복은 최대 체력까지만 쌓는다.
        const room = kind === 'hp' && step > 0 ? shields.healRoom(state.players[target], queued.amount) : Infinity;
        queued.amount += Math.min(step, room);
        window.clearTimeout(queued.timer);

        if (!queued.amount) {
            clearQueuedDelta(queue, kind, target);
            return;
        }

        updateQueuedButtons(kind, target, queued.amount);
        queued.timer = window.setTimeout(() => {
            const amount = queued.amount;
            const rollbackState = cloneState();
            clearQueuedDelta(queue, kind, target);
            postAction(
                { action, target, amount },
                optimisticUpdate(target, amount),
                rollbackState,
            );
        }, delay);
        queue.set(target, queued);
    }

    function flushResourceDelta(queue, kind, target, optimistic) {
        const queued = queue.get(target);
        if (!queued?.amount) return;
        const amount = queued.amount;
        clearQueuedDelta(queue, kind, target);
        postAction({action: kind, target, amount}, optimistic(target, amount));
    }

    document.addEventListener('click', event => {
        const button = event.target.closest('[data-shield-target], [data-shield-reset]');
        if (!button || button.disabled || !state.can_control || state.is_expired || partyExchangeBusy) return;
        const target = button.dataset.shieldTarget || button.dataset.shieldReset;
        if (!shields.supportsShield(state.players[target])) return;
        if (button.dataset.shieldReset) {
            flushResourceDelta(pendingHp, 'hp', target, optimisticHp);
            flushResourceDelta(pendingShield, 'shield', target, optimisticShield);
            postAction({action: 'shield_reset', target}, optimisticShield(target, 0, true));
        } else queueDelta(pendingShield, 'shield', target, Number(button.dataset.shieldStep), 900, 'shield', optimisticShield);
    });

    let partyExchangeBusy = false;
    let lastPartyCompleted = state.party ? state.party.completed : true;
    async function flushPartyDeltas() {
        const actions = [];
        for (const [kind, queue] of [['hp', pendingHp], ['fp', pendingFp], ['shield', pendingShield]]) {
            for (const [target, queued] of queue) {
                if (queued.amount) actions.push({action: kind, target, amount: queued.amount});
                clearQueuedDelta(queue, kind, target);
            }
        }
        const hadBatch = queuedActionBatch.length > 0;
        const batchResult = await flushActionBatch();
        if (hadBatch && !batchResult) throw new Error('입력 저장을 확인하지 못했습니다. 다시 시도해주세요.');
        if (actions.length) {
            const result = await postAction({action: 'batch', actions});
            if (!result) throw new Error('HP·FP 입력 저장을 확인하지 못했습니다. 다시 시도해주세요.');
        }
    }
    document.querySelector('[data-party-exchange]')?.addEventListener('click', async () => {
        if (partyExchangeBusy || !state.can_control || !state.party) return;
        partyExchangeBusy = true;
        renderState();
        try {
            await flushPartyDeltas();
            await postAction({action: 'party_exchange', expected_exchange: state.party.exchanges});
        } catch (error) { showRealtimeToast(error.message); }
        finally { partyExchangeBusy = false; renderState(); }
    });
    document.querySelectorAll('[data-party-return]').forEach(link => link.addEventListener('click', async (event) => {
        if (!state.can_control) return;
        event.preventDefault();
        const href = event.currentTarget.href;
        try { await flushPartyDeltas(); location.assign(href); }
        catch (error) { showRealtimeToast(error.message); }
    }));

    // 모으지 않고 바로 보내는 조작: 8버튼, 3버튼 텐키, 자율 레이아웃
    function applyNow(target, kind, amount) {
        const player = state.players?.[target];
        if (!state.can_control || state.is_expired || partyExchangeBusy || !player?.character) return;
        flushResourceDelta(pendingShield, 'shield', target, optimisticShield);
        flushResourceDelta(pendingHp, 'hp', target, optimisticHp);
        if (kind === 'hp_set') {
            // 체력 텐키: 입력한 값이 체력이 되도록 차이만큼 보낸다. 보호막은 그대로 둔다.
            const current = state.players[target];
            for (const input of window.CalculatorPadModel.hpSetInputs(current.hp, shields.shieldAmount(current), amount)) {
                const optimistic = input.kind === 'hp' ? optimisticHp : optimisticShield;
                postAction({action: input.kind, target, amount: input.amount}, optimistic(target, input.amount), cloneState());
            }
        } else if (kind === 'fp') {
            flushResourceDelta(pendingFp, 'fp', target, optimisticFp);
            postAction({action: 'fp', target, amount}, optimisticFp(target, amount), cloneState());
        } else if (kind === 'fp_reset') {
            clearQueuedDelta(pendingFp, 'fp', target);
            postAction({action: 'fp_reset', target}, optimisticFpReset(target));
        } else if (kind === 'hp') {
            if (!amount || (amount > 0 && !shields.healRoom(player))) return;
            postAction({ action: 'hp', target, amount }, optimisticHp(target, amount), cloneState());
        } else if (shields.supportsShield(player)) {
            if (kind === 'shield_reset') postAction({action: 'shield_reset', target}, optimisticShield(target, 0, true));
            else if (amount > 0 || shields.shieldAmount(player)) postAction({action: 'shield', target, amount}, optimisticShield(target, amount));
        }
    }
    window.addEventListener('lumen-calculator-input', (event) => applyNow(event.detail.target, event.detail.kind, event.detail.amount));

    document.querySelectorAll("[data-hp-target]").forEach((button) => {
        button.addEventListener("click", () => {
            if (!state.can_control || state.is_expired) return;
            const player = state.players ? state.players[button.dataset.hpTarget] : null;
            if (!player || !player.character) return;
            const target = button.dataset.hpTarget;
            const step = Number(button.dataset.hpStep || 0);
            // 8버튼(4×2)은 원하는 값을 바로 누르는 방식이라 모으지 않고 즉시 보낸다. 4버튼은 연타를 모아 보낸다.
            if (button.closest('.is-eight')) {
                applyNow(target, 'hp', step);
                return;
            }
            queueDelta(pendingHp, "hp", target, step, 900, "hp", optimisticHp);
        });
    });

    document.querySelectorAll("[data-fp-target]").forEach((button) => {
        button.addEventListener("click", () => {
            if (!state.can_control || state.is_expired) return;
            const player = state.players ? state.players[button.dataset.fpTarget] : null;
            if (!player || !player.character) return;
            const target = button.dataset.fpTarget;
            const step = Number(button.dataset.fpStep || 0);
            queueDelta(pendingFp, "fp", target, step, 700, "fp", optimisticFp);
        });
    });

    document.querySelectorAll("[data-fp-reset]").forEach((button) => {
        button.addEventListener("click", () => {
            if (!state.can_control || state.is_expired) return;
            const player = state.players ? state.players[button.dataset.fpReset] : null;
            if (!player || !player.character) return;
            clearQueuedDelta(pendingFp, "fp", button.dataset.fpReset);
            postAction(
                { action: "fp_reset", target: button.dataset.fpReset },
                optimisticFpReset(button.dataset.fpReset),
            );
        });
    });

    document.querySelectorAll("[data-battle-action]").forEach((button) => {
        button.addEventListener("click", () => {
            const action = button.dataset.battleAction;
            if (action === "timer") {
                postAction({ action: "timer" }, optimisticTimer());
                setShortTimerDisplay();
                window.setTimeout(setShortTimerDisplay, 80);
            }
            if (action === "undo") {
                window.characterCalculator?.suppressMotion();
                postAction({ action: "undo" });
            }
            if (action === "sudden") {
                const enable = !state.sudden_death;
                const message = enable
                    ? t("서든 데스에 진입할까요? 각 플레이어의 HP는 1000, FP는 0이 되고 추가 턴 3턴이 시작됩니다.")
                    : t("서든 데스를 해제할까요?");
                if (!window.confirm(message)) return;
                window.characterCalculator?.suppressMotion();
                postAction(
                    { action: "sudden_death", enabled: enable },
                    optimisticSuddenDeath(enable),
                );
            }
        });
    });

    document.querySelectorAll("[data-battle-reset]").forEach((button) => {
        button.addEventListener("click", () => {
            if (!state.can_control || state.is_expired) return;
            if (!window.confirm(t("계산기 세션을 초기화할까요? 현재 HP, FP, 패시브, 타이머, 로그가 초기 상태로 돌아갑니다."))) {
                return;
            }
            window.characterCalculator?.suppressMotion();
            clearPendingLocalAdjustments();
            historyLoaded = false;
            postAction({ action: "reset_session" });
        });
    });

    document.querySelectorAll("[data-fullscreen-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
            const root = document.querySelector("[data-battle-session]") || document.documentElement;
            if (!document.fullscreenElement) {
                if (root.requestFullscreen) {
                    // 전체 화면이 되면 가능한 브라우저(안드로이드 크롬 등)에서 가로로 잠근다.
                    // 잠그지 못하는 브라우저는 calculator.css의 세로 화면 회전이 가로 배치를 맡는다.
                    root.requestFullscreen()
                        .then(() => screen.orientation && screen.orientation.lock && screen.orientation.lock("landscape"))
                        .catch(() => {});
                }
                return;
            }
            if (document.exitFullscreen) {
                document.exitFullscreen().catch(() => {});
            }
        });
    });

    document.querySelectorAll("[data-report-set]").forEach((button) => {
        button.addEventListener("click", () => postAction({ action: "report_set" }));
    });

    document.querySelectorAll("[data-extra-time]").forEach((button) => {
        button.addEventListener("click", () => {
            postAction({ action: "extra_time", seconds: Number(button.dataset.extraTime || 0) });
        });
    });

    document.querySelectorAll("[data-history-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
            setHistoryOpen(!historyOpen);
        });
    });

    document.querySelectorAll("[data-history-backdrop]").forEach((button) => {
        button.addEventListener("click", () => {
            setHistoryOpen(false);
        });
    });

    document.querySelectorAll("[data-history-target]").forEach((button) => {
        button.addEventListener("click", () => {
            historyFilter = button.dataset.historyTarget;
            if (!historyOpen) {
                setHistoryOpen(true);
                return;
            }
            fetchHistory(true);
        });
    });

    document.querySelectorAll("[data-share-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
            setShareOpen(true);
        });
    });

    document.querySelectorAll("[data-share-close]").forEach((button) => {
        button.addEventListener("click", () => {
            setShareOpen(false);
        });
    });

    document.querySelectorAll("[data-copy-link]").forEach((button) => {
        button.addEventListener("click", () => {
            const value = button.dataset.copyLink;
            const markCopied = () => {
                button.classList.add("is-copied");
                window.setTimeout(() => { button.classList.remove("is-copied"); }, 1200);
            };
            if (navigator.clipboard) {
                navigator.clipboard.writeText(value).then(() => {
                    markCopied();
                    window.setTimeout(() => setShareOpen(false), 500);
                });
                return;
            }
            window.prompt(t("링크"), value);
            markCopied();
            window.setTimeout(() => setShareOpen(false), 500);
        });
    });

    applyLocalTimerBaseline(state);
    renderState();
    connectSocket();
    window.setInterval(() => {
        if (socketReady && socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "presence" }));
        }
    }, 30000);
    window.setInterval(() => {
        if (state.round_timer.remaining_seconds > 0) state.round_timer.remaining_seconds -= 1;
        const roundTimeLarge = document.querySelector("[data-battle-round-time-large]");
        if (roundTimeLarge && state.round_timer.ends_at) roundTimeLarge.textContent = formatSeconds(state.round_timer.remaining_seconds);
        setShortTimerDisplay();
    }, 1000);
})();
