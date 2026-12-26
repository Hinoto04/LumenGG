var charDatas = {};

const lumenText = window.lumenLanguageText || {};
function t(key, fallback) {
    return lumenText[key] || fallback;
}

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
}

function safeUrl(value) {
    const url = String(value || "").trim();
    if (!url) return "";
    if (url.startsWith("/") || url.startsWith("https://") || url.startsWith("http://")) {
        return url;
    }
    return "";
}

function HexToRGB(hex, alpha) {
    if (typeof hex !== "string" || !/^#[0-9a-fA-F]{6}$/.test(hex)) {
        hex = "#7d8794";
    }
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    if (alpha !== undefined) {
        return "rgba(" + r + ", " + g + ", " + b + ", " + alpha + ")";
    }
    return "rgb(" + r + ", " + g + ", " + b + ")";
}

function formatStatNumber(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) {
        return "-";
    }
    return Number.isInteger(num) ? String(num) : num.toFixed(1);
}

function formatDelta(value) {
    const num = Number(value) || 0;
    if (num === 0) return "0";
    return num > 0 ? `+${num.toFixed(1)}` : num.toFixed(1);
}

function pickDisplaySet(windowSize) {
    if (windowSize > 1200) windowSize = 1200;
    if (windowSize > 768) {
        $("#픽창").css("--size", ((windowSize * 0.7) - 5 * 11) / 12 + "px");
    } else {
        $("#픽창").css("--size", (768 - 5 * 11) / 12 + "px");
    }
}

const isV2CharacterPage = document.querySelector(".v2-character-page") !== null;
const ctx = $("#캐릭터그래프")[0].getContext("2d");

var currentCharId = null;
var compareCharId = "";
var currentGraphMeta = null;
var showBaseOverlay = true;
var showAvgOverlay = false;
var currentMasteryMode = "pvp";
var currentCommentFilter = "all";
var pickerViewMode = "diamond";
var pickerGroupFilter = "";
var pickerSortMode = "release";

function v2CssVar(name, fallback) {
    if (!isV2CharacterPage) {
        return fallback;
    }
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
}

const graph = new Chart(ctx, {
    type: "radar",
    data: {
        labels: [t("power", "화력"), t("combo", "연계"), t("reversal", "변수창출"), t("safety", "안정성"), t("tempo", "템포")],
        datasets: [
            {
                label: t("data", "데이터"),
                data: [0, 0, 0, 0, 0],
                fill: true,
                backgroundColor: "rgba(255, 99, 132, 0.24)",
                borderColor: "rgb(255, 99, 132)",
                borderWidth: 2.5,
                pointBackgroundColor: "rgb(255, 99, 132)",
                pointRadius: 3.5,
                pointHoverRadius: 5,
            },
            {
                label: t("base", "기본"),
                data: [],
                fill: false,
                hidden: true,
                borderColor: "rgba(184, 176, 164, 0.75)",
                borderWidth: 1.5,
                borderDash: [4, 4],
                pointBackgroundColor: "rgba(184, 176, 164, 0.75)",
                pointRadius: 2,
                pointHoverRadius: 3,
            },
            {
                label: t("userAvg", "유저 평균"),
                data: [],
                fill: false,
                hidden: true,
                borderColor: "#e0b45b",
                borderWidth: 1.8,
                borderDash: [2, 3],
                pointBackgroundColor: "#e0b45b",
                pointRadius: 2.5,
                pointHoverRadius: 4,
            },
            {
                label: t("compareHint", "비교"),
                data: [],
                fill: true,
                hidden: true,
                backgroundColor: "rgba(91, 190, 176, 0.16)",
                borderColor: "#5bbeb0",
                borderWidth: 2.2,
                pointBackgroundColor: "#5bbeb0",
                pointRadius: 3,
                pointHoverRadius: 4.5,
            },
        ],
    },
    options: {
        responsive: false,
        scales: {
            r: {
                suggestedMin: 0,
                suggestedMax: 10,
                grid: {
                    color: isV2CharacterPage ? v2CssVar("--v2-line", "rgba(244, 241, 234, .16)") : undefined,
                },
                angleLines: {
                    color: isV2CharacterPage ? v2CssVar("--v2-line", "rgba(244, 241, 234, .16)") : undefined,
                },
                ticks: {
                    stepSize: 2,
                    color: isV2CharacterPage ? v2CssVar("--v2-muted", "#b8b0a4") : undefined,
                    backdropColor: isV2CharacterPage ? "transparent" : undefined,
                    font: isV2CharacterPage ? { weight: "800" } : undefined,
                },
                pointLabels: {
                    color: isV2CharacterPage ? v2CssVar("--v2-text", "#f4f1ea") : undefined,
                    font: {
                        size: 16,
                        weight: isV2CharacterPage ? "900" : undefined,
                    },
                },
            },
        },
        plugins: {
            legend: {
                display: false,
            },
            tooltip: {
                callbacks: {
                    label: function (context) {
                        const meta = currentGraphMeta;
                        const index = context.dataIndex;
                        const valText = formatStatNumber(context.raw);
                        if (context.datasetIndex === 1) {
                            return `${t("base", "기본")}: ${valText}`;
                        }
                        if (context.datasetIndex === 2) {
                            const cnt = meta && meta.counts ? Number(meta.counts[index]) || 0 : 0;
                            return `${t("userAvg", "유저 평균")}: ${valText} (${t("evalCount", "평가")} ${cnt})`;
                        }
                        if (context.datasetIndex === 3) {
                            return `${context.dataset.label} (${t("compareHint", "비교")}): ${valText}`;
                        }
                        if (meta && Array.isArray(meta.base) && meta.base[index] !== undefined) {
                            const delta = Number(meta.deltas && meta.deltas[index]) || 0;
                            const count = Number(meta.counts && meta.counts[index]) || 0;
                            if (count > 0) {
                                return `${context.dataset.label}: ${valText} (${t("base", "기본")} ${formatStatNumber(meta.base[index])}, ${formatDelta(delta)} · ${t("evalCount", "평가")} ${count})`;
                            }
                            return `${context.dataset.label}: ${valText} (${t("base", "기본")} ${formatStatNumber(meta.base[index])})`;
                        }
                        return `${context.dataset.label}: ${valText}`;
                    },
                },
            },
        },
    },
});

function applyGraphTheme() {
    if (!isV2CharacterPage || !graph) {
        return;
    }
    const scale = graph.options.scales.r;
    scale.grid.color = v2CssVar("--v2-line", "rgba(244, 241, 234, .16)");
    scale.angleLines.color = v2CssVar("--v2-line", "rgba(244, 241, 234, .16)");
    scale.ticks.color = v2CssVar("--v2-muted", "#b8b0a4");
    scale.ticks.backdropColor = "transparent";
    scale.ticks.font = { weight: "800" };
    scale.pointLabels.color = v2CssVar("--v2-text", "#f4f1ea");
    scale.pointLabels.font = { size: 16, weight: "900" };
    const mutedColor = v2CssVar("--v2-muted", "rgba(184, 176, 164, .75)");
    graph.data.datasets[1].borderColor = mutedColor;
    graph.data.datasets[1].pointBackgroundColor = mutedColor;
    graph.data.datasets[2].borderColor = v2CssVar("--v2-accent", "#e0b45b");
    graph.data.datasets[2].pointBackgroundColor = v2CssVar("--v2-accent", "#e0b45b");
    graph.update("none");
}

if (isV2CharacterPage) {
    applyGraphTheme();
    new MutationObserver(applyGraphTheme).observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
    });
}

// 카드 이미지(패시브·스킨·토큰) 전환
var passiveOn = false;
var skinIndex = 0;
var skinList = [];
var tokenIndex = -1;
var tokenList = [];
var passiveImg = "";

function updateArtButtonLabels() {
    if (!isV2CharacterPage) {
        return;
    }
    const skinLabel = skinList.length > 1
        ? `${t("skin", "스킨")} ${passiveOn || tokenIndex >= 0 ? "-" : skinIndex + 1}/${skinList.length}`
        : t("skin", "스킨");
    const tokenLabel = tokenList.length > 0
        ? `${t("token", "토큰")} ${tokenIndex >= 0 && !passiveOn ? tokenIndex + 1 : 0}/${tokenList.length}`
        : t("token", "토큰");
    $("#skinChange").text(skinLabel);
    $("#tokenChange").text(tokenLabel);
    $("#passiveChange").toggleClass("is-active", passiveOn);
}

function skinChange(change) {
    if (!skinList.length) return;
    passiveOn = false;
    tokenIndex = -1;
    if (change) {
        skinIndex = (skinIndex + 1) % skinList.length;
    }
    $("#캐릭터카드 > img").attr("src", skinList[skinIndex]);
    updateArtButtonLabels();
}

function tokenChange(change) {
    if (!tokenList.length) return;
    passiveOn = false;
    if (change || tokenIndex < 0) {
        tokenIndex = (tokenIndex + 1) % tokenList.length;
    }
    $("#캐릭터카드 > img").attr("src", tokenList[tokenIndex]);
    updateArtButtonLabels();
}

function passiveChange() {
    if (!passiveImg) return;
    if (passiveOn) {
        passiveOn = false;
        skinChange(0);
    } else {
        passiveOn = true;
        $("#캐릭터카드 > img").attr("src", passiveImg);
        updateArtButtonLabels();
    }
}

// 레거시 페이지 전환
var nowPage = 0;
var pageId = ["#그래프", "#상징카드정보"];
var pageName = [t("graph", "그래프"), t("keyCards", "중요한 카드")];
var pageType = ["flex", "grid"];
function nextPage() {
    $(pageId[nowPage]).css("display", "none");
    nowPage = (nowPage + 1) % pageId.length;
    $(pageId[nowPage]).css("display", pageType[nowPage]);
    $("#페이지명").text(pageName[nowPage]);
}
function previousPage() {
    $(pageId[nowPage]).css("display", "none");
    nowPage = (nowPage + pageId.length - 1) % pageId.length;
    $(pageId[nowPage]).css("display", pageType[nowPage]);
    $("#페이지명").text(pageName[nowPage]);
}

function switchV2Tab(tabName) {
    if (!isV2CharacterPage) return;
    $(".v2-character-tab").each(function () {
        const active = $(this).data("tab") === tabName;
        $(this).toggleClass("is-active", active).attr("aria-selected", active ? "true" : "false");
    });
    $(".v2-character-tab-pane").each(function () {
        const active = $(this).data("tab-pane") === tabName;
        $(this).toggleClass("is-active", active).prop("hidden", !active);
    });
}

function updateUrlCharId(id) {
    if (!window.history || !window.history.replaceState) return;
    try {
        const url = new URL(window.location.href);
        url.searchParams.set("id", String(id));
        window.history.replaceState({}, "", url.pathname + url.search + url.hash);
    } catch (_err) {
        // URL API 미지원 환경은 무시
    }
}

function refreshGraphDatasets() {
    if (!currentCharId || !charDatas[currentCharId]) return;
    const main = charDatas[currentCharId];
    const graphColor = main.char.color;
    const graphData = (main.char.datas && main.char.datas.graph) || [];
    const meta = main.graphMeta || null;
    currentGraphMeta = meta;

    graph.data.datasets[0].data = graphData;
    graph.data.datasets[0].label = main.char.name;
    graph.data.datasets[0].backgroundColor = HexToRGB(graphColor, 0.24);
    graph.data.datasets[0].borderColor = graphColor;
    graph.data.datasets[0].pointBackgroundColor = graphColor;

    const hasShift = !!(meta && Array.isArray(meta.deltas) && meta.deltas.some((d) => Number(d) !== 0));
    const showBase = showBaseOverlay && hasShift && Array.isArray(meta.base);
    graph.data.datasets[1].data = showBase ? meta.base : [];
    graph.data.datasets[1].hidden = !showBase;
    graph.data.datasets[1].borderColor = isV2CharacterPage
        ? v2CssVar("--v2-muted", "rgba(184, 176, 164, .75)")
        : "rgba(110, 110, 110, 0.65)";
    graph.data.datasets[1].pointBackgroundColor = graph.data.datasets[1].borderColor;

    const hasAvg = !!(meta && Array.isArray(meta.average) && meta.average.some((v) => v !== null && v !== undefined));
    const showAvg = isV2CharacterPage && showAvgOverlay && hasAvg;
    graph.data.datasets[2].data = showAvg
        ? meta.average.map((v, idx) => (v !== null && v !== undefined ? Number(v) : (graphData[idx] ?? 0)))
        : [];
    graph.data.datasets[2].hidden = !showAvg;
    graph.data.datasets[2].borderColor = v2CssVar("--v2-accent", "#e0b45b");
    graph.data.datasets[2].pointBackgroundColor = graph.data.datasets[2].borderColor;

    const cmp = isV2CharacterPage && compareCharId && String(compareCharId) !== String(currentCharId)
        ? charDatas[compareCharId]
        : null;
    if (cmp && cmp.char && cmp.char.datas && Array.isArray(cmp.char.datas.graph)) {
        const cmpColor = cmp.char.color || "#5bbeb0";
        graph.data.datasets[3].label = cmp.char.name;
        graph.data.datasets[3].data = cmp.char.datas.graph;
        graph.data.datasets[3].backgroundColor = HexToRGB(cmpColor, 0.16);
        graph.data.datasets[3].borderColor = cmpColor;
        graph.data.datasets[3].pointBackgroundColor = cmpColor;
        graph.data.datasets[3].hidden = false;
    } else {
        graph.data.datasets[3].data = [];
        graph.data.datasets[3].hidden = true;
    }

    graph.update();

    const noteEl = $("#그래프안내");
    if (noteEl.length) {
        const evaluators = meta ? Number(meta.total_evaluators) || 0 : 0;
        const maxDelta = meta && meta.max_delta ? formatStatNumber(meta.max_delta) : "1.0";
        const parts = [];
        if (hasShift && showBaseOverlay) {
            parts.push(`${t("graphNoteApplied", "점선: 기본 수치 · 실선: 유저 평가 소폭 반영")} (${t("evalCount", "평가")} ${evaluators}, ±${maxDelta})`);
        } else if (evaluators > 0) {
            parts.push(`${t("graphNoteSame", "유저 평가가 반영되었으나 기본 수치와 같습니다")} (${t("evalCount", "평가")} ${evaluators}, ±${maxDelta})`);
        } else {
            parts.push(t("graphNoteEmpty", "아직 반영된 수치 평가가 없어 기본 수치를 표시합니다."));
        }
        if (cmp) {
            parts.push(`${t("compareHint", "비교 중")}: ${main.char.name} vs ${cmp.char.name}`);
        }
        noteEl.text(parts.join(" · "));
    }
}

function renderStatBreakdown(payload) {
    const target = $("#수치상세");
    if (!target.length) return;
    const labels = [t("power", "화력"), t("combo", "연계"), t("reversal", "변수창출"), t("safety", "안정성"), t("tempo", "템포")];
    const graphData = (payload.char.datas && payload.char.datas.graph) || [];
    const meta = payload.graphMeta || {};
    const color = payload.char.color || "#e0b45b";
    if (!graphData.length) {
        target.empty();
        return;
    }
    const html = labels.map((label, idx) => {
        const value = Number(graphData[idx]) || 0;
        const base = meta.base && meta.base[idx] !== undefined ? Number(meta.base[idx]) : value;
        const delta = meta.deltas && meta.deltas[idx] !== undefined ? Number(meta.deltas[idx]) : 0;
        const avg = meta.average && meta.average[idx] !== null && meta.average[idx] !== undefined ? Number(meta.average[idx]) : null;
        const count = meta.counts && meta.counts[idx] !== undefined ? Number(meta.counts[idx]) : 0;
        const deltaClass = delta > 0 ? "is-up" : (delta < 0 ? "is-down" : "");
        const deltaHtml = delta !== 0 ? `<em class="v2-character-stat-delta ${deltaClass}">${formatDelta(delta)}</em>` : "";
        const avgText = count > 0 && avg !== null
            ? `${t("userAvg", "유저 평균")} ${avg.toFixed(1)} · ${count}`
            : t("unrated", "미평가");
        return `
            <div class="v2-character-stat-row">
                <span class="v2-character-stat-label">${escapeHtml(label)}</span>
                <div class="v2-character-stat-track">
                    <div class="v2-character-stat-fill" style="width:${Math.max(0, Math.min(100, value * 10))}%; background:${escapeHtml(color)};"></div>
                    <i class="v2-character-stat-base-mark" style="left:${Math.max(0, Math.min(100, base * 10))}%;"></i>
                </div>
                <strong class="v2-character-stat-val">${formatStatNumber(value)}${deltaHtml}</strong>
                <small class="v2-character-stat-meta">${escapeHtml(avgText)}</small>
            </div>
        `;
    }).join("");
    target.html(html);
}

function renderHandStrip(handData) {
    const box = $("#핸드수정보");
    const list = $("#핸드수목록");
    if (!box.length || !list.length) return;
    if (!handData || typeof handData !== "object") {
        box.prop("hidden", true);
        return;
    }
    const entries = Object.entries(handData)
        .filter(([hp, count]) => hp && count !== null && count !== undefined)
        .sort((a, b) => Number(b[0]) - Number(a[0]));
    if (!entries.length) {
        box.prop("hidden", true);
        return;
    }
    list.html(entries.map(([hp, count]) => `
        <span class="v2-character-hand-chip"><b>${escapeHtml(hp)}</b><em>${escapeHtml(count)}${t("copiesUnit", "장")}</em></span>
    `).join(""));
    box.prop("hidden", false);
}

function renderPassiveBox(passives) {
    const box = $("#패시브요약");
    if (!box.length) return;
    if (!Array.isArray(passives) || !passives.length) {
        box.prop("hidden", true).empty();
        return;
    }
    box.html(passives.map((item) => {
        const href = item.id ? `/card/detail/${Number(item.id)}/` : "";
        const title = href
            ? `<a href="${escapeHtml(href)}">${escapeHtml(item.name)}</a>`
            : `<strong>${escapeHtml(item.name)}</strong>`;
        const body = escapeHtml(item.text || "").replace(/\n/g, "<br>");
        return `
            <div class="v2-character-passive-item">
                <div class="v2-character-passive-head">
                    <span class="v2-character-badge">${t("passive", "패시브")}</span>
                    ${title}
                </div>
                ${body ? `<p>${body}</p>` : ""}
            </div>
        `;
    }).join(""));
    box.prop("hidden", false);
}

function renderCardPoolAndTopCards(insights, color) {
    const summaryEl = $("#카드풀요약");
    const topEl = $("#주요채용카드");
    if (!summaryEl.length || !topEl.length) return;

    const cs = insights && insights.card_summary;
    if (!cs) {
        summaryEl.empty();
    } else {
        const posBar = (cs.positions || []).map((pos, idx) => {
            const cls = idx === 0 ? "is-high" : (idx === 1 ? "is-mid" : "is-low");
            if (!pos.pct) return "";
            return `<span class="v2-character-pos-seg ${cls}" style="width:${pos.pct}%;" title="${escapeHtml(pos.key)} ${pos.count} (${pos.pct}%)"></span>`;
        }).join("");
        const posLegend = (cs.positions || []).map((pos, idx) => {
            const cls = idx === 0 ? "is-high" : (idx === 1 ? "is-mid" : "is-low");
            return `<span><i class="${cls}"></i>${escapeHtml(pos.key)} ${pos.count} (${pos.pct}%)</span>`;
        }).join("");
        summaryEl.html(`
            <div class="v2-character-kpi-grid">
                <div class="v2-character-kpi"><span>${t("totalCards", "플레이 카드")}</span><strong>${cs.total}</strong></div>
                <div class="v2-character-kpi"><span>${t("ultimate", "얼티밋")}</span><strong>${cs.ultimate_count}</strong></div>
                <div class="v2-character-kpi"><span>${t("avgSpeed", "평균 속도")}</span><strong>${cs.avg_frame !== null ? cs.avg_frame : "-"}</strong></div>
                <div class="v2-character-kpi"><span>${t("avgDamage", "평균 데미지")}</span><strong>${cs.avg_damage !== null ? cs.avg_damage : "-"}</strong></div>
            </div>
            <div class="v2-character-type-chips">
                <span>${t("attack", "공격")} <b>${cs.types.attack}</b></span>
                <span>${t("defense", "수비")} <b>${cs.types.defense}</b></span>
                <span>${t("special", "특수")} <b>${cs.types.special}</b></span>
                <span>${t("passive", "패시브")} <b>${cs.types.passive}</b></span>
                ${safeUrl(cs.list_url) ? `<a class="v2-character-inline-link" href="${escapeHtml(safeUrl(cs.list_url))}">${t("viewAllCards", "전체 카드 보기")} →</a>` : ""}
            </div>
            <div class="v2-character-pos-wrap">
                <div class="v2-character-mini-title">${t("posRatio", "공격 판정 분포")}</div>
                <div class="v2-character-pos-bar">${posBar}</div>
                <div class="v2-character-pos-legend">${posLegend}</div>
            </div>
        `);
    }

    const meta = insights && insights.meta;
    const topCards = (meta && meta.top_cards) || [];
    if (!topCards.length) {
        topEl.html(`<div class="v2-character-subhead v2-character-subhead-gap"><h3>${t("topAdopted", "주요 채용 카드")}</h3></div><p class="v2-character-muted-note">${escapeHtml(t("noTopCards", "집계할 공개 덱 카드 데이터가 부족합니다."))}</p>`);
        return;
    }
    const rows = topCards.map((card) => `
        <a class="v2-character-top-card-row" href="${escapeHtml(safeUrl(card.url))}">
            ${safeUrl(card.img_sm) ? `<img src="${escapeHtml(safeUrl(card.img_sm))}" alt="">` : `<span class="v2-character-thumb-placeholder"></span>`}
            <div class="v2-character-top-card-info">
                <strong>${escapeHtml(card.name)}</strong>
                <div class="v2-character-mini-bar">
                    <span style="width:${Math.max(0, Math.min(100, card.rate))}%; background:${escapeHtml(color)};"></span>
                </div>
            </div>
            <div class="v2-character-top-card-num">
                <b>${card.rate.toFixed(1)}%</b>
                <small>${t("avgCopies", "평균")} ${card.avg_count}${t("copiesUnit", "장")}</small>
            </div>
        </a>
    `).join("");
    topEl.html(`
        <div class="v2-character-subhead v2-character-subhead-gap">
            <h3>${t("topAdopted", "주요 채용 카드")}</h3>
            <span class="v2-character-muted-note">${Number(meta.qualified_deck_count) || 0}${t("deckCountSuffix", "개 덱 기준")}</span>
        </div>
        <div class="v2-character-top-card-list">${rows}</div>
    `);
}

function renderMastery(insights) {
    const summaryEl = $("#전적요약");
    const listEl = $("#장인목록");
    const rivalEl = $("#상대목록");
    const guideEl = $("#장인기준안내");
    if (!listEl.length) return;

    const mastery = (insights && insights.mastery) || null;
    if (!mastery) {
        summaryEl.empty();
        listEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noMastery", "조건을 충족한 시뮬레이터 전적이 아직 없습니다."))}</p>`);
        rivalEl.empty();
        return;
    }

    guideEl.text(
        currentMasteryMode === "all"
            ? t("allGuide", "대인전+AI 5판 이상 · 윌슨 95% 신뢰하한으로 판수와 승률을 함께 반영합니다.")
            : t("pvpGuide", "대인전 5판 이상(미러전 포함) · 윌슨 95% 신뢰하한으로 판수와 승률을 함께 반영합니다.")
    );

    const s = mastery.summary || {};
    summaryEl.html(`
        <div class="v2-character-kpi"><span>${t("games", "판수")}</span><strong>${Number(s.games) || 0}${t("gamesUnit", "판")}</strong></div>
        <div class="v2-character-kpi"><span>${t("winRate", "승률")}</span><strong>${s.win_rate !== null && s.win_rate !== undefined ? `${s.win_rate.toFixed(1)}%` : "-"}</strong></div>
        <div class="v2-character-kpi"><span>${t("mirrors", "미러전")}</span><strong>${Number(s.mirrors) || 0}${t("gamesUnit", "판")}</strong></div>
        <div class="v2-character-kpi"><span>${t("avgTurns", "평균 턴")}</span><strong>${s.avg_turns !== null && s.avg_turns !== undefined ? s.avg_turns.toFixed(1) : "-"}</strong></div>
    `);

    const rows = currentMasteryMode === "all" ? (mastery.all || []) : (mastery.pvp || []);
    if (!rows.length) {
        listEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noMastery", "조건을 충족한 시뮬레이터 전적이 아직 없습니다."))}</p>`);
    } else {
        listEl.html(rows.map((row) => {
            const rankClass = row.rank <= 3 ? `is-top-${row.rank}` : "";
            const drawText = row.draws > 0 ? ` ${row.draws}${t("recordDraw", "무")}` : "";
            return `
                <a class="v2-character-mastery-row" href="${escapeHtml(safeUrl(row.profile_url))}">
                    <span class="v2-character-rank ${rankClass}">${row.rank}</span>
                    ${safeUrl(row.icon_img) ? `<img class="v2-character-avatar" src="${escapeHtml(safeUrl(row.icon_img))}" alt="">` : `<span class="v2-character-avatar is-empty"></span>`}
                    <div class="v2-character-mastery-info">
                        <strong>${escapeHtml(row.name)}</strong>
                        <small>${row.wins}${t("recordWin", "승")} ${row.losses}${t("recordLoss", "패")}${drawText} · ${row.games}${t("gamesUnit", "판")}</small>
                    </div>
                    <div class="v2-character-mastery-stats">
                        <b>${row.win_rate.toFixed(1)}%</b>
                        <small>${t("masteryScore", "장인 점수")} ${row.mastery_score.toFixed(1)}</small>
                    </div>
                </a>
            `;
        }).join(""));
    }

    const rivals = mastery.rivals || [];
    if (!rivals.length) {
        rivalEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noRivals", "집계된 대인전 상대 기록이 없습니다."))}</p>`);
    } else {
        rivalEl.html(rivals.map((rv) => `
            <button type="button" class="v2-character-rival-row" data-compare-id="${Number(rv.character_id)}">
                ${safeUrl(rv.icon_img) ? `<img class="v2-character-avatar" src="${escapeHtml(safeUrl(rv.icon_img))}" alt="">` : `<span class="v2-character-avatar is-empty"></span>`}
                <span class="v2-character-rival-name">${escapeHtml(rv.name)}</span>
                <div class="v2-character-mini-bar">
                    <span class="${rv.win_rate >= 50 ? "is-good" : "is-bad"}" style="width:${Math.max(0, Math.min(100, rv.win_rate))}%;"></span>
                </div>
                <span class="v2-character-rival-num"><b>${rv.win_rate.toFixed(1)}%</b> <small>(${rv.wins}-${rv.losses})</small></span>
            </button>
        `).join(""));
    }
}

function renderMeta(insights) {
    const summaryEl = $("#메타요약");
    const decksEl = $("#인기덱목록");
    const tourEl = $("#대회기록목록");
    if (!summaryEl.length) return;

    const meta = insights && insights.meta;
    if (!meta) {
        summaryEl.empty();
        decksEl.empty();
        tourEl.empty();
        return;
    }

    $("#메타-덱전체링크").attr("href", safeUrl(meta.deck_list_url) || "/deck/");
    $("#메타-대회통계링크").attr("href", safeUrl(meta.tournament_stats_url) || "/tournament/stats/");

    summaryEl.html(`
        <div class="v2-character-kpi"><span>${t("publicDecks", "공개 덱")}</span><strong>${Number(meta.deck_count) || 0}</strong></div>
        <div class="v2-character-kpi"><span>${t("csPlaces", "대회 입상")}</span><strong>${Number(meta.cs_total) || 0}</strong></div>
        <div class="v2-character-kpi"><span>${t("submissions", "대회 제출")}</span><strong>${Number(meta.submission_count) || 0}</strong></div>
    `);

    const decks = meta.decks || [];
    if (!decks.length) {
        decksEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noDecks", "공개된 덱이 아직 없습니다."))}</p>`);
    } else {
        decksEl.html(decks.map((d) => `
            <div class="v2-character-list-row">
                <div class="v2-character-list-main">
                    <a class="v2-character-list-title" href="${escapeHtml(safeUrl(d.url))}">${escapeHtml(d.name)}</a>
                    <small><a href="${escapeHtml(safeUrl(d.author_url))}">${escapeHtml(d.author_name)}</a> · ${escapeHtml(d.created)}</small>
                </div>
                <span class="v2-character-badge">♥ ${Number(d.likes) || 0}</span>
            </div>
        `).join(""));
    }

    const tours = meta.tournaments || [];
    if (!tours.length) {
        tourEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noTournaments", "등록된 대회 입상 기록이 없습니다."))}</p>`);
    } else {
        tourEl.html(tours.map((row) => {
            const deckTitle = safeUrl(row.deck_url)
                ? `<a class="v2-character-list-title" href="${escapeHtml(safeUrl(row.deck_url))}">${escapeHtml(row.deck_name)}</a>`
                : `<span class="v2-character-list-title">${escapeHtml(row.deck_name)}</span>`;
            const placeText = row.place ? `${row.place}${t("rankSuffix", "위")}` : "-";
            return `
                <div class="v2-character-list-row">
                    <span class="v2-character-badge">${escapeHtml(placeText)}</span>
                    <div class="v2-character-list-main">
                        ${deckTitle}
                        <small>${escapeHtml(row.event_name)}${row.player_name ? ` · ${escapeHtml(row.player_name)}` : ""}${row.date ? ` · ${escapeHtml(row.date)}` : ""}</small>
                    </div>
                </div>
            `;
        }).join(""));
    }
}

function renderRefs(insights) {
    const qnaEl = $("#관련QNA목록");
    const ruleEl = $("#관련규칙목록");
    if (!qnaEl.length || !ruleEl.length) return;

    const refs = insights && insights.references;
    const qnas = (refs && refs.qnas) || [];
    if (!qnas.length) {
        qnaEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noQna", "연결된 공식 Q&A가 없습니다."))}</p>`);
    } else {
        qnaEl.html(qnas.map((q) => `
            <a class="v2-character-list-row" href="${escapeHtml(safeUrl(q.url))}">
                ${q.faq ? `<span class="v2-character-badge is-accent">FAQ</span>` : `<span class="v2-character-badge">Q&A</span>`}
                <div class="v2-character-list-main">
                    <span class="v2-character-list-title">${escapeHtml(q.title)}</span>
                </div>
            </a>
        `).join(""));
    }

    const rules = (refs && refs.rules) || [];
    if (!rules.length) {
        ruleEl.html(`<p class="v2-character-muted-note">${escapeHtml(t("noRules", "연결된 규칙서 항목이 없습니다."))}</p>`);
    } else {
        ruleEl.html(rules.map((r) => `
            <a class="v2-character-list-row" href="${escapeHtml(safeUrl(r.href))}">
                <span class="v2-character-badge">${escapeHtml(r.book_label || "")}${r.number ? ` ${escapeHtml(r.number)}` : ""}</span>
                <div class="v2-character-list-main">
                    <span class="v2-character-list-title">${escapeHtml(r.title)}</span>
                    ${r.summary ? `<small>${escapeHtml(r.summary)}</small>` : ""}
                </div>
            </a>
        `).join(""));
    }
}

function hasAnyScore(item) {
    return ["power", "combo", "reversal", "safety", "tempo"].some(
        (key) => item[key] !== null && item[key] !== undefined && Number(item[key]) >= 0
    );
}

function commentLoad(commentList) {
    $("#댓글목록").empty();
    const isV2 = $("#댓글목록").hasClass("v2-character-comments");
    const allComments = Array.isArray(commentList) ? commentList : [];
    const filtered = currentCommentFilter === "scored" ? allComments.filter(hasAnyScore) : allComments;
    if ($("#코멘트개수").length) {
        $("#코멘트개수").text(allComments.length ? `(${filtered.length}/${allComments.length})` : "(0)");
    }
    if (!filtered.length) {
        if (isV2) {
            $("#댓글목록").html(`<div class="v2-panel v2-character-empty">${escapeHtml(t("noComments", "아직 등록된 코멘트가 없습니다."))}</div>`);
        }
        return;
    }

    $.each(filtered, function (_index, item) {
        const dateText = item.created_display ? `<span class="v2-character-comment-date">${escapeHtml(item.created_display)}</span>` : "";
        if (isV2) {
            $("#댓글목록").append(`
                <div class="v2-character-comment v2-panel">
                    <div class="v2-character-comment-head">
                        <div class="v2-character-comment-author">
                            <a href="/common/profile/${Number(item.author_id)}">${escapeHtml(item.author_name)}</a>
                            ${dateText}
                        </div>
                        <div class="v2-character-comment-scores">
                            <span>${t("power", "화력")} ${item.power !== null && item.power !== undefined ? item.power : t("unrated", "미평가")}</span>
                            <span>${t("combo", "연계")} ${item.combo !== null && item.combo !== undefined ? item.combo : t("unrated", "미평가")}</span>
                            <span>${t("variable", "변수")} ${item.reversal !== null && item.reversal !== undefined ? item.reversal : t("unrated", "미평가")}</span>
                            <span>${t("stable", "안정")} ${item.safety !== null && item.safety !== undefined ? item.safety : t("unrated", "미평가")}</span>
                            <span>${t("tempo", "템포")} ${item.tempo !== null && item.tempo !== undefined ? item.tempo : t("unrated", "미평가")}</span>
                        </div>
                    </div>
                    <p>${escapeHtml(item.comment).replace(/\n/g, "<br>")}</p>
                </div>
            `);
        } else {
            $("#댓글목록").append(`
                <div class="댓글 배경색1 mb-2">
                    <div class="d-flex flex-wrap">
                        <div class="me-2"><a href="/common/profile/${Number(item.author_id)}">
                            ${escapeHtml(item.author_name)} | </a></div>
                        <div class="점수 flex-grow-1">
                            <div>${t("power", "화력")} : ${item.power !== null && item.power !== undefined ? item.power : t("unrated", "미평가")}</div>
                            <div>${t("combo", "연계")} : ${item.combo !== null && item.combo !== undefined ? item.combo : t("unrated", "미평가")}</div>
                            <div>${t("reversal", "변수창출")} : ${item.reversal !== null && item.reversal !== undefined ? item.reversal : t("unrated", "미평가")}</div>
                            <div>${t("safety", "안정성")} : ${item.safety !== null && item.safety !== undefined ? item.safety : t("unrated", "미평가")}</div>
                            <div>${t("tempo", "템포")} : ${item.tempo !== null && item.tempo !== undefined ? item.tempo : t("unrated", "미평가")}</div>
                        </div>
                    </div>
                    <div class="ms-2">${escapeHtml(item.comment).replace(/\n/g, "<br>")}</div>
                </div>
            `);
        }
    });
}

function updateIdentityCards(identityList) {
    const items = Array.isArray(identityList) ? identityList : [];
    for (let idx = 0; idx < 3; idx++) {
        const el = $(`#상징${idx + 1}`);
        const item = items[idx];
        const card = item && Array.isArray(item.card) && item.card[0] ? item.card[0] : null;
        if (!item || !card) {
            el.hide();
            continue;
        }
        el.show();
        el.find("img").attr("src", card.img_mid || "").attr("alt", card.name || "");
        el.find("p").text(item.text || "");
        if (el.is("a") && card.id) {
            el.attr("href", `/card/detail/${Number(card.id)}/`);
        }
    }
}

function applyPickerFilterAndSort() {
    if (!isV2CharacterPage) return;
    const query = ($("#픽검색").val() || "").trim().toLowerCase();
    const isFiltering = Boolean(query || pickerGroupFilter);
    const effectiveView = isFiltering ? "grid" : pickerViewMode;

    const gridContainer = $("#픽그리드");
    const gridItems = gridContainer.find(".v2-character-grid-item").get();
    gridItems.sort((a, b) => {
        const $a = $(a);
        const $b = $(b);
        if (pickerSortMode === "name") {
            return String($a.data("name")).localeCompare(String($b.data("name")), "ko");
        }
        return String($a.data("released")).localeCompare(String($b.data("released"))) || (Number($a.data("id")) - Number($b.data("id")));
    });

    let visibleCount = 0;
    gridItems.forEach((item) => {
        const $item = $(item);
        const name = String($item.data("name") || "").toLowerCase();
        const group = String($item.data("group") || "");
        const ok = (!query || name.includes(query)) && (!pickerGroupFilter || group === pickerGroupFilter);
        $item.toggle(ok);
        if (ok) visibleCount++;
        gridContainer.append(item);
    });

    const diamondWrap = $("#픽창위치");
    const showGrid = effectiveView === "grid";
    diamondWrap.prop("hidden", showGrid);
    gridContainer.prop("hidden", !showGrid);
    $("#픽빈안내").prop("hidden", !(showGrid && visibleCount === 0));
    $("#픽보기전환")
        .text(pickerViewMode === "diamond" ? t("gridView", "그리드 보기") : t("diamondView", "다이아몬드 보기"))
        .attr("data-view", pickerViewMode)
        .prop("disabled", isFiltering);
}

function dataSet(id) {
    currentCharId = String(id);
    const payload = charDatas[id];
    const char = payload.char;

    skinIndex = 0;
    skinList = payload.skin || [];
    tokenIndex = -1;
    tokenList = payload.token || [];
    passiveOn = false;
    passiveImg = payload.passive && payload.passive.length ? payload.passive[0].img : "";
    $("#passiveChange").prop("disabled", !passiveImg);
    $("#skinChange").prop("disabled", skinList.length <= 1);
    $("#tokenChange").prop("disabled", tokenList.length < 1);
    skinChange(0);

    $("#캐릭터이름").text(char.name);
    $("#캐릭터그룹").text(char.group);
    if ($("#캐릭터컬러점").length) {
        $("#캐릭터컬러점").css("background", char.color || "#7d8794");
    }
    $("#빠른링크-카드").attr("href", `/card/?char=${Number(id)}`);
    $("#빠른링크-덱").attr("href", `/deck/?char=${Number(id)}`);
    $("#빠른링크-덱만들기").attr("href", `/deck/create?char=${Number(id)}`);

    $("#id_character").val(id);
    if (payload.selfComment) {
        const sc = payload.selfComment;
        $("#id_comment").val(sc.comment || "");
        $("#id_power").val(sc.power !== null && sc.power !== undefined ? sc.power : -1);
        $("#id_combo").val(sc.combo !== null && sc.combo !== undefined ? sc.combo : -1);
        $("#id_reversal").val(sc.reversal !== null && sc.reversal !== undefined ? sc.reversal : -1);
        $("#id_safety").val(sc.safety !== null && sc.safety !== undefined ? sc.safety : -1);
        $("#id_tempo").val(sc.tempo !== null && sc.tempo !== undefined ? sc.tempo : -1);
        $("#코멘트삭제").prop("hidden", false);
        $('#코멘트작성 button[type="submit"]').text(t("commentUpdate", "수정"));
    } else {
        $("#id_comment").val("");
        $("#id_power").val(-1);
        $("#id_combo").val(-1);
        $("#id_reversal").val(-1);
        $("#id_safety").val(-1);
        $("#id_tempo").val(-1);
        $("#코멘트삭제").prop("hidden", true);
        $('#코멘트작성 button[type="submit"]').text(t("commentWrite", "작성"));
    }

    refreshGraphDatasets();
    renderStatBreakdown(payload);
    renderHandStrip(char.datas && char.datas.hand);
    renderPassiveBox(payload.passive || []);
    updateIdentityCards(char.datas && char.datas.identity);
    renderCardPoolAndTopCards(payload.insights, char.color || "#e0b45b");
    renderMastery(payload.insights);
    renderMeta(payload.insights);
    renderRefs(payload.insights);
    commentLoad(payload.comments);

    $("#특징").text("");
    if (char.datas && char.datas.playing) {
        $("#특징").append(char.datas.playing);
    }

    $(".pickImg").removeClass("selected").filter(function () {
        return $(this).attr("alt") == String(id);
    }).addClass("selected");
    $(".v2-character-grid-item").removeClass("is-selected").filter(function () {
        return String($(this).data("id")) === String(id);
    }).addClass("is-selected");

    updateUrlCharId(id);
}

function dataLoad(id, options) {
    const force = options && options.force;
    const isCompareOnly = options && options.compareOnly;
    if (!force && charDatas[id]) {
        if (isCompareOnly) {
            refreshGraphDatasets();
        } else {
            dataSet(id);
        }
        return;
    }
    $.ajax({
        type: "GET",
        url: "/character/" + String(id),
        contentType: "application/json",
        success: function (res) {
            charDatas[id] = res;
            if (isCompareOnly) {
                refreshGraphDatasets();
            } else {
                dataSet(id);
            }
        },
        error: function (xhr, status, error) {
            console.log(error);
        },
    });
}

window.reloadCurrentCharacter = function (id) {
    const targetId = id || currentCharId;
    if (!targetId) return;
    delete charDatas[targetId];
    dataLoad(targetId, { force: true });
};

function openLightbox() {
    const src = $("#캐릭터카드 > img").attr("src");
    if (!src) return;
    $("#이미지모달대상").attr("src", src).attr("alt", $("#캐릭터이름").text() || "");
    $("#이미지모달").prop("hidden", false);
}

function closeLightbox() {
    $("#이미지모달").prop("hidden", true);
}

$(document).ready(function () {
    let windowWidth = $(window).width();
    pickDisplaySet(windowWidth);

    $(window).resize(function () {
        windowWidth = $(window).width();
        pickDisplaySet(windowWidth);
    });

    $("#passiveChange").click(function () { passiveChange(); });
    $("#skinChange").click(function () { skinChange(1); });
    $("#tokenChange").click(function () { tokenChange(1); });
    $("#previousPage").click(function () { previousPage(); });
    $("#nextPage").click(function () { nextPage(); });

    $(".pickImg").each(function (_index, item) {
        const id = $(item).attr("alt");
        $(item).click(function () {
            $("#코멘트상태").text("").removeClass("is-ok is-error");
            dataLoad(id);
        });
    });

    $(".v2-character-grid-item").click(function () {
        const id = String($(this).data("id"));
        $("#코멘트상태").text("").removeClass("is-ok is-error");
        dataLoad(id);
    });

    $(".v2-character-tab").click(function () {
        switchV2Tab($(this).data("tab"));
    });

    $("#비교캐릭터선택").change(function () {
        compareCharId = String($(this).val() || "");
        if (!compareCharId) {
            refreshGraphDatasets();
            return;
        }
        dataLoad(compareCharId, { compareOnly: true });
    });

    $("#토글기본").click(function () {
        showBaseOverlay = !showBaseOverlay;
        $(this).toggleClass("is-active", showBaseOverlay).attr("aria-pressed", showBaseOverlay ? "true" : "false");
        refreshGraphDatasets();
    });

    $("#토글평균").click(function () {
        showAvgOverlay = !showAvgOverlay;
        $(this).toggleClass("is-active", showAvgOverlay).attr("aria-pressed", showAvgOverlay ? "true" : "false");
        refreshGraphDatasets();
    });

    $("[data-mastery-mode]").click(function () {
        currentMasteryMode = String($(this).data("mastery-mode"));
        $("[data-mastery-mode]").removeClass("is-active");
        $(this).addClass("is-active");
        if (currentCharId && charDatas[currentCharId]) {
            renderMastery(charDatas[currentCharId].insights);
        }
    });

    $(document).on("click", ".v2-character-rival-row", function () {
        const targetId = String($(this).data("compare-id") || "");
        if (!targetId) return;
        compareCharId = targetId;
        $("#비교캐릭터선택").val(targetId);
        switchV2Tab("graph");
        dataLoad(targetId, { compareOnly: true });
    });

    $("[data-comment-filter]").click(function () {
        currentCommentFilter = String($(this).data("comment-filter"));
        $("[data-comment-filter]").removeClass("is-active");
        $(this).addClass("is-active");
        if (currentCharId && charDatas[currentCharId]) {
            commentLoad(charDatas[currentCharId].comments);
        }
    });

    $("#픽검색").on("input", applyPickerFilterAndSort);
    $("#픽정렬").change(function () {
        pickerSortMode = String($(this).val() || "release");
        applyPickerFilterAndSort();
    });
    $("#픽보기전환").click(function () {
        pickerViewMode = pickerViewMode === "diamond" ? "grid" : "diamond";
        applyPickerFilterAndSort();
    });
    $("#픽그룹필터").on("click", ".v2-chip-btn", function () {
        pickerGroupFilter = String($(this).data("group") || "");
        $("#픽그룹필터 .v2-chip-btn").removeClass("is-active");
        $(this).addClass("is-active");
        applyPickerFilterAndSort();
    });

    if (isV2CharacterPage) {
        $("#캐릭터카드").click(openLightbox).on("keydown", function (e) {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                openLightbox();
            }
        });
        $("#이미지모달").on("click", "[data-close-modal]", closeLightbox);
        $(document).on("keydown", function (e) {
            if (e.key === "Escape" && !$("#이미지모달").prop("hidden")) {
                closeLightbox();
            }
        });
    }
});
