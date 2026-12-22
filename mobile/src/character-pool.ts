/** 캐릭터 추천(app/character-random.tsx)의 풀과 뽑기. 네이티브 모듈 없이 테스트한다. */

/** 세츠메이(중립 카드 묶음)의 캐릭터 id. 플레이 캐릭터가 아니라 고르거나 뽑을 수 없다. */
export const NEUTRAL_CHARACTER_ID = 1;

export function playableCharacters<T extends { id: number }>(characters: T[]): T[] {
  return characters.filter((character) => character.id !== NEUTRAL_CHARACTER_ID);
}

/** 풀에서 뺀 캐릭터를 바꾼다. 뺀 쪽을 기억하므로 새 캐릭터는 저절로 풀에 들어간다. */
export function toggleExcluded(excluded: ReadonlySet<number>, id: number): Set<number> {
  const next = new Set(excluded);
  if (!next.delete(id)) next.add(id);
  return next;
}

/** 풀에서 하나를 같은 확률로 뽑는다. 풀이 비면 null. random은 0 이상 1 미만. */
export function drawCharacter<T>(pool: T[], random: () => number = Math.random): T | null {
  return pool.length ? pool[Math.floor(random() * pool.length)]! : null;
}
