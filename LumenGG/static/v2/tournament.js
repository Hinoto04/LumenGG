const tournamentConfig = window.v2TournamentConfig || {};
const tournamentTranslations = tournamentConfig.translations || {};

function tournamentText(key, fallback, params = {}) {
    let value = tournamentTranslations[key] || fallback;
    Object.entries(params).forEach(([paramKey, paramValue]) => {
        value = value.replaceAll(`{${paramKey}}`, paramValue);
    });
    return value;
}

document.querySelectorAll('[data-round-timer]').forEach((timer) => {
    const endsAt = new Date(timer.dataset.endsAt);
    const timeoutActions = Array.from(document.querySelectorAll("[data-round-timeout-action]"))
        .filter((action) => action.dataset.endsAt === timer.dataset.endsAt);

    const tick = () => {
        const remaining = endsAt.getTime() - Date.now();
        if (Number.isNaN(remaining)) {
            timer.textContent = '--:--';
            timeoutActions.forEach((action) => { action.hidden = true; });
            return;
        }
        if (remaining <= 0) {
            timer.textContent = tournamentText("timeout", "시간 초과");
            timer.classList.add('is-over');
            timeoutActions.forEach((action) => { action.hidden = false; });
            return;
        }
        const totalSeconds = Math.floor(remaining / 1000);
        const minutes = Math.floor(totalSeconds / 60);
        const seconds = totalSeconds % 60;
        timer.textContent = `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
        timeoutActions.forEach((action) => { action.hidden = true; });
    };

    tick();
    setInterval(tick, 1000);
});

function deckResultLabel(deck) {
    const ownerMark = deck.is_owner ? tournamentText("myDeck", "내 덱") : deck.visibility;
    return `#${deck.id} ${deck.name} / ${deck.author} / ${deck.character} / ${ownerMark}`;
}

function selectTournamentDeck(picker, deck) {
    const hiddenInput = picker.querySelector('input[type="hidden"][name^="deck_"]');
    const selected = picker.querySelector("[data-deck-selected]");
    const results = picker.querySelector("[data-deck-search-results]");
    const searchInput = picker.querySelector("[data-deck-search-input]");
    if (!hiddenInput || !selected || !results) return;

    hiddenInput.value = deck.id;
    selected.innerHTML = "";

    const title = document.createElement("strong");
    title.textContent = `#${deck.id} ${deck.name}`;
    const meta = document.createElement("span");
    meta.textContent = `${deck.author} / ${deck.character} / ${deck.visibility}`;
    selected.append(title, meta);
    picker.dataset.selectedOwner = deck.is_owner ? "self" : "other";

    results.replaceChildren();
    if (searchInput) searchInput.value = "";
}

function renderTournamentDeckResults(picker, decks) {
    const results = picker.querySelector("[data-deck-search-results]");
    if (!results) return;
    results.replaceChildren();

    if (!decks.length) {
        const empty = document.createElement("div");
        empty.className = "v2-tournament-deck-result is-empty";
        empty.textContent = tournamentText("noResults", "검색 결과가 없습니다.");
        results.appendChild(empty);
        return;
    }

    decks.forEach((deck) => {
        const button = document.createElement("button");
        button.className = "v2-tournament-deck-result";
        button.type = "button";

        const title = document.createElement("strong");
        title.textContent = `#${deck.id} ${deck.name}`;
        const meta = document.createElement("span");
        meta.textContent = `${deck.author} / ${deck.character} / ${deck.version} / ${deck.is_owner ? tournamentText("myDeck", "내 덱") : deck.visibility}`;
        button.append(title, meta);
        button.setAttribute("aria-label", deckResultLabel(deck));
        button.addEventListener("click", () => selectTournamentDeck(picker, deck));
        results.appendChild(button);
    });
}

function setupTournamentDeckSearch() {
    if (!tournamentConfig.deckSearchUrl) return;

    document.querySelectorAll("[data-deck-picker]").forEach((picker) => {
        const input = picker.querySelector("[data-deck-search-input]");
        if (!input) return;

        let timerId = null;
        input.addEventListener("input", () => {
            window.clearTimeout(timerId);
            const query = input.value.trim();
            const results = picker.querySelector("[data-deck-search-results]");
            const isDeckId = /^\d+$/.test(query);

            if (query.length < 2 && !isDeckId) {
                if (results) results.replaceChildren();
                return;
            }

            timerId = window.setTimeout(() => {
                const url = new URL(tournamentConfig.deckSearchUrl, window.location.origin);
                url.searchParams.set("q", query);
                fetch(url)
                    .then((response) => response.json())
                    .then((decks) => renderTournamentDeckResults(picker, decks))
                    .catch(() => renderTournamentDeckResults(picker, []));
            }, 180);
        });
    });
}

setupTournamentDeckSearch();

function setupTournamentSections() {
    const tabs = Array.from(document.querySelectorAll("[data-tournament-tab]"));
    const panels = Array.from(document.querySelectorAll("[data-tournament-panel]"));
    if (!tabs.length || !panels.length) return;

    const validKeys = new Set(tabs.map((tab) => tab.dataset.tournamentTab));
    const hashKey = window.location.hash.replace(/^#section-/, "");
    const initialKey = validKeys.has(hashKey) ? hashKey : tabs[0].dataset.tournamentTab;

    const activate = (key, updateHash) => {
        if (!validKeys.has(key)) return;
        tabs.forEach((tab) => {
            const active = tab.dataset.tournamentTab === key;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach((panel) => {
            panel.hidden = panel.dataset.tournamentPanel !== key;
        });
        if (updateHash) {
            window.history.replaceState(null, "", `#section-${key}`);
        }
    };

    tabs.forEach((tab) => {
        tab.setAttribute("aria-selected", "false");
        tab.addEventListener("click", () => activate(tab.dataset.tournamentTab, true));
    });

    activate(initialKey, false);
}

setupTournamentSections();

function setupRoundTabs() {
    const tabs = Array.from(document.querySelectorAll("[data-round-tab]"));
    const panels = Array.from(document.querySelectorAll("[data-round-panel]"));
    if (!tabs.length || !panels.length) return;

    const validKeys = new Set(tabs.map((tab) => tab.dataset.roundTab));
    const defaultPanel = panels.find((panel) => panel.dataset.roundDefault === "true") || panels[0];
    const initialKey = defaultPanel ? defaultPanel.dataset.roundPanel : tabs[0].dataset.roundTab;

    const activate = (key) => {
        if (!validKeys.has(key)) return;
        tabs.forEach((tab) => {
            const active = tab.dataset.roundTab === key;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach((panel) => {
            panel.hidden = panel.dataset.roundPanel !== key;
        });
    };

    tabs.forEach((tab) => {
        tab.setAttribute("aria-selected", "false");
        tab.addEventListener("click", () => activate(tab.dataset.roundTab));
    });

    activate(initialKey);
}

setupRoundTabs();

document.querySelectorAll("[data-round-start-form]").forEach((form) => {
    form.addEventListener("submit", () => {
        const submitButton = form.querySelector('button[type="submit"]');
        if (!submitButton || submitButton.disabled) return;
        submitButton.disabled = true;
        submitButton.setAttribute("aria-busy", "true");
        submitButton.textContent = tournamentText("creatingRound", "라운드 생성 중");
    });
});

document.querySelectorAll("[data-match-result-form]").forEach((form) => {
    const player1ScoreInput = form.querySelector('[data-result-score="p1"]');
    const player2ScoreInput = form.querySelector('[data-result-score="p2"]');
    const winnerSelect = form.querySelector("[data-result-winner]");
    if (!player1ScoreInput || !player2ScoreInput || !winnerSelect) return;

    const syncWinner = () => {
        const player1Score = Number.parseInt(player1ScoreInput.value || "0", 10);
        const player2Score = Number.parseInt(player2ScoreInput.value || "0", 10);
        if (!Number.isFinite(player1Score) || !Number.isFinite(player2Score)) return;

        if (player1Score > player2Score) {
            winnerSelect.value = winnerSelect.options[1] ? winnerSelect.options[1].value : "";
        } else if (player2Score > player1Score) {
            winnerSelect.value = winnerSelect.options[2] ? winnerSelect.options[2].value : "";
        } else if (player1Score >= 1 && player2Score >= 1) {
            const drawOption = Array.from(winnerSelect.options).find((option) => option.value === "draw");
            if (drawOption) winnerSelect.value = "draw";
        }
    };

    player1ScoreInput.addEventListener("input", syncWinner);
    player2ScoreInput.addEventListener("input", syncWinner);
    player1ScoreInput.addEventListener("change", syncWinner);
    player2ScoreInput.addEventListener("change", syncWinner);
});

function tournamentHpRatio(hp, initialHp) {
    if (hp === "" || hp === null || hp === undefined) return null;
    const current = Number(hp);
    const initial = Number(initialHp);
    if (!Number.isFinite(current) || !Number.isFinite(initial) || initial <= 0) return null;
    return Math.max(0, Math.min(1, current / initial));
}

function tournamentHpColor(hp, initialHp) {
    const ratio = tournamentHpRatio(hp, initialHp);
    if (ratio === null) return "transparent";
    const hue = Math.round(4 + (ratio * 136));
    return `hsl(${hue} 58% 52%)`;
}

function safeCssUrl(value) {
    const url = String(value || "").trim();
    return url ? `url("${url.replaceAll('"', "%22")}")` : "none";
}

/** 테이블 보드의 체력바. ``previous``가 있으면 달라진 만큼 피해·회복 효과를 보여 준다. */
function updateTournamentHpBar(matchRow, side, hp, initialHp, previous) {
    const bar = matchRow.querySelector(`[data-battle-hp-bar="${side}"]`);
    if (!bar) return;
    const ratio = tournamentHpRatio(hp, initialHp);
    bar.classList.toggle("is-empty", ratio === null);
    bar.classList.toggle("is-low", ratio !== null && ratio > 0 && ratio <= 0.25);
    bar.classList.toggle("is-ko", ratio === 0);
    bar.style.setProperty("--board-hp", String(ratio ?? 0));
    if (ratio === null) {
        bar.removeAttribute("aria-valuenow");
        return;
    }
    bar.style.setProperty("--board-hp-tick", `${100000 / Number(initialHp)}%`);
    bar.setAttribute("aria-valuemax", String(initialHp));
    bar.setAttribute("aria-valuenow", String(hp));

    const change = previous === null ? 0 : Number(hp) - previous;
    if (!change) return;
    const delta = document.createElement("span");
    delta.className = `v2-board-hp-delta ${change < 0 ? "is-damage" : "is-heal"}`;
    delta.textContent = change < 0 ? String(change) : `+${change}`;
    delta.setAttribute("aria-hidden", "true");
    bar.append(delta);
    window.setTimeout(() => delta.remove(), 1500);
    if (change < 0) {
        bar.classList.remove("is-hit");
        void bar.offsetWidth; // 연달아 맞아도 흔들림을 처음부터 다시 보여 준다.
        bar.classList.add("is-hit");
    }
}

function applyTournamentMatchVisual(matchRow, summary) {
    // 다음 게임으로 넘어가 체력이 다시 찬 것은 회복으로 보여 주지 않는다.
    const sameGame = !!summary && matchRow.dataset.battleSetNumber === String(summary.set_number ?? "");
    const previousHp = (value) => (sameGame && value !== undefined && value !== "" ? Number(value) : null);
    const previous = {
        p1: previousHp(matchRow.dataset.battleP1Hp),
        p2: previousHp(matchRow.dataset.battleP2Hp),
    };
    const p1Hp = summary ? summary.p1_hp : matchRow.dataset.battleP1Hp;
    const p1InitialHp = summary ? summary.p1_initial_hp : matchRow.dataset.battleP1InitialHp;
    const p1CharacterImg = summary ? summary.p1_character_img : matchRow.dataset.battleP1CharacterImg;
    const p2Hp = summary ? summary.p2_hp : matchRow.dataset.battleP2Hp;
    const p2InitialHp = summary ? summary.p2_initial_hp : matchRow.dataset.battleP2InitialHp;
    const p2CharacterImg = summary ? summary.p2_character_img : matchRow.dataset.battleP2CharacterImg;

    matchRow.style.setProperty("--tournament-p1-hp-color", tournamentHpColor(p1Hp, p1InitialHp));
    matchRow.style.setProperty("--tournament-p2-hp-color", tournamentHpColor(p2Hp, p2InitialHp));
    matchRow.style.setProperty("--tournament-p1-character-img", safeCssUrl(p1CharacterImg));
    matchRow.style.setProperty("--tournament-p2-character-img", safeCssUrl(p2CharacterImg));

    updateTournamentHpBar(matchRow, "p1", p1Hp, p1InitialHp, previous.p1);
    updateTournamentHpBar(matchRow, "p2", p2Hp, p2InitialHp, previous.p2);

    if (summary) {
        matchRow.dataset.battleSetNumber = summary.set_number ?? "";
        matchRow.dataset.battleP1Hp = summary.p1_hp ?? "";
        matchRow.dataset.battleP1InitialHp = summary.p1_initial_hp ?? "";
        matchRow.dataset.battleP1CharacterImg = summary.p1_character_img || "";
        matchRow.dataset.battleP2Hp = summary.p2_hp ?? "";
        matchRow.dataset.battleP2InitialHp = summary.p2_initial_hp ?? "";
        matchRow.dataset.battleP2CharacterImg = summary.p2_character_img || "";
    }
}

let tournamentBoardReloadTimer = null;

/** 테이블 보드: 매치가 끝났거나 라운드가 바뀌었으면 결과 표시를 위해 화면을 다시 불러온다. */
function tournamentBoardNeedsReload(data) {
    if (!("boardRoundId" in tournamentConfig)) return false;
    const round = data._round;
    if (round && (round.id !== tournamentConfig.boardRoundId || round.status !== tournamentConfig.boardRoundStatus)) {
        return true;
    }
    return Array.from(document.querySelectorAll("[data-battle-match-id]")).some((matchRow) => {
        const summary = data[String(matchRow.dataset.battleMatchId)];
        return summary && summary.match_status && summary.match_status !== matchRow.dataset.matchStatus;
    });
}

function tournamentHpText(summary, side) {
    if (summary[`${side}_ready`]) return `${summary[`${side}_hp`]} HP / FP ${summary[`${side}_fp`]}`;
    if (summary.online) {
        return summary.over || summary.match_status === "reported" ? "-" : tournamentText("deckPreparing", "덱 준비 중");
    }
    return tournamentText("characterRequired", "캐릭터 선택 필요");
}

function renderTournamentBattleState(data) {
    // 마지막 피해와 K.O.를 체력바로 보여 준 뒤 다시 불러온다.
    if (!tournamentBoardReloadTimer && tournamentBoardNeedsReload(data)) {
        tournamentBoardReloadTimer = window.setTimeout(() => window.location.reload(), 2000);
    }
    document.querySelectorAll("[data-battle-match-id]").forEach((matchRow) => {
        const summary = data[String(matchRow.dataset.battleMatchId)];
        // 세션이 없는 매치는 진행 상태(match_status)만 온다.
        if (!summary || !("p1_ready" in summary)) return;
        const p1 = matchRow.querySelector('[data-battle-hp="p1"]');
        const p2 = matchRow.querySelector('[data-battle-hp="p2"]');
        const sudden = matchRow.querySelector("[data-battle-sudden]");
        if (p1) p1.textContent = tournamentHpText(summary, "p1");
        if (p2) p2.textContent = tournamentHpText(summary, "p2");
        const setInfo = matchRow.querySelector("[data-battle-set]");
        if (setInfo) {
            if (summary.online) {
                const preparing = summary.preparing ? ` ${tournamentText("preparing", "준비 중")}` : "";
                setInfo.textContent = `${tournamentText("game", "게임")} ${summary.set_number}${preparing} / ${summary.p1_set_score}:${summary.p2_set_score}`;
            } else if (summary.sudden_death) {
                setInfo.textContent = `${tournamentText("suddenDeath", "서든 데스")} / ${tournamentText("extraTurn", "추가 턴")} ${summary.sudden_death_turns_remaining || 0}`;
            } else {
                setInfo.textContent = summary.set_number
                ? `${summary.set_number} ${tournamentText("set", "세트")} / ${summary.p1_set_score}:${summary.p2_set_score} / ${tournamentText("confirmed", "확인")} ${summary.p1_confirmed ? "P1" : "-"} ${summary.p2_confirmed ? "P2" : "-"}`
                : `${summary.p1_set_score}:${summary.p2_set_score}`;
            }
        }
        if (sudden) {
            sudden.hidden = !summary.sudden_death;
        }
        applyTournamentMatchVisual(matchRow, summary);
    });
}

function buildTournamentWebSocketUrl(path) {
    const url = new URL(path, window.location.href);
    url.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return url.toString();
}

function setupTournamentBattleState() {
    if (!document.querySelector("[data-battle-match-id]")) return;

    document.querySelectorAll("[data-battle-match-id]").forEach((matchRow) => {
        applyTournamentMatchVisual(matchRow, null);
    });

    let reconnectAttempts = 0;
    let reconnectTimer = null;
    let socket = null;

    const fetchOnceFallback = () => {
        if (!tournamentConfig.battleStateUrl) return;
        fetch(tournamentConfig.battleStateUrl)
            .then((response) => response.json())
            .then(renderTournamentBattleState)
            .catch(() => {});
    };

    const connectSocket = () => {
        if (!tournamentConfig.battleStateWsPath || !("WebSocket" in window)) {
            fetchOnceFallback();
            return;
        }

        window.clearTimeout(reconnectTimer);
        socket = new WebSocket(buildTournamentWebSocketUrl(tournamentConfig.battleStateWsPath));

        socket.addEventListener("open", () => {
            reconnectAttempts = 0;
        });

        let trailingTimer = null;
        let askedTrailing = false;
        socket.addEventListener("message", (event) => {
            try {
                const message = JSON.parse(event.data);
                if (message.type === "state") {
                    renderTournamentBattleState(message.state || {});
                    // 서버는 온라인 대전 변화를 1초에 한 번만 알린다. 그 사이 변화는 잠시 뒤 한 번 더 받아 온다.
                    // 그렇게 물어 받은 응답에는 다시 묻지 않는다.
                    if (askedTrailing) {
                        askedTrailing = false;
                    } else if (!trailingTimer) {
                        trailingTimer = window.setTimeout(() => {
                            trailingTimer = null;
                            if (socket && socket.readyState === WebSocket.OPEN) {
                                askedTrailing = true;
                                socket.send(JSON.stringify({ type: "state" }));
                            }
                        }, 1500);
                    }
                }
            } catch (error) {
                // Ignore malformed realtime payloads and keep the current display.
            }
        });

        socket.addEventListener("close", () => {
            const delay = Math.min(15000, 1000 * (2 ** reconnectAttempts));
            reconnectAttempts += 1;
            reconnectTimer = window.setTimeout(connectSocket, delay);
        });

        socket.addEventListener("error", () => {});
    };

    connectSocket();

    window.addEventListener("beforeunload", () => {
        window.clearTimeout(reconnectTimer);
        if (socket) socket.close();
    });
}

setupTournamentBattleState();

document.querySelectorAll("[data-tournament-join-form]").forEach((form) => {
    form.addEventListener("submit", () => {
        const hasExternalDeck = Array.from(form.querySelectorAll("[data-deck-picker]"))
            .some((picker) => picker.dataset.selectedOwner === "other");
        if (hasExternalDeck) {
            window.alert(tournamentText("externalDeckAlert", "타인의 덱으로 참가 신청하는 경우, 해당 덱이 내 덱으로 복사된 뒤 신청됩니다."));
        }
    });
});
