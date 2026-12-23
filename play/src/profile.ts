import { useLayoutEffect, type CSSProperties } from "react";
import type { PlayerProfile, PlayEnvelope, ProfilePanel, Side } from "./protocol";
import { usePlay } from "./store";

/**
 * 플레이어가 마이페이지에서 고른 프로필 패널과 카드 슬리브(뒷면).
 * 모양(CSS 배경 값)은 서버가 정해 보내고(common/cosmetics.py) 여기서는 칠하기만 한다.
 * 값이 없는 자리(비로그인·AI·예전 서버·예전 리플레이)는 원래 모양 그대로다.
 */
export function profileOf(envelope: PlayEnvelope | null | undefined, side: Side): PlayerProfile | null {
  return envelope?.player_profiles?.[side] ?? null;
}

/**
 * 카드 뒷면에 붙일 클래스. 기본 슬리브면 빈 문자열이다.
 * 색은 useSleeveVars가 문서에 둔 변수로 칠한다. 이동·파괴 연출이 카드를 복제하며 인라인 스타일을 지워도(moves.ts)
 * 클래스는 남으므로 날아가는 카드도 같은 뒷면으로 보인다.
 */
export function sleeveClass(envelope: PlayEnvelope | null | undefined, side: Side): string {
  return profileOf(envelope, side)?.sleeve.background ? `has-sleeve sleeve-${side}` : "";
}

export function useSleeveClass(side: Side): string {
  return usePlay((s) => sleeveClass(s.envelope, side));
}

/** 두 자리의 슬리브 색을 문서 전체의 CSS 변수로 둔다(styles.css .has-sleeve). 대전 화면이 한 번 부른다. */
export function useSleeveVars(envelope: PlayEnvelope | null): void {
  const p1 = profileOf(envelope, "p1")?.sleeve;
  const p2 = profileOf(envelope, "p2")?.sleeve;
  // 상태가 올 때마다 새 객체이므로 값(key)이 바뀔 때만 다시 넣는다. 카드가 그려지기 전에 넣어야 깜박이지 않는다.
  useLayoutEffect(() => {
    const root = document.documentElement.style;
    const names: string[] = [];
    for (const [side, sleeve] of [["p1", p1], ["p2", p2]] as const) {
      if (!sleeve?.background) continue;
      const values = { back: sleeve.background, border: sleeve.border, ink: sleeve.ink || "transparent" };
      for (const [name, value] of Object.entries(values)) {
        names.push(`--sleeve-${side}-${name}`);
        root.setProperty(`--sleeve-${side}-${name}`, value);
      }
    }
    return () => names.forEach((name) => root.removeProperty(name));
  }, [p1?.key, p2?.key]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** 패널 배경을 깔 요소의 스타일. 기본 패널이면 undefined */
export function panelStyle(panel: ProfilePanel | null | undefined): CSSProperties | undefined {
  if (!panel?.background) return undefined;
  return { "--panel-background": panel.background, "--panel-accent": panel.accent } as CSSProperties;
}
