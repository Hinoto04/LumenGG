import { requireOptionalNativeModule } from "expo";
import type { AudioPlayer } from "expo-audio";
import type { CalculatorSound } from "./calculator-feedback";

/** 계산기 효과음. 소리 모듈이 없는 예전 빌드에서는 아무 일도 하지 않는다. */
const SOURCES: Record<CalculatorSound, number> = {
  tap: require("../assets/sounds/tap.wav"),
  hit1: require("../assets/sounds/hit1.wav"),
  hit2: require("../assets/sounds/hit2.wav"),
  hit3: require("../assets/sounds/hit3.wav"),
  heal: require("../assets/sounds/heal.wav"),
  shield: require("../assets/sounds/shield.wav"),
  down: require("../assets/sounds/down.wav"),
};
const VOLUME: Record<CalculatorSound, number> = { tap: 0.35, hit1: 0.5, hit2: 0.65, hit3: 0.85, heal: 0.55, shield: 0.5, down: 0.8 };
// 연타해도 앞 소리가 끊기지 않게 소리마다 재생기를 둘씩 번갈아 쓴다.
const POOL = 2;
let enabled = false;
let players: Map<CalculatorSound, AudioPlayer[]> | null = null;
let turn = 0;

function prepare() {
  if (players) return;
  players = new Map();
  try {
    if (!requireOptionalNativeModule("ExpoAudio")) return;
    const audio = require("expo-audio") as typeof import("expo-audio");
    // 무음 모드를 따르고, 듣고 있던 음악은 멈추지 않는다.
    void audio.setAudioModeAsync({ playsInSilentMode: false, interruptionMode: "mixWithOthers" }).catch(() => undefined);
    for (const name of Object.keys(SOURCES) as CalculatorSound[])
      players.set(
        name,
        Array.from({ length: POOL }, () => {
          const player = audio.createAudioPlayer(SOURCES[name]);
          player.volume = VOLUME[name];
          return player;
        }),
      );
  } catch {
    // 소리를 낼 수 없어도 계산기는 그대로 쓴다.
  }
}
export function setCalculatorSoundEnabled(value: boolean) {
  enabled = value;
  if (value) {
    prepare();
    return;
  }
  // 재생기를 남겨 두면 이어폰의 재생 버튼이 음악 앱 대신 이 앱으로 온다.
  const old = players;
  players = null;
  old?.forEach((pool) =>
    pool.forEach((player) => {
      try {
        player.remove();
      } catch {
        // 이미 정리된 재생기
      }
    }),
  );
}
export function playCalculatorSound(name: CalculatorSound) {
  if (!enabled) return;
  const player = players?.get(name)?.[turn++ % POOL];
  if (!player) return;
  try {
    void player
      .seekTo(0)
      .then(() => player.play())
      .catch(() => undefined);
  } catch {
    // 재생 실패는 조작에 영향을 주지 않는다.
  }
}
