/**
 * 해금 알림: 새로 열린 프로필 패널·카드 슬리브를 화면 구석에 띄운다. 서버: common/unlocks.py
 *
 * - 사이트 화면(base_v2.html)은 열릴 때 스스로 확인한다(data-auto). 접속하지 않은 사이에 열린 것도 여기서 나온다.
 * - 대전 화면(play.html)은 게임이 끝나면 클라이언트가 window.LumenUnlocks.check({game, seat, seat_token})를 부른다.
 * - 보여 준 뒤에만 "봤음"을 보낸다. 바로 다른 화면으로 넘어가면 다음 화면에서 다시 나온다.
 */
(() => {
    const script = document.currentScript;
    const url = script.dataset.url;
    const customizeUrl = script.dataset.customizeUrl;
    const CHECK_KEY = "lumen-unlocks-checked";
    // 화면을 빠르게 넘길 때마다 묻지 않는다.
    const CHECK_INTERVAL = 15000;
    const SEEN_AFTER = 4000;
    // 게임이 끝난 직후에는 전적이 아직 저장되지 않았을 수 있어 잠시 뒤 묻고, 없으면 한 번 더 묻는다.
    const GAME_DELAYS = [1500, 5000];

    const csrf = () => {
        const cookie = document.cookie.split("; ").find((item) => item.startsWith("csrftoken="));
        return cookie ? decodeURIComponent(cookie.slice("csrftoken=".length)) : "";
    };

    const post = async (body, keepalive = false) => {
        const response = await fetch(url, {
            method: "POST",
            credentials: "same-origin",
            keepalive,
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
            body: JSON.stringify(body),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
    };

    const element = (tag, className, text) => {
        const node = document.createElement(tag);
        node.className = className;
        if (text) node.textContent = text;
        return node;
    };

    // 칭호만 열렸거나 보상이 없는 단계는 그림이 없어 트로피를 보인다.
    const swatch = (rewards) => {
        const reward = rewards.find((item) => item.background);
        if (!reward) return element("span", "lumen-unlock-trophy", "🏆");
        const node = element("span", `lumen-unlock-${reward.kind}`);
        // 모양은 서버의 상수(common/cosmetics.py)라 그대로 칠한다.
        node.style.background = reward.background;
        if (reward.border) node.style.borderColor = reward.border;
        if (reward.ink) {
            node.style.color = reward.ink;
            node.append(element("i", "", "L"));
        }
        return node;
    };

    let open = null;

    const show = (data, account) => {
        open?.remove();
        const box = element("section", "lumen-unlocks");
        box.setAttribute("role", "status");
        box.append(element("strong", "lumen-unlocks-title", data.labels.title));
        const list = element("ul", "lumen-unlocks-list");
        data.unlocks.forEach((item) => {
            const row = element("li", "");
            const text = element("div", "");
            text.append(element("b", "", item.name), element("span", "", item.description));
            item.rewards.forEach((reward) => text.append(element("small", "", `${reward.kind_label} · ${reward.name}`)));
            row.append(swatch(item.rewards), text);
            list.append(row);
        });
        box.append(list);

        let sent = false;
        const seen = () => {
            if (sent) return;
            sent = true;
            post({ ...account, seen: data.unlocks.map((item) => item.key) }, true).catch(() => { sent = false; });
        };
        const actions = element("div", "lumen-unlocks-actions");
        // 앱의 대전 화면(WebView)에는 사이트 로그인이 없어 마이페이지로 보내지 않는다. 앱의 마이페이지에서 고른다.
        if (!window.ReactNativeWebView) {
            const link = element("a", "", data.labels.customize);
            link.href = customizeUrl;
            link.addEventListener("click", seen);
            actions.append(link);
        }
        const close = element("button", "", data.labels.close);
        close.type = "button";
        close.addEventListener("click", () => {
            seen();
            box.remove();
        });
        actions.append(close);
        box.append(actions);
        document.body.append(box);
        open = box;

        // 뒤에 숨은 탭에서는 본 것으로 치지 않는다.
        const markWhenVisible = () => {
            if (document.visibilityState !== "visible") return;
            document.removeEventListener("visibilitychange", markWhenVisible);
            setTimeout(() => {
                if (box.isConnected && document.visibilityState === "visible") seen();
            }, SEEN_AFTER);
        };
        document.addEventListener("visibilitychange", markWhenVisible);
        markWhenVisible();
    };

    const ask = async (account) => {
        try {
            const data = await post(account);
            if (!data.unlocks?.length) return false;
            show(data, account);
            return true;
        } catch {
            return false; // 알림을 못 받아도 화면은 그대로 쓴다. 다음 화면에서 다시 묻는다.
        }
    };

    window.LumenUnlocks = {
        /** 게임이 끝난 뒤: 그 자리 계정(로그인했으면 로그인한 계정)의 새 해금을 알린다. */
        async check(account = {}) {
            for (const delay of GAME_DELAYS) {
                await new Promise((resolve) => setTimeout(resolve, delay));
                if (await ask(account)) return;
            }
        },
    };

    if (script.dataset.auto === undefined) return;
    try {
        const last = Number(sessionStorage.getItem(CHECK_KEY) || 0);
        if (Date.now() - last < CHECK_INTERVAL) return;
        sessionStorage.setItem(CHECK_KEY, String(Date.now()));
    } catch {
        /* 저장할 수 없으면 화면마다 묻는다 */
    }
    void ask({});
})();
