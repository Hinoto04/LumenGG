/**
 * 꾸미기 견본을 그리는 WebView 문서.
 *
 * 패널·슬리브의 모양은 서버가 CSS 배경 값으로 정한다(LumenGG/common/cosmetics.py). React Native는 반복·원뿔 그라데이션을
 * 그리지 못하므로 작은 WebView에 그대로 칠한다. 그래서 새 패널이 생겨도 앱을 고치지 않아도 된다.
 * 문서에는 계정 토큰을 넣지 않는다. 고른 것만 postMessage로 앱에 알린다.
 */
import type {
  Achievement,
  AchievementGroup,
  CosmeticChoice,
  CosmeticField,
  ProfileData,
  Reward,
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
.frame{position:relative;display:block;width:76px;aspect-ratio:1}
.frame::before{content:"";position:absolute;inset:18%;border-radius:50%;background:radial-gradient(circle at 50% 38%,#4a4d5a 0 18%,transparent 19%),radial-gradient(circle at 50% 92%,#4a4d5a 0 38%,transparent 39%),#24262e}
.frame img{position:relative;display:block;width:100%;height:100%}
.sleeve.custom i::before{content:"";position:absolute;inset:7%;border:.06em solid;border-radius:.16em}`;

const PICKER_CSS = `
main{max-width:760px;margin:0 auto;padding:0 16px 24px}
.preview{position:relative;display:flex;align-items:center;gap:12px;height:112px;margin-top:4px;padding:14px;border:1px solid #303030;border-radius:14px;overflow:hidden;background:linear-gradient(90deg,#1b1b1b,#303030)}
.preview::before{content:"";position:absolute;inset:0;background:linear-gradient(90deg,rgba(10,10,14,.68),rgba(10,10,14,.2) 70%)}
.preview>*{position:relative}
.preview .name{flex:1;min-width:0}
.preview .name small{display:block;color:#e0b45b;font-weight:700}
.preview b{display:block;overflow:hidden;font-size:20px;text-overflow:ellipsis;white-space:nowrap}
.face-box{position:relative;flex:none}
.face-box:has(.over:not([hidden])){margin:0 10px 0 8px}
.face-box .over{position:absolute;top:50%;left:50%;width:156%;translate:-50% -50%}
.face{flex:none;display:grid;place-items:center;width:60px;height:60px;overflow:hidden;border:2px solid #e0b45b;border-radius:50%;background:#252525;font-size:22px;font-weight:900}
.face img{width:100%;height:100%;object-fit:cover}
.face img.tilted{transform:rotate(45deg)}
.preview .sleeve{flex:none;width:58px;font-size:7px}
.grid{display:grid;gap:12px}
.wide{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.card,.face-grid{grid-template-columns:repeat(auto-fill,minmax(74px,1fr));justify-items:center;text-align:center}
button{display:grid;align-content:start;gap:5px;margin:0;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:inherit}
button .panel{height:64px}
button .sleeve{width:66px;margin:0 auto;font-size:7.9px}
button b{font-size:13px;font-weight:600}
button .frame{margin:0 auto;border-radius:50%}
select{width:100%;min-height:44px;padding:0 12px;border:1px solid #3a3a3a;border-radius:10px;background:#1f1f1f;color:inherit;font:inherit}
.characters{display:grid;gap:8px}
.characters label{display:grid;grid-template-columns:34px 5em minmax(0,1fr);align-items:center;gap:10px}
.characters .icon{overflow:hidden;width:34px;height:34px;border-radius:50%;background:#252525}
.characters img{width:100%;height:100%;object-fit:cover}
.characters img.tilted{transform:rotate(45deg)}
button[aria-checked=true] :is(.panel,.sleeve,.frame){outline:3px solid #e0b45b;outline-offset:2px}
button[aria-checked=true] b{color:#e0b45b}`;

const PICKER_JS = `
const send=(message)=>window.ReactNativeWebView&&window.ReactNativeWebView.postMessage(JSON.stringify(message));
const preview=document.querySelector(".preview");
const show=(button)=>{
  const {field}=button.dataset,look=button.firstElementChild;
  document.querySelectorAll('button[data-field="'+field+'"]').forEach((item)=>item.setAttribute("aria-checked",String(item===button)));
  if(field==="panel")preview.style.background=look.style.background;
  else if(field==="sleeve")preview.querySelector(".sleeve").replaceWith(look.cloneNode(true));
  else if(field==="frame"){const over=preview.querySelector(".over"),image=look.querySelector("img");over.hidden=!image;if(image)over.src=image.src}
};
const showTitle=(select)=>{preview.querySelector(".name small").textContent=select.value?select.selectedOptions[0].text:""};
document.addEventListener("click",(event)=>{
  const button=event.target.closest("button");if(!button)return;
  show(button);send({type:"pick",field:button.dataset.field,key:button.dataset.key});
});
document.addEventListener("change",({target})=>{
  const {field,character}=target.dataset;if(!field)return;
  if(field==="title")showTitle(target);
  send({type:"pick",field,key:target.value,character});
});
window.setFace=(html)=>{document.querySelector(".face").innerHTML=html};
document.querySelectorAll('button[aria-checked="true"]').forEach(show);
const titles=document.querySelector('select[data-field="title"]');if(titles)showTitle(titles);`;

function page(css: string, body: string, script = ""): string {
  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1"><style>${BASE_CSS}${css}</style></head><body>${body}${script && `<script>${script}</script>`}</body></html>`;
}

function panelSwatch(background?: string): string {
  return `<span class="panel"${background ? ` style="background:${escapeHtml(background)}"` : ""}></span>`;
}

function sleeveSwatch(look: CosmeticChoice): string {
  if (!look.background) return `<span class="sleeve"><i>L</i></span>`;
  const style = `background:${look.background};border-color:${look.border || "transparent"};color:${look.ink || "transparent"}`;
  return `<span class="sleeve custom" style="${escapeHtml(style)}">${look.ink ? "<i>L</i>" : ""}</span>`;
}

function frameSwatch(look: CosmeticChoice): string {
  return `<span class="frame">${look.image ? `<img src="${escapeHtml(look.image)}" alt="">` : ""}</span>`;
}

/** 보상의 견본. 칭호는 글자뿐이라 빈 문자열이다. */
function rewardSwatch(reward: Reward): string {
  if (reward.kind === "title") return "";
  if (reward.kind === "sleeve") return sleeveSwatch(reward);
  return reward.kind === "frame"
    ? frameSwatch(reward)
    : panelSwatch(reward.background);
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

const SWATCH = {
  wide: (item: CosmeticChoice) => panelSwatch(item.background),
  card: sleeveSwatch,
  face: frameSwatch,
};

function options(items: CosmeticChoice[], value: string): string {
  return items
    .map(
      (item) =>
        `<option value="${escapeHtml(item.key)}"${item.key === value ? " selected" : ""}>${escapeHtml(item.name)}</option>`,
    )
    .join("");
}

function fieldHtml(item: CosmeticField): string {
  const name = escapeHtml(item.field);
  let body: string;
  if (item.type === "select")
    body = `<select data-field="${name}" aria-label="${escapeHtml(item.title)}">${options(item.options, item.value)}</select>`;
  else if (item.type === "characters")
    body = `<div class="characters">${item.characters
      .map(
        (character) =>
          `<label><span class="icon">${character.icon ? `<img src="${escapeHtml(character.icon)}" alt=""${character.tilted ? ' class="tilted"' : ""}>` : ""}</span><span>${escapeHtml(character.name)}</span>` +
          `<select data-field="${name}" data-character="${Number(character.id)}">${options(item.options, item.value[character.id] ?? "")}</select></label>`,
      )
      .join("")}</div>`;
  else
    body =
      `<div class="grid ${item.shape === "face" ? "face-grid" : item.shape}" role="radiogroup" aria-label="${escapeHtml(item.title)}">` +
      item.options
        .map(
          (choice) =>
            `<button type="button" role="radio" data-field="${name}" data-key="${escapeHtml(choice.key)}" aria-checked="${choice.key === item.value}">` +
            `${(SWATCH[item.shape] ?? SWATCH.wide)(choice)}<b>${escapeHtml(choice.name)}</b></button>`,
        )
        .join("") +
      `</div>`;
  return `<h2>${escapeHtml(item.title)}</h2><p>${escapeHtml(item.note)}</p>${body}`;
}

export function pickerHtml(
  data: Pick<
    ProfileData,
    "username" | "nickname" | "selected" | "form" | "characters"
  >,
): string {
  const name = displayName(data);
  const icon =
    data.characters.find((item) => item.id === data.selected.character_id)
      ?.icon ?? "";
  return page(
    PICKER_CSS,
    `<main><div class="preview"><span class="face-box"><span class="face">${faceHtml(icon, name)}</span><img class="over" alt="" hidden></span>` +
      `<span class="name"><small></small><b>${escapeHtml(name)}</b></span><span class="sleeve"><i>L</i></span></div>` +
      data.form.map(fieldHtml).join("") +
      `</main>`,
    PICKER_JS,
  );
}

export interface PickerMessage {
  field: string;
  key: string;
  /** 캐릭터별 슬리브처럼 캐릭터마다 고르는 칸이면 캐릭터 번호 */
  character?: string;
}

export function pickerMessage(raw: string): PickerMessage | null {
  try {
    const value = JSON.parse(raw) as Record<string, unknown> | null;
    if (
      value?.type === "pick" &&
      typeof value.field === "string" &&
      typeof value.key === "string" &&
      (value.character === undefined || typeof value.character === "string")
    )
      return {
        field: value.field,
        key: value.key,
        ...(value.character === undefined ? {} : { character: value.character }),
      };
  } catch {
    /* 우리 문서가 보낸 것이 아니다 */
  }
  return null;
}

const ACHIEVEMENTS_CSS = `
main{max-width:760px;margin:0 auto;padding:0 16px 32px}
nav{position:sticky;top:0;z-index:1;display:flex;gap:6px;overflow-x:auto;margin:0 -16px;padding:10px 16px;background:#111;scrollbar-width:none}
nav::-webkit-scrollbar{display:none}
nav button{flex:none;min-height:40px;padding:0 12px;border:1px solid #3a3a3a;border-radius:10px;background:#1f1f1f;color:#b8b0a4;font:inherit;font-size:14px;font-weight:700}
nav button[aria-pressed=true]{border-color:rgba(224,180,91,.6);background:#2b2519;color:#e0b45b}
nav small{color:inherit;font-weight:400}
section{margin-bottom:24px}
section h2{margin-top:6px}
ul{display:grid;gap:10px;margin:0;padding:0;list-style:none}
li{overflow:hidden;border:1px solid #303030;border-radius:12px;background:#1b1b1b}
li:is(.earned,.started){border-color:rgba(224,180,91,.6)}
li>div{display:grid;gap:3px;padding:10px 14px 12px}
li b{font-size:15px}
.chip{margin-left:6px;padding:1px 7px;border-radius:99px;background:rgba(224,180,91,.16);color:#e0b45b;font-size:12px}
.panel{height:76px;border-radius:0}
li>.frame{margin:14px 14px 0}
.with-sleeve{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;padding-left:14px}
.with-sleeve .sleeve{width:58px;margin:12px 0;font-size:7px}
.mission .sleeve{width:92px}
.with-sleeve>.panel{grid-column:1/-1;margin-left:-14px}
li:not(.earned)>:is(.panel,.sleeve,.frame){filter:grayscale(.4) brightness(.62)}
.state{color:#b8b0a4;font-weight:700}
.earned .state{color:#e0b45b}
.reward{color:#f4f1ea}
.stages{display:grid;gap:2px;margin:6px 0 2px;padding:6px 0 0;border-top:1px solid #303030;color:#8f887d;font-size:12px}
.stages .on{color:#e0b45b}
.bar{height:5px;margin:4px 0 2px;overflow:hidden;border-radius:9px;background:#383838}
.bar i{display:block;height:100%;background:#e0b45b}`;

/** 고른 분류만 남긴다. 목록을 내려 본 뒤에 골라도 새 목록의 처음부터 보인다. */
const ACHIEVEMENTS_JS = `
const nav=document.querySelector("nav");
nav.addEventListener("click",(event)=>{
  const button=event.target.closest("button");if(!button)return;
  const {group}=button.dataset;
  nav.querySelectorAll("button").forEach((item)=>item.setAttribute("aria-pressed",String(item===button)));
  document.querySelectorAll("section").forEach((item)=>{item.hidden=group!==""&&item.dataset.group!==group});
  nav.scrollLeft=button.offsetLeft-(nav.clientWidth-button.offsetWidth)/2;
  window.scrollTo(0,0);
});`;

/** 1,000,000처럼 자릿수를 나눈 수 */
const grouped = (value: number) => String(Number(value) || 0).replace(/\B(?=(\d{3})+$)/g, ",");

const rewardText = (reward: Reward) => `${reward.kind_label} · ${reward.name}`;

function achievementHtml(item: Achievement, t: (key: string) => string): string {
  const staged = item.stage_count > 1;
  const swatches = item.rewards.map(rewardSwatch).join("");
  const classes = [
    item.earned ? "earned" : item.stage > 0 && "started",
    item.rewards.some((reward) => reward.kind === "sleeve") && "with-sleeve",
  ].filter(Boolean);
  const stages = staged
    ? `<div class="stages">${item.stages
        .map(
          (stage) =>
            `<span${stage.earned ? ' class="on"' : ""}>${escapeHtml(`${stage.earned ? "●" : "○"} ${grouped(stage.goal)}  ${stage.rewards.map(rewardText).join(", ")}`)}</span>`,
        )
        .join("")}</div>`
    : "";
  return (
    `<li class="${classes.join(" ")}">${swatches}<div>` +
    `<b>${escapeHtml(item.name)}${staged ? `<span class="chip">${Number(item.stage)}/${Number(item.stage_count)}</span>` : ""}</b>` +
    `<small>${escapeHtml(item.description)}</small>` +
    item.rewards
      .map((reward) => `<small class="reward">${escapeHtml(rewardText(reward))}</small>`)
      .join("") +
    (item.earned
      ? `<small class="state">✓ ${escapeHtml(`${t("달성")} · ${item.earned_at ?? ""}`)}</small>`
      : `<span class="bar"><i style="width:${Number(item.percent) || 0}%"></i></span><small class="state">${grouped(item.value)} / ${grouped(item.goal)}</small>`) +
    stages +
    `<small>${escapeHtml(`${t(staged && item.stage ? "이룬 단계까지 달성한 유저" : "달성한 유저")} ${item.ratio_text}`)}</small>` +
    `</div></li>`
  );
}

/** 업적 목록. 아직 열지 못한 꾸미기는 여기서 달성 보상으로만 보인다. */
export function achievementsHtml(
  groups: AchievementGroup[],
  t: (key: string) => string,
): string {
  const rows = groups.flatMap((group) => group.rows);
  const sum = (pick: (row: Achievement) => number) =>
    rows.reduce((total, row) => total + pick(row), 0);
  const choice = (key: string, title: string, earned: number, total: number | null) =>
    `<button type="button" data-group="${escapeHtml(key)}" aria-pressed="${!key}">${escapeHtml(title)} <small>${Number(earned)}${total === null ? "" : ` / ${Number(total)}`}</small></button>`;
  return page(
    ACHIEVEMENTS_CSS,
    `<main><nav aria-label="${escapeHtml(t("업적 분류"))}">` +
      choice("", t("전체"), sum((row) => row.stage), sum((row) => row.stage_count)) +
      groups
        .map((group) => choice(group.key, group.title, group.earned, group.total))
        .join("") +
      `</nav>` +
      groups
        .map(
          (group) =>
            `<section data-group="${escapeHtml(group.key)}"><h2>${escapeHtml(group.title)}</h2><p>${escapeHtml(group.note)}</p><ul class="${escapeHtml(group.key)}">${group.rows.map((row) => achievementHtml(row, t)).join("")}</ul></section>`,
        )
        .join("") +
      `</main>`,
    ACHIEVEMENTS_JS,
  );
}

const NOTICE_CSS = `
body{background:#1b1b1b}
ul{display:grid;gap:12px;margin:0;padding:0;list-style:none}
li{display:grid;grid-template-columns:84px minmax(0,1fr);align-items:center;gap:12px;min-height:66px}
li div{display:grid}
.panel{height:48px}
.frame{width:60px;margin:0 auto}
.trophy{justify-self:center;font-size:30px}
.reward{color:#e0b45b}
.sleeve{width:48px;margin:0 auto;border-width:1px;font-size:5.8px}`;

export const NOTICE_ROW_HEIGHT = 84;

/** 달성 알림 목록 */
export function noticeHtml(unlocks: UnlockNotices["unlocks"]): string {
  return page(
    NOTICE_CSS,
    "<ul>" +
      unlocks
        .map(({ name, description, rewards }) => {
          // 칭호만 얻었거나 보상이 없는 단계는 그림이 없어 트로피를 보인다.
          const swatch = rewards.map(rewardSwatch).find(Boolean);
          return (
            `<li>${swatch ?? '<span class="trophy">🏆</span>'}<div><b>${escapeHtml(name)}</b><small>${escapeHtml(description)}</small>` +
            rewards
              .map((reward) => `<small class="reward">${escapeHtml(rewardText(reward))}</small>`)
              .join("") +
            `</div></li>`
          );
        })
        .join("") +
      "</ul>",
  );
}
