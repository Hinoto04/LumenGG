import { useEffect, useState } from "react";
import { t } from "../i18n";
import { appBridge } from "../net/account";
import { getJson } from "../net/http";

/**
 * 콤보 루트를 글로 내보낸다(battlelog/combo_export.py). HTML은 서버가 만들고, 여기서는 미리 보고 복사한다.
 * - 서식째 복사: 블로그·카페의 보통 편집기에 그대로 붙인다.
 * - HTML 복사: HTML 편집 모드나 덱 설명 HTML에 붙인다.
 */
interface Exported {
  html: string;
  text: string;
}

const OPTIONS = [
  ["images", t("카드 이미지")],
  ["conditions", t("시작 조건")],
  ["effects", t("효과와 선택")],
  ["note", t("비고")],
] as const;

type OptionKey = (typeof OPTIONS)[number][0];

/** 클립보드 API를 못 쓰는 곳(앱 WebView, http)에서는 선택해서 복사한다. */
function copyBySelection(data: Exported, kind: "rich" | "html" | "text"): boolean {
  const onCopy = (event: ClipboardEvent) => {
    event.preventDefault();
    event.clipboardData?.setData("text/plain", kind === "html" ? data.html : data.text);
    if (kind === "rich") event.clipboardData?.setData("text/html", data.html);
  };
  document.addEventListener("copy", onCopy);
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    document.removeEventListener("copy", onCopy);
  }
}

async function copy(data: Exported, kind: "rich" | "html" | "text"): Promise<boolean> {
  try {
    if (kind === "rich") {
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": new Blob([data.html], { type: "text/html" }),
          "text/plain": new Blob([data.text], { type: "text/plain" }),
        }),
      ]);
    } else {
      await navigator.clipboard.writeText(kind === "html" ? data.html : data.text);
    }
    return true;
  } catch {
    return copyBySelection(data, kind);
  }
}

export function ComboExport({ ids, onClose }: { ids: number[]; onClose: () => void }) {
  const [options, setOptions] = useState<Record<OptionKey, boolean>>({ images: true, conditions: true, effects: true, note: true });
  const [data, setData] = useState<Exported | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const query = `ids=${ids.join(",")}${OPTIONS.map(([key]) => (options[key] ? "" : `&${key}=0`)).join("")}`;
  useEffect(() => {
    let alive = true;
    setError(null);
    getJson<Exported>(`/battlelog/play/api/combo-routes/export/?${query}`)
      .then((next) => alive && setData(next))
      .catch((exception) => {
        if (!alive) return;
        setData(null);
        // 앱의 페이지는 로그인 없이 열리므로 비공개 루트를 읽지 못한다.
        setError(appBridge() ? t("앱에서는 공개한 루트만 내보낼 수 있습니다.") : (exception as Error).message);
      });
    return () => {
      alive = false;
    };
  }, [query]);

  const run = async (kind: "rich" | "html" | "text") => {
    if (!data) return;
    setMessage((await copy(data, kind)) ? t("복사했습니다.") : t("복사하지 못했습니다."));
  };

  return (
    <div className="combo-export">
      <div className="combo-editor-head">
        <button type="button" className="btn-ghost" onClick={onClose}>
          ← {t("뒤로")}
        </button>
        <h3>{t("글로 내보내기")}</h3>
        {ids.length > 1 && <span className="muted">{t("루트 {n}개", { n: ids.length })}</span>}
      </div>
      <div className="combo-chip-row">
        {OPTIONS.map(([key, label]) => (
          <label key={key} className={options[key] ? "combo-chip is-on" : "combo-chip"}>
            <input type="checkbox" checked={options[key]} onChange={(event) => setOptions({ ...options, [key]: event.target.checked })} />
            {label}
          </label>
        ))}
      </div>
      {error && <p className="lobby-error">{error}</p>}
      {data && (
        <>
          <div className="combo-export-actions">
            <button type="button" className="btn-primary" onClick={() => void run("rich")}>
              {t("서식째 복사")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => void run("html")}>
              {t("HTML 복사")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => void run("text")}>
              {t("텍스트 복사")}
            </button>
            <span className="muted" role="status">
              {message}
            </span>
          </div>
          <p className="muted combo-hint">
            {t("블로그나 카페 편집기에는 서식째 복사해 붙이고, HTML 편집 모드에는 HTML을 붙이세요. 덱 설명에는 덱 편집 화면의 \"콤보 루트 넣기\"로 바로 넣을 수 있습니다.")}
          </p>
          <iframe
            className="combo-export-preview"
            title={t("미리보기")}
            sandbox=""
            srcDoc={`<!doctype html><meta charset="utf-8"><style>body{margin:12px;background:#fff;color:#222;font:15px/1.6 sans-serif}</style>${data.html}`}
          />
        </>
      )}
    </div>
  );
}
