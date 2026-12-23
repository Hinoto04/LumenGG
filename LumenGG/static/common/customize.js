// 꾸미기 탭: 고른 패널을 저장하기 전에 위쪽 프로필에 미리 보여 준다.
(() => {
    const form = document.getElementById("v2Customize");
    const head = document.getElementById("v2ProfileHead");
    if (!form || !head) return;
    form.addEventListener("change", (event) => {
        if (event.target.name !== "panel") return;
        const { background, accent } = event.target.dataset;
        head.classList.toggle("has-panel", Boolean(background));
        head.style.setProperty("--panel-background", background || "none");
        head.style.setProperty("--panel-accent", accent);
    });
})();
