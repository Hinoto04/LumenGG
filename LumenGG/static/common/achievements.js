// 업적 탭: 목차에서 고른 분류만 보인다. 고른 분류는 주소 끝(#achievements-…)에 남아 새로 고쳐도 그대로다.
(() => {
    const root = document.getElementById("v2Achievements");
    if (!root) return;
    const links = [...root.querySelectorAll(".v2-achievement-toc a")];
    const sections = [...root.querySelectorAll(".v2-achievement-groups > section")];

    const show = () => {
        const active = links.find((link) => link.hash === location.hash) ?? links[0];
        links.forEach((link) => {
            link.classList.toggle("is-active", link === active);
            if (link === active) link.setAttribute("aria-current", "true");
            else link.removeAttribute("aria-current");
        });
        sections.forEach((section) => {
            section.hidden = active !== links[0] && `#${section.id}` !== active.hash;
        });
        // 좁은 화면의 한 줄 목차에서 고른 것이 잘려 있으면 끌어온다. 화면은 세로로 움직이지 않는다.
        const bar = active.parentElement;
        bar.scrollLeft = active.offsetLeft - bar.offsetLeft - (bar.clientWidth - active.offsetWidth) / 2;
    };

    root.querySelector(".v2-achievement-toc").addEventListener("click", (event) => {
        const link = event.target.closest("a");
        if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        history.replaceState(null, "", link.hash);
        show();
        // 목록을 내려 본 뒤에 고르면 새 목록의 처음부터 보인다.
        if (root.getBoundingClientRect().top < 0) root.scrollIntoView({ behavior: "instant" });
    });
    window.addEventListener("hashchange", show);
    show();
})();
