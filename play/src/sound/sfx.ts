import { create } from "zustand";
import { isRefinedFx } from "../fx/style";

/**
 * 효과음.
 *
 * 기본 소리는 Web Audio로 그 자리에서 합성한다(파일·라이선스가 필요 없다).
 * 구입하거나 내려받은 음원이 있으면 play/public/sfx/에 넣고 manifest.json에
 * {"이름": "파일명"}을 적으면 그 소리가 합성음 대신 재생된다. 목록은 SOUND_NAMES와 docs/PLAY_SOUND.md.
 * 빌드하면 public/ 아래 파일이 LumenGG/static/play/sfx/로 함께 복사된다.
 */

export const SOUND_NAMES = [
  "card_move", // 카드가 존을 옮김(드로우·버림 등)
  "card_ready", // 배틀존에 카드를 뒷면으로 냄(레디)
  "card_reveal", // 배틀 공개
  "rush", // 판정: 카드가 상대에게 돌진
  "hit", // 판정: 히트
  "counter", // 판정: 카운터
  "guard", // 판정: 가드
  "dodge", // 판정: 회피
  "clash", // 판정: 상쇄
  "grab", // 판정: 잡기
  "damage", // HP 감소
  "heal", // HP 회복
  "fp_up", // FP 증가
  "fp_down", // FP 감소
  "effect", // 카드 효과 발동
  "passive", // 패시브(카운터·상태) 변화
  "shield", // 실드가 피해를 막음
  "combo", // 콤보 시작
  "catch", // 캐치 시작
  "break", // 카드 브레이크
  "shuffle", // 덱 섞기
  "phase", // 페이즈 시작
  "turn", // 새 턴
  "prompt", // 내 선택이 필요함
  "tick", // 제한 시간 5초 이하
  "win", // 승리
  "lose", // 패배
  "ui", // 버튼·드래그 놓기
] as const;

export type SoundName = (typeof SOUND_NAMES)[number];

/**
 * 카드 전용 연출의 소리(anim/boardFx.ts 등). 합성음이 없어 파일이 있을 때만 난다.
 * 파일은 scripts/build_sfx.py가 음원 라이브러리에서 잘라 만들고 manifest.json에 적는다.
 */
export const FX_SOUND_NAMES = [
  "viola_dart_throw", // 블랙 다트: 다트가 날아감
  "viola_dart_hit", // 블랙 다트: 꽂히고 금이 감
  "viola_needle_spike", // 니들 스파이크: 가시 하나가 솟음
  "viola_needle_pierce", // 니들 스파이크: 상대 카드를 뚫음
  "viola_charm", // 매혹: 하트 연기가 피어오름
  "viola_bond_out", // 은연 등불 하나가 꺼짐
  "muyoung_jce_slashes", // 극검 -무영참-: 고속 다중 칼날 절단
  "muyoung_jce_sheath", // 극검 -무영참-: 납도 금속 클릭
  "muyoung_jce_shatter", // 극검 -무영참-: 공간 복귀 유리 파쇄
  "wpn_slash", // 검·단검·발톱 베기
  "wpn_heavy_slash", // 강한 베기
  "wpn_punch", // 주먹·발 타격
  "wpn_pierce", // 창·찌르기·화살
  "wpn_clash", // 금속 충돌·방어
  "wpn_fire", // 화염
  "wpn_lightning", // 전격·낙뢰
  "wpn_ice", // 얼음·유리 파쇄
  "wpn_magic", // 마법·성광·인장
  "wpn_pan", // 프라이팬 맑은 깡! 타격음
] as const;

export type FxSoundName = (typeof FX_SOUND_NAMES)[number];

/** 신규 연출(refined) 전용 얼티밋·효과 시그니처 사운드 */
export const SIG_SOUND_NAMES = [
  "sig_ora_charge", // 플래티나 임팩트: 슬로우모션 에너지 응축
  "sig_ora_barrage", // 플래티나 임팩트: 고속 연타 + 피니시 백금 폭발
  "sig_nabi_load", // N.A.B.I: 리볼버 장전 철컥
  "sig_nabi_spin", // N.A.B.I: 실린더 회전 라쳇
  "sig_nabi_fire", // N.A.B.I: 총성 + 발사 후 실린더 회전
  "sig_exit", // 임파서블 엑시트: 스포트라이트 + 카드 플러터
  "sig_ballare", // 엔드리스 발라레: 왈츠 아르페지오 + 리본
  "sig_blackout", // 블랙아웃: 암전 셔터 + 발도 참격
  "sig_lightning", // 오버 라이트닝 차지: 균열 → 벼락 → 천둥 여운
  "sig_blood_pact", // 블러디 메리 ①: 심박(두근-두근)
  "sig_blood_mary", // 블러디 메리: 심박 + 진홍 참격
  "sig_yinyang", // 음양순환극 무진: 사찰 범종 + 조화 배음
  "sig_muyoung", // 극검 -무영참-: 발도(샤링!) + 청염 검기
  "sig_night_veil", // 밤의 장막: 장막 하강 + 자정의 종
  "sig_snow_country", // 설국: 결정 동결 + 눈보라
  "sig_rakshasa", // 나찰폭염사왕: 폭염 포효 + 화룡 폭발
  "sig_moon", // 달의 권능: 달빛 하프 글리산도 + 천체 화음
  "sig_starlight", // 별빛의 아이: 별똥별 오르골 + 잔향
  "sig_meteor", // 별의 심판: 거대 푸른 메테오 강하 + 대폭발
  "sig_iomong", // 진•오몽!! 킥!!: 회오리 바람 + 경쾌한 강타 킥
  "sig_garage", // 개러지 스타일: 유압 기어 + 금속 렌치
  "sig_stance_on", // 다운 스탠스 활성: 무거운 유압 하강 잠금
  "sig_stance_off", // 다운 스탠스 해제: 공압 해방 + 상승
  "sig_climax", // 클라이막스!: 콘서트 드롭 + 삼원색 화음
  "sig_last_word", // 라스트 워드: 파츠 퍼지 → 오버드라이브 대포 폭발
  "sig_chimera", // 야나르타쉬: 암흑 인장 + 9속성 파편 폭발
  "sig_storm_slayer", // 스톰슬레이어: 쌍둥이 낙뢰 + 폭풍 참격
  "sig_yinyang_awaken", // 음양각성: 상승 범종 + 조화 각성
  "sig_wolf_hunt", // 사냥 개시: 찬 바람 하울링 + 발톱
  "sig_execution_night", // 처형의 밤: 붉은 달 종소리 + 처형 교차 참격
  "sig_lucky_days", // 럭키 데이즈: 카드 팬 셔플 + 금빛 잭팟 차임
  "sig_femme_fatale", // 팜므파탈: 벨벳 장미 하프 글리산도 + 매혹 잔향
  "sig_prophetes", // 프로페테스: 예언의 대종 + 신비로운 심층 공명
  "sig_genius", // 슈퍼 퍼펙트 지니어스: 기어 맞물림 + 민트 신스 아르페지오
  "sig_thermo", // 열역학 제2법칙: 증기 히스 + 고온·저온 공명 폭발
  "sig_infinite_flame", // 무간초열: 심연 화로 저음 + 불씨 균열 + 화염 굉음
  "sig_starlight_beam", // 스타라이트: 에너지 충전 → 거대 성광 빔 발사 + 대충격
  "sig_shooting_star", // 슈팅스타: 마법진 전개 → 곡선 광선 일제 사출 + 연속 착탄
] as const;

export type SigSoundName = (typeof SIG_SOUND_NAMES)[number];

const SETTINGS_KEY = "lumen-play-sound";
/** 처음 켰을 때의 볼륨. 음원 효과음이 커서 낮춰 둔다(사용자가 바꾸면 그 값을 저장해 쓴다). */
const DEFAULT_VOLUME = 0.3;

interface SoundSettings {
  volume: number;
  muted: boolean;
  /** iOS 무음 스위치를 켜도 효과음을 낸다 */
  ignoreSilentSwitch: boolean;
}

function loadSettings(): SoundSettings {
  try {
    const raw = JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "null") as Partial<SoundSettings> | null;
    if (raw && typeof raw === "object") {
      const volume = Number(raw.volume);
      return {
        volume: Number.isFinite(volume) ? Math.min(1, Math.max(0, volume)) : DEFAULT_VOLUME,
        muted: !!raw.muted,
        ignoreSilentSwitch: !!raw.ignoreSilentSwitch,
      };
    }
  } catch {
    /* 저장소를 못 쓰면 기본값 */
  }
  return { volume: DEFAULT_VOLUME, muted: false, ignoreSilentSwitch: false };
}

interface SoundStore extends SoundSettings {
  setVolume: (volume: number) => void;
  setMuted: (muted: boolean) => void;
  setIgnoreSilentSwitch: (on: boolean) => void;
}

export const useSound = create<SoundStore>((set, get) => {
  const save = () => {
    try {
      const { volume, muted, ignoreSilentSwitch } = get();
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({ volume, muted, ignoreSilentSwitch }));
    } catch {
      /* 무시 */
    }
  };
  return {
    ...loadSettings(),
    setVolume: (volume) => {
      set({ volume: Math.min(1, Math.max(0, volume)), muted: false });
      save();
      if (master) master.gain.value = volume;
    },
    setMuted: (muted) => {
      set({ muted });
      save();
    },
    setIgnoreSilentSwitch: (ignoreSilentSwitch) => {
      set({ ignoreSilentSwitch });
      save();
      applyAudioSession();
    },
  };
});

// ---------------------------------------------------------------------------
// 오디오 컨텍스트: 브라우저는 사용자 입력이 있기 전에는 소리를 막는다.

let context: AudioContext | null = null;
let master: GainNode | null = null;
let reverb: ConvolverNode | null = null;
let noise: AudioBuffer | null = null;
const files = new Map<string, AudioBuffer>();
let manifestLoaded = false;

function audio(): AudioContext | null {
  if (context) return context;
  const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  try {
    context = new Ctor();
  } catch {
    return null;
  }
  // 음량 → 압축기(작은 소리는 끌어올리고 큰 소리는 눌러 단단하게) → 출력.
  master = context.createGain();
  master.gain.value = useSound.getState().volume;
  const compressor = context.createDynamicsCompressor();
  compressor.threshold.value = -20;
  compressor.knee.value = 8;
  compressor.ratio.value = 5;
  compressor.attack.value = 0.002;
  compressor.release.value = 0.12;
  const makeup = context.createGain();
  makeup.gain.value = 1.6;
  // 끝단 리미터: 여러 소리가 겹쳐도 찢어지지 않게 0dB 아래로 묶는다.
  const limiter = context.createDynamicsCompressor();
  limiter.threshold.value = -3;
  limiter.knee.value = 0;
  limiter.ratio.value = 20;
  limiter.attack.value = 0.001;
  limiter.release.value = 0.08;
  master.connect(compressor);
  compressor.connect(makeup);
  makeup.connect(limiter);
  limiter.connect(context.destination);
  // 공간감용 짧은 잔향. 반짝임·금속음에만 조금 섞는다.
  reverb = context.createConvolver();
  reverb.buffer = impulse(context, 1.1, 2.8);
  const wet = context.createGain();
  wet.gain.value = 0.5;
  reverb.connect(wet);
  wet.connect(master);
  const length = Math.floor(context.sampleRate * 1.5);
  noise = context.createBuffer(1, length, context.sampleRate);
  const data = noise.getChannelData(0);
  for (let i = 0; i < length; i++) data[i] = Math.random() * 2 - 1;
  void loadManifest(context);
  return context;
}

async function loadManifest(ctx: AudioContext) {
  if (manifestLoaded) return;
  manifestLoaded = true;
  const base = `${import.meta.env.BASE_URL}sfx/`;
  let manifest: Record<string, string> = {};
  try {
    const response = await fetch(`${base}manifest.json`, { cache: "no-cache" });
    if (!response.ok) return;
    manifest = (await response.json()) as Record<string, string>;
  } catch {
    return;
  }
  await Promise.all(
    Object.entries(manifest).map(async ([name, file]) => {
      const known = (SOUND_NAMES as readonly string[]).includes(name) || (FX_SOUND_NAMES as readonly string[]).includes(name);
      if (!known || typeof file !== "string" || !file) return;
      try {
        const response = await fetch(base + file);
        if (!response.ok) return;
        files.set(name, await ctx.decodeAudioData(await response.arrayBuffer()));
      } catch {
        /* 못 읽은 파일은 합성음으로 대신한다 */
      }
    }),
  );
}

/**
 * 사용자 입력에서 오디오를 깨운다. main.tsx에서 한 번 부른다.
 *
 * - iOS WebKit은 pointerdown을 사용자 입력으로 치지 않아 touchend·click에서도 깨운다.
 * - 깨운 직후 무음 버퍼를 한 번 재생해야 소리가 나는 iOS 버전이 있다.
 * - 전화·앱 전환 뒤에는 상태가 interrupted/suspended로 바뀌므로 리스너를 떼지 않고
 *   다음 입력과 화면 복귀 때마다 다시 깨운다.
 */
export function installSoundUnlock() {
  let primed = false;
  const unlock = () => {
    const ctx = audio();
    if (!ctx) return;
    applyAudioSession();
    if (ctx.state !== "running") void ctx.resume().catch(() => undefined);
    if (!primed) {
      primed = true;
      try {
        const silent = ctx.createBufferSource();
        silent.buffer = ctx.createBuffer(1, 1, ctx.sampleRate);
        silent.connect(ctx.destination);
        silent.start(0);
      } catch {
        primed = false;
      }
    }
  };
  for (const type of ["pointerdown", "touchstart", "touchend", "mousedown", "click", "keydown"]) {
    window.addEventListener(type, unlock, { capture: true, passive: true });
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && context && context.state !== "running") void context.resume().catch(() => undefined);
  });
}

/**
 * iOS(Safari 17+, 앱 WebView): 기본값에서는 무음 스위치를 켜면 효과음도 나지 않는다.
 * '무음 모드에서도 재생'을 켜면 오디오 세션을 playback으로 바꿔 무음 스위치와 상관없이 낸다.
 * (playback은 다른 앱의 음악을 멈출 수 있어 기본값은 끄고 둔다.)
 */
type AudioSessionNavigator = Navigator & { audioSession?: { type: string } };

export function hasAudioSession(): boolean {
  return typeof navigator !== "undefined" && !!(navigator as AudioSessionNavigator).audioSession;
}

function applyAudioSession() {
  const session = (navigator as AudioSessionNavigator).audioSession;
  if (!session) return;
  const wanted = useSound.getState().ignoreSilentSwitch ? "playback" : "auto";
  try {
    if (session.type !== wanted) session.type = wanted;
  } catch {
    /* 지원하지 않는 값이면 그대로 둔다 */
  }
}

// ---------------------------------------------------------------------------
// 재생

const lastPlayed = new Map<string, number>();
/** 같은 소리가 너무 촘촘하게 겹치지 않게 한다(빠른 재생·동시 이벤트). */
const MIN_GAP_MS = 70;

/** 카드 연출 소리. 파일이 없거나 아직 못 읽었으면 조용히 넘어간다. */
export function playFxSound(name: FxSoundName, { gain = 1 }: { gain?: number } = {}) {
  if (!files.has(name)) return;
  playSound(name, { gain });
}

/** 신규 연출(refined)에서 기존 합성음을 대체하는 고품질 효과음 */
export function playSigSound(name: SigSoundName, { gain = 1 }: { gain?: number } = {}) {
  if (!isRefinedFx()) return;
  const { muted, volume } = useSound.getState();
  if (muted || volume <= 0) return;
  if (typeof document !== "undefined" && document.hidden) return;
  const ctx = audio();
  if (!ctx || !master) return;
  if (ctx.state !== "running") {
    void ctx.resume().catch(() => undefined);
    return;
  }
  const nowMs = performance.now();
  if (nowMs - (lastPlayed.get(name) ?? -Infinity) < 120) return;
  lastPlayed.set(name, nowMs);
  const out = ctx.createGain();
  out.gain.value = gain;
  out.connect(master);
  SIG_RECIPES[name](new Synth(ctx, out, reverb!, noise!));
}

export function playSound(name: SoundName | FxSoundName, { gain = 1 }: { gain?: number } = {}) {
  const { muted, volume } = useSound.getState();
  if (muted || volume <= 0) return;
  if (typeof document !== "undefined" && document.hidden) return;
  const ctx = audio();
  if (!ctx || !master) return;
  if (ctx.state !== "running") {
    // 앱 전환·전화 뒤 멈춘 상태. 다시 깨워 보고 이번 소리는 건너뛴다.
    void ctx.resume().catch(() => undefined);
    return;
  }
  const nowMs = performance.now();
  if (nowMs - (lastPlayed.get(name) ?? -Infinity) < MIN_GAP_MS) return;
  lastPlayed.set(name, nowMs);
  const out = ctx.createGain();
  out.gain.value = gain;
  out.connect(master);
  const refined = isRefinedFx();
  const refinedRecipe = refined ? REFINED_RECIPES[name as SoundName] : undefined;
  const file = files.get(name);
  // refined 모드에서는 effect.mp3 대신 은은한 시그니처 호환 사운드를 쓰고,
  // MP3가 없는 모든 전투 합성음을 REFINED_RECIPES로 업그레이드한다.
  if (file && !(refined && name === "effect")) {
    const source = ctx.createBufferSource();
    source.buffer = file;
    source.connect(out);
    source.start();
    return;
  }
  if (refinedRecipe) {
    refinedRecipe(new Synth(ctx, out, reverb!, noise!));
    return;
  }
  const recipe = RECIPES[name as SoundName];
  if (recipe) recipe(new Synth(ctx, out, reverb!, noise!));
}


// ---------------------------------------------------------------------------
// 합성음
//
// 시원하게 들리도록 소리마다 세 겹을 쌓는다.
//   1) 아주 짧은 고음 잡음(어택): 귀에 걸리는 첫소리
//   2) 음정이 뚝 떨어지는 사인파(킥): 묵직한 몸통
//   3) 필터를 훑는 잡음이나 화음(꼬리): 쉭·쨍 하는 잔상
// 반짝임·금속음은 잔향(wet)을 섞어 공간감을 준다.

/** 지수 감쇠 잡음으로 만든 잔향 임펄스 */
function impulse(ctx: AudioContext, seconds: number, decay: number): AudioBuffer {
  const length = Math.floor(ctx.sampleRate * seconds);
  const buffer = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let channel = 0; channel < 2; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / length, decay);
  }
  return buffer;
}

type Wave = OscillatorType;

interface Shape {
  at?: number;
  attack?: number;
  decay?: number;
  level?: number;
  /** 잔향으로 보내는 양(0~1) */
  wet?: number;
  /** 좌우 위치(-1~1) */
  pan?: number;
}

class Synth {
  readonly t: number;
  constructor(
    readonly ctx: AudioContext,
    readonly out: AudioNode,
    readonly reverb: AudioNode,
    readonly noiseBuffer: AudioBuffer,
  ) {
    this.t = ctx.currentTime + 0.005;
  }

  /** 음 하나: 주파수가 from→to로 미끄러지고 attack 뒤 decay로 사라진다. */
  tone(wave: Wave, from: number, to: number, shape: Shape = {}) {
    const { at = 0, attack = 0.004, decay = 0.2 } = shape;
    const start = this.t + at;
    const osc = this.ctx.createOscillator();
    osc.type = wave;
    osc.frequency.setValueAtTime(from, start);
    if (to !== from) osc.frequency.exponentialRampToValueAtTime(Math.max(1, to), start + attack + decay * 0.7);
    osc.connect(this.envelope(start, { level: 0.3, ...shape, attack, decay }));
    osc.start(start);
    osc.stop(start + attack + decay + 0.05);
  }

  /** 잡음: 필터로 깎아 쉭, 탁, 쾅 같은 질감을 만든다. */
  noise(filter: BiquadFilterType, from: number, to: number, shape: Shape & { q?: number } = {}) {
    const { at = 0, attack = 0.002, decay = 0.15, q = 1 } = shape;
    const start = this.t + at;
    const source = this.ctx.createBufferSource();
    source.buffer = this.noiseBuffer;
    const biquad = this.ctx.createBiquadFilter();
    biquad.type = filter;
    biquad.Q.value = q;
    biquad.frequency.setValueAtTime(from, start);
    if (to !== from) biquad.frequency.exponentialRampToValueAtTime(Math.max(1, to), start + attack + decay);
    source.connect(biquad);
    biquad.connect(this.envelope(start, { level: 0.3, ...shape, attack, decay }));
    source.start(start, Math.random() * 0.5);
    source.stop(start + attack + decay + 0.05);
  }

  /** 묵직한 몸통: 높은 음에서 낮은 음으로 빠르게 떨어지는 사인파 */
  kick(from: number, to: number, shape: Shape = {}) {
    this.tone("sine", from, to, { decay: 0.22, level: 0.8, ...shape });
  }

  /** 첫소리 딱 */
  snap(shape: Shape = {}) {
    this.noise("highpass", 3500, 3500, { decay: 0.025, level: 0.5, ...shape });
  }

  /** 쉭: 필터가 from→to로 훑는다 */
  swoosh(from: number, to: number, shape: Shape & { q?: number } = {}) {
    this.noise("bandpass", from, to, { attack: 0.03, decay: 0.16, level: 0.45, q: 1.6, ...shape });
  }

  /** 맑은 종소리: 기음과 배음 */
  bell(freq: number, shape: Shape = {}) {
    this.tone("sine", freq, freq, { decay: 0.5, level: 0.16, wet: 0.5, ...shape });
    this.tone("sine", freq * 2.01, freq * 2.01, { decay: 0.25, level: 0.06, wet: 0.5, ...shape });
  }

  /** 쨍: 어긋난 배음을 겹친 금속음 */
  metal(freq: number, shape: Shape = {}) {
    [1, 1.47, 2.09, 2.76, 3.52].forEach((ratio, i) =>
      this.tone("triangle", freq * ratio, freq * ratio * 0.995, {
        decay: 0.55 - i * 0.07,
        level: 0.11 - i * 0.015,
        wet: 0.6,
        ...shape,
      }),
    );
  }

  /** FM 합성: 종·검날·공명음처럼 풍부한 배음 질감 */
  fm(carrier: number, modFreq: number, modDepth: number, shape: Shape & { to?: number; wave?: Wave } = {}) {
    const { at = 0, attack = 0.004, decay = 0.35, level = 0.22, to = carrier, wave = "sine" } = shape;
    const start = this.t + at;
    const c = this.ctx.createOscillator();
    const m = this.ctx.createOscillator();
    const mg = this.ctx.createGain();
    c.type = wave;
    m.type = "sine";
    c.frequency.setValueAtTime(carrier, start);
    if (to !== carrier) c.frequency.exponentialRampToValueAtTime(Math.max(1, to), start + attack + decay * 0.8);
    m.frequency.setValueAtTime(modFreq, start);
    mg.gain.setValueAtTime(Math.max(0.01, modDepth), start);
    mg.gain.exponentialRampToValueAtTime(0.01, start + attack + decay * 0.72);
    m.connect(mg);
    mg.connect(c.frequency);
    c.connect(this.envelope(start, { ...shape, attack, decay, level }));
    c.start(start);
    m.start(start);
    const stop = start + attack + decay + 0.06;
    c.stop(stop);
    m.stop(stop);
  }

  /** 묵직한 서브 베이스 충격 */
  sub(from: number, to: number, shape: Shape = {}) {
    this.tone("sine", from, to, { attack: 0.003, decay: 0.38, level: 0.72, ...shape });
    this.tone("triangle", from * 1.45, to * 1.25, { attack: 0.002, decay: 0.14, level: 0.24, ...shape });
  }

  /** 따뜻한 패드 화음(필터를 거쳐 거친 톱니파를 부드럽게 다듬는다) */
  pad(freqs: number[], shape: Shape & { cutoff?: number } = {}) {
    const { at = 0, attack = 0.08, decay = 0.65, level = 0.06, cutoff = 1800 } = shape;
    const start = this.t + at;
    const filter = this.ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(cutoff, start);
    filter.frequency.exponentialRampToValueAtTime(Math.max(260, cutoff * 0.38), start + attack + decay);
    filter.connect(this.envelope(start, { ...shape, attack, decay, level: 1 }));
    freqs.forEach((f, idx) => {
      const osc = this.ctx.createOscillator();
      osc.type = idx % 2 === 0 ? "triangle" : "sine";
      osc.frequency.setValueAtTime(f, start);
      const g = this.ctx.createGain();
      g.gain.value = level;
      osc.connect(g);
      g.connect(filter);
      osc.start(start);
      osc.stop(start + attack + decay + 0.08);
    });
  }

  /** 날카로운 타격 균열 */
  crack(shape: Shape = {}) {
    this.noise("bandpass", 2400, 900, { attack: 0.001, decay: 0.045, q: 1.1, level: 0.52, ...shape });
    this.noise("highpass", 4200, 2600, { attack: 0.001, decay: 0.025, level: 0.32, ...shape });
  }

  /** 매끄러운 공기 가르기 */
  wind(from: number, to: number, shape: Shape & { q?: number } = {}) {
    this.noise("bandpass", from, to, { attack: 0.06, decay: 0.24, q: 1.2, level: 0.34, wet: 0.28, ...shape });
  }

  private envelope(start: number, { attack = 0.004, decay = 0.2, level = 0.3, wet = 0, pan = 0 }: Shape): GainNode {
    const gain = this.ctx.createGain();
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(level, start + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + attack + decay);
    let node: AudioNode = gain;
    if (pan && this.ctx.createStereoPanner) {
      const panner = this.ctx.createStereoPanner();
      panner.pan.value = pan;
      gain.connect(panner);
      node = panner;
    }
    node.connect(this.out);
    if (wet > 0) {
      const send = this.ctx.createGain();
      send.gain.value = wet;
      node.connect(send);
      send.connect(this.reverb);
    }
    return gain;
  }
}

const RECIPES: Record<SoundName, (s: Synth) => void> = {
  card_move: (s) => {
    s.swoosh(6000, 1800, { attack: 0.01, decay: 0.09, level: 0.4, q: 0.9 });
    s.snap({ at: 0.07, decay: 0.015, level: 0.25 });
  },
  card_ready: (s) => {
    s.swoosh(2500, 7000, { attack: 0.04, decay: 0.04, level: 0.3 });
    s.snap({ at: 0.07, level: 0.6 });
    s.noise("lowpass", 3000, 500, { at: 0.07, decay: 0.07, level: 0.6 });
    s.kick(220, 70, { at: 0.07, decay: 0.12, level: 0.6 });
  },
  card_reveal: (s) => {
    s.swoosh(1200, 8000, { attack: 0.08, decay: 0.08, level: 0.45 });
    s.snap({ at: 0.11, level: 0.4 });
    s.bell(1047, { at: 0.11, level: 0.14 });
    s.bell(1568, { at: 0.11, level: 0.1 });
  },
  rush: (s) => {
    s.swoosh(700, 6500, { attack: 0.12, decay: 0.08, level: 0.5 });
    s.noise("bandpass", 900, 2600, { attack: 0.1, decay: 0.06, level: 0.25, q: 1.2 });
  },
  hit: (s) => {
    s.snap({ level: 0.8 });
    s.kick(200, 42, { decay: 0.3, level: 1 });
    s.noise("lowpass", 7000, 400, { decay: 0.2, level: 0.75 });
    s.noise("bandpass", 1600, 900, { decay: 0.08, level: 0.5, q: 2 });
  },
  counter: (s) => {
    s.swoosh(900, 5000, { attack: 0.05, decay: 0.03, level: 0.4 });
    s.snap({ at: 0.06, level: 0.9 });
    s.kick(260, 35, { at: 0.06, decay: 0.45, level: 1 });
    s.noise("lowpass", 9000, 250, { at: 0.06, decay: 0.35, level: 0.85, wet: 0.3 });
    s.tone("sawtooth", 160, 45, { at: 0.06, decay: 0.3, level: 0.2 });
    s.kick(150, 40, { at: 0.2, decay: 0.25, level: 0.7 });
    s.noise("lowpass", 4000, 300, { at: 0.2, decay: 0.15, level: 0.45 });
  },
  guard: (s) => {
    s.snap({ level: 0.7 });
    s.kick(180, 90, { decay: 0.1, level: 0.5 });
    s.metal(820, { level: 0.12 });
    s.noise("bandpass", 4200, 3000, { decay: 0.12, level: 0.35, q: 3 });
  },
  dodge: (s) => {
    s.swoosh(500, 7000, { attack: 0.05, decay: 0.12, level: 0.6, pan: -0.5 });
    s.swoosh(1200, 9000, { at: 0.07, attack: 0.03, decay: 0.12, level: 0.35, pan: 0.6 });
  },
  clash: (s) => {
    s.snap({ level: 0.9 });
    s.kick(160, 60, { decay: 0.15, level: 0.6 });
    s.metal(1150, { level: 0.13 });
    s.metal(1630, { at: 0.02, level: 0.09 });
    s.noise("highpass", 6000, 3500, { decay: 0.3, level: 0.35, wet: 0.4 });
  },
  grab: (s) => {
    s.swoosh(3000, 700, { attack: 0.02, decay: 0.1, level: 0.4 });
    s.snap({ at: 0.1, level: 0.5 });
    s.kick(170, 60, { at: 0.1, decay: 0.2, level: 0.8 });
    s.noise("lowpass", 1500, 300, { at: 0.1, decay: 0.15, level: 0.5 });
  },
  damage: (s) => {
    s.snap({ level: 0.5 });
    s.kick(150, 45, { decay: 0.25, level: 0.85 });
    s.noise("lowpass", 2500, 250, { decay: 0.15, level: 0.45 });
  },
  heal: (s) => {
    s.swoosh(800, 4000, { attack: 0.1, decay: 0.2, level: 0.2 });
    [784, 988, 1175, 1568].forEach((f, i) => s.bell(f, { at: i * 0.06, level: 0.14 }));
  },
  fp_up: (s) => {
    s.tone("square", 988, 988, { decay: 0.06, level: 0.09 });
    s.tone("square", 1319, 1319, { at: 0.06, decay: 0.16, level: 0.09, wet: 0.25 });
  },
  fp_down: (s) => {
    s.tone("square", 1175, 1175, { decay: 0.06, level: 0.08 });
    s.tone("square", 784, 740, { at: 0.06, decay: 0.16, level: 0.08 });
  },
  effect: (s) => {
    s.swoosh(600, 9000, { attack: 0.12, decay: 0.15, level: 0.35, wet: 0.3 });
    [1047, 1319, 1568, 2093].forEach((f, i) => s.bell(f, { at: 0.05 + i * 0.045, level: 0.12 }));
    s.noise("highpass", 8000, 12000, { at: 0.05, attack: 0.05, decay: 0.35, level: 0.12, wet: 0.5 });
  },
  passive: (s) => {
    s.bell(1568, { level: 0.14 });
    s.bell(2349, { at: 0.07, level: 0.12 });
  },
  shield: (s) => {
    s.snap({ level: 0.4 });
    s.tone("sine", 330, 300, { decay: 0.45, level: 0.3, wet: 0.3 });
    s.tone("triangle", 660, 640, { decay: 0.4, level: 0.12, wet: 0.4 });
    s.noise("highpass", 5000, 9000, { attack: 0.03, decay: 0.3, level: 0.12, wet: 0.5 });
  },
  combo: (s) => {
    s.swoosh(300, 6000, { attack: 0.14, decay: 0.05, level: 0.5 });
    s.snap({ at: 0.15, level: 0.7 });
    s.kick(200, 50, { at: 0.15, decay: 0.25, level: 0.9 });
    [523, 659, 784, 1047].forEach((f) => s.tone("sawtooth", f, f, { at: 0.15, decay: 0.3, level: 0.05, wet: 0.3 }));
  },
  catch: (s) => {
    s.noise("highpass", 6000, 6000, { decay: 0.03, level: 0.8 });
    s.swoosh(7000, 900, { at: 0.02, attack: 0.01, decay: 0.12, level: 0.5 });
    s.tone("square", 1568, 523, { at: 0.02, decay: 0.15, level: 0.08 });
    s.kick(180, 60, { at: 0.03, decay: 0.15, level: 0.6 });
  },
  break: (s) => {
    s.snap({ level: 0.9 });
    s.kick(140, 50, { decay: 0.18, level: 0.6 });
    s.noise("highpass", 3000, 1200, { decay: 0.3, level: 0.55, wet: 0.3 });
    for (let i = 0; i < 6; i++) {
      const f = 2500 + Math.random() * 3500;
      s.tone("triangle", f, f, { at: 0.02 + i * 0.025, decay: 0.12, level: 0.06, wet: 0.5, pan: Math.random() * 1.4 - 0.7 });
    }
  },
  shuffle: (s) => {
    for (let i = 0; i < 8; i++) {
      s.noise("bandpass", 4500, 2000, { at: i * 0.035, decay: 0.03, level: 0.25, q: 1, pan: i % 2 ? 0.4 : -0.4 });
    }
    s.snap({ at: 0.3, level: 0.4 });
  },
  phase: (s) => {
    s.swoosh(400, 3000, { attack: 0.08, decay: 0.15, level: 0.2 });
    s.bell(784, { at: 0.06, level: 0.16 });
  },
  turn: (s) => {
    s.kick(120, 50, { decay: 0.35, level: 0.7 });
    s.swoosh(300, 5000, { attack: 0.12, decay: 0.2, level: 0.3 });
    [392, 587, 784].forEach((f, i) => s.bell(f, { at: 0.04 + i * 0.07, level: 0.15, decay: 0.8 }));
  },
  prompt: (s) => {
    s.bell(1175, { level: 0.16, decay: 0.2 });
    s.bell(1760, { at: 0.08, level: 0.15, decay: 0.3 });
  },
  tick: (s) => {
    s.tone("square", 1400, 1400, { decay: 0.035, level: 0.08 });
    s.snap({ decay: 0.01, level: 0.15 });
  },
  win: (s) => {
    s.kick(160, 50, { decay: 0.3, level: 0.7 });
    [523, 659, 784, 1047].forEach((f, i) =>
      s.tone("square", f, f, { at: i * 0.1, decay: i === 3 ? 0.9 : 0.2, level: 0.08, wet: 0.35 }),
    );
    [1047, 1319, 1568].forEach((f) => s.bell(f, { at: 0.3, decay: 1.1, level: 0.12 }));
  },
  lose: (s) => {
    [392, 349, 311, 262].forEach((f, i) =>
      s.tone("triangle", f, f * 0.97, { at: i * 0.2, decay: i === 3 ? 1 : 0.35, level: 0.2, wet: 0.35 }),
    );
    s.kick(90, 40, { at: 0.6, decay: 0.5, level: 0.5 });
  },
  ui: (s) => {
    s.snap({ decay: 0.012, level: 0.25 });
    s.tone("sine", 900, 600, { decay: 0.05, level: 0.12 });
  },
};

/**
 * 신규 연출(refined) 전용 전투·효과 합성음.
 * 거친 8비트 사각파·톱니파를 걷어내고 FM 배음·서브 베이스·필터링된 공기 질감으로 다듬었다.
 */
const REFINED_RECIPES: Partial<Record<SoundName, (s: Synth) => void>> = {
  rush: (s) => {
    s.wind(380, 3200, { attack: 0.1, decay: 0.14, level: 0.34, q: 1.4, pan: -0.25 });
    s.wind(620, 4400, { at: 0.02, attack: 0.09, decay: 0.12, level: 0.2, q: 1.8, pan: 0.25 });
  },
  hit: (s) => {
    s.crack({ level: 0.62 });
    s.sub(168, 44, { decay: 0.24, level: 0.82 });
    s.noise("lowpass", 2800, 260, { decay: 0.18, level: 0.48, wet: 0.18 });
  },
  counter: (s) => {
    s.wind(520, 4200, { attack: 0.04, decay: 0.06, level: 0.28 });
    s.crack({ at: 0.045, level: 0.78 });
    s.sub(210, 34, { at: 0.045, decay: 0.46, level: 0.92 });
    s.fm(420, 630, 520, { at: 0.045, decay: 0.36, level: 0.14, wet: 0.42 });
    s.noise("lowpass", 5200, 200, { at: 0.05, decay: 0.32, level: 0.56, wet: 0.32 });
    s.sub(130, 38, { at: 0.17, decay: 0.28, level: 0.5 });
  },
  guard: (s) => {
    s.crack({ decay: 0.03, level: 0.42 });
    s.sub(185, 82, { decay: 0.14, level: 0.54 });
    s.fm(580, 1180, 320, { decay: 0.26, level: 0.16, wet: 0.45 });
    s.noise("bandpass", 2200, 1200, { decay: 0.14, q: 2.2, level: 0.28, wet: 0.25 });
  },
  dodge: (s) => {
    s.wind(480, 3600, { attack: 0.035, decay: 0.16, level: 0.4, q: 1.5, pan: -0.55 });
    s.wind(900, 5200, { at: 0.06, attack: 0.03, decay: 0.14, level: 0.24, q: 1.9, pan: 0.55 });
  },
  clash: (s) => {
    s.crack({ level: 0.68 });
    s.sub(150, 56, { decay: 0.16, level: 0.56 });
    s.fm(1320, 2190, 920, { decay: 0.44, level: 0.16, wet: 0.58, pan: -0.25 });
    s.fm(1760, 2940, 740, { at: 0.015, decay: 0.38, level: 0.12, wet: 0.58, pan: 0.25 });
    s.noise("bandpass", 5600, 2600, { decay: 0.22, q: 2.0, level: 0.24, wet: 0.38 });
  },
  grab: (s) => {
    s.wind(2400, 520, { attack: 0.015, decay: 0.11, level: 0.3 });
    s.crack({ at: 0.09, decay: 0.03, level: 0.48 });
    s.sub(160, 52, { at: 0.09, decay: 0.22, level: 0.68 });
    s.noise("lowpass", 1100, 240, { at: 0.09, decay: 0.14, level: 0.38 });
  },
  damage: (s) => {
    s.sub(128, 38, { decay: 0.26, level: 0.72 });
    s.noise("lowpass", 1600, 220, { decay: 0.16, level: 0.38 });
  },
  effect: (s) => {
    s.wind(700, 4800, { attack: 0.06, decay: 0.18, level: 0.16, wet: 0.35 });
    s.fm(784, 1568, 120, { at: 0.02, decay: 0.42, level: 0.085, wet: 0.55, pan: -0.18 });
    s.fm(1175, 2350, 90, { at: 0.07, decay: 0.46, level: 0.08, wet: 0.58, pan: 0.18 });
  },
  passive: (s) => {
    s.fm(988, 1976, 85, { decay: 0.4, level: 0.1, wet: 0.52 });
    s.fm(1480, 2960, 70, { at: 0.05, decay: 0.48, level: 0.085, wet: 0.55 });
  },
  shield: (s) => {
    s.crack({ decay: 0.025, level: 0.3 });
    s.pad([330, 495, 659], { attack: 0.02, decay: 0.48, level: 0.085, cutoff: 1900, wet: 0.48 });
    s.fm(990, 1980, 240, { decay: 0.34, level: 0.09, wet: 0.56 });
  },
  combo: (s) => {
    s.wind(380, 4200, { attack: 0.11, decay: 0.08, level: 0.3 });
    s.sub(190, 52, { at: 0.11, decay: 0.28, level: 0.72 });
    s.pad([392, 587, 784, 988], { at: 0.11, attack: 0.02, decay: 0.44, level: 0.075, cutoff: 2600, wet: 0.42 });
  },
  catch: (s) => {
    s.crack({ decay: 0.02, level: 0.52 });
    s.fm(920, 1840, 420, { at: 0.015, decay: 0.16, to: 1480, level: 0.13, wet: 0.35 });
    s.sub(175, 58, { at: 0.02, decay: 0.18, level: 0.52 });
  },
  break: (s) => {
    s.crack({ level: 0.64 });
    s.sub(132, 42, { decay: 0.22, level: 0.58 });
    s.noise("bandpass", 3400, 1100, { decay: 0.26, q: 0.9, level: 0.38, wet: 0.36 });
    [2100, 2740, 3420, 4180, 4860].forEach((f, i) =>
      s.fm(f, f * 1.41, f * 0.4, {
        at: 0.02 + i * 0.026,
        decay: 0.24,
        level: 0.055,
        wet: 0.58,
        pan: (i - 2) * 0.32,
      }),
    );
  },
  phase: (s) => {
    s.wind(480, 2400, { attack: 0.07, decay: 0.18, level: 0.15, wet: 0.35 });
    s.fm(659, 1318, 60, { at: 0.04, decay: 0.42, level: 0.085, wet: 0.5 });
  },
  turn: (s) => {
    s.sub(116, 46, { decay: 0.36, level: 0.55 });
    s.pad([294, 440, 587], { at: 0.03, attack: 0.05, decay: 0.72, level: 0.07, cutoff: 1700, wet: 0.52 });
    s.fm(880, 1760, 110, { at: 0.06, decay: 0.68, level: 0.08, wet: 0.56 });
  },
  win: (s) => {
    s.sub(146, 52, { decay: 0.36, level: 0.58 });
    s.pad([262, 392, 494, 587, 659], { at: 0.06, attack: 0.12, decay: 1.15, level: 0.075, cutoff: 2800, wet: 0.62 });
    [523, 659, 784, 1047].forEach((f, i) =>
      s.fm(f, f * 2, 120, { at: 0.08 + i * 0.09, decay: 0.9, level: 0.095, wet: 0.6, pan: (i - 1.5) * 0.28 }),
    );
  },
  lose: (s) => {
    s.pad([220, 262, 311], { attack: 0.14, decay: 1.1, level: 0.08, cutoff: 900, wet: 0.55 });
    [392, 349, 311, 262].forEach((f, i) =>
      s.tone("triangle", f, f * 0.975, { at: i * 0.2, attack: 0.03, decay: i === 3 ? 0.95 : 0.36, level: 0.14, wet: 0.45 }),
    );
    s.sub(88, 36, { at: 0.56, decay: 0.55, level: 0.46 });
  },
};

/** 카드별 얼티밋 시그니처 사운드 */
const SIG_RECIPES: Record<SigSoundName, (s: Synth) => void> = {
  // 플래티나 임팩트: 슬로우모션 타임다운 + 백금 에너지 응축
  sig_ora_charge: (s) => {
    s.sub(140, 34, { attack: 0.02, decay: 0.52, level: 0.72 });
    s.tone("sine", 240, 1180, { attack: 0.28, decay: 0.18, level: 0.18, wet: 0.52 });
    s.wind(220, 4800, { attack: 0.32, decay: 0.12, q: 2.0, level: 0.36, wet: 0.4 });
    s.fm(587, 1174, 240, { at: 0.14, attack: 0.22, decay: 0.22, to: 1174, level: 0.12, wet: 0.56 });
  },
  // 플래티나 임팩트: 초대형 단일 정권 폭발
  sig_ora_barrage: (s) => {
    s.crack({ decay: 0.065, level: 0.95 });
    s.sub(240, 26, { decay: 0.72, level: 1.0 });
    s.noise("lowpass", 8200, 160, { decay: 0.62, level: 0.78, wet: 0.54 });
    s.fm(740, 1480, 560, { at: 0.01, decay: 0.68, level: 0.16, wet: 0.68 });
    s.wind(4200, 620, { at: 0.04, attack: 0.02, decay: 0.48, q: 1.1, level: 0.36, wet: 0.52 });
  },
  // N.A.B.I: 장전 철컥
  sig_nabi_load: (s) => {
    s.fm(1850, 2920, 680, { decay: 0.06, level: 0.18, wet: 0.25 });
    s.crack({ at: 0.01, decay: 0.018, level: 0.32 });
    [0.14, 0.21, 0.29, 0.38, 0.48].forEach((at, i) => {
      s.fm(2200 - i * 80, 3800, 500, { at, decay: 0.032, level: 0.11, wet: 0.18 });
      s.noise("highpass", 4500, 3800, { at, decay: 0.012, level: 0.18 });
    });
    s.sub(160, 90, { at: 0.58, decay: 0.08, level: 0.42 });
    s.fm(1420, 2400, 720, { at: 0.58, decay: 0.09, level: 0.2, wet: 0.3 });
  },
  sig_nabi_spin: (s) => {
    [0, 0.06, 0.125, 0.2, 0.29, 0.4].forEach((at, i) => {
      s.fm(2100 + i * 35, 3900, 480, { at, decay: 0.028, level: 0.12, wet: 0.16 });
      s.noise("highpass", 4800, 3600, { at, decay: 0.011, level: 0.2 });
    });
    s.fm(1350, 2240, 680, { at: 0.5, decay: 0.09, level: 0.18, wet: 0.28 });
  },
  // N.A.B.I: 묵직한 리볼버 발포 + 격발 후 실린더 회전·래치 락
  sig_nabi_fire: (s) => {
    s.crack({ decay: 0.055, level: 0.92 });
    s.sub(240, 34, { decay: 0.38, level: 0.95 });
    s.noise("lowpass", 6800, 190, { decay: 0.42, level: 0.72, wet: 0.48 });
    s.noise("bandpass", 1200, 480, { at: 0.04, decay: 0.36, q: 1.2, level: 0.34, wet: 0.56 });
    // 발사 직후 한 칸(+60°) 회전하며 다음 탄환이 위로 맞물리는 찰칵-철컥 소리
    s.fm(2180, 3980, 480, { at: 0.44, decay: 0.036, level: 0.14, wet: 0.18 });
    s.noise("highpass", 4600, 3800, { at: 0.44, decay: 0.015, level: 0.22 });
    s.fm(1380, 2320, 740, { at: 0.68, decay: 0.09, level: 0.22, wet: 0.28 });
    s.sub(150, 86, { at: 0.68, decay: 0.07, level: 0.38 });
  },
  // 임파서블 엑시트: 스포트라이트 + 카드 플러터
  sig_exit: (s) => {
    s.crack({ decay: 0.022, level: 0.36 });
    s.pad([523, 659, 784, 988], { at: 0.03, attack: 0.05, decay: 0.68, level: 0.065, cutoff: 2600, wet: 0.55 });
    [0.08, 0.14, 0.2, 0.26, 0.32].forEach((at, i) => {
      s.noise("bandpass", 3600, 2200, { at, decay: 0.028, q: 1.2, level: 0.2, pan: (i % 2 ? 1 : -1) * 0.5 });
    });
  },
  // 엔드리스 발라레: 왈츠 아르페지오
  sig_ballare: (s) => {
    s.wind(520, 2600, { attack: 0.08, decay: 0.42, level: 0.2, wet: 0.5 });
    [523, 659, 784, 988, 1175, 1319].forEach((f, i) => {
      s.fm(f, f * 2, 75, { at: i * 0.075, decay: 0.72, level: 0.09, wet: 0.65, pan: (i - 2.5) * 0.22 });
    });
  },
  // 블랙아웃: 셔터 암전 + 날카로운 발도 참격
  sig_blackout: (s) => {
    s.sub(110, 30, { decay: 0.52, level: 0.85 });
    s.noise("lowpass", 900, 120, { decay: 0.38, level: 0.44, wet: 0.35 });
    s.fm(2400, 3960, 1100, { at: 0.32, decay: 0.28, to: 1680, level: 0.14, wet: 0.46 });
    s.wind(5200, 1100, { at: 0.34, attack: 0.01, decay: 0.18, q: 1.6, level: 0.34, wet: 0.32 });
  },
  // 오버 라이트닝 차지: 균열 → 벼락 작렬 → 멀리 굴러가는 천둥
  sig_lightning: (s) => {
    s.crack({ decay: 0.04, level: 0.78 });
    s.noise("highpass", 3200, 1800, { decay: 0.09, level: 0.45, wet: 0.3 });
    s.sub(190, 28, { at: 0.02, decay: 0.68, level: 0.96 });
    s.noise("lowpass", 8200, 160, { at: 0.02, decay: 0.85, level: 0.72, wet: 0.62 });
    s.noise("lowpass", 950, 110, { at: 0.18, attack: 0.12, decay: 0.95, level: 0.52, wet: 0.65 });
  },
  // 블러디 메리 ①: 이중 심박(두근-두근)
  sig_blood_pact: (s) => {
    s.sub(92, 34, { attack: 0.012, decay: 0.18, level: 0.88 });
    s.sub(74, 30, { at: 0.18, attack: 0.01, decay: 0.22, level: 0.76 });
    s.pad([147, 155, 220], { attack: 0.08, decay: 0.62, level: 0.06, cutoff: 760, wet: 0.48 });
  },
  // 블러디 메리: 심박 + 진홍 참격 + 어두운 여운
  sig_blood_mary: (s) => {
    s.sub(94, 32, { attack: 0.01, decay: 0.22, level: 0.86 });
    s.sub(78, 28, { at: 0.22, attack: 0.01, decay: 0.28, level: 0.78 });
    s.crack({ at: 0.06, decay: 0.04, level: 0.56 });
    s.wind(2800, 620, { at: 0.06, attack: 0.01, decay: 0.22, level: 0.36, wet: 0.42 });
    s.fm(294, 311, 220, { at: 0.1, decay: 0.72, level: 0.09, wet: 0.62 });
  },
  // 음양순환극 무진: 사찰 범종 + 조화 싱잉볼
  sig_yinyang: (s) => {
    s.sub(110, 108, { attack: 0.01, decay: 1.05, level: 0.48, wet: 0.65 });
    s.fm(220, 440, 290, { attack: 0.008, decay: 1.15, level: 0.18, wet: 0.72 });
    s.fm(440, 660, 140, { at: 0.08, attack: 0.04, decay: 0.96, level: 0.1, wet: 0.72, pan: -0.25 });
    s.fm(659, 988, 90, { at: 0.16, attack: 0.05, decay: 0.92, level: 0.085, wet: 0.72, pan: 0.25 });
  },
  // 극검 -무영참-: 다중 공간 절단 → 유리 균열 정지 → 납도 "철컥"(0.88s) → 복귀 대파쇄(1.06s)
  sig_muyoung: (s) => {
    // 1) 10연 고속 공간 절단 (0.06~0.51s)
    [0.06, 0.11, 0.16, 0.21, 0.26, 0.31, 0.36, 0.41, 0.46, 0.51].forEach((at, i) => {
      const f = 2200 + (i % 4) * 320;
      s.fm(f, f * 1.62, 780, { at, decay: 0.11, to: f * 0.72, level: 0.085, wet: 0.36, pan: (i % 2 ? 1 : -1) * 0.58 });
      s.wind(5800, 1400, { at, attack: 0.008, decay: 0.1, q: 1.8, level: 0.22, wet: 0.28, pan: (i % 2 ? 1 : -1) * 0.52 });
    });
    // 2) 유리 균열 삐걱임 (0.50s)
    s.fm(3400, 4950, 920, { at: 0.5, decay: 0.24, level: 0.065, wet: 0.52 });
    // 3) 납도 "철컥!" (0.88s)
    s.crack({ at: 0.88, decay: 0.025, level: 0.62 });
    s.fm(3280, 5240, 1100, { at: 0.88, decay: 0.12, level: 0.14, wet: 0.4 });
    // 4) 일순 복귀 + 유리 파쇄 대충격 (1.06s)
    s.crack({ at: 1.06, decay: 0.07, level: 0.94 });
    s.sub(220, 28, { at: 1.06, decay: 0.64, level: 0.98 });
    s.noise("highpass", 4200, 1800, { at: 1.06, decay: 0.46, level: 0.54, wet: 0.52 });
    [2640, 3520, 4400, 5280].forEach((f, i) => {
      s.fm(f, f * 1.47, 260, { at: 1.07 + i * 0.025, decay: 0.38, level: 0.06, wet: 0.62, pan: (i - 1.5) * 0.45 });
    });
  },
  // 밤의 장막: 무거운 장막 하강 + 까마귀 날갯짓 + 자정의 종
  sig_night_veil: (s) => {
    s.wind(1400, 260, { attack: 0.12, decay: 0.65, q: 0.9, level: 0.34, wet: 0.55 });
    s.pad([165, 247, 294], { attack: 0.14, decay: 1.05, level: 0.08, cutoff: 820, wet: 0.65 });
    s.fm(330, 660, 180, { at: 0.28, attack: 0.01, decay: 1.0, level: 0.13, wet: 0.72 });
  },
  // 설국: 얼음 결정 동결 + 맑은 눈보라
  sig_snow_country: (s) => {
    s.wind(1800, 4800, { attack: 0.18, decay: 0.85, q: 2.2, level: 0.24, wet: 0.65, pan: -0.3 });
    s.wind(3200, 1200, { at: 0.12, attack: 0.2, decay: 0.9, q: 1.8, level: 0.22, wet: 0.65, pan: 0.3 });
    [1319, 1760, 2093, 2637, 3136].forEach((f, i) => {
      s.fm(f, f * 2.41, f * 0.22, { at: 0.04 + i * 0.06, decay: 0.62, level: 0.065, wet: 0.72, pan: (i - 2) * 0.3 });
    });
  },
  // 나찰폭염사왕: 폭발 굉음 + 화염 포효
  sig_rakshasa: (s) => {
    s.crack({ decay: 0.05, level: 0.72 });
    s.sub(160, 26, { decay: 0.68, level: 0.98 });
    s.noise("lowpass", 3600, 180, { attack: 0.02, decay: 0.78, level: 0.76, wet: 0.45 });
    s.noise("bandpass", 520, 1800, { at: 0.08, attack: 0.08, decay: 0.56, q: 1.1, level: 0.38, wet: 0.42 });
    s.fm(180, 270, 320, { at: 0.04, decay: 0.52, to: 92, level: 0.16, wet: 0.38 });
  },
  // 달의 권능: 천체 하프 글리산도 + 은빛 월광 화음
  sig_moon: (s) => {
    [523, 659, 784, 988, 1175, 1568].forEach((f, i) => {
      s.fm(f, f * 2, 65, { at: i * 0.055, decay: 0.85, level: 0.075, wet: 0.74, pan: (i - 2.5) * 0.22 });
    });
    s.pad([262, 392, 494, 740], { at: 0.12, attack: 0.14, decay: 1.05, level: 0.07, cutoff: 2100, wet: 0.72 });
    s.sub(131, 65, { at: 0.28, decay: 0.48, level: 0.45 });
  },
  // 별빛의 아이: 맑은 별똥별 종소리
  sig_starlight: (s) => {
    [1047, 1319, 1568, 2093, 2637].forEach((f, i) => {
      s.fm(f, f * 2, 80, { at: i * 0.05, decay: 0.68, level: 0.07, wet: 0.72, pan: (i - 2) * 0.25 });
    });
    s.wind(2400, 6200, { attack: 0.04, decay: 0.3, q: 2.0, level: 0.12, wet: 0.5 });
  },
  // 별의 심판: 카드 위에서 거대하게 응축·성장 → 고속 사출 → 푸른 대충격
  sig_meteor: (s) => {
    s.tone("sine", 260, 1080, { attack: 0.42, decay: 0.16, level: 0.14, wet: 0.56 });
    s.wind(420, 4200, { attack: 0.38, decay: 0.2, q: 1.8, level: 0.24, wet: 0.42 });
    s.wind(3800, 420, { at: 0.54, attack: 0.05, decay: 0.34, q: 1.6, level: 0.42, wet: 0.4 });
    s.crack({ at: 0.88, decay: 0.08, level: 0.96 });
    s.sub(220, 24, { at: 0.88, decay: 0.86, level: 1.0 });
    s.noise("lowpass", 7800, 150, { at: 0.88, decay: 0.8, level: 0.78, wet: 0.62 });
    [1047, 1568, 2093].forEach((f, i) => s.fm(f, f * 1.5, 180, { at: 0.92 + i * 0.05, decay: 0.72, level: 0.08, wet: 0.68 }));
  },
  // 진•오몽!! 킥!!: 경쾌한 돌풍 + 묵직한 드롭킥 타격
  sig_iomong: (s) => {
    s.wind(520, 4600, { attack: 0.08, decay: 0.16, q: 1.5, level: 0.36, wet: 0.35 });
    s.crack({ at: 0.16, decay: 0.045, level: 0.86 });
    s.sub(210, 42, { at: 0.16, decay: 0.38, level: 0.92 });
    s.fm(988, 1976, 220, { at: 0.2, decay: 0.32, level: 0.1, wet: 0.48 });
  },
  // 개러지 스타일: 금속 렌치 & 기어 맞물림
  sig_garage: (s) => {
    s.fm(1280, 2140, 620, { decay: 0.12, level: 0.18, wet: 0.32 });
    s.crack({ at: 0.08, decay: 0.025, level: 0.45 });
    s.sub(140, 52, { at: 0.08, decay: 0.24, level: 0.62 });
    s.wind(2200, 900, { at: 0.14, attack: 0.04, decay: 0.26, q: 1.6, level: 0.22 });
  },
  // 다운 스탠스 활성: 무거운 유압 하강 잠금
  sig_stance_on: (s) => {
    s.wind(2600, 420, { attack: 0.02, decay: 0.22, q: 1.8, level: 0.34, wet: 0.2 });
    s.sub(150, 38, { at: 0.14, decay: 0.34, level: 0.84 });
    s.fm(620, 1240, 340, { at: 0.14, decay: 0.18, level: 0.14, wet: 0.32 });
    s.crack({ at: 0.14, decay: 0.03, level: 0.56 });
  },
  // 다운 스탠스 해제: 공압 벤트 방출 + 가벼운 상승 잠금 해제
  sig_stance_off: (s) => {
    s.wind(900, 4200, { attack: 0.03, decay: 0.28, q: 1.9, level: 0.3, wet: 0.32 });
    s.fm(880, 1760, 240, { at: 0.06, decay: 0.26, to: 1320, level: 0.12, wet: 0.42 });
    s.tone("sine", 340, 680, { at: 0.06, decay: 0.22, level: 0.14, wet: 0.35 });
  },
  // 클라이막스!: 콘서트 베이스 드롭 + 삼원색 파워 화음
  sig_climax: (s) => {
    s.sub(190, 36, { decay: 0.48, level: 0.92 });
    s.crack({ decay: 0.04, level: 0.72 });
    s.pad([262, 330, 392, 494, 587], { at: 0.02, attack: 0.03, decay: 0.82, level: 0.08, cutoff: 3200, wet: 0.56 });
    s.noise("highpass", 5200, 3400, { at: 0.02, decay: 0.54, level: 0.28, wet: 0.52 });
  },
  // 라스트 워드: 장갑 퍼지 → 충전 와인 → 오버드라이브 대포 폭발
  sig_last_word: (s) => {
    s.fm(1800, 3100, 820, { decay: 0.12, level: 0.16, wet: 0.3 });
    s.tone("sine", 260, 1480, { at: 0.06, attack: 0.22, decay: 0.14, level: 0.16, wet: 0.38 });
    s.crack({ at: 0.32, decay: 0.09, level: 0.98 });
    s.sub(230, 22, { at: 0.32, decay: 0.88, level: 1.0 });
    s.noise("lowpass", 8400, 140, { at: 0.32, decay: 0.82, level: 0.82, wet: 0.58 });
    s.fm(520, 1040, 480, { at: 0.34, decay: 0.62, level: 0.14, wet: 0.6 });
  },
  // 야나르타쉬: 암흑 공명 → 9속성 파편 대폭발
  sig_chimera: (s) => {
    s.pad([147, 220, 277, 349], { attack: 0.06, decay: 0.65, level: 0.08, cutoff: 1400, wet: 0.58 });
    s.crack({ at: 0.12, decay: 0.06, level: 0.88 });
    s.sub(195, 28, { at: 0.12, decay: 0.76, level: 0.96 });
    s.noise("lowpass", 6200, 170, { at: 0.12, decay: 0.68, level: 0.68, wet: 0.54 });
    [1320, 1980, 2640].forEach((f, i) => s.fm(f, f * 1.41, 320, { at: 0.16 + i * 0.04, decay: 0.42, level: 0.07, wet: 0.6, pan: (i - 1) * 0.4 }));
  },
  // 스톰슬레이어: 쌍둥이 낙뢰 → 뇌광 참격
  sig_storm_slayer: (s) => {
    s.crack({ decay: 0.05, level: 0.84 });
    s.sub(190, 28, { decay: 0.66, level: 0.96 });
    s.noise("lowpass", 8200, 160, { decay: 0.76, level: 0.72, wet: 0.6 });
    s.fm(2560, 4200, 1200, { at: 0.14, decay: 0.34, to: 1620, level: 0.16, wet: 0.5 });
    s.wind(5800, 900, { at: 0.16, attack: 0.015, decay: 0.28, q: 1.5, level: 0.38, wet: 0.4 });
  },
  // 음양각성: 상승 범종 공명 + 조화 개방
  sig_yinyang_awaken: (s) => {
    s.sub(120, 118, { attack: 0.015, decay: 1.15, level: 0.52, wet: 0.68 });
    s.fm(220, 440, 320, { attack: 0.01, decay: 1.18, to: 330, level: 0.19, wet: 0.74 });
    s.fm(494, 740, 160, { at: 0.1, attack: 0.04, decay: 0.96, level: 0.11, wet: 0.74, pan: -0.25 });
    s.fm(740, 1110, 120, { at: 0.18, attack: 0.04, decay: 0.96, level: 0.1, wet: 0.74, pan: 0.25 });
  },
  // 사냥 개시: 찬 하울링 바람 + 날카로운 발톱
  sig_wolf_hunt: (s) => {
    s.wind(420, 1380, { attack: 0.16, decay: 0.56, q: 4.5, level: 0.34, wet: 0.58 });
    s.tone("sine", 392, 587, { at: 0.08, attack: 0.14, decay: 0.46, level: 0.11, wet: 0.62 });
    s.crack({ at: 0.32, decay: 0.035, level: 0.62 });
    s.wind(4400, 920, { at: 0.32, attack: 0.01, decay: 0.18, q: 1.6, level: 0.34, wet: 0.34 });
  },
  // 처형의 밤: 붉은 달 종소리 + 교차 처형 참격 + 심박 울림
  sig_execution_night: (s) => {
    s.sub(96, 30, { attack: 0.015, decay: 0.62, level: 0.9 });
    s.fm(262, 311, 240, { attack: 0.01, decay: 1.05, level: 0.16, wet: 0.72 });
    s.crack({ at: 0.22, decay: 0.045, level: 0.74 });
    s.wind(5200, 880, { at: 0.22, attack: 0.01, decay: 0.24, q: 1.5, level: 0.4, wet: 0.4 });
    s.crack({ at: 0.34, decay: 0.045, level: 0.74 });
    s.sub(110, 32, { at: 0.34, decay: 0.58, level: 0.85 });
  },
  // 럭키 데이즈: 카드 팬 연속 셔플 + 금빛 잭팟 화음
  sig_lucky_days: (s) => {
    [0, 0.05, 0.1, 0.15, 0.2].forEach((at, i) => {
      s.noise("bandpass", 3400 + i * 280, 2000, { at, decay: 0.032, q: 1.3, level: 0.24, pan: (i - 2) * 0.26 });
    });
    [784, 988, 1175, 1568, 1976].forEach((f, i) => {
      s.fm(f, f * 2, 72, { at: 0.18 + i * 0.048, decay: 0.66, level: 0.085, wet: 0.66, pan: (i - 2) * 0.2 });
    });
    s.pad([523, 659, 784, 1047], { at: 0.18, attack: 0.04, decay: 0.74, level: 0.06, cutoff: 3000, wet: 0.58 });
  },
  // 팜므파탈: 벨벳 장미 하프 글리산도 + 매혹적인 어두운 여운
  sig_femme_fatale: (s) => {
    s.pad([220, 262, 330, 415], { attack: 0.1, decay: 1.08, level: 0.075, cutoff: 1750, wet: 0.72 });
    [440, 523, 659, 831, 1047, 1319].forEach((f, i) => {
      s.fm(f, f * 2.01, 56, { at: 0.04 + i * 0.07, decay: 0.88, level: 0.072, wet: 0.74, pan: (i - 2.5) * 0.22 });
    });
    s.wind(1800, 640, { at: 0.12, attack: 0.1, decay: 0.58, q: 1.4, level: 0.18, wet: 0.58 });
  },
  // 프로페테스: 예언의 대종 + 시계 태엽 + 신비로운 공명
  sig_prophetes: (s) => {
    s.sub(116, 84, { attack: 0.015, decay: 1.12, level: 0.58, wet: 0.66 });
    s.fm(233, 349, 260, { attack: 0.01, decay: 1.18, level: 0.17, wet: 0.74 });
    [0.06, 0.2, 0.34].forEach((at, i) => {
      s.fm(1860 - i * 180, 3720, 420, { at, decay: 0.055, level: 0.09, pan: (i - 1) * 0.3 });
    });
    s.pad([233, 277, 349, 466], { at: 0.14, attack: 0.12, decay: 0.96, level: 0.065, cutoff: 1450, wet: 0.68 });
  },
  // 슈퍼 퍼펙트 지니어스: 정밀 기어 맞물림 + 민트 신스 아르페지오
  sig_genius: (s) => {
    s.fm(1420, 2380, 560, { decay: 0.09, level: 0.15, wet: 0.28 });
    s.crack({ at: 0.07, decay: 0.024, level: 0.44 });
    s.fm(1760, 2940, 480, { at: 0.1, decay: 0.1, level: 0.14, wet: 0.32 });
    [587, 880, 1175, 1480, 1760].forEach((f, i) => {
      s.fm(f, f * 1.5, 95, { at: 0.14 + i * 0.045, decay: 0.44, level: 0.085, wet: 0.52, pan: (i - 2) * 0.22 });
    });
    s.sub(165, 62, { at: 0.14, decay: 0.26, level: 0.56 });
  },
  // 열역학 제2법칙: 증기 히스 + 고온→저온 압력 공명
  sig_thermo: (s) => {
    s.wind(4600, 1200, { attack: 0.04, decay: 0.52, q: 1.5, level: 0.38, wet: 0.46, pan: -0.35 });
    s.wind(980, 5200, { at: 0.08, attack: 0.06, decay: 0.56, q: 2.0, level: 0.3, wet: 0.56, pan: 0.35 });
    s.crack({ at: 0.24, decay: 0.055, level: 0.78 });
    s.sub(185, 34, { at: 0.24, decay: 0.62, level: 0.92 });
    s.fm(1319, 3180, 340, { at: 0.28, decay: 0.68, to: 659, level: 0.12, wet: 0.62 });
  },
  // 무간초열: 심연 화로 저음 + 불씨 균열 + 화염 굉음
  sig_infinite_flame: (s) => {
    s.sub(124, 26, { attack: 0.02, decay: 0.92, level: 0.96, wet: 0.46 });
    s.noise("lowpass", 2400, 140, { attack: 0.04, decay: 0.96, level: 0.72, wet: 0.54 });
    s.noise("bandpass", 420, 1500, { at: 0.1, attack: 0.12, decay: 0.68, q: 1.1, level: 0.36, wet: 0.48 });
    [0.08, 0.16, 0.24, 0.36].forEach((at, i) => {
      s.crack({ at, decay: 0.028, level: 0.42, pan: (i % 2 ? 1 : -1) * 0.45 });
    });
    s.fm(165, 248, 280, { at: 0.06, decay: 0.88, to: 98, level: 0.15, wet: 0.58 });
  },
  // 스타라이트: 충전 와인(0~0.24s) → 거대 성광 빔 발사(0.24s) → 충격 폭발(0.36s)
  sig_starlight_beam: (s) => {
    s.tone("sine", 360, 1320, { attack: 0.2, decay: 0.08, level: 0.14, wet: 0.52 });
    s.wind(900, 4600, { attack: 0.18, decay: 0.14, q: 1.8, level: 0.26, wet: 0.42 });
    s.wind(5200, 680, { at: 0.24, attack: 0.02, decay: 0.44, q: 1.3, level: 0.42, wet: 0.48 });
    s.crack({ at: 0.36, decay: 0.07, level: 0.88 });
    s.sub(210, 32, { at: 0.36, decay: 0.62, level: 0.96 });
    s.noise("lowpass", 7600, 200, { at: 0.36, decay: 0.56, level: 0.66, wet: 0.58 });
    [1047, 1568, 2093].forEach((f, i) => {
      s.fm(f, f * 1.5, 110, { at: 0.38 + i * 0.04, decay: 0.54, level: 0.075, wet: 0.66 });
    });
  },
  // 슈팅스타: 마법진 전개(0~0.18s) → 곡선 빔 일제 발사(0.18~0.42s) → 집중 착탄(0.56s)
  sig_shooting_star: (s) => {
    [0, 0.04, 0.08].forEach((at, i) => {
      s.fm(1175 + i * 260, (1175 + i * 260) * 2, 85, { at, decay: 0.28, level: 0.065, wet: 0.6, pan: (i - 1) * 0.45 });
    });
    [0.18, 0.22, 0.26, 0.3, 0.34, 0.38].forEach((at, i) => {
      s.wind(3800, 1200, { at, attack: 0.01, decay: 0.14, q: 1.9, level: 0.18, wet: 0.4, pan: (i % 2 ? 1 : -1) * 0.55 });
    });
    s.crack({ at: 0.54, decay: 0.045, level: 0.72 });
    s.sub(185, 38, { at: 0.56, decay: 0.44, level: 0.84 });
    [1319, 1760, 2093].forEach((f, i) => {
      s.fm(f, f * 2, 90, { at: 0.56 + i * 0.035, decay: 0.42, level: 0.07, wet: 0.62 });
    });
  },
};
