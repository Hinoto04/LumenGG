/**
 * 꾸미기 견본을 그리는 WebView 문서.
 *
 * 패널·슬리브의 모양은 서버가 CSS 배경 값으로 정한다(LumenGG/common/cosmetics.py). React Native는 반복·원뿔 그라데이션을
 * 그리지 못하므로 작은 WebView에 그대로 칠한다. 그래서 새 패널이 생겨도 앱을 고치지 않아도 된다.
 * 문서에는 계정 토큰을 넣지 않는다. 고른 것만 postMessage로 앱에 알린다.
 */
import type {
  AchievementGroup,
  CosmeticChoice,
  ProfileData,
  UnlockNotices,
} from "./profile-model";
import { displayName } from "./types";

export function escapeHtml(value: unknown): string {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (char) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        char
      ]!,
  );
}

const BASE_CSS = `
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{color-scheme:dark}
body{margin:0;background:#111;color:#f4f1ea;font:15px/1.4 -apple-system,Roboto,"Noto Sans KR",sans-serif;-webkit-user-select:none;user-select:none;word-break:keep-all;overflow-wrap:anywhere}
h2{margin:20px 0 4px;font-size:17px}
p{margin:0 0 10px;color:#b8b0a4;font-size:12px}
small{color:#b8b0a4;font-size:12px}
.panel{display:block;border-radius:10px;background:linear-gradient(90deg,#1b1b1b,#303030)}
.sleeve{position:relative;display:block;aspect-ratio:784/1064;border:2px solid rgba(91,190,176,.35);border-radius:6px;background:radial-gradient(circle at 50% 50%,rgba(91,190,176,.25),transparent 45%),repeating-linear-gradient(45deg,#2b2722 0 7%,#1f1c19 7% 14%);color:rgba(91,190,176,.55)}
.sleeve i{position:absolute;inset:0;display:grid;place-items:center;font-size:2.6em;font-weight:900}
.sleeve.custom i::before{content:"";position:absolute;inset:7%;border:.06em solid;border-radius:.16em}`;

const PICKER_CSS = `
main{max-width:760px;margin:0 auto;padding:0 16px 24px}
.preview{position:relative;display:flex;align-items:center;gap:12px;height:112px;margin-top:4px;padding:14px;border:1px solid #303030;border-radius:14px;overflow:hidden;background:linear-gradient(90deg,#1b1b1b,#303030)}
.preview::before{content:"";position:absolute;inset:0;background:linear-gradient(90deg,rgba(10,10,14,.68),rgba(10,10,14,.2) 70%)}
.preview>*{position:relative}
.preview b{flex:1;min-width:0;overflow:hidden;font-size:20px;text-overflow:ellipsis;white-space:nowrap}
.face{flex:none;display:grid;place-items:center;width:60px;height:60px;overflow:hidden;border:2px solid #e0b45b;border-radius:50%;background:#252525;font-size:22px;font-weight:900}
.face img{width:100%;height:100%;object-fit:cover}
.face img.tilted{transform:rotate(45deg)}
.preview .sleeve{flex:none;width:58px;font-size:7px}
.grid{display:grid;gap:12px}
.panels{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.sleeves{grid-template-columns:repeat(auto-fill,minmax(74px,1fr));justify-items:center;text-align:center}
button{display:grid;align-content:start;gap:5px;margin:0;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:inherit}
button .panel{height:64px}
button .sleeve{width:66px;margin:0 auto;font-size:7.9px}
button b{font-size:13px;font-weight:600}
button[aria-checked=true] :is(.panel,.sleeve){outline:3px solid #e0b45b;outline-offset:2px}
button[aria-checked=true] b{color:#e0b45b}`;

const PICKER_JS = `
const send=(message)=>window.ReactNativeWebView&&window.ReactNativeWebView.postMessage(JSON.stringify(message));
const preview={panel:document.querySelector(".preview"),sleeve:document.querySelector(".preview .sleeve")};
const show=(button)=>{
  const {kind}=button.dataset,look=button.querySelector("."+kind);
  document.querySelectorAll('button[data-kind="'+kind+'"]').forEach((item)=>item.setAttribute("aria-checked",String(item===button)));
  if(kind==="panel"){preview.panel.style.background=look.style.background;return}
  const copy=look.cloneNode(true);preview.sleeve.replaceWith(copy);preview.sleeve=copy;
};
document.addEventListener("click",(event)=>{
  const button=event.target.closest("button");if(!button)return;
  const {kind,key}=button.dataset;
  show(button);send({type:"pick",kind,key});
});
window.setFace=(html)=>{document.querySelector(".face").innerHTML=html};
document.querySelectorAll('button[aria-checked="true"]').forEach(show);`;

function page(css: string, body: string, script = ""): string {
  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1"><style>${BASE_CSS}${css}</style></head><body>${body}${script && `<script>${script}</script>`}</body></html>`;
}

function panelSwatch(background: string): string {
  return `<span class="panel"${background ? ` style="background:${escapeHtml(background)}"` : ""}></span>`;
}

function sleeveSwatch(look: {
  background: string;
  border?: string;
  ink?: string;
}): string {
  if (!look.background) return `<span class="sleeve"><i>L</i></span>`;
  const style = `background:${look.background};border-color:${look.border || "transparent"};color:${look.ink || "transparent"}`;
  return `<span class="sleeve custom" style="${escapeHtml(style)}">${look.ink ? "<i>L</i>" : ""}</span>`;
}

/** 얼굴 칸의 내용. 캐릭터 아이콘 파일은 마름모 칸에 맞춰 반시계로 45도 기울어져 있어 돌려 세운다. */
export function faceHtml(icon: string, name: string): string {
  if (!icon) return escapeHtml(name.slice(0, 1).toUpperCase());
  const tilted = /(^|\/)(CharacterIcon\/|icon_)/i.test(icon);
  return `<img src="${escapeHtml(icon)}" alt=""${tilted ? ' class="tilted"' : ""}>`;
}

/** 이미 뜬 문서의 얼굴만 바꾸는 스크립트 */
export function faceScript(icon: string, name: string): string {
  return `window.setFace&&window.setFace(${JSON.stringify(faceHtml(icon, name)).replace(/</g, "\\u003c")});true;`;
}

function choice(
  kind: "panel" | "sleeve",
  item: CosmeticChoice,
  selected: string,
): string {
  return (
    `<button type="button" role="radio" data-kind="${kind}" data-key="${escapeHtml(item.key)}" aria-checked="${item.key === selected}">` +
    `${kind === "panel" ? panelSwatch(item.background) : sleeveSwatch(item)}<b>${escapeHtml(item.name)}</b></button>`
  );
}

export function pickerHtml(
  data: Pick<ProfileData, "username" | "nickname" | "selected" | "panels" | "sleeves" | "characters">,
  t: (key: string) => string,
): string {
  const name = displayName(data);
  const icon =
    data.characters.find((item) => item.id === data.selected.character_id)
      ?.icon ?? "";
  const group = (
    kind: "panel" | "sleeve",
    title: string,
    note: string,
    items: CosmeticChoice[],
    selected: string,
  ) =>
    `<h2>${escapeHtml(t(title))}</h2><p>${escapeHtml(t(note))}</p><div class="grid ${kind}s" role="radiogroup" aria-label="${escapeHtml(t(title))}">` +
    items.map((item) => choice(kind, item, selected)).join("") +
    `</div>`;
  return page(
    PICKER_CSS,
    `<main><div class="preview"><span class="face">${faceHtml(icon, name)}</span><b>${escapeHtml(name)}</b><span class="sleeve"><i>L</i></span></div>` +
      group(
        "panel",
        "프로필 패널",
        "시뮬레이터의 내 체력 패널에 보입니다. 업적을 이루면 더 열립니다.",
        data.panels,
        data.selected.panel,
      ) +
      group(
        "sleeve",
        "카드 슬리브",
        "시뮬레이터에서 내 카드의 뒷면으로 보입니다. 업적을 이루면 더 열립니다.",
        data.sleeves,
        data.selected.sleeve,
      ) +
      `</main>`,
    PICKER_JS,
  );
}

export interface PickerMessage {
  kind: "panel" | "sleeve";
  key: string;
}

export function pickerMessage(raw: string): PickerMessage | null {
  try {
    const value = JSON.parse(raw) as Record<string, unknown> | null;
    if (
      value?.type === "pick" &&
      (value.kind === "panel" || value.kind === "sleeve") &&
      typeof value.key === "string"
    )
      return { kind: value.kind, key: value.key };
  } catch {
    /* 우리 문서가 보낸 것이 아니다 */
  }
  return null;
}

const ACHIEVEMENTS_CSS = `
main{max-width:760px;margin:0 auto;padding:0 16px 32px}
.total{margin:16px 0 0;color:#e0b45b;font-size:15px;font-weight:700}
ul{display:grid;gap:10px;margin:0;padding:0;list-style:none}
li{overflow:hidden;border:1px solid #303030;border-radius:12px;background:#1b1b1b}
li.earned{border-color:rgba(224,180,91,.6)}
li div{display:grid;gap:3px;padding:10px 14px 12px}
li b{font-size:15px}
.panel{height:76px;border-radius:0}
.with-sleeve{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;padding-left:14px}
.with-sleeve .sleeve{width:58px;margin:12px 0;font-size:7px}
.mission .sleeve{width:92px}
li:not(.earned) :is(.panel,.sleeve){filter:grayscale(.4) brightness(.62)}
.state{color:#b8b0a4;font-weight:700}
.earned .state{color:#e0b45b}
.bar{height:5px;margin:4px 0 2px;overflow:hidden;border-radius:9px;background:#383838}
.bar i{display:block;height:100%;background:#e0b45b}`;

/** 업적 목록. 아직 열지 못한 패널·슬리브는 여기서 달성 보상으로만 보인다. */
export function achievementsHtml(
  groups: AchievementGroup[],
  t: (key: string) => string,
): string {
  const rows = groups.flatMap((group) => group.rows);
  const earned = rows.filter((row) => row.earned).length;
  const row = (item: AchievementGroup["rows"][number]) => {
    const { reward } = item;
    const classes = [
      item.earned && "earned",
      reward.kind === "sleeve" && "with-sleeve",
    ].filter(Boolean);
    return (
      `<li class="${classes.join(" ")}">${reward.kind === "panel" ? panelSwatch(reward.background) : sleeveSwatch(reward)}` +
      `<div><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.description)}</small>` +
      `<small>${escapeHtml(`${reward.kind_label} · ${reward.name}`)}</small>` +
      (item.earned
        ? `<small class="state">✓ ${escapeHtml(`${t("달성")} · ${item.earned_at ?? ""}`)}</small>`
        : `<span class="bar"><i style="width:${Number(item.percent) || 0}%"></i></span><small class="state">${Number(item.value)} / ${Number(item.goal)}</small>`) +
      `</div></li>`
    );
  };
  return page(
    ACHIEVEMENTS_CSS,
    `<main><p class="total">${escapeHtml(t("달성한 업적"))} ${earned} / ${rows.length}</p>` +
      groups
        .map(
          (group) =>
            `<h2>${escapeHtml(group.title)}</h2><p>${escapeHtml(group.note)}</p><ul class="${escapeHtml(group.key)}">${group.rows.map(row).join("")}</ul>`,
        )
        .join("") +
      `</main>`,
  );
}

const NOTICE_CSS = `
body{background:#1b1b1b}
ul{display:grid;gap:12px;margin:0;padding:0;list-style:none}
li{display:grid;grid-template-columns:84px minmax(0,1fr);align-items:center;gap:12px;min-height:66px}
li div{display:grid}
.panel{height:48px}
.sleeve{width:48px;margin:0 auto;border-width:1px;font-size:5.8px}`;

export const NOTICE_ROW_HEIGHT = 78;

/** 해금 알림 목록 */
export function noticeHtml(unlocks: UnlockNotices["unlocks"]): string {
  return page(
    NOTICE_CSS,
    "<ul>" +
      unlocks
        .map(
          ({ name, description, reward }) =>
            `<li>${reward.kind === "panel" ? panelSwatch(reward.background) : sleeveSwatch(reward)}<div><small>${escapeHtml(reward.kind_label)}</small><b>${escapeHtml(reward.name)}</b><small>${escapeHtml(`${name} · ${description}`)}</small></div></li>`,
        )
        .join("") +
      "</ul>",
  );
}
