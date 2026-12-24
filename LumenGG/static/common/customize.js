// 꾸미기 탭: 고른 것을 저장하기 전에 위쪽 프로필에 미리 보여 준다.
(() => {
    const form = document.getElementById("v2Customize");
    const head = document.getElementById("v2ProfileHead");
    const frame = document.getElementById("v2AvatarFrame");
    const title = document.getElementById("v2ProfileTitle");
    if (!form || !head) return;
    form.addEventListener("change", ({ target }) => {
        if (target.name === "panel") {
            const { background, accent } = target.dataset;
            head.classList.toggle("has-panel", Boolean(background));
            head.style.setProperty("--panel-background", background || "none");
            head.style.setProperty("--panel-accent", accent);
        } else if (target.name === "frame") {
            frame.hidden = !target.dataset.image;
            if (target.dataset.image) frame.src = target.dataset.image;
        } else if (target.name === "title") {
            title.textContent = target.value ? target.selectedOptions[0].text : "PROFILE";
            title.classList.toggle("is-title", Boolean(target.value));
        }
    });
})();
