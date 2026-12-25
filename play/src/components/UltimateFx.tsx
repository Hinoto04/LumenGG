import { motion } from "motion/react";
import { useEffect, useState, type CSSProperties } from "react";
import { bodyRect, cardRectAnywhere, effectUrl } from "../anim/boardFx";
import type { CutIn } from "../anim/fx";
import { playFxSound, playSigSound, type SigSoundName } from "../sound/sfx";
import { usePlay } from "../store";

/**
 * 신규 연출 스타일(refined) 전용 얼티밋 시그니처 연출.
 * 기존 대각선 띠·반복 영문 글자·카드명 텍스트를 모두 빼고,
 * 카드 모티프와 효과·데미지를 보드 위 무대 연출로 직접 표현한다.
 */

const SIGNATURE_CODES = new Set([
  "CB01-AT-011", // 델피: 플래티나 임팩트 (슬로우모션 에너지 응축 + 백금 백화 섬광 + 연타)
  "DFR-AT-033", // 요한: N.A.B.I (6발 리볼버 러시안 룰렛: 맞힘→상대, 빗나감→자신, 발사 후 회전)
  "CB01-AT-013", // 키스: 임파서블 엑시트 (괴도 스포트라이트 쇼타임)
  "DFR-AT-020", // 비올라: 엔드리스 발라레 (끝없는 왈츠 리본)
  "CB01-AT-022", // 레브: 블랙아웃 (원형 암전 셔터 + 까마귀 마크 + 참격)
  "CB01-AT-009", // 루트: 오버 라이트닝 차지 (다중 갈래 현실감 낙뢰 + 번개 코어)
  "CB01-AT-036", // 이제벨: 블러디 메리 (심박 진홍 비네트 + 거미 마크 + 핏방울)
  "CB01-AT-025", // 타오: 음양순환극 무진 (수묵 배경 + 음양 마크 + 쌍방향 붓 원호)
  "RFS-AT-001", // 무영: 극검 -무영참- (청염 발도 + 갓까마귀 마크 + 횡참격)
  "DFR-AT-021", // 레브: 밤의 장막 (암흑 장막 하강 + 초승달 + 까마귀 마크)
  "CB04-AT-001", // 부쿠키: 설국 (설경 결정 봉인 + 눈꽃 + 부쿠키 마크)
  "CB01-AT-031", // 린: 나찰폭염사왕 (폭염 분출 + 공식 도깨비 가면 + 불씨)
  "CB03-AT-001", // 미녕이: 달의 권능 (보름달 + 은빛 월광 기둥 + 별 마크)
  "DFR-AT-027", // 리타: 별빛의 아이 (별똥별 궤도 + 공식 별빛 문장)
  "CB01-AT-028", // 리타: 별의 심판 (푸른 빛 거대 메테오 강하 + 대충격)
  "CB01-AT-001", // 이오몽: 진•오몽!! 킥!! (설풍 스피드라인 + 오목눈이 마크 + 강타)
  "DFR-AT-017", // 델피: 개러지 스타일 (유압 기어 + 공식 렌치·해머 문장)
  "DFR-AT-001", // CMYK: 클라이막스! (삼원색 콘서트 조명 + 음파 링 + CMYK 로고)
  "RFS-AT-013", // 핀프: 라스트 워드 (파츠 퍼지 + X-5 + 초대형 자폭)
  "CB02-AT-001", // 키메라: 야나르타쉬 (암흑 인장 + 9속성 파편 폭발)
  "DFR-AT-015", // 루트: 스톰슬레이어 (쌍둥이 프랙탈 낙뢰 + 뇌광 참격)
  "DFR-AT-023", // 타오: 음양각성 (음양 연꽃 각성 + 패왕포효권)
  "CB01-AT-016", // 울프: 사냥 개시 (푸른 보름달 + 늑대 마크 + 발톱)
  "DFR-AT-019", // 울프: 처형의 밤 (핏빛 보름달 + 교차 처형 발톱)
  "DFR-AT-018", // 키스: 럭키 데이즈 (황금 예고장 3장 부채 + 토끼 마크 + 스포트라이트)
  "CB01-AT-020", // 비올라: 팜므파탈 (벨벳 장미 개화 + 은연 등불 2개)
  "CB01-AT-034", // 요한: 프로페테스 (예언의 성좌 거미줄 + 진실의 눈)
  "CB01-AT-006", // 니아: 슈퍼 퍼펙트 지니어스 (민트 정밀 기어 + 고양이 마크)
  "DFR-AT-012", // 니아: 열역학 제2법칙 (열기·냉기 이중 와류 + 압력 충격파)
  "DFR-AT-030", // 린: 무간초열 (심연 화로 + 쌍둥이 불기둥 + 암흑 인장)
]);

const SIGNATURE_CUES = new Set([
  "@sig:ora_aura",
  "@sig:nabi_cylinder",
  "@sig:nabi_bang_rival",
  "@sig:nabi_bang_self",
  "@sig:spotlight_exit",
  "@sig:ballare_encore",
  "@sig:blackout_veil",
  "@sig:over_lightning",
  "@sig:blood_pact",
  "@sig:yinyang_cycle",
  "@sig:muyoung_blade",
  "@sig:night_veil",
  "@sig:frost_seal",
  "@sig:rakshasa_ember",
  "@sig:rakshasa_inferno",
  "@sig:moon_judgment",
  "@sig:starlight_orbit",
  "@sig:blue_meteor",
  "@sig:garage_shift",
  "@sig:down_stance_on",
  "@sig:down_stance_off",
  "@sig:climax_encore",
  "@sig:last_word_purge",
  "@sig:chimera_flare",
  "@sig:storm_slayer",
  "@sig:yinyang_awaken",
  "@sig:wolf_hunt",
  "@sig:execution_night",
  "@sig:execution_finale",
  "@sig:lucky_days",
  "@sig:femme_fatale",
  "@sig:prophetes",
  "@sig:genius",
  "@sig:thermo",
  "@sig:infinite_flame",
  "@sig:starlight_beam",
  "@sig:shooting_star",
  "@sig:nia_gatling",
  "@sig:nia_cannon",
  "@sig:nia_rush",
  "@sig:nia_screw",
  "@sig:nia_drill",
  "@sig:nia_chop",
  "@sig:nia_rocket",
  "@sig:nia_catch",
  "@sig:nia_bounce",
  "@sig:nia_nyang",
  "@sig:nia_bomber",
  "@sig:nia_blast",
  "@sig:nia_sorry",
  "@sig:nia_burst_ray",
  "@sig:nia_fire",
  "@sig:viola_dart",
  "@sig:viola_prelude",
  "@sig:viola_fortissimo",
  "@sig:viola_adagio",
  "@sig:viola_accent",
  "@sig:viola_needles",
  "@sig:viola_prison",
  "@sig:viola_arabesque",
  "@sig:viola_shadow_cut",
  "@sig:viola_crescent",
  "@sig:viola_mirror_kick",
  "@sig:viola_divertissement",
  "@sig:viola_pirouette",
  "@sig:viola_battement",
  "@sig:viola_bad_catch",
  "@sig:viola_prep",
  "@sig:viola_nocturne",
]);

const ULTIMATE_SOUNDS: Record<string, SigSoundName> = {
  "DFR-AT-033": "sig_nabi_load",
  "CB01-AT-013": "sig_exit",
  "DFR-AT-020": "sig_ballare",
  "CB01-AT-022": "sig_blackout",
  "CB01-AT-009": "sig_lightning",
  "CB01-AT-036": "sig_blood_mary",
  "CB01-AT-025": "sig_yinyang",
  "DFR-AT-021": "sig_night_veil",
  "CB04-AT-001": "sig_snow_country",
  "CB01-AT-031": "sig_rakshasa",
  "CB03-AT-001": "sig_moon",
  "DFR-AT-027": "sig_starlight",
  "CB01-AT-028": "sig_meteor",
  "CB01-AT-001": "sig_iomong",
  "DFR-AT-017": "sig_garage",
  "DFR-AT-001": "sig_climax",
  "RFS-AT-013": "sig_last_word",
  "CB02-AT-001": "sig_chimera",
  "DFR-AT-015": "sig_storm_slayer",
  "DFR-AT-023": "sig_yinyang_awaken",
  "CB01-AT-016": "sig_wolf_hunt",
  "DFR-AT-019": "sig_execution_night",
  "DFR-AT-018": "sig_lucky_days",
  "CB01-AT-020": "sig_femme_fatale",
  "CB01-AT-034": "sig_prophetes",
  "CB01-AT-006": "sig_genius",
  "DFR-AT-012": "sig_thermo",
  "DFR-AT-030": "sig_infinite_flame",
};

const CUE_SOUNDS: Record<string, SigSoundName> = {
  "@sig:ora_aura": "sig_ora_charge",
  "@sig:nabi_cylinder": "sig_nabi_spin",
  "@sig:nabi_bang_rival": "sig_nabi_fire",
  "@sig:nabi_bang_self": "sig_nabi_fire",
  "@sig:spotlight_exit": "sig_exit",
  "@sig:ballare_encore": "sig_ballare",
  "@sig:blackout_veil": "sig_blackout",
  "@sig:over_lightning": "sig_lightning",
  "@sig:blood_pact": "sig_blood_pact",
  "@sig:yinyang_cycle": "sig_yinyang",
  "@sig:muyoung_blade": "sig_muyoung",
  "@sig:night_veil": "sig_night_veil",
  "@sig:frost_seal": "sig_snow_country",
  "@sig:rakshasa_ember": "sig_rakshasa",
  "@sig:rakshasa_inferno": "sig_rakshasa",
  "@sig:moon_judgment": "sig_moon",
  "@sig:starlight_orbit": "sig_starlight",
  "@sig:blue_meteor": "sig_meteor",
  "@sig:garage_shift": "sig_garage",
  "@sig:down_stance_on": "sig_stance_on",
  "@sig:down_stance_off": "sig_stance_off",
  "@sig:climax_encore": "sig_climax",
  "@sig:last_word_purge": "sig_last_word",
  "@sig:chimera_flare": "sig_chimera",
  "@sig:storm_slayer": "sig_storm_slayer",
  "@sig:yinyang_awaken": "sig_yinyang_awaken",
  "@sig:wolf_hunt": "sig_wolf_hunt",
  "@sig:execution_night": "sig_wolf_hunt",
  "@sig:execution_finale": "sig_execution_night",
  "@sig:lucky_days": "sig_lucky_days",
  "@sig:femme_fatale": "sig_femme_fatale",
  "@sig:prophetes": "sig_prophetes",
  "@sig:genius": "sig_genius",
  "@sig:thermo": "sig_thermo",
  "@sig:infinite_flame": "sig_infinite_flame",
  "@sig:starlight_beam": "sig_starlight_beam",
  "@sig:shooting_star": "sig_shooting_star",
};

/** N.A.B.I 실린더 잔탄 수 (히트 시 6발 장전 → 발사마다 5→4→3→2→1→0 감소) */
let nabiRounds = 6;

export function resetNabiRounds() {
  nabiRounds = 6;
}

export function peekNabiRounds(): number {
  return nabiRounds;
}

export function consumeNabiRound(): number {
  const before = nabiRounds;
  nabiRounds = Math.max(0, nabiRounds - 1);
  return before;
}

export function hasSignatureUltimate(code: string | null | undefined): boolean {
  return !!code && SIGNATURE_CODES.has(code.toUpperCase());
}

export function isSignatureCue(word: string | null | undefined): boolean {
  return !!word && SIGNATURE_CUES.has(word);
}

export function SignatureUltimate({ cutin, code }: { cutin: CutIn; code: string }) {
  const key = code.toUpperCase();
  const mine = cutin.mine;
  useEffect(() => {
    const sfx = ULTIMATE_SOUNDS[key];
    if (sfx) playSigSound(sfx);
  }, [key]);
  return (
    <motion.div
      className={`fx-sig fx-sig-${key.toLowerCase()} ${mine ? "is-mine" : "is-theirs"}`}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, transition: { duration: 0.28 } }}
      transition={{ duration: 0.1 }}
      aria-hidden
    >
      {key === "CB01-AT-011" && <PlatinumImpactScene mine={mine} />}
      {key === "DFR-AT-033" && <NabiRouletteScene />}
      {key === "CB01-AT-013" && <ImpossibleExitScene mine={mine} />}
      {key === "DFR-AT-020" && <EndlessBallareScene />}
      {key === "CB01-AT-022" && <BlackoutScene mine={mine} />}
      {key === "CB01-AT-009" && <OverLightningScene />}
      {key === "CB01-AT-036" && <BloodyMaryScene />}
      {key === "CB01-AT-025" && <YinYangMuzinScene />}
      {key === "RFS-AT-001" && <MuyoungSlashScene mine={mine} />}
      {key === "DFR-AT-021" && <NightVeilScene />}
      {key === "CB04-AT-001" && <SnowCountryScene />}
      {key === "CB01-AT-031" && <RakshasaInfernoScene />}
      {key === "CB03-AT-001" && <MoonAuthorityScene mine={mine} />}
      {key === "DFR-AT-027" && <StarlightChildScene />}
      {key === "CB01-AT-028" && <StarJudgmentScene mine={mine} />}
      {key === "CB01-AT-001" && <IomongKickScene mine={mine} />}
      {key === "DFR-AT-017" && <GarageStyleScene />}
      {key === "DFR-AT-001" && <ClimaxScene />}
      {key === "RFS-AT-013" && <LastWordScene mine={mine} />}
      {key === "CB02-AT-001" && <ChimeraScene />}
      {key === "DFR-AT-015" && <StormSlayerScene mine={mine} />}
      {key === "DFR-AT-023" && <YinYangAwakenScene />}
      {key === "CB01-AT-016" && <WolfHuntScene />}
      {key === "DFR-AT-019" && <ExecutionNightScene showMoon={hasIntimidation(cutin.side)} />}
      {key === "DFR-AT-018" && <LuckyDaysScene />}
      {key === "CB01-AT-020" && <FemmeFataleScene />}
      {key === "CB01-AT-034" && <ProphetesScene />}
      {key === "CB01-AT-006" && <GeniusScene />}
      {key === "DFR-AT-012" && <ThermoSecondLawScene />}
      {key === "DFR-AT-030" && <InfiniteFlameScene />}
    </motion.div>
  );
}

export function SignatureCue({ cutin }: { cutin: CutIn }) {
  const cue = cutin.word ?? "";
  useEffect(() => {
    const sfx = CUE_SOUNDS[cue];
    if (sfx) playSigSound(sfx);
  }, [cue]);
  return (
    <motion.div
      className={`fx-sig fx-sig-cue ${cutin.mine ? "is-mine" : "is-theirs"}`}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, transition: { duration: 0.24 } }}
      transition={{ duration: 0.08 }}
      aria-hidden
    >
      {cue === "@sig:ora_aura" && <OraAuraCue />}
      {cue === "@sig:nabi_cylinder" && <NabiCylinderCue />}
      {cue === "@sig:nabi_bang_rival" && <NabiBangCue mine={cutin.mine} toSelf={false} />}
      {cue === "@sig:nabi_bang_self" && <NabiBangCue mine={cutin.mine} toSelf={true} />}
      {cue === "@sig:spotlight_exit" && <SpotlightExitCue mine={cutin.mine} />}
      {cue === "@sig:ballare_encore" && <BallareEncoreCue />}
      {cue === "@sig:blackout_veil" && <BlackoutVeilCue />}
      {cue === "@sig:over_lightning" && <OverLightningCue />}
      {cue === "@sig:blood_pact" && <BloodPactCue />}
      {cue === "@sig:yinyang_cycle" && <YinYangCycleCue />}
      {cue === "@sig:muyoung_blade" && <MuyoungBladeCue />}
      {cue === "@sig:night_veil" && <NightVeilCue />}
      {cue === "@sig:frost_seal" && <FrostSealCue />}
      {cue === "@sig:rakshasa_ember" && <RakshasaEmberCue />}
      {cue === "@sig:rakshasa_inferno" && <RakshasaInfernoScene />}
      {cue === "@sig:moon_judgment" && <MoonJudgmentCue />}
      {cue === "@sig:starlight_orbit" && <StarlightOrbitCue />}
      {cue === "@sig:blue_meteor" && <StarJudgmentScene mine={cutin.mine} />}
      {cue === "@sig:garage_shift" && <GarageShiftCue />}
      {cue === "@sig:down_stance_on" && <DownStanceOnCue />}
      {cue === "@sig:down_stance_off" && <DownStanceOffCue />}
      {cue === "@sig:climax_encore" && <ClimaxEncoreCue />}
      {cue === "@sig:last_word_purge" && <LastWordPurgeCue />}
      {cue === "@sig:chimera_flare" && <ChimeraScene />}
      {cue === "@sig:storm_slayer" && <StormSlayerCue />}
      {cue === "@sig:yinyang_awaken" && <YinYangAwakenCue />}
      {cue === "@sig:wolf_hunt" && <WolfHuntCue />}
      {cue === "@sig:execution_night" && <ExecutionNightScene showMoon={hasIntimidation(cutin.side)} />}
      {cue === "@sig:execution_finale" && <ExecutionFinaleScene showMoon={hasIntimidation(cutin.side)} />}
      {cue === "@sig:lucky_days" && <LuckyDaysScene />}
      {cue === "@sig:femme_fatale" && <FemmeFataleScene />}
      {cue === "@sig:prophetes" && <ProphetesScene />}
      {cue === "@sig:genius" && <GeniusScene />}
      {cue === "@sig:thermo" && <ThermoSecondLawScene />}
      {cue === "@sig:infinite_flame" && <InfiniteFlameScene />}
      {cue === "@sig:starlight_beam" && <StarlightBeamCue cutin={cutin} />}
      {cue === "@sig:shooting_star" && <ShootingStarVolleyCue cutin={cutin} />}
      {cue === "@sig:nia_gatling" && <RaiRefiCue cutin={cutin} mode="gatling" />}
      {cue === "@sig:nia_cannon" && <RaiRefiCue cutin={cutin} mode="cannon" />}
      {cue === "@sig:nia_rush" && <RaiRefiCue cutin={cutin} mode="rush" />}
      {cue === "@sig:nia_screw" && <RaiRefiCue cutin={cutin} mode="screw" />}
      {cue === "@sig:nia_drill" && <RaiRefiCue cutin={cutin} mode="drill" />}
      {cue === "@sig:nia_chop" && <RaiRefiCue cutin={cutin} mode="chop" />}
      {cue === "@sig:nia_rocket" && <RaiRefiCue cutin={cutin} mode="rocket" />}
      {cue === "@sig:nia_catch" && <RaiRefiCue cutin={cutin} mode="catch" />}
      {cue === "@sig:nia_bounce" && <RaiRefiCue cutin={cutin} mode="bounce" />}
      {cue === "@sig:nia_nyang" && <RaiRefiCue cutin={cutin} mode="nyang" />}
      {cue === "@sig:nia_bomber" && <RaiRefiCue cutin={cutin} mode="bomber" />}
      {cue === "@sig:nia_blast" && <RaiRefiCue cutin={cutin} mode="blast" />}
      {cue === "@sig:nia_sorry" && <RaiRefiCue cutin={cutin} mode="sorry" />}
      {cue === "@sig:nia_burst_ray" && <RaiRefiCue cutin={cutin} mode="burst_ray" />}
      {cue === "@sig:nia_fire" && <RaiRefiCue cutin={cutin} mode="fire_rail" />}
      {cue.startsWith("@sig:viola_") && <ViolaCue cutin={cutin} mode={cue.slice(11) as ViolaMode} />}
    </motion.div>
  );
}

// ------------------------------------------------------------------ 1. 플래티나 임팩트 (백금 에너지 응축 + 단일 강타 + 백화 섬광)

function PlatinumImpactScene({ mine }: { mine: boolean }) {
  const fistUrl = effectUrl("refined/cut_fist");
  const targetY = mine ? "14%" : "86%";
  const chargeY = mine ? "74%" : "26%";
  useEffect(() => {
    playSigSound("sig_ora_charge");
    const timer = window.setTimeout(() => playSigSound("sig_ora_barrage"), 460);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="fx-sig-ora" style={{ "--ora-y": targetY, "--ora-charge-y": chargeY } as CSSProperties}>
      {/* 준비동작(0~0.48s): 침착한 백금 에너지 응축 */}
      <motion.span
        className="fx-ora-charge-dim"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.56, 0.68, 0] }}
        transition={{ duration: 0.56, times: [0, 0.34, 0.78, 1], ease: "easeOut" }}
      />
      {[0, 0.1, 0.2].map((d, i) => (
        <motion.span
          key={`charge-${i}`}
          className="fx-ora-charge-ring"
          initial={{ scale: 2.2, opacity: 0 }}
          animate={{ scale: [2.2, 0.24], opacity: [0, 0.92, 0] }}
          transition={{ delay: d, duration: 0.34, times: [0, 0.32, 1], ease: [0.4, 0, 0.9, 0.5] }}
        />
      ))}
      <motion.span
        className="fx-ora-charge-core"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.45, 0.52, 2.35], opacity: [0, 0.95, 1, 0] }}
        transition={{ duration: 0.56, times: [0, 0.45, 0.8, 1], ease: "easeOut" }}
      />
      {/* 본 공격(0.46s~): 화면 전체 백화 섬광 + 초대형 단일 정권 */}
      <motion.span
        className="fx-ora-whiteout"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.98, 0.55, 0] }}
        transition={{ delay: 0.46, duration: 0.76, times: [0, 0.1, 0.42, 1], ease: "easeOut" }}
      />
      <motion.div
        className="fx-ora-bloom"
        initial={{ scale: 0.35, opacity: 0 }}
        animate={{ scale: [0.35, 1.65, 2.2], opacity: [0, 0.96, 0] }}
        transition={{ delay: 0.46, duration: 0.88, times: [0, 0.3, 1], ease: "easeOut" }}
      />
      <motion.img
        src={fistUrl}
        alt=""
        className="fx-ora-fist is-finish"
        style={{ left: "50%", top: "var(--ora-y)" }}
        initial={{ scale: 0.45, opacity: 0, rotate: 0 }}
        animate={{ scale: [0.45, 2.05, 2.6], opacity: [0, 1, 0], rotate: 0 }}
        transition={{ delay: 0.46, duration: 0.68, times: [0, 0.22, 1], ease: [0.14, 0.9, 0.22, 1] }}
      />
      <motion.span
        className="fx-ora-ring"
        style={{ top: "var(--ora-y)" }}
        initial={{ scale: 0.12, opacity: 0 }}
        animate={{ scale: [0.12, 1.75, 2.75], opacity: [0, 0.98, 0] }}
        transition={{ delay: 0.48, duration: 0.72, times: [0, 0.2, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-ora-ring is-inner"
        style={{ top: "var(--ora-y)" }}
        initial={{ scale: 0.18, opacity: 0 }}
        animate={{ scale: [0.18, 1.28, 2.0], opacity: [0, 0.9, 0] }}
        transition={{ delay: 0.54, duration: 0.62, times: [0, 0.24, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function OraAuraCue() {
  return (
    <div className="fx-sig-ora-cue">
      <motion.span
        className="fx-ora-whiteout is-soft"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.55, 0] }}
        transition={{ duration: 0.45, times: [0, 0.24, 1] }}
      />
      <motion.div
        className="fx-ora-bloom is-vertical"
        initial={{ scaleY: 0.3, opacity: 0 }}
        animate={{ scaleY: [0.3, 1.12, 1.28], opacity: [0, 0.85, 0] }}
        transition={{ duration: 0.82, times: [0, 0.38, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-ora-ring is-cue"
        initial={{ scale: 0.35, opacity: 0 }}
        animate={{ scale: [0.35, 1.35, 1.75], opacity: [0, 0.9, 0] }}
        transition={{ duration: 0.72, times: [0, 0.32, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 2. N.A.B.I (6발 리볼버 러시안 룰렛)

function RevolverCylinder({
  size = "min(44vmin, 260px)",
  startDeg = 0,
  spinDeg = 600,
  postSpinDeg,
  duration = 0.96,
  roundsLeft = 6,
}: {
  size?: string;
  startDeg?: number;
  spinDeg?: number;
  postSpinDeg?: number;
  duration?: number;
  roundsLeft?: number;
}) {
  const chambers = [0, 60, 120, 180, 240, 300];
  const animate =
    postSpinDeg != null
      ? {
          // 0~0.22 격발 반동 → 0.22~0.40 멈춤 → 0.40~0.68 다음 탄환을 위로(+60°) → 0.68~1 고정
          rotate: [startDeg, startDeg, startDeg, postSpinDeg, postSpinDeg],
          scale: [0.92, 1.09, 0.98, 1.02, 1],
          opacity: [0, 1, 1, 1, 1],
        }
      : { rotate: spinDeg, scale: [0.72, 1.04, 1], opacity: [0, 1, 1] };
  const transition =
    postSpinDeg != null
      ? {
          rotate: { duration, times: [0, 0.22, 0.4, 0.68, 1], ease: ["linear" as const, "linear" as const, [0.18, 0.88, 0.24, 1] as [number, number, number, number], "linear" as const] },
          scale: { duration, times: [0, 0.12, 0.34, 0.68, 1], ease: "easeOut" as const },
          opacity: { duration: 0.12 },
        }
      : {
          rotate: { duration, ease: [0.08, 0.88, 0.2, 1] as [number, number, number, number] },
          scale: { duration: 0.28, ease: "easeOut" as const },
          opacity: { duration: 0.16 },
        };
  return (
    <motion.svg
      className="fx-nabi-cylinder"
      viewBox="-100 -100 200 200"
      style={{ width: size, height: size }}
      initial={{ rotate: startDeg, scale: postSpinDeg != null ? 0.92 : 0.72, opacity: 0 }}
      animate={animate}
      transition={transition}
    >
      <circle r="92" className="fx-nabi-rim" />
      <circle r="82" className="fx-nabi-body" />
      {chambers.map((deg, idx) => {
        const rad = ((deg - 90) * Math.PI) / 180;
        const cx = Math.cos(rad) * 51;
        const cy = Math.sin(rad) * 51;
        const isLive = idx < roundsLeft;
        return (
          <g key={deg}>
            <circle cx={cx} cy={cy} r="20" className={isLive ? "fx-nabi-hole is-live" : "fx-nabi-hole"} />
            {isLive && (
              <>
                <circle cx={cx} cy={cy} r="14" className="fx-nabi-bullet" />
                <circle cx={cx} cy={cy} r="5.5" className="fx-nabi-primer" />
              </>
            )}
          </g>
        );
      })}
      <circle r="14" className="fx-nabi-axis" />
      <circle r="5" className="fx-nabi-pin" />
    </motion.svg>
  );
}

function NabiRouletteScene() {
  const eyeUrl = effectUrl("refined/cut_eye");
  const [rounds] = useState(() => {
    resetNabiRounds();
    return 6;
  });
  return (
    <div className="fx-sig-nabi">
      <div className="fx-nabi-vignette" />
      <motion.img
        src={eyeUrl}
        alt=""
        className="fx-nabi-eye"
        initial={{ opacity: 0, scale: 0.85 }}
        animate={{ opacity: [0, 0.22, 0.12], scale: [0.85, 1.02, 1.06] }}
        transition={{ duration: 1.2, times: [0, 0.35, 1] }}
      />
      <div className="fx-nabi-crosshair" />
      <RevolverCylinder spinDeg={780} duration={0.92} roundsLeft={rounds} />
      <motion.span
        className="fx-nabi-hammer"
        initial={{ opacity: 0, scale: 0.6 }}
        animate={{ opacity: [0, 0, 1, 0], scale: [0.6, 0.8, 1.35, 1.8] }}
        transition={{ duration: 1.15, times: [0, 0.72, 0.8, 1] }}
      />
    </div>
  );
}

function NabiCylinderCue() {
  const [rounds] = useState(() => peekNabiRounds());
  // 다음 발사할 탄환(rounds - 1)이 위(12시)에 멈추도록 맞춘다
  const readyDeg = rounds > 0 ? (7 - rounds) * 60 : 360;
  return (
    <div className="fx-sig-nabi is-light">
      <div className="fx-nabi-crosshair" />
      <RevolverCylinder size="min(36vmin, 220px)" spinDeg={360 + readyDeg} duration={0.8} roundsLeft={rounds} />
    </div>
  );
}

function NabiBangCue({ mine, toSelf }: { mine: boolean; toSelf: boolean }) {
  // 맞힘: 상대 쪽으로 발사 / 빗나감: 자신 쪽으로 발사
  // consumeNabiRound()가 이미 1발 차감한 뒤 마운트되므로 5→4→3→2→1→0 잔탄을 그대로 표시한다.
  const shootUp = toSelf ? !mine : mine;
  const targetY = shootUp ? "22%" : "82%";
  const [rounds] = useState(() => peekNabiRounds());
  // 방금 발사한 약실(idx === rounds)을 12시(위)에 두고, 남은 탄환이 있으면 한 칸(+60°) 돌려 다음 탄환을 위로 올린다.
  const firedDeg = (6 - rounds) * 60;
  const nextDeg = rounds > 0 ? firedDeg + 60 : firedDeg;
  return (
    <div className="fx-sig-nabi-bang" style={{ "--shot-y": targetY } as CSSProperties}>
      <motion.span
        className={`fx-nabi-flash ${toSelf ? "is-self" : ""}`}
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0] }}
        transition={{ duration: 0.28, times: [0, 0.16, 1] }}
      />
      <div className="fx-nabi-bang-cyl">
        <RevolverCylinder size="min(26vmin, 160px)" startDeg={firedDeg} spinDeg={0} postSpinDeg={nextDeg} duration={1.06} roundsLeft={rounds} />
      </div>
      <motion.span
        className={`fx-nabi-barrel ${shootUp ? "is-up" : "is-down"} ${toSelf ? "is-self" : ""}`}
        initial={{ scaleY: 0, opacity: 0 }}
        animate={{ scaleY: [0, 1, 1.05], opacity: [0, 1, 0] }}
        transition={{ duration: 0.44, times: [0, 0.2, 1], ease: "easeOut" }}
      />
      <motion.span
        className={`fx-nabi-muzzle ${toSelf ? "is-self" : ""}`}
        style={{ top: "var(--shot-y)" }}
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.5, 2.3], opacity: [0, 1, 0] }}
        transition={{ delay: 0.06, duration: 0.5, times: [0, 0.24, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 3. 임파서블 엑시트 (괴도 스포트라이트 쇼타임)

const EXIT_CARDS = [
  { x: -38, y: -14, r: -28, dx: 42, dy: 10, d: 0.08, tone: "gold" },
  { x: 36, y: -22, r: 24, dx: -44, dy: 14, d: 0.12, tone: "pink" },
  { x: -42, y: 8, r: -14, dx: 48, dy: -16, d: 0.16, tone: "ivory" },
  { x: 40, y: 12, r: 34, dx: -46, dy: -14, d: 0.19, tone: "gold" },
  { x: -24, y: -32, r: -42, dx: 28, dy: 28, d: 0.22, tone: "pink" },
  { x: 26, y: 28, r: 18, dx: -30, dy: -26, d: 0.26, tone: "ivory" },
  { x: -16, y: 26, r: 32, dx: 26, dy: -28, d: 0.29, tone: "gold" },
  { x: 18, y: -30, r: -20, dx: -24, dy: 30, d: 0.32, tone: "pink" },
] as const;

function ImpossibleExitScene({ mine }: { mine: boolean }) {
  const rabbitUrl = effectUrl("refined/cut_rabbit");
  return (
    <div className={`fx-sig-exit ${mine ? "is-mine" : "is-theirs"}`}>
      <motion.div
        className="fx-exit-beam"
        initial={{ opacity: 0, scaleX: 0.25 }}
        animate={{ opacity: [0, 0.95, 0.72, 0], scaleX: [0.25, 1.04, 1, 1.1] }}
        transition={{ duration: 1.25, times: [0, 0.2, 0.7, 1], ease: "easeOut" }}
      />
      <motion.div
        className="fx-exit-spot"
        initial={{ opacity: 0, scale: 0.45 }}
        animate={{ opacity: [0, 0.9, 0.65, 0], scale: [0.45, 1, 1.05, 1.18] }}
        transition={{ duration: 1.25, times: [0, 0.22, 0.72, 1], ease: "easeOut" }}
      />
      <motion.img
        src={rabbitUrl}
        alt=""
        className="fx-exit-rabbit"
        initial={{ opacity: 0, scale: 0.55, rotate: -18 }}
        animate={{ opacity: [0, 0.95, 0.78, 0], scale: [0.55, 1.05, 1.1, 1.22], rotate: [-18, 0, 8, 16] }}
        transition={{ duration: 1.18, times: [0, 0.26, 0.65, 1], ease: "easeOut" }}
      />
      {EXIT_CARDS.map((c, i) => (
        <motion.span
          key={i}
          className={`fx-exit-card is-${c.tone}`}
          style={{ left: `calc(50% + ${c.x}vmin)`, top: `calc(50% + ${c.y}vmin)` }}
          initial={{ x: 0, y: 0, rotate: c.r, opacity: 0, scale: 0.6 }}
          animate={{ x: `${c.dx}vmin`, y: `${c.dy}vmin`, rotate: c.r + (i % 2 ? 120 : -120), opacity: [0, 0.95, 0.85, 0], scale: [0.6, 1.05, 1, 0.85] }}
          transition={{ delay: c.d, duration: 0.78, times: [0, 0.2, 0.7, 1], ease: [0.18, 0.82, 0.28, 1] }}
        />
      ))}
    </div>
  );
}

function SpotlightExitCue({ mine }: { mine: boolean }) {
  return (
    <div className={`fx-sig-exit is-cue ${mine ? "is-mine" : "is-theirs"}`}>
      <motion.div
        className="fx-exit-beam"
        initial={{ opacity: 0, scaleX: 0.2 }}
        animate={{ opacity: [0, 0.72, 0], scaleX: [0.2, 0.92, 1.05] }}
        transition={{ duration: 0.75, times: [0, 0.35, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 4. 엔드리스 발라레 (끝없는 왈츠 리본)

const BALLARE_PETALS = [
  { x: 18, y: 22, r: 24, dx: 24, dy: 42, d: 0.05 },
  { x: 78, y: 18, r: -18, dx: -20, dy: 46, d: 0.1 },
  { x: 32, y: 68, r: 42, dx: 30, dy: -36, d: 0.14 },
  { x: 72, y: 72, r: -35, dx: -28, dy: -34, d: 0.18 },
  { x: 52, y: 14, r: 12, dx: 18, dy: 52, d: 0.22 },
  { x: 12, y: 54, r: -48, dx: 34, dy: -16, d: 0.25 },
  { x: 86, y: 48, r: 30, dx: -32, dy: 20, d: 0.28 },
  { x: 46, y: 84, r: -24, dx: 22, dy: -44, d: 0.31 },
] as const;

function WaltzRibbons({ strong = false }: { strong?: boolean }) {
  return (
    <motion.svg
      className="fx-ballare-svg"
      viewBox="0 0 1000 1000"
      preserveAspectRatio="xMidYMid slice"
      initial={{ rotate: strong ? -24 : -10, scale: 0.9 }}
      animate={{ rotate: strong ? 34 : 18, scale: 1.06 }}
      transition={{ duration: strong ? 1.35 : 1.2, ease: [0.22, 0.72, 0.24, 1] }}
    >
      <motion.path
        d="M -120 680 C 120 220, 420 920, 560 460 C 700 0, 920 580, 1140 240"
        className="fx-ballare-ribbon is-gold"
        initial={{ pathLength: 0, opacity: 0 }}
        animate={{ pathLength: [0, 1, 1], opacity: [0, 0.92, 0] }}
        transition={{ duration: strong ? 1.3 : 1.15, times: [0, 0.45, 1], ease: "easeInOut" }}
      />
      <motion.path
        d="M -120 340 C 180 820, 440 140, 620 560 C 780 940, 960 280, 1140 660"
        className="fx-ballare-ribbon is-violet"
        initial={{ pathLength: 0, opacity: 0 }}
        animate={{ pathLength: [0, 1, 1], opacity: [0, 0.9, 0] }}
        transition={{ delay: 0.08, duration: strong ? 1.28 : 1.12, times: [0, 0.48, 1], ease: "easeInOut" }}
      />
      <motion.circle
        cx="500"
        cy="500"
        r={strong ? 300 : 250}
        className="fx-ballare-loop"
        initial={{ pathLength: 0, opacity: 0, rotate: -90 }}
        animate={{ pathLength: [0, 1, 1], opacity: [0, 0.65, 0], rotate: 90 }}
        transition={{ duration: strong ? 1.35 : 1.15, times: [0, 0.5, 1], ease: "easeInOut" }}
        style={{ transformOrigin: "500px 500px" }}
      />
    </motion.svg>
  );
}

function EndlessBallareScene() {
  return (
    <div className="fx-sig-ballare">
      <div className="fx-ballare-wash" />
      <WaltzRibbons />
      {BALLARE_PETALS.map((petal, i) => (
        <motion.span
          key={i}
          className="fx-ballare-petal"
          style={{ left: `${petal.x}%`, top: `${petal.y}%` }}
          initial={{ x: 0, y: 0, rotate: petal.r, opacity: 0, scale: 0.6 }}
          animate={{ x: `${petal.dx}vmin`, y: `${petal.dy}vmin`, rotate: petal.r + 180, opacity: [0, 0.92, 0], scale: [0.6, 1.1, 0.7] }}
          transition={{ delay: petal.d, duration: 0.95, times: [0, 0.3, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function BallareEncoreCue() {
  return (
    <div className="fx-sig-ballare is-encore">
      <div className="fx-ballare-wash" />
      <WaltzRibbons strong />
    </div>
  );
}

// ------------------------------------------------------------------ 5. 블랙아웃 (원형 암전 셔터 + 까마귀 마크 + 참격)

function BlackoutScene({ mine }: { mine: boolean }) {
  const ravenUrl = effectUrl("refined/cut_raven");
  return (
    <div className={`fx-sig-blackout ${mine ? "is-mine" : "is-theirs"}`}>
      <motion.div
        className="fx-blackout-shutter"
        initial={{ opacity: 0, scale: 1.45 }}
        animate={{ opacity: [0, 0.96, 0.98, 0], scale: [1.45, 0.96, 0.88, 1.35] }}
        transition={{ duration: 1.2, times: [0, 0.2, 0.68, 1], ease: [0.22, 0.8, 0.25, 1] }}
      />
      <motion.img
        src={ravenUrl}
        alt=""
        className="fx-blackout-raven"
        initial={{ opacity: 0, scale: 0.76 }}
        animate={{ opacity: [0, 0.82, 0.65, 0], scale: [0.76, 1, 1.04, 1.16] }}
        transition={{ delay: 0.14, duration: 0.85, times: [0, 0.22, 0.65, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-blackout-slash"
        style={{ top: mine ? "28%" : "72%" }}
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.15, 1.25], opacity: [0, 1, 0] }}
        transition={{ delay: 0.36, duration: 0.42, times: [0, 0.25, 1], ease: [0.16, 0.9, 0.22, 1] }}
      />
      <motion.span
        className="fx-blackout-slash is-crimson"
        style={{ top: mine ? "28%" : "72%" }}
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.18, 1.28], opacity: [0, 0.92, 0] }}
        transition={{ delay: 0.43, duration: 0.4, times: [0, 0.26, 1], ease: [0.16, 0.9, 0.22, 1] }}
      />
    </div>
  );
}

function BlackoutVeilCue() {
  return (
    <div className="fx-sig-blackout">
      <motion.div
        className="fx-blackout-veil"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.72, 0] }}
        transition={{ duration: 0.95, times: [0, 0.35, 1], ease: "easeInOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 6. 오버 라이트닝 차지 (다중 갈래 현실감 낙뢰 + 번개 코어)

type Pt = [number, number];

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function subdivideBolt(start: Pt, end: Pt, rand: () => number, disp: number, depth: number): Pt[] {
  let pts: Pt[] = [start, end];
  let stepDisp = disp;
  for (let d = 0; d < depth; d++) {
    const next: Pt[] = [pts[0]!];
    for (let i = 0; i < pts.length - 1; i++) {
      const [x1, y1] = pts[i]!;
      const [x2, y2] = pts[i + 1]!;
      const dx = x2 - x1;
      const dy = y2 - y1;
      const len = Math.hypot(dx, dy) || 1;
      // 진행 방향의 수직 법선으로 자연스럽게 흔들어 준다
      const nx = -dy / len;
      const ny = dx / len;
      const jitter = (rand() - 0.5) * 2 * stepDisp;
      next.push([x1 + dx * 0.5 + nx * jitter, y1 + dy * 0.5 + ny * jitter]);
      next.push(pts[i + 1]!);
    }
    pts = next;
    stepDisp *= 0.54;
  }
  return pts;
}

const toPath = (pts: Pt[]) =>
  pts.map(([x, y], i) => `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");

interface BoltSpec {
  main: string;
  forks: { d: string; w: number }[];
  delay: number;
  width: number;
  corona: number;
}

function buildBoltSpec(
  start: Pt,
  end: Pt,
  seed: number,
  disp: number,
  delay: number,
  width: number,
  corona: number,
  forkCount: number,
): BoltSpec {
  const rand = mulberry32(seed);
  const mainPts = subdivideBolt(start, end, rand, disp, 5);
  const forks: { d: string; w: number }[] = [];
  for (let i = 0; i < forkCount; i++) {
    const idx = Math.floor((0.12 + rand() * 0.62) * (mainPts.length - 2));
    const origin = mainPts[idx]!;
    const side = rand() > 0.5 ? 1 : -1;
    const len = 110 + rand() * 190;
    const ang = Math.PI * 0.5 + side * (0.38 + rand() * 0.55);
    const tip: Pt = [origin[0] + Math.cos(ang) * len, origin[1] + Math.sin(ang) * len];
    const forkPts = subdivideBolt(origin, tip, rand, disp * 0.42, 4);
    forks.push({ d: toPath(forkPts), w: width * (0.36 + rand() * 0.2) });
    // 주 가지에서 뻗는 가는 잔가지
    if (rand() > 0.35 && forkPts.length > 6) {
      const subOrigin = forkPts[Math.floor(forkPts.length * (0.32 + rand() * 0.34))]!;
      const subAng = ang + (rand() > 0.5 ? 1 : -1) * (0.42 + rand() * 0.38);
      const subLen = len * (0.42 + rand() * 0.25);
      const subTip: Pt = [subOrigin[0] + Math.cos(subAng) * subLen, subOrigin[1] + Math.sin(subAng) * subLen];
      forks.push({ d: toPath(subdivideBolt(subOrigin, subTip, rand, disp * 0.22, 3)), w: width * 0.22 });
    }
  }
  return { main: toPath(mainPts), forks, delay, width, corona };
}

const LIGHTNING_BOLTS: BoltSpec[] = [
  // 좌측 선행 낙뢰
  buildBoltSpec([215, -20], [268, 760], 1031, 68, 0.04, 5.2, 20, 4),
  // 우측 보조 낙뢰
  buildBoltSpec([790, -20], [742, 710], 2089, 64, 0.13, 4.8, 18, 4),
  // 중앙 주 낙뢰 (화면 상단→하단 강타)
  buildBoltSpec([516, -20], [500, 1020], 4099, 88, 0.22, 8.6, 30, 7),
];

function LightningSvg({ strong = true }: { strong?: boolean }) {
  const bolts = strong ? LIGHTNING_BOLTS : [LIGHTNING_BOLTS[2]!];
  return (
    <svg className="fx-lightning-svg" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice">
      {bolts.map((b, i) => {
        const isMain = !strong || i === 2;
        const delay = strong ? b.delay : 0;
        const opacityTrack = isMain ? [0, 1, 0.14, 0.96, 0.2, 0.65, 0] : [0, 0.9, 0.1, 0.72, 0];
        const timesTrack = isMain ? [0, 0.1, 0.22, 0.34, 0.52, 0.68, 1] : [0, 0.14, 0.3, 0.5, 1];
        const dur = isMain ? 0.62 : 0.46;
        return (
          <g key={i}>
            {/* 외곽 청색 코로나 */}
            <motion.path
              d={b.main}
              className="fx-lightning-corona"
              style={{ strokeWidth: strong ? b.corona : b.corona * 0.78 }}
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1], opacity: opacityTrack }}
              transition={{
                pathLength: { delay, duration: 0.08, ease: "linear" },
                opacity: { delay, duration: dur, times: timesTrack, ease: "easeOut" },
              }}
            />
            {/* 갈래 가지들 */}
            {b.forks.map((f, j) => (
              <g key={j}>
                <motion.path
                  d={f.d}
                  className="fx-lightning-fork-glow"
                  style={{ strokeWidth: f.w * 2.9 }}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: opacityTrack.map((v) => v * 0.62) }}
                  transition={{ delay: delay + 0.025, duration: dur * 0.86, times: timesTrack, ease: "easeOut" }}
                />
                <motion.path
                  d={f.d}
                  className="fx-lightning-fork"
                  style={{ strokeWidth: f.w }}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: opacityTrack }}
                  transition={{ delay: delay + 0.025, duration: dur * 0.86, times: timesTrack, ease: "easeOut" }}
                />
              </g>
            ))}
            {/* 전기 청색 중간층 */}
            <motion.path
              d={b.main}
              className="fx-lightning-mid"
              style={{ strokeWidth: strong ? b.width : b.width * 0.78 }}
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1], opacity: opacityTrack }}
              transition={{
                pathLength: { delay, duration: 0.075, ease: "linear" },
                opacity: { delay, duration: dur, times: timesTrack, ease: "easeOut" },
              }}
            />
            {/* 백열 코어 */}
            <motion.path
              d={b.main}
              className="fx-lightning-hot"
              style={{ strokeWidth: strong ? b.width * 0.36 : b.width * 0.3 }}
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1], opacity: opacityTrack }}
              transition={{
                pathLength: { delay, duration: 0.07, ease: "linear" },
                opacity: { delay, duration: dur, times: timesTrack, ease: "easeOut" },
              }}
            />
          </g>
        );
      })}
    </svg>
  );
}

function OverLightningScene() {
  const rootUrl = effectUrl("refined/cut_root");
  return (
    <div className="fx-sig-lightning">
      <motion.div
        className="fx-lightning-sky"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.86, 0.38, 0.74, 0] }}
        transition={{ duration: 1.15, times: [0, 0.14, 0.28, 0.44, 1] }}
      />
      <motion.span
        className="fx-lightning-flash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.94, 0.22, 0.86, 0] }}
        transition={{ delay: 0.21, duration: 0.46, times: [0, 0.1, 0.26, 0.42, 1] }}
      />
      <LightningSvg strong />
      <motion.span
        className="fx-lightning-impact"
        initial={{ scale: 0.25, opacity: 0 }}
        animate={{ scale: [0.25, 1.35, 1.9], opacity: [0, 1, 0] }}
        transition={{ delay: 0.23, duration: 0.48, times: [0, 0.18, 1], ease: "easeOut" }}
      />
      <motion.img
        src={rootUrl}
        alt=""
        className="fx-lightning-mark"
        initial={{ opacity: 0, scale: 0.65 }}
        animate={{ opacity: [0, 0.9, 0.48, 0], scale: [0.65, 1.05, 1.12, 1.24] }}
        transition={{ delay: 0.24, duration: 0.88, times: [0, 0.2, 0.62, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-lightning-ring"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.4, 2.05], opacity: [0, 0.92, 0] }}
        transition={{ delay: 0.24, duration: 0.66, times: [0, 0.24, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function OverLightningCue() {
  return (
    <div className="fx-sig-lightning">
      <motion.span
        className="fx-lightning-flash is-soft"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.64, 0.16, 0.42, 0] }}
        transition={{ duration: 0.4, times: [0, 0.14, 0.34, 0.54, 1] }}
      />
      <LightningSvg strong={false} />
    </div>
  );
}

// ------------------------------------------------------------------ 7. 블러디 메리 (심박 진홍 비네트 + 공식 거미 마크 + 핏방울)

const BLOOD_DROPS = [
  { x: 18, y: 26, s: 1.0, dx: -10, dy: 24, d: 0.12 },
  { x: 82, y: 24, s: 1.2, dx: 12, dy: 26, d: 0.16 },
  { x: 24, y: 74, s: 0.9, dx: -12, dy: -22, d: 0.2 },
  { x: 76, y: 76, s: 1.1, dx: 14, dy: -20, d: 0.24 },
  { x: 42, y: 18, s: 0.8, dx: -6, dy: 28, d: 0.26 },
  { x: 60, y: 84, s: 0.95, dx: 8, dy: -26, d: 0.3 },
  { x: 14, y: 52, s: 0.85, dx: 16, dy: 8, d: 0.34 },
  { x: 86, y: 48, s: 1.05, dx: -16, dy: -8, d: 0.38 },
] as const;

function BloodyMaryScene() {
  const spiderUrl = effectUrl("refined/cut_spider");
  return (
    <div className="fx-sig-blood">
      {/* 이중 심박(두근-두근)으로 조여오는 진홍 비네트 */}
      <motion.div
        className="fx-blood-vignette"
        initial={{ opacity: 0, scale: 1.08 }}
        animate={{ opacity: [0, 0.95, 0.62, 1, 0.72, 0], scale: [1.08, 0.96, 1.02, 0.94, 1, 1.06] }}
        transition={{ duration: 1.22, times: [0, 0.14, 0.28, 0.44, 0.7, 1], ease: "easeInOut" }}
      />
      <motion.div
        className="fx-blood-pulse"
        initial={{ scale: 0.45, opacity: 0 }}
        animate={{ scale: [0.45, 1.08, 0.92, 1.38, 1.72], opacity: [0, 0.85, 0.36, 0.92, 0] }}
        transition={{ duration: 1.16, times: [0, 0.18, 0.34, 0.5, 1], ease: "easeOut" }}
      />
      <svg className="fx-blood-web" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice">
        {[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => {
          const rad = (deg * Math.PI) / 180;
          return (
            <motion.line
              key={deg}
              x1="500"
              y1="500"
              x2={500 + Math.cos(rad) * 560}
              y2={500 + Math.sin(rad) * 560}
              className="fx-blood-thread"
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1], opacity: [0, 0.48, 0] }}
              transition={{ delay: 0.08, duration: 0.96, times: [0, 0.32, 1], ease: "easeOut" }}
            />
          );
        })}
        {[170, 290, 420].map((r, i) => (
          <motion.circle
            key={r}
            cx="500"
            cy="500"
            r={r}
            className="fx-blood-ring-svg"
            initial={{ scale: 0.4, opacity: 0 }}
            animate={{ scale: [0.4, 1, 1.16], opacity: [0, 0.5, 0] }}
            transition={{ delay: 0.1 + i * 0.09, duration: 0.92, times: [0, 0.36, 1], ease: "easeOut" }}
            style={{ transformOrigin: "500px 500px" }}
          />
        ))}
      </svg>
      <motion.img
        src={spiderUrl}
        alt=""
        className="fx-blood-spider"
        initial={{ opacity: 0, scale: 0.7 }}
        animate={{ opacity: [0, 0.92, 0.85, 0], scale: [0.7, 1.04, 0.98, 1.18] }}
        transition={{ delay: 0.08, duration: 1.08, times: [0, 0.24, 0.62, 1], ease: "easeOut" }}
      />
      {BLOOD_DROPS.map((drop, i) => (
        <motion.span
          key={i}
          className="fx-blood-drop"
          style={{ left: `${drop.x}%`, top: `${drop.y}%`, transform: `scale(${drop.s})` }}
          initial={{ x: 0, y: 0, opacity: 0 }}
          animate={{ x: `${drop.dx}vmin`, y: `${drop.dy}vmin`, opacity: [0, 0.9, 0] }}
          transition={{ delay: drop.d, duration: 0.78, times: [0, 0.25, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function BloodPactCue() {
  return (
    <div className="fx-sig-blood is-cue">
      <motion.div
        className="fx-blood-vignette is-soft"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.85, 0.34, 0.9, 0] }}
        transition={{ duration: 0.86, times: [0, 0.16, 0.34, 0.52, 1], ease: "easeInOut" }}
      />
      <motion.div
        className="fx-blood-pulse is-cue"
        initial={{ scale: 1.25, opacity: 0 }}
        animate={{ scale: [1.25, 0.72, 1.15, 0.64], opacity: [0, 0.75, 0.35, 0] }}
        transition={{ duration: 0.84, times: [0, 0.22, 0.45, 1], ease: "easeInOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 8. 음양순환극 무진 (수묵 + 공식 음양 마크 + 쌍방향 붓 원호)

function YinYangArcs({ strong = true }: { strong?: boolean }) {
  return (
    <svg className="fx-yinyang-svg" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid meet">
      {/* 음(청색) 시계 방향 붓 원호 */}
      <motion.path
        d="M 500 170 A 330 330 0 1 1 205 655"
        className="fx-yinyang-arc is-yin"
        style={{ strokeWidth: strong ? 14 : 10, transformOrigin: "500px 500px" }}
        initial={{ pathLength: 0, opacity: 0, rotate: -40 }}
        animate={{ pathLength: [0, 1, 1], opacity: [0, 0.92, 0], rotate: 165 }}
        transition={{ duration: strong ? 1.22 : 0.95, times: [0, 0.42, 1], ease: [0.22, 0.78, 0.26, 1] }}
      />
      {/* 양(금색) 반시계 방향 붓 원호 */}
      <motion.path
        d="M 500 830 A 330 330 0 1 1 795 345"
        className="fx-yinyang-arc is-yang"
        style={{ strokeWidth: strong ? 14 : 10, transformOrigin: "500px 500px" }}
        initial={{ pathLength: 0, opacity: 0, rotate: 40 }}
        animate={{ pathLength: [0, 1, 1], opacity: [0, 0.92, 0], rotate: -165 }}
        transition={{ duration: strong ? 1.22 : 0.95, times: [0, 0.42, 1], ease: [0.22, 0.78, 0.26, 1] }}
      />
      {/* 안쪽 조화 원 */}
      <motion.circle
        cx="500"
        cy="500"
        r={strong ? 248 : 228}
        className="fx-yinyang-orbit"
        initial={{ scale: 0.68, opacity: 0 }}
        animate={{ scale: [0.68, 1.04, 1.18], opacity: [0, 0.68, 0] }}
        transition={{ delay: 0.08, duration: strong ? 1.14 : 0.88, times: [0, 0.38, 1], ease: "easeOut" }}
        style={{ transformOrigin: "500px 500px" }}
      />
    </svg>
  );
}

const YINYANG_ORBS = [
  { a: 0, tone: "yin" },
  { a: 180, tone: "yang" },
  { a: 90, tone: "yin" },
  { a: 270, tone: "yang" },
] as const;

function YinYangMuzinScene() {
  const taoUrl = effectUrl("refined/cut_tao");
  return (
    <div className="fx-sig-yinyang">
      <motion.div
        className="fx-yinyang-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.78, 0] }}
        transition={{ duration: 1.26, times: [0, 0.18, 0.72, 1] }}
      />
      <YinYangArcs strong />
      <motion.img
        src={taoUrl}
        alt=""
        className="fx-yinyang-mark"
        initial={{ opacity: 0, scale: 0.62, rotate: -90 }}
        animate={{ opacity: [0, 0.95, 0.88, 0], scale: [0.62, 1.02, 1.06, 1.18], rotate: [-90, 28, 72, 130] }}
        transition={{ duration: 1.22, times: [0, 0.24, 0.68, 1], ease: [0.22, 0.78, 0.24, 1] }}
      />
      {YINYANG_ORBS.map((orb, i) => {
        const rad = (orb.a * Math.PI) / 180;
        const dx = Math.cos(rad) * 32;
        const dy = Math.sin(rad) * 32;
        return (
          <motion.span
            key={i}
            className={`fx-yinyang-orb is-${orb.tone}`}
            initial={{ x: 0, y: 0, scale: 0.4, opacity: 0 }}
            animate={{ x: `${dx}vmin`, y: `${dy}vmin`, scale: [0.4, 1.15, 0.6], opacity: [0, 0.95, 0] }}
            transition={{ delay: 0.18 + i * 0.05, duration: 0.88, times: [0, 0.32, 1], ease: "easeOut" }}
          />
        );
      })}
    </div>
  );
}

function YinYangCycleCue() {
  const taoUrl = effectUrl("refined/cut_tao");
  return (
    <div className="fx-sig-yinyang is-cue">
      <YinYangArcs strong={false} />
      <motion.img
        src={taoUrl}
        alt=""
        className="fx-yinyang-mark is-cue"
        initial={{ opacity: 0, scale: 0.7, rotate: -45 }}
        animate={{ opacity: [0, 0.56, 0], scale: [0.7, 1.02, 1.16], rotate: [-45, 55, 110] }}
        transition={{ duration: 0.95, times: [0, 0.32, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 9. 극검 -무영참- (청염 발도 + 갓까마귀 마크 + 횡참격)

const MUYOUNG_FEATHERS = [
  { x: 18, y: 24, dx: 26, dy: 24, r: -28, d: 1.06 },
  { x: 78, y: 22, dx: -24, dy: 28, r: 34, d: 1.08 },
  { x: 26, y: 74, dx: 28, dy: -22, r: -16, d: 1.07 },
  { x: 74, y: 72, dx: -26, dy: -24, r: 42, d: 1.1 },
  { x: 48, y: 18, dx: 12, dy: 30, r: 14, d: 1.09 },
  { x: 52, y: 78, dx: -14, dy: -28, r: -36, d: 1.11 },
] as const;

/** 극검 -무영참- 공간 절단 10연 참격선 (0.06~0.58s 고속 교차 → 0.88s 납도 정지 → 1.06s 복귀 폭발) */
const MUYOUNG_SLASHES = [
  { x: 50, y: 22, rot: -12, d: 0.06, w: 4 },
  { x: 46, y: 58, rot: 32, d: 0.11, w: 3 },
  { x: 56, y: 36, rot: -46, d: 0.16, w: 5 },
  { x: 42, y: 44, rot: 14, d: 0.21, w: 3 },
  { x: 58, y: 68, rot: -26, d: 0.26, w: 4 },
  { x: 44, y: 28, rot: 54, d: 0.31, w: 3 },
  { x: 54, y: 50, rot: -62, d: 0.36, w: 4 },
  { x: 48, y: 74, rot: 8, d: 0.41, w: 3 },
  { x: 52, y: 40, rot: 38, d: 0.46, w: 5 },
  { x: 50, y: 50, rot: -6, d: 0.51, w: 6 },
] as const;

/** 깨진 유리 파편 폴리곤 (각 파편이 미세하게 어긋났다가 1.06s에 일순 복귀·파쇄된다) */
const MUYOUNG_SHARDS = [
  { pts: "0,0 320,0 260,210 0,160", ox: -14, oy: -10, rot: -1.4 },
  { pts: "320,0 640,0 590,260 260,210", ox: 12, oy: -14, rot: 1.2 },
  { pts: "640,0 1000,0 1000,240 590,260", ox: 16, oy: -8, rot: -1.1 },
  { pts: "0,160 260,210 340,510 0,460", ox: -18, oy: 6, rot: 1.5 },
  { pts: "260,210 590,260 470,560 340,510", ox: -8, oy: 12, rot: -1.8 },
  { pts: "590,260 1000,240 1000,580 470,560", ox: 18, oy: 10, rot: 1.6 },
  { pts: "0,460 340,510 290,1000 0,1000", ox: -14, oy: 16, rot: -1.3 },
  { pts: "340,510 470,560 680,1000 290,1000", ox: 8, oy: 18, rot: 1.2 },
  { pts: "470,560 1000,580 1000,1000 680,1000", ox: 16, oy: 14, rot: -1.5 },
] as const;

const MUYOUNG_WARPS = [
  { dx: -16, dy: -8, rot: -3.2, skew: -4 },
  { dx: 18, dy: -10, rot: 2.8, skew: 3.5 },
  { dx: -12, dy: 12, rot: 3.6, skew: -3 },
  { dx: 14, dy: 9, rot: -2.6, skew: 4.5 },
  { dx: 8, dy: -14, rot: 2.2, skew: -2.5 },
] as const;

function MuyoungSlashScene({ mine }: { mine: boolean }) {
  const crowUrl = effectUrl("refined/cut_muyoung");
  const slashY = mine ? "34%" : "66%";
  useEffect(() => {
    // 1) 실제 녹음된 Sonniss 음원 3단계 재생 (다중 절단 → 납도 → 유리 파쇄)
    const timers: number[] = [
      window.setTimeout(() => playFxSound("muyoung_jce_slashes"), 20),
      window.setTimeout(() => playFxSound("muyoung_jce_sheath"), 860),
      window.setTimeout(() => playFxSound("muyoung_jce_shatter"), 1040),
    ];
    // 2) 유리 파편이 어긋나 멈춘 동안(0.36~1.04s) 보드 위 실제 카드들도 미세하게 겹치고 뒤틀렸다가 1.06s에 일순 복귀
    const cards = [...document.querySelectorAll<HTMLElement>(".board .card")];
    const anims: Animation[] = cards.map((el, i) => {
      const w = MUYOUNG_WARPS[i % MUYOUNG_WARPS.length]!;
      return el.animate(
        [
          { transform: "translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1)", filter: "none", offset: 0 },
          { transform: "translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1)", filter: "none", offset: 0.2 },
          {
            transform: `translate(${w.dx}px, ${w.dy}px) rotate(${w.rot}deg) skewX(${w.skew}deg) scale(1.04)`,
            filter: "drop-shadow(-4px 0 0 rgba(88, 206, 255, 0.58)) drop-shadow(4px 0 0 rgba(255, 92, 168, 0.44))",
            offset: 0.34,
          },
          {
            transform: `translate(${w.dx * 1.12}px, ${w.dy * 1.12}px) rotate(${w.rot * 1.1}deg) skewX(${w.skew * 1.1}deg) scale(1.05)`,
            filter: "drop-shadow(-5px 0 0 rgba(88, 206, 255, 0.65)) drop-shadow(5px 0 0 rgba(255, 92, 168, 0.5))",
            offset: 0.88,
          },
          { transform: "translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1)", filter: "brightness(1.35)", offset: 0.94 },
          { transform: "translate(0px, 0px) rotate(0deg) skewX(0deg) scale(1)", filter: "none", offset: 1 },
        ],
        { duration: 1180, easing: "cubic-bezier(0.22, 0.72, 0.24, 1)", fill: "none" },
      );
    });
    return () => {
      timers.forEach((id) => window.clearTimeout(id));
      anims.forEach((a) => a.cancel());
    };
  }, []);
  return (
    <div className="fx-sig-muyoung" style={{ "--muyoung-y": slashY } as CSSProperties}>
      {/* 공간 암전 (0~1.06s 유지 → 복귀 순간 해제) */}
      <motion.div
        className="fx-muyoung-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.94, 0.96, 0.3, 0] }}
        transition={{ duration: 1.48, times: [0, 0.08, 0.72, 0.78, 1] }}
      />
      {/* 갓까마귀 문장 (공간 정지 동안 희미하게 잔존 → 1.06s에 번쩍임) */}
      <motion.img
        src={crowUrl}
        alt=""
        className="fx-muyoung-mark"
        initial={{ opacity: 0, scale: 0.76 }}
        animate={{ opacity: [0, 0.48, 0.42, 0.95, 0], scale: [0.76, 0.98, 1.02, 1.24, 1.38] }}
        transition={{ duration: 1.46, times: [0, 0.14, 0.68, 0.75, 1], ease: "easeOut" }}
      />
      {/* 유리 파편 시프트 & 균열 (0.48~1.06s 깨진 공간 정지 → 1.06s 복귀하며 파쇄) */}
      <svg className="fx-muyoung-shatter" viewBox="0 0 1000 1000" preserveAspectRatio="none">
        {MUYOUNG_SHARDS.map((shard, i) => (
          <motion.polygon
            key={`shard-${i}`}
            points={shard.pts}
            className="fx-muyoung-shard"
            style={{ transformOrigin: "500px 500px" }}
            initial={{ opacity: 0, x: 0, y: 0, rotate: 0, scale: 1 }}
            animate={{
              opacity: [0, 0, 0.85, 0.92, 0.55, 0],
              x: [0, 0, shard.ox, shard.ox * 1.15, 0, shard.ox * 3.8],
              y: [0, 0, shard.oy, shard.oy * 1.15, 0, shard.oy * 3.8],
              rotate: [0, 0, shard.rot, shard.rot * 1.2, 0, shard.rot * 4.2],
              scale: [1, 1, 1, 1, 0.98, 1.08],
            }}
            transition={{ duration: 1.48, times: [0, 0.28, 0.42, 0.68, 0.74, 1], ease: [0.22, 0.75, 0.24, 1] }}
          />
        ))}
      </svg>
      {/* 고속 10연 교차 참격선: 각도 고정 래퍼 안에 넣어 회전 없이 폭발(1.06s) 순간까지 선명하게 유지 */}
      {MUYOUNG_SLASHES.map((s, i) => {
        const endAt = 1.14;
        const dur = Math.max(0.4, endAt - s.d);
        const flashAt = Math.min(0.12, 0.05 / dur);
        const thinAt = Math.min(0.28, 0.13 / dur);
        const holdAt = Math.min(0.95, Math.max(thinAt + 0.1, (1.05 - s.d) / dur));
        return (
          <span
            key={`cut-${i}`}
            className="fx-muyoung-cut-anchor"
            style={{ left: `${s.x}%`, top: `${s.y}%`, transform: `translate(-50%, -50%) rotate(${s.rot}deg)` }}
          >
            <motion.span
              className="fx-muyoung-multicut"
              style={{ height: `${s.w}px` }}
              initial={{ scaleX: 0, scaleY: 0.2, opacity: 0 }}
              animate={{
                scaleX: [0, 1, 1, 1, 1],
                scaleY: [0.2, 2.6, 0.34, 0.32, 0.1],
                opacity: [0, 1, 0.88, 0.85, 0],
              }}
              transition={{ delay: s.d, duration: dur, times: [0, flashAt, thinAt, holdAt, 1], ease: [0.14, 0.9, 0.22, 1] }}
            />
          </span>
        );
      })}
      {/* 0.88s 납도 섬광("철컥") → 1.06s 공간 복귀 섬광(섬광 세기 설정 연동) */}
      <motion.span
        className="fx-muyoung-sheath"
        initial={{ scale: 0.12, opacity: 0 }}
        animate={{ scale: [0.12, 1.35, 0.2], opacity: [0, 0.98, 0] }}
        transition={{ delay: 0.86, duration: 0.22, times: [0, 0.36, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-muyoung-flash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.98, 0] }}
        transition={{ delay: 1.04, duration: 0.36, times: [0, 0.18, 1] }}
      />
      {/* 1.06s 공간 복귀와 함께 폭발하는 깃털 */}
      {MUYOUNG_FEATHERS.map((f, i) => (
        <motion.span
          key={i}
          className="fx-muyoung-feather"
          style={{ left: `${f.x}%`, top: `${f.y}%` }}
          initial={{ x: 0, y: 0, rotate: f.r, opacity: 0, scale: 0.6 }}
          animate={{ x: `${f.dx}vmin`, y: `${f.dy}vmin`, rotate: f.r + (i % 2 ? 120 : -120), opacity: [0, 0.95, 0], scale: [0.6, 1.16, 0.7] }}
          transition={{ delay: f.d, duration: 0.42, times: [0, 0.28, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function MuyoungBladeCue() {
  return (
    <div className="fx-sig-muyoung is-cue">
      <motion.span
        className="fx-muyoung-slash is-core"
        style={{ top: "50%" }}
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.15, 1.2], opacity: [0, 0.9, 0] }}
        transition={{ duration: 0.48, times: [0, 0.28, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 10. 밤의 장막 (암흑 장막 하강 + 초승달 + 까마귀 마크)

const NIGHT_STARS = [
  { x: 14, y: 18 },
  { x: 28, y: 32 },
  { x: 46, y: 14 },
  { x: 64, y: 26 },
  { x: 82, y: 16 },
  { x: 90, y: 38 },
  { x: 18, y: 58 },
  { x: 76, y: 62 },
] as const;

function NightVeilScene() {
  const ravenUrl = effectUrl("refined/cut_raven");
  return (
    <div className="fx-sig-nightveil">
      <motion.div
        className="fx-nightveil-curtain"
        initial={{ y: "-100%", opacity: 0.2 }}
        animate={{ y: ["-100%", "0%", "0%"], opacity: [0.2, 0.96, 0] }}
        transition={{ duration: 1.45, times: [0, 0.34, 1], ease: [0.26, 0.82, 0.28, 1] }}
      />
      {NIGHT_STARS.map((st, i) => (
        <motion.span
          key={i}
          className="fx-nightveil-star"
          style={{ left: `${st.x}%`, top: `${st.y}%` }}
          initial={{ opacity: 0, scale: 0.4 }}
          animate={{ opacity: [0, 0.95, 0.3, 0], scale: [0.4, 1.1, 0.8, 0.2] }}
          transition={{ delay: 0.14 + i * 0.05, duration: 0.95, times: [0, 0.28, 0.65, 1] }}
        />
      ))}
      <motion.svg
        className="fx-nightveil-moon"
        viewBox="0 0 200 200"
        initial={{ opacity: 0, scale: 0.72, rotate: -18 }}
        animate={{ opacity: [0, 0.85, 0.72, 0], scale: [0.72, 1.02, 1.06, 1.12], rotate: [-18, 0, 6, 12] }}
        transition={{ delay: 0.16, duration: 1.24, times: [0, 0.28, 0.7, 1], ease: "easeOut" }}
      >
        <path d="M 118 28 A 74 74 0 1 0 162 152 A 60 60 0 1 1 118 28 Z" className="fx-nightveil-crescent" />
      </motion.svg>
      <motion.img
        src={ravenUrl}
        alt=""
        className="fx-nightveil-raven"
        initial={{ opacity: 0, scale: 0.78 }}
        animate={{ opacity: [0, 0.84, 0.68, 0], scale: [0.78, 1.02, 1.06, 1.14] }}
        transition={{ delay: 0.22, duration: 1.12, times: [0, 0.25, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function NightVeilCue() {
  return (
    <div className="fx-sig-nightveil is-cue">
      <motion.div
        className="fx-nightveil-curtain is-soft"
        initial={{ y: "-80%", opacity: 0 }}
        animate={{ y: ["-80%", "0%"], opacity: [0, 0.68, 0] }}
        transition={{ duration: 0.95, times: [0, 0.38, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 11. 설국 (설경 결정 봉인 + 눈보라 + 부쿠키 마크)

const SNOW_FLAKES = [
  { x: 12, y: 10, dx: 8, dy: 68, s: 1.1, d: 0 },
  { x: 24, y: -4, dx: 12, dy: 74, s: 0.8, d: 0.08 },
  { x: 38, y: 6, dx: -6, dy: 64, s: 1.25, d: 0.04 },
  { x: 52, y: -8, dx: 10, dy: 78, s: 0.9, d: 0.14 },
  { x: 66, y: 4, dx: -8, dy: 72, s: 1.15, d: 0.06 },
  { x: 78, y: -6, dx: 14, dy: 76, s: 0.85, d: 0.12 },
  { x: 90, y: 8, dx: -10, dy: 66, s: 1.05, d: 0.18 },
] as const;

function FrostCrystalSvg() {
  return (
    <motion.svg
      className="fx-snow-svg"
      viewBox="-120 -120 240 240"
      initial={{ opacity: 0, scale: 0.45, rotate: -30 }}
      animate={{ opacity: [0, 0.9, 0.78, 0], scale: [0.45, 1.02, 1.12, 1.24], rotate: [-30, 10, 28, 45] }}
      transition={{ duration: 1.26, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
    >
      {[0, 60, 120, 180, 240, 300].map((deg) => (
        <g key={deg} transform={`rotate(${deg})`}>
          <line x1="0" y1="0" x2="0" y2="-98" className="fx-snow-arm" />
          <line x1="0" y1="-56" x2="-22" y2="-76" className="fx-snow-twig" />
          <line x1="0" y1="-56" x2="22" y2="-76" className="fx-snow-twig" />
          <line x1="0" y1="-34" x2="-14" y2="-48" className="fx-snow-twig" />
          <line x1="0" y1="-34" x2="14" y2="-48" className="fx-snow-twig" />
        </g>
      ))}
      <circle r="38" className="fx-snow-ring-svg" />
      <circle r="68" className="fx-snow-ring-svg is-outer" />
    </motion.svg>
  );
}

function SnowCountryScene() {
  const bukukiUrl = effectUrl("refined/cut_bukuki");
  return (
    <div className="fx-sig-snow">
      <motion.div
        className="fx-snow-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.85, 0.68, 0] }}
        transition={{ duration: 1.35, times: [0, 0.22, 0.72, 1] }}
      />
      <FrostCrystalSvg />
      <motion.img
        src={bukukiUrl}
        alt=""
        className="fx-snow-mark"
        initial={{ opacity: 0, scale: 0.65 }}
        animate={{ opacity: [0, 0.72, 0.56, 0], scale: [0.65, 1.0, 1.04, 1.1] }}
        transition={{ delay: 0.14, duration: 1.08, times: [0, 0.25, 0.68, 1], ease: "easeOut" }}
      />
      {SNOW_FLAKES.map((fl, i) => (
        <motion.span
          key={i}
          className="fx-snow-flake"
          style={{ left: `${fl.x}%`, top: `${fl.y}%`, transform: `scale(${fl.s})` }}
          initial={{ x: 0, y: 0, opacity: 0 }}
          animate={{ x: `${fl.dx}vmin`, y: `${fl.dy}vh`, opacity: [0, 0.9, 0] }}
          transition={{ delay: fl.d, duration: 1.1, times: [0, 0.28, 1], ease: "linear" }}
        />
      ))}
    </div>
  );
}

function FrostSealCue() {
  return (
    <div className="fx-sig-snow is-cue">
      <motion.div
        className="fx-snow-wash is-soft"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.58, 0] }}
        transition={{ duration: 0.85, times: [0, 0.35, 1] }}
      />
      <FrostCrystalSvg />
    </div>
  );
}

// ------------------------------------------------------------------ 12. 나찰폭염사왕 (폭염 분출 + 공식 도깨비 가면 + 불씨)

const RAKSHASA_EMBERS = [
  { x: 18, dx: -8, dy: -62, s: 1.1, d: 0.06 },
  { x: 30, dx: 6, dy: -74, s: 0.85, d: 0.12 },
  { x: 44, dx: -4, dy: -82, s: 1.25, d: 0.04 },
  { x: 58, dx: 8, dy: -76, s: 1.0, d: 0.1 },
  { x: 70, dx: -6, dy: -68, s: 0.9, d: 0.16 },
  { x: 82, dx: 10, dy: -60, s: 1.15, d: 0.08 },
] as const;

function RakshasaInfernoScene() {
  const rinUrl = effectUrl("refined/cut_rin");
  return (
    <div className="fx-sig-rakshasa">
      <motion.div
        className="fx-rakshasa-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.94, 0.72, 0] }}
        transition={{ duration: 1.22, times: [0, 0.16, 0.65, 1] }}
      />
      <motion.span
        className="fx-rakshasa-pillar"
        initial={{ scaleY: 0.15, opacity: 0 }}
        animate={{ scaleY: [0.15, 1.08, 1.24], opacity: [0, 0.9, 0] }}
        transition={{ duration: 0.98, times: [0, 0.24, 1], ease: "easeOut" }}
      />
      <motion.img
        src={rinUrl}
        alt=""
        className="fx-rakshasa-mark"
        initial={{ opacity: 0, scale: 0.56, y: 28 }}
        animate={{ opacity: [0, 0.96, 0.86, 0], scale: [0.56, 1.08, 1.14, 1.26], y: [28, 0, -6, -16] }}
        transition={{ duration: 1.12, times: [0, 0.22, 0.66, 1], ease: [0.16, 0.88, 0.24, 1] }}
      />
      <motion.span
        className="fx-rakshasa-ring"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.45, 2.25], opacity: [0, 0.95, 0] }}
        transition={{ delay: 0.08, duration: 0.76, times: [0, 0.26, 1], ease: "easeOut" }}
      />
      {RAKSHASA_EMBERS.map((e, i) => (
        <motion.span
          key={i}
          className="fx-rakshasa-ember"
          style={{ left: `${e.x}%`, transform: `scale(${e.s})` }}
          initial={{ x: 0, y: 0, opacity: 0 }}
          animate={{ x: `${e.dx}vmin`, y: `${e.dy}vh`, opacity: [0, 0.95, 0] }}
          transition={{ delay: e.d, duration: 0.88, times: [0, 0.28, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function RakshasaEmberCue() {
  return (
    <div className="fx-sig-rakshasa is-cue">
      <motion.span
        className="fx-rakshasa-pillar is-soft"
        initial={{ scaleY: 0.2, opacity: 0 }}
        animate={{ scaleY: [0.2, 1.0, 1.18], opacity: [0, 0.7, 0] }}
        transition={{ duration: 0.82, times: [0, 0.3, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-rakshasa-ring is-cue"
        initial={{ scale: 0.28, opacity: 0 }}
        animate={{ scale: [0.28, 1.45, 1.9], opacity: [0, 0.82, 0] }}
        transition={{ duration: 0.72, times: [0, 0.28, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 13. 달의 권능 (보름달 + 월광 기둥 + 별 마크)

const MOON_STARS = [
  { x: 22, y: 26, s: 1.1, d: 0.08 },
  { x: 78, y: 22, s: 0.95, d: 0.14 },
  { x: 18, y: 66, s: 0.9, d: 0.18 },
  { x: 82, y: 68, s: 1.15, d: 0.22 },
  { x: 36, y: 16, s: 0.8, d: 0.26 },
  { x: 66, y: 78, s: 0.85, d: 0.3 },
] as const;

function MoonAuthorityScene({ mine }: { mine: boolean }) {
  const starUrl = effectUrl("refined/cut_minyeong");
  const targetY = mine ? "25%" : "75%";
  return (
    <div className="fx-sig-moon" style={{ "--moon-y": targetY } as CSSProperties}>
      <motion.div
        className="fx-moon-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.88, 0.68, 0] }}
        transition={{ duration: 1.24, times: [0, 0.2, 0.68, 1] }}
      />
      <motion.div
        className="fx-moon-disc"
        initial={{ scale: 0.56, opacity: 0 }}
        animate={{ scale: [0.56, 1.04, 1.1, 1.2], opacity: [0, 0.94, 0.8, 0] }}
        transition={{ duration: 1.18, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
      <motion.svg
        className="fx-moon-orbit"
        viewBox="-120 -120 240 240"
        initial={{ rotate: -60, scale: 0.62, opacity: 0 }}
        animate={{ rotate: 110, scale: [0.62, 1.05, 1.22], opacity: [0, 0.85, 0] }}
        transition={{ duration: 1.2, times: [0, 0.34, 1], ease: "easeOut" }}
      >
        <circle r="92" className="fx-moon-ring-svg" />
        <ellipse rx="108" ry="44" transform="rotate(-18)" className="fx-moon-ring-svg is-tilt" />
      </motion.svg>
      <motion.span
        className="fx-moon-beam"
        initial={{ scaleX: 0.25, opacity: 0 }}
        animate={{ scaleX: [0.25, 1.05, 1.2], opacity: [0, 0.82, 0] }}
        transition={{ delay: 0.14, duration: 0.86, times: [0, 0.26, 1], ease: "easeOut" }}
      />
      <motion.img
        src={starUrl}
        alt=""
        className="fx-moon-mark"
        initial={{ opacity: 0, scale: 0.58, rotate: -16 }}
        animate={{ opacity: [0, 0.88, 0.72, 0], scale: [0.58, 1.0, 1.06, 1.14], rotate: [-16, 0, 8, 14] }}
        transition={{ delay: 0.12, duration: 1.06, times: [0, 0.24, 0.66, 1], ease: "easeOut" }}
      />
      {MOON_STARS.map((st, i) => (
        <motion.span
          key={i}
          className="fx-moon-spark"
          style={{ left: `${st.x}%`, top: `${st.y}%`, transform: `scale(${st.s})` }}
          initial={{ scale: 0.3, opacity: 0 }}
          animate={{ scale: [0.3, 1.25, 0.5], opacity: [0, 0.96, 0] }}
          transition={{ delay: st.d, duration: 0.78, times: [0, 0.3, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function MoonJudgmentCue() {
  return (
    <div className="fx-sig-moon is-cue">
      <motion.div
        className="fx-moon-disc is-cue"
        initial={{ scale: 0.5, opacity: 0 }}
        animate={{ scale: [0.5, 1.08, 1.24], opacity: [0, 0.72, 0] }}
        transition={{ duration: 0.86, times: [0, 0.34, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 14. 별빛의 아이 (별똥별 궤도 + 공식 별빛 문장)

function StarlightChildScene() {
  const ritaUrl = effectUrl("refined/cut_rita");
  return (
    <div className="fx-sig-starlight">
      <motion.div
        className="fx-starlight-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.82, 0.6, 0] }}
        transition={{ duration: 1.18, times: [0, 0.22, 0.7, 1] }}
      />
      <motion.svg
        className="fx-starlight-svg"
        viewBox="-140 -140 280 280"
        initial={{ rotate: -40, scale: 0.65, opacity: 0 }}
        animate={{ rotate: 110, scale: [0.65, 1.02, 1.14], opacity: [0, 0.88, 0] }}
        transition={{ duration: 1.16, times: [0, 0.32, 1], ease: "easeOut" }}
      >
        <ellipse rx="112" ry="52" transform="rotate(-18)" className="fx-starlight-ring" />
        <ellipse rx="112" ry="52" transform="rotate(24)" className="fx-starlight-ring is-gold" />
      </motion.svg>
      <motion.img
        src={ritaUrl}
        alt=""
        className="fx-starlight-mark"
        initial={{ opacity: 0, scale: 0.6 }}
        animate={{ opacity: [0, 0.94, 0.76, 0], scale: [0.6, 1.04, 1.08, 1.18] }}
        transition={{ duration: 1.08, times: [0, 0.24, 0.66, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function StarlightOrbitCue() {
  return (
    <div className="fx-sig-starlight is-cue">
      <motion.svg
        className="fx-starlight-svg is-cue"
        viewBox="-140 -140 280 280"
        initial={{ rotate: -25, scale: 0.72, opacity: 0 }}
        animate={{ rotate: 85, scale: [0.72, 1.08, 1.2], opacity: [0, 0.75, 0] }}
        transition={{ duration: 0.84, times: [0, 0.36, 1], ease: "easeOut" }}
      >
        <ellipse rx="108" ry="48" transform="rotate(-14)" className="fx-starlight-ring" />
      </motion.svg>
    </div>
  );
}

// ------------------------------------------------------------------ 15. 별의 심판 (카드 일러스트 기반 아스트랄 구체 성장 → 사출)

function AstralMeteorCore() {
  return (
    <svg className="fx-meteor-svg" viewBox="-120 -120 240 240" aria-hidden>
      {/* 바깥 회전 청금·백금 오라 고리 */}
      <motion.circle
        r="96"
        className="fx-meteor-aura-ring"
        animate={{ rotate: 360 }}
        transition={{ duration: 2.2, ease: "linear", repeat: Infinity }}
        style={{ transformOrigin: "0px 0px" }}
      />
      <motion.ellipse
        rx="108"
        ry="54"
        transform="rotate(-24)"
        className="fx-meteor-vortex-ring"
        animate={{ rotate: -360 }}
        transition={{ duration: 1.8, ease: "linear", repeat: Infinity }}
        style={{ transformOrigin: "0px 0px" }}
      />
      {/* 카드 일러스트처럼 백열 균열·번개가 감도는 구체 내부 */}
      <path d="M -52 -18 Q -18 -58 26 -42 Q 62 -16 44 34 Q 14 68 -36 46 Q -66 18 -52 -18 Z" className="fx-meteor-inner-swirl" />
      <path d="M -40 -48 L -10 -12 L -28 8 L 8 44 L 38 14 L 18 -8 L 46 -40" className="fx-meteor-crackle" />
      <path d="M 32 -52 L 4 -16 L 24 6 L -18 48" className="fx-meteor-crackle is-thin" />
      <circle r="32" className="fx-meteor-white-core" />
    </svg>
  );
}

function StarJudgmentScene({ mine }: { mine: boolean }) {
  const ritaUrl = effectUrl("refined/cut_rita");
  const startY = mine ? "70%" : "30%";
  const targetY = mine ? "18%" : "82%";
  const travelY = mine ? "-52vh" : "52vh";
  const tailAngle = mine ? 90 : -90;
  return (
    <div className="fx-sig-meteor" style={{ "--meteor-start-y": startY, "--meteor-y": targetY, "--meteor-rot": `${tailAngle}deg` } as CSSProperties}>
      <motion.div
        className="fx-meteor-sky"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.9, 0.84, 0] }}
        transition={{ duration: 1.56, times: [0, 0.16, 0.74, 1] }}
      />
      {/* 별의 심판 카드 자리에서 작은 별빛 구체가 거대하게 성장(0~0.54s)한 뒤 직선으로 적에게 꽂힌다(0.54~0.90s) */}
      <motion.div
        className="fx-meteor-streak"
        style={{ top: "var(--meteor-start-y)" }}
        initial={{ y: "0vh", scale: 0.16, opacity: 0 }}
        animate={{
          y: ["0vh", "0vh", "0vh", travelY, travelY],
          scale: [0.16, 0.72, 1.38, 1.92, 2.25],
          opacity: [0, 1, 1, 1, 0],
        }}
        transition={{ duration: 1.02, times: [0, 0.28, 0.54, 0.88, 1], ease: [0.24, 0.08, 0.82, 0.42] }}
      >
        <span className="fx-meteor-body">
          <motion.span
            className="fx-meteor-tail"
            initial={{ opacity: 0, scaleX: 0.1 }}
            animate={{ opacity: [0, 0, 0.95, 0], scaleX: [0.1, 0.1, 1.15, 1.35] }}
            transition={{ duration: 1.02, times: [0, 0.52, 0.82, 1], ease: "easeOut" }}
          />
          <span className="fx-meteor-shell" />
          <AstralMeteorCore />
        </span>
      </motion.div>
      <motion.span
        className="fx-meteor-flash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0, 0.98, 0.44, 0] }}
        transition={{ duration: 1.48, times: [0, 0.58, 0.64, 0.8, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-meteor-ring"
        initial={{ scale: 0.16, opacity: 0 }}
        animate={{ scale: [0.16, 2.25, 3.55], opacity: [0, 1, 0] }}
        transition={{ delay: 0.88, duration: 0.72, times: [0, 0.22, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-meteor-ring is-inner"
        initial={{ scale: 0.22, opacity: 0 }}
        animate={{ scale: [0.22, 1.55, 2.6], opacity: [0, 0.94, 0] }}
        transition={{ delay: 0.94, duration: 0.64, times: [0, 0.26, 1], ease: "easeOut" }}
      />
      <motion.img
        src={ritaUrl}
        alt=""
        className="fx-meteor-mark"
        initial={{ opacity: 0, scale: 0.52 }}
        animate={{ opacity: [0, 0, 0.94, 0], scale: [0.52, 0.72, 1.2, 1.38] }}
        transition={{ duration: 1.52, times: [0, 0.58, 0.72, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 16. 진•오몽!! 킥!! (설풍 스피드라인 + 오목눈이 마크 + 강타)

function IomongKickScene({ mine }: { mine: boolean }) {
  const birdUrl = effectUrl("refined/cut_iomong");
  const targetY = mine ? "24%" : "76%";
  return (
    <div className="fx-sig-iomong" style={{ "--iomong-y": targetY } as CSSProperties}>
      <motion.div
        className="fx-iomong-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.85, 0.62, 0] }}
        transition={{ duration: 1.08, times: [0, 0.16, 0.64, 1] }}
      />
      <motion.span
        className="fx-iomong-arc"
        initial={{ scaleX: 0, opacity: 0, rotate: -26 }}
        animate={{ scaleX: [0, 1.25, 1.32], opacity: [0, 0.96, 0], rotate: -14 }}
        transition={{ delay: 0.08, duration: 0.48, times: [0, 0.28, 1], ease: [0.16, 0.9, 0.22, 1] }}
      />
      <motion.img
        src={birdUrl}
        alt=""
        className="fx-iomong-mark"
        initial={{ opacity: 0, scale: 0.5, rotate: -24 }}
        animate={{ opacity: [0, 0.96, 0.82, 0], scale: [0.5, 1.14, 1.02, 1.22], rotate: [-24, 6, -4, 10] }}
        transition={{ duration: 0.98, times: [0, 0.24, 0.62, 1], ease: [0.18, 0.88, 0.26, 1] }}
      />
      <motion.span
        className="fx-iomong-ring"
        initial={{ scale: 0.18, opacity: 0 }}
        animate={{ scale: [0.18, 1.55, 2.3], opacity: [0, 0.95, 0] }}
        transition={{ delay: 0.12, duration: 0.62, times: [0, 0.24, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 17. 개러지 스타일 (유압 기어 + 다운 스탠스 활성/해제)

function GarageStyleScene() {
  const delphiUrl = effectUrl("refined/cut_delphi");
  return (
    <div className="fx-sig-garage">
      <motion.div
        className="fx-garage-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.86, 0.68, 0] }}
        transition={{ duration: 1.12, times: [0, 0.2, 0.68, 1] }}
      />
      <motion.svg
        className="fx-garage-gear"
        viewBox="-100 -100 200 200"
        initial={{ rotate: 0, scale: 0.68, opacity: 0 }}
        animate={{ rotate: 120, scale: [0.68, 1.04, 1.16], opacity: [0, 0.72, 0] }}
        transition={{ duration: 1.08, times: [0, 0.3, 1], ease: "easeOut" }}
      >
        <circle r="76" className="fx-garage-ring" />
        {[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => (
          <rect key={deg} x="-9" y="-92" width="18" height="16" rx="2" transform={`rotate(${deg})`} className="fx-garage-tooth" />
        ))}
      </motion.svg>
      <motion.img
        src={delphiUrl}
        alt=""
        className="fx-garage-mark"
        initial={{ opacity: 0, scale: 0.6 }}
        animate={{ opacity: [0, 0.94, 0.8, 0], scale: [0.6, 1.06, 1.02, 1.18] }}
        transition={{ duration: 1.04, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function GarageShiftCue() {
  return (
    <div className="fx-sig-garage is-cue">
      <motion.svg
        className="fx-garage-gear is-cue"
        viewBox="-100 -100 200 200"
        initial={{ rotate: 0, scale: 0.72, opacity: 0 }}
        animate={{ rotate: 90, scale: [0.72, 1.06, 1.18], opacity: [0, 0.68, 0] }}
        transition={{ duration: 0.78, times: [0, 0.36, 1], ease: "easeOut" }}
      >
        <circle r="72" className="fx-garage-ring" />
      </motion.svg>
    </div>
  );
}

function DownStanceOnCue() {
  return (
    <div className="fx-sig-stance is-on">
      <motion.div
        className="fx-stance-bar is-on"
        initial={{ scaleX: 0.3, y: "-14vh", opacity: 0 }}
        animate={{ scaleX: [0.3, 1.04, 1.1], y: ["-14vh", "0vh", "0vh"], opacity: [0, 1, 0] }}
        transition={{ duration: 0.84, times: [0, 0.28, 1], ease: [0.22, 0.9, 0.24, 1] }}
      />
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="fx-stance-chevron is-down"
          style={{ top: `${36 + i * 11}%` }}
          initial={{ y: -24, opacity: 0 }}
          animate={{ y: [-24, 16, 30], opacity: [0, 0.95, 0] }}
          transition={{ delay: i * 0.06, duration: 0.56, times: [0, 0.35, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

function DownStanceOffCue() {
  return (
    <div className="fx-sig-stance is-off">
      <motion.div
        className="fx-stance-bar is-off"
        initial={{ scaleX: 0.5, y: "0vh", opacity: 0 }}
        animate={{ scaleX: [0.5, 1.06, 1.14], y: ["0vh", "-14vh", "-20vh"], opacity: [0, 0.88, 0] }}
        transition={{ duration: 0.78, times: [0, 0.32, 1], ease: "easeOut" }}
      />
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="fx-stance-chevron is-up"
          style={{ top: `${60 - i * 11}%` }}
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: [20, -18, -32], opacity: [0, 0.9, 0] }}
          transition={{ delay: i * 0.06, duration: 0.54, times: [0, 0.36, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ 18. 클라이막스! (삼원색 콘서트 조명 + 음파 링 + CMYK 로고)

function ClimaxScene() {
  const cmykUrl = effectUrl("refined/cut_cmyk");
  return (
    <div className="fx-sig-climax">
      <motion.div
        className="fx-climax-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.82, 0.62, 0] }}
        transition={{ duration: 1.16, times: [0, 0.18, 0.68, 1] }}
      />
      <motion.span
        className="fx-climax-beam is-cyan"
        initial={{ rotate: -34, opacity: 0 }}
        animate={{ rotate: [-34, -14, -6], opacity: [0, 0.82, 0] }}
        transition={{ duration: 1.02, times: [0, 0.32, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-climax-beam is-magenta"
        initial={{ rotate: 0, opacity: 0 }}
        animate={{ rotate: [0, 4, -4], opacity: [0, 0.86, 0] }}
        transition={{ duration: 1.02, times: [0, 0.3, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-climax-beam is-yellow"
        initial={{ rotate: 34, opacity: 0 }}
        animate={{ rotate: [34, 14, 6], opacity: [0, 0.82, 0] }}
        transition={{ duration: 1.02, times: [0, 0.32, 1], ease: "easeOut" }}
      />
      {["cyan", "magenta", "yellow"].map((tone, i) => (
        <motion.span
          key={tone}
          className={`fx-climax-ring is-${tone}`}
          initial={{ scale: 0.2, opacity: 0 }}
          animate={{ scale: [0.2, 1.5, 2.25], opacity: [0, 0.9, 0] }}
          transition={{ delay: i * 0.08, duration: 0.72, times: [0, 0.26, 1], ease: "easeOut" }}
        />
      ))}
      <motion.img
        src={cmykUrl}
        alt=""
        className="fx-climax-mark"
        initial={{ opacity: 0, scale: 0.56 }}
        animate={{ opacity: [0, 0.98, 0.84, 0], scale: [0.56, 1.08, 1.02, 1.18] }}
        transition={{ duration: 1.04, times: [0, 0.22, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function ClimaxEncoreCue() {
  return (
    <div className="fx-sig-climax is-cue">
      {["cyan", "magenta", "yellow"].map((tone, i) => (
        <motion.span
          key={tone}
          className={`fx-climax-ring is-${tone}`}
          initial={{ scale: 0.28, opacity: 0 }}
          animate={{ scale: [0.28, 1.4, 1.9], opacity: [0, 0.72, 0] }}
          transition={{ delay: i * 0.07, duration: 0.64, times: [0, 0.3, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ 19. 라스트 워드 (붙잡고 초대형 자폭 + 파편 퍼지 + X-5)

const PURGE_SHARDS = [
  { x: -16, y: -12, dx: -44, dy: -32, r: -68 },
  { x: 16, y: -12, dx: 44, dy: -32, r: 68 },
  { x: -20, y: 8, dx: -48, dy: 24, r: -84 },
  { x: 20, y: 8, dx: 48, dy: 24, r: 84 },
  { x: -10, y: -22, dx: -26, dy: -46, r: -42 },
  { x: 12, y: 20, dx: 30, dy: 42, r: 48 },
  { x: -28, y: -4, dx: -52, dy: -6, r: -95 },
  { x: 28, y: 4, dx: 52, dy: 6, r: 95 },
] as const;

function LastWordScene({ mine }: { mine: boolean }) {
  const finfUrl = effectUrl("refined/cut_finf");
  const blastY = mine ? "20%" : "80%";
  return (
    <div className={`fx-sig-lastword ${mine ? "is-mine" : "is-theirs"}`} style={{ "--blast-y": blastY } as CSSProperties}>
      <motion.div
        className="fx-lastword-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.94, 0.85, 0] }}
        transition={{ duration: 1.48, times: [0, 0.14, 0.72, 1] }}
      />
      {/* 붙잡은 상대에게 과부하 경고 링이 조여든다 */}
      <motion.span
        className="fx-lastword-clamp"
        initial={{ scale: 2.3, opacity: 0 }}
        animate={{ scale: [2.3, 0.62, 0.45], opacity: [0, 1, 0] }}
        transition={{ duration: 0.34, times: [0, 0.72, 1], ease: [0.4, 0, 0.9, 0.5] }}
      />
      {/* 초대형 자폭 화구(화면 전체를 집어삼킨다) */}
      <motion.span
        className="fx-lastword-dome"
        initial={{ scale: 0.14, opacity: 0 }}
        animate={{ scale: [0.14, 2.4, 3.85], opacity: [0, 1, 0] }}
        transition={{ delay: 0.22, duration: 1.12, times: [0, 0.24, 1], ease: [0.14, 0.88, 0.22, 1] }}
      />
      <motion.span
        className="fx-lastword-flash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0, 1, 0.56, 0] }}
        transition={{ duration: 1.24, times: [0, 0.2, 0.26, 0.54, 1], ease: "easeOut" }}
      />
      {[0, 0.08, 0.16].map((d, i) => (
        <motion.span
          key={`blast-ring-${i}`}
          className={`fx-lastword-ring ${i === 1 ? "is-hot" : ""}`}
          initial={{ scale: 0.12, opacity: 0 }}
          animate={{ scale: [0.12, 2.2, 3.5], opacity: [0, 0.96, 0] }}
          transition={{ delay: 0.24 + d, duration: 0.88, times: [0, 0.24, 1], ease: "easeOut" }}
        />
      ))}
      {PURGE_SHARDS.map((s, i) => (
        <motion.span
          key={i}
          className="fx-lastword-shard"
          style={{ left: `calc(50% + ${s.x}vmin)`, top: `calc(var(--blast-y) + ${s.y}vmin)` }}
          initial={{ x: 0, y: 0, rotate: s.r * 0.3, opacity: 0, scale: 0.7 }}
          animate={{ x: `${s.dx}vmin`, y: `${s.dy}vmin`, rotate: s.r * 2.5, opacity: [0, 1, 0], scale: [0.7, 1.35, 0.65] }}
          transition={{ delay: 0.22 + i * 0.02, duration: 0.92, times: [0, 0.22, 1], ease: "easeOut" }}
        />
      ))}
      <motion.img
        src={finfUrl}
        alt=""
        className="fx-lastword-mark"
        initial={{ opacity: 0, scale: 0.58 }}
        animate={{ opacity: [0, 0, 0.94, 0], scale: [0.58, 0.76, 1.18, 1.32] }}
        transition={{ duration: 1.32, times: [0, 0.2, 0.48, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function LastWordPurgeCue() {
  return (
    <div className="fx-sig-lastword is-cue">
      {PURGE_SHARDS.map((s, i) => (
        <motion.span
          key={i}
          className="fx-lastword-shard is-cue"
          style={{ left: `calc(50% + ${s.x * 0.7}vmin)`, top: `calc(50% + ${s.y * 0.7}vmin)` }}
          initial={{ x: 0, y: 0, rotate: 0, opacity: 0 }}
          animate={{ x: `${s.dx * 0.7}vmin`, y: `${s.dy * 0.7}vmin`, rotate: s.r * 2, opacity: [0, 0.9, 0] }}
          transition={{ delay: i * 0.02, duration: 0.68, times: [0, 0.28, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ 20. 키메라 · 야나르타쉬 (9속성 파편 + 암흑 인장)

const CHIMERA_COLORS = ["#ff3a52", "#ffae42", "#4cc4ff", "#a270ff", "#55c98a", "#ff72c6", "#f4f6ff", "#ffd648", "#ff6836"] as const;

function ChimeraScene() {
  const chimeraUrl = effectUrl("refined/cut_chimera");
  return (
    <div className="fx-sig-chimera">
      <motion.div
        className="fx-chimera-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.74, 0] }}
        transition={{ duration: 1.28, times: [0, 0.18, 0.68, 1] }}
      />
      {CHIMERA_COLORS.map((color, i) => {
        const ang = (i / 9) * Math.PI * 2;
        const ox = Math.cos(ang) * 34;
        const oy = Math.sin(ang) * 34;
        return (
          <motion.span
            key={i}
            className="fx-chimera-orb"
            style={{ background: color, boxShadow: `0 0 18px ${color}` }}
            initial={{ x: `${ox}vmin`, y: `${oy}vmin`, scale: 0.6, opacity: 0 }}
            animate={{ x: [`${ox}vmin`, "0vmin", `${-ox * 0.6}vmin`], y: [`${oy}vmin`, "0vmin", `${-oy * 0.6}vmin`], scale: [0.6, 1.35, 0.4], opacity: [0, 1, 0] }}
            transition={{ duration: 0.88, times: [0, 0.48, 1], ease: "easeInOut" }}
          />
        );
      })}
      <motion.span
        className="fx-chimera-ring"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.65, 2.5], opacity: [0, 0.96, 0] }}
        transition={{ delay: 0.36, duration: 0.74, times: [0, 0.22, 1], ease: "easeOut" }}
      />
      <motion.img
        src={chimeraUrl}
        alt=""
        className="fx-chimera-mark"
        initial={{ opacity: 0, scale: 0.58 }}
        animate={{ opacity: [0, 0.96, 0.82, 0], scale: [0.58, 1.12, 1.04, 1.24] }}
        transition={{ duration: 1.16, times: [0, 0.28, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 21. 루트 · 스톰슬레이어 (쌍둥이 프랙탈 낙뢰 + 뇌광 참격)

function StormSlayerScene({ mine }: { mine: boolean }) {
  const rootUrl = effectUrl("refined/cut_root");
  const slashY = mine ? "28%" : "72%";
  return (
    <div className="fx-sig-storm" style={{ "--storm-y": slashY } as CSSProperties}>
      <motion.div
        className="fx-lightning-sky"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.9, 0.45, 0.78, 0] }}
        transition={{ duration: 1.2, times: [0, 0.14, 0.3, 0.48, 1] }}
      />
      <LightningSvg strong />
      <motion.span
        className="fx-storm-slash is-glow"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.28, 1.34], opacity: [0, 0.96, 0] }}
        transition={{ delay: 0.18, duration: 0.56, times: [0, 0.24, 1], ease: [0.14, 0.9, 0.22, 1] }}
      />
      <motion.span
        className="fx-storm-slash is-core"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.24, 1.3], opacity: [0, 1, 0] }}
        transition={{ delay: 0.2, duration: 0.44, times: [0, 0.22, 1], ease: [0.14, 0.9, 0.22, 1] }}
      />
      <motion.img
        src={rootUrl}
        alt=""
        className="fx-lightning-mark"
        initial={{ opacity: 0, scale: 0.62 }}
        animate={{ opacity: [0, 0.92, 0.52, 0], scale: [0.62, 1.08, 1.14, 1.26] }}
        transition={{ delay: 0.16, duration: 0.96, times: [0, 0.22, 0.66, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function StormSlayerCue() {
  return (
    <div className="fx-sig-storm is-cue">
      <LightningSvg strong={false} />
      <motion.span
        className="fx-storm-slash is-core"
        style={{ top: "50%" }}
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.18, 1.22], opacity: [0, 0.9, 0] }}
        transition={{ duration: 0.46, times: [0, 0.28, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 22. 타오 · 음양각성 (음양 연꽃 각성)

function YinYangAwakenScene() {
  const taoUrl = effectUrl("refined/cut_tao");
  return (
    <div className="fx-sig-yinyang is-awaken">
      <motion.div
        className="fx-yinyang-awaken-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.78, 0] }}
        transition={{ duration: 1.28, times: [0, 0.2, 0.72, 1] }}
      />
      <YinYangArcs strong />
      <motion.span
        className="fx-yinyang-flare"
        initial={{ scale: 0.25, opacity: 0 }}
        animate={{ scale: [0.25, 1.6, 2.35], opacity: [0, 0.95, 0] }}
        transition={{ delay: 0.1, duration: 0.86, times: [0, 0.28, 1], ease: "easeOut" }}
      />
      <motion.img
        src={taoUrl}
        alt=""
        className="fx-yinyang-mark is-awaken"
        initial={{ opacity: 0, scale: 0.54, rotate: -120 }}
        animate={{ opacity: [0, 0.98, 0.9, 0], scale: [0.54, 1.14, 1.18, 1.3], rotate: [-120, 45, 110, 180] }}
        transition={{ duration: 1.24, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function YinYangAwakenCue() {
  return (
    <div className="fx-sig-yinyang is-cue">
      <YinYangArcs strong={false} />
      <motion.span
        className="fx-yinyang-flare is-cue"
        initial={{ scale: 0.35, opacity: 0 }}
        animate={{ scale: [0.35, 1.45, 1.9], opacity: [0, 0.76, 0] }}
        transition={{ duration: 0.72, times: [0, 0.34, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 23. 울프 · 사냥 개시 (푸른 보름달 + 늑대 마크 + 발톱)

function WolfHuntScene() {
  const wolfUrl = effectUrl("refined/cut_wolf");
  return (
    <div className="fx-sig-wolf">
      <motion.div
        className="fx-wolf-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.88, 0.72, 0] }}
        transition={{ duration: 1.2, times: [0, 0.2, 0.7, 1] }}
      />
      <motion.div
        className="fx-wolf-moon"
        initial={{ scale: 0.6, opacity: 0 }}
        animate={{ scale: [0.6, 1.04, 1.14], opacity: [0, 0.9, 0] }}
        transition={{ duration: 1.14, times: [0, 0.28, 1], ease: "easeOut" }}
      />
      <motion.img
        src={wolfUrl}
        alt=""
        className="fx-wolf-mark"
        initial={{ opacity: 0, scale: 0.64 }}
        animate={{ opacity: [0, 0.96, 0.8, 0], scale: [0.64, 1.08, 1.04, 1.18] }}
        transition={{ duration: 1.12, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-wolf-claw"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.2, 1.25], opacity: [0, 0.95, 0] }}
        transition={{ delay: 0.16, duration: 0.5, times: [0, 0.28, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function WolfHuntCue() {
  return (
    <div className="fx-sig-wolf is-cue">
      <motion.span
        className="fx-wolf-claw"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.15, 1.2], opacity: [0, 0.88, 0] }}
        transition={{ duration: 0.46, times: [0, 0.3, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 24. 울프 · 처형의 밤 (발동: 핏빛 보름달 / 실제 처형 승리: 교차 처형 발톱)

const INTIMIDATION_ON = new Set<unknown>([true, "true", "on", "ON"]);

function hasIntimidation(side: CutIn["side"]): boolean {
  const value = usePlay.getState().envelope?.state.players[side]?.passive_state?.intimidation?.value;
  return INTIMIDATION_ON.has(value);
}

function ExecutionNightScene({ showMoon }: { showMoon: boolean }) {
  const wolfUrl = effectUrl("refined/cut_wolf");
  return (
    <div className="fx-sig-wolf is-execution">
      <motion.div
        className="fx-wolf-wash is-red"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.9, 0.78, 0] }}
        transition={{ duration: 1.32, times: [0, 0.2, 0.72, 1] }}
      />
      {showMoon && (
        <motion.div
          className="fx-wolf-moon is-red"
          initial={{ scale: 0.58, opacity: 0 }}
          animate={{ scale: [0.58, 1.08, 1.18], opacity: [0, 0.94, 0] }}
          transition={{ duration: 1.28, times: [0, 0.28, 1], ease: "easeOut" }}
        />
      )}
      <motion.img
        src={wolfUrl}
        alt=""
        className="fx-wolf-mark is-red"
        initial={{ opacity: 0, scale: 0.62 }}
        animate={{ opacity: [0, 0.94, 0.8, 0], scale: [0.62, 1.08, 1.04, 1.16] }}
        transition={{ duration: 1.22, times: [0, 0.26, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

function ExecutionFinaleScene({ showMoon }: { showMoon: boolean }) {
  const wolfUrl = effectUrl("refined/cut_wolf");
  return (
    <div className="fx-sig-wolf is-execution">
      <motion.div
        className="fx-wolf-wash is-red"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.96, 0.86, 0] }}
        transition={{ duration: 1.48, times: [0, 0.16, 0.74, 1] }}
      />
      {showMoon && (
        <motion.div
          className="fx-wolf-moon is-red"
          initial={{ scale: 0.58, opacity: 0 }}
          animate={{ scale: [0.58, 1.14, 1.3], opacity: [0, 0.98, 0] }}
          transition={{ duration: 1.42, times: [0, 0.28, 1], ease: "easeOut" }}
        />
      )}
      <motion.img
        src={wolfUrl}
        alt=""
        className="fx-wolf-mark is-red"
        initial={{ opacity: 0, scale: 0.6 }}
        animate={{ opacity: [0, 0.98, 0.88, 0], scale: [0.6, 1.16, 1.08, 1.28] }}
        transition={{ duration: 1.36, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-wolf-claw is-red is-a"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.28, 1.34], opacity: [0, 1, 0] }}
        transition={{ delay: 0.16, duration: 0.6, times: [0, 0.24, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-wolf-claw is-red is-b"
        initial={{ scaleX: 0, opacity: 0 }}
        animate={{ scaleX: [0, 1.28, 1.34], opacity: [0, 1, 0] }}
        transition={{ delay: 0.26, duration: 0.6, times: [0, 0.24, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 25. 키스 · 럭키 데이즈 (황금 예고장 3장 부채 + 토끼 마크)

const LUCKY_CARDS = [
  { rot: -26, dx: -16, dy: 2, d: 0.08, tone: "gold" },
  { rot: 0, dx: 0, dy: -4, d: 0.14, tone: "ivory" },
  { rot: 26, dx: 16, dy: 2, d: 0.2, tone: "pink" },
] as const;

function LuckyDaysScene() {
  const rabbitUrl = effectUrl("refined/cut_rabbit");
  return (
    <div className="fx-sig-lucky">
      <motion.div
        className="fx-lucky-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.9, 0.72, 0] }}
        transition={{ duration: 1.24, times: [0, 0.18, 0.7, 1] }}
      />
      <motion.span
        className="fx-lucky-ring"
        initial={{ scale: 0.25, opacity: 0 }}
        animate={{ scale: [0.25, 1.38, 1.95], opacity: [0, 0.92, 0] }}
        transition={{ delay: 0.1, duration: 0.88, times: [0, 0.3, 1], ease: "easeOut" }}
      />
      {LUCKY_CARDS.map((card, i) => (
        <motion.span
          key={i}
          className={`fx-lucky-card is-${card.tone}`}
          initial={{ x: "0vmin", y: "12vmin", rotate: 0, scale: 0.4, opacity: 0 }}
          animate={{
            x: `${card.dx}vmin`,
            y: [`12vmin`, `${card.dy}vmin`, `${card.dy - 2}vmin`],
            rotate: card.rot,
            scale: [0.4, 1.12, 1.04],
            opacity: [0, 1, 0.94, 0],
          }}
          transition={{ delay: card.d, duration: 0.94, times: [0, 0.32, 0.72, 1], ease: [0.18, 0.84, 0.24, 1] }}
        />
      ))}
      <motion.img
        src={rabbitUrl}
        alt=""
        className="fx-lucky-mark"
        initial={{ opacity: 0, scale: 0.52, rotate: -14 }}
        animate={{ opacity: [0, 0.96, 0.82, 0], scale: [0.52, 1.08, 1.04, 1.18], rotate: [-14, 0, 6, 12] }}
        transition={{ delay: 0.14, duration: 1.06, times: [0, 0.26, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 26. 비올라 · 팜므파탈 (벨벳 장미 개화 + 은연 등불 2개)

const FEMME_PETALS = [
  { x: -24, y: -12, dx: -14, dy: 24, r: -30, d: 0.08 },
  { x: 24, y: -16, dx: 16, dy: 28, r: 28, d: 0.14 },
  { x: -16, y: 18, dx: -20, dy: -14, r: 42, d: 0.18 },
  { x: 18, y: 14, dx: 20, dy: -18, r: -38, d: 0.22 },
  { x: -4, y: -26, dx: 10, dy: 34, r: 16, d: 0.26 },
  { x: 8, y: 24, dx: -12, dy: -30, r: -18, d: 0.3 },
] as const;

function FemmeFataleScene() {
  return (
    <div className="fx-sig-femme">
      <motion.div
        className="fx-femme-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.78, 0] }}
        transition={{ duration: 1.38, times: [0, 0.2, 0.72, 1] }}
      />
      <motion.svg
        className="fx-femme-rose"
        viewBox="-120 -120 240 240"
        initial={{ scale: 0.32, rotate: -38, opacity: 0 }}
        animate={{ scale: [0.32, 1.06, 1.2], rotate: [-38, 12, 28], opacity: [0, 0.96, 0] }}
        transition={{ duration: 1.32, times: [0, 0.36, 1], ease: [0.2, 0.82, 0.24, 1] }}
      >
        {[0, 60, 120, 180, 240, 300].map((deg) => (
          <path
            key={`outer-${deg}`}
            d="M 0 -10 C 32 -16, 62 -56, 36 -86 C 14 -108, -14 -108, -36 -86 C -62 -56, -32 -16, 0 -10 Z"
            transform={`rotate(${deg})`}
            className="fx-femme-petal-outer"
          />
        ))}
        {[30, 90, 150, 210, 270, 330].map((deg) => (
          <path
            key={`inner-${deg}`}
            d="M 0 -8 C 20 -14, 38 -38, 22 -58 C 10 -70, -10 -70, -22 -58 C -38 -38, -20 -14, 0 -8 Z"
            transform={`rotate(${deg})`}
            className="fx-femme-petal-inner"
          />
        ))}
        <circle r="18" className="fx-femme-core" />
      </motion.svg>
      {[-14, 14].map((x, i) => (
        <motion.span
          key={i}
          className="fx-femme-lantern"
          style={{ left: `calc(50% + ${x}vmin)` }}
          initial={{ y: "8vmin", scale: 0.3, opacity: 0 }}
          animate={{ y: ["8vmin", "-2vmin", "-6vmin"], scale: [0.3, 1.18, 0.92], opacity: [0, 0.98, 0] }}
          transition={{ delay: 0.22 + i * 0.12, duration: 0.98, times: [0, 0.34, 1], ease: "easeOut" }}
        />
      ))}
      {FEMME_PETALS.map((p, i) => (
        <motion.span
          key={i}
          className="fx-femme-drift"
          style={{ left: `calc(50% + ${p.x}vmin)`, top: `calc(50% + ${p.y}vmin)` }}
          initial={{ x: 0, y: 0, rotate: p.r, opacity: 0 }}
          animate={{ x: `${p.dx}vmin`, y: `${p.dy}vmin`, rotate: p.r + 140, opacity: [0, 0.9, 0] }}
          transition={{ delay: p.d, duration: 0.98, times: [0, 0.3, 1], ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ 27. 요한 · 프로페테스 (예언의 성좌 + 진실의 눈)

function ProphetesScene() {
  const eyeUrl = effectUrl("refined/cut_eye");
  return (
    <div className="fx-sig-prophetes">
      <motion.div
        className="fx-prophetes-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.78, 0] }}
        transition={{ duration: 1.32, times: [0, 0.18, 0.72, 1] }}
      />
      <motion.svg
        className="fx-prophetes-astro"
        viewBox="-140 -140 280 280"
        initial={{ scale: 0.56, rotate: -40, opacity: 0 }}
        animate={{ scale: [0.56, 1.04, 1.18], rotate: [-40, 22, 54], opacity: [0, 0.92, 0] }}
        transition={{ duration: 1.28, times: [0, 0.3, 1], ease: "easeOut" }}
      >
        <circle r="118" className="fx-prophetes-ring" />
        <circle r="86" className="fx-prophetes-ring is-dashed" />
        <polygon points="0,-112 97,56 -97,56" className="fx-prophetes-tri" />
        <polygon points="0,112 97,-56 -97,-56" className="fx-prophetes-tri is-alt" />
        {[0, 60, 120, 180, 240, 300].map((deg) => {
          const rad = (deg * Math.PI) / 180;
          return <line key={deg} x1="0" y1="0" x2={Math.cos(rad) * 124} y2={Math.sin(rad) * 124} className="fx-prophetes-spoke" />;
        })}
      </motion.svg>
      <motion.span
        className="fx-prophetes-pulse"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.48, 2.2], opacity: [0, 0.88, 0] }}
        transition={{ delay: 0.18, duration: 0.84, times: [0, 0.26, 1], ease: "easeOut" }}
      />
      <motion.img
        src={eyeUrl}
        alt=""
        className="fx-prophetes-mark"
        initial={{ opacity: 0, scaleY: 0.12, scaleX: 0.72 }}
        animate={{ opacity: [0, 0.98, 0.86, 0], scaleY: [0.12, 1.08, 1, 1.12], scaleX: [0.72, 1.06, 1, 1.14] }}
        transition={{ duration: 1.18, times: [0, 0.24, 0.68, 1], ease: [0.18, 0.88, 0.22, 1] }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 28. 니아 · 슈퍼 퍼펙트 지니어스 (민트 정밀 기어 + 고양이 마크)

function PrecisionGear({ r, teeth, className }: { r: number; teeth: number; className: string }) {
  return (
    <g className={className}>
      <circle r={r} />
      <circle r={r * 0.66} />
      <circle r={r * 0.24} />
      {Array.from({ length: teeth }, (_, i) => {
        const deg = (i / teeth) * 360;
        return <rect key={i} x={-r * 0.12} y={-r - r * 0.22} width={r * 0.24} height={r * 0.28} rx={2} transform={`rotate(${deg})`} />;
      })}
    </g>
  );
}

function GeniusScene() {
  const catUrl = effectUrl("refined/cut_cat");
  return (
    <div className="fx-sig-genius">
      <motion.div
        className="fx-genius-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.88, 0.7, 0] }}
        transition={{ duration: 1.2, times: [0, 0.18, 0.68, 1] }}
      />
      <motion.svg
        className="fx-genius-gears"
        viewBox="-160 -140 320 280"
        initial={{ opacity: 0, scale: 0.68 }}
        animate={{ opacity: [0, 0.94, 0], scale: [0.68, 1.04, 1.16] }}
        transition={{ duration: 1.18, times: [0, 0.28, 1], ease: "easeOut" }}
      >
        <motion.g
          animate={{ rotate: 160 }}
          transition={{ duration: 1.2, ease: [0.18, 0.86, 0.26, 1] }}
          style={{ transformOrigin: "-34px 12px" }}
        >
          <g transform="translate(-34 12)">
            <PrecisionGear r={66} teeth={10} className="fx-genius-gear is-mint" />
          </g>
        </motion.g>
        <motion.g
          animate={{ rotate: -220 }}
          transition={{ duration: 1.2, ease: [0.18, 0.86, 0.26, 1] }}
          style={{ transformOrigin: "54px -38px" }}
        >
          <g transform="translate(54 -38)">
            <PrecisionGear r={40} teeth={8} className="fx-genius-gear is-white" />
          </g>
        </motion.g>
      </motion.svg>
      <motion.span
        className="fx-genius-ring"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.45, 2.1], opacity: [0, 0.92, 0] }}
        transition={{ delay: 0.14, duration: 0.78, times: [0, 0.26, 1], ease: "easeOut" }}
      />
      <motion.img
        src={catUrl}
        alt=""
        className="fx-genius-mark"
        initial={{ opacity: 0, scale: 0.48 }}
        animate={{ opacity: [0, 0.98, 0.84, 0], scale: [0.48, 1.12, 1.02, 1.18] }}
        transition={{ delay: 0.1, duration: 1.04, times: [0, 0.26, 0.66, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 29. 니아 · 열역학 제2법칙 (고온·저온 이중 와류 + 증기 폭발)

function ThermoSecondLawScene() {
  const catUrl = effectUrl("refined/cut_cat");
  return (
    <div className="fx-sig-thermo">
      <motion.div
        className="fx-thermo-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.92, 0.76, 0] }}
        transition={{ duration: 1.34, times: [0, 0.18, 0.72, 1] }}
      />
      <motion.svg
        className="fx-thermo-vortex"
        viewBox="-150 -150 300 300"
        initial={{ opacity: 0, scale: 0.54 }}
        animate={{ opacity: [0, 0.96, 0], scale: [0.54, 1.08, 1.34] }}
        transition={{ duration: 1.28, times: [0, 0.34, 1], ease: "easeOut" }}
      >
        <motion.path
          d="M 0 -106 A 106 106 0 0 1 92 53"
          className="fx-thermo-arc is-hot"
          animate={{ rotate: 300 }}
          transition={{ duration: 1.26, ease: "easeInOut" }}
          style={{ transformOrigin: "0px 0px" }}
        />
        <motion.path
          d="M 0 106 A 106 106 0 0 1 -92 -53"
          className="fx-thermo-arc is-cold"
          animate={{ rotate: -300 }}
          transition={{ duration: 1.26, ease: "easeInOut" }}
          style={{ transformOrigin: "0px 0px" }}
        />
        <motion.circle
          r="76"
          className="fx-thermo-arc is-hot is-thin"
          animate={{ rotate: -220 }}
          transition={{ duration: 1.26, ease: "easeInOut" }}
          style={{ transformOrigin: "0px 0px" }}
        />
        <motion.circle
          r="56"
          className="fx-thermo-arc is-cold is-thin"
          animate={{ rotate: 240 }}
          transition={{ duration: 1.26, ease: "easeInOut" }}
          style={{ transformOrigin: "0px 0px" }}
        />
      </motion.svg>
      <motion.span
        className="fx-thermo-burst"
        initial={{ scale: 0.16, opacity: 0 }}
        animate={{ scale: [0.16, 1.9, 2.75], opacity: [0, 0.96, 0] }}
        transition={{ delay: 0.24, duration: 0.82, times: [0, 0.24, 1], ease: "easeOut" }}
      />
      <motion.img
        src={catUrl}
        alt=""
        className="fx-thermo-mark"
        initial={{ opacity: 0, scale: 0.56 }}
        animate={{ opacity: [0, 0.98, 0.84, 0], scale: [0.56, 1.12, 1.04, 1.2] }}
        transition={{ delay: 0.12, duration: 1.12, times: [0, 0.26, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 30. 린 · 무간초열 (심연 화로 + 쌍둥이 불기둥 + 암흑 인장)

const INFIN_EMBERS = [
  { x: -24, dx: -6, dy: -46, d: 0.04 },
  { x: -12, dx: 4, dy: -54, d: 0.12 },
  { x: 0, dx: -3, dy: -60, d: 0.08 },
  { x: 14, dx: 5, dy: -52, d: 0.18 },
  { x: 26, dx: 7, dy: -44, d: 0.14 },
  { x: -18, dx: -5, dy: -48, d: 0.24 },
  { x: 18, dx: 6, dy: -50, d: 0.28 },
] as const;

function InfiniteFlameScene() {
  const rinUrl = effectUrl("refined/cut_rin");
  return (
    <div className="fx-sig-infinflame">
      <motion.div
        className="fx-infinflame-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.94, 0.82, 0] }}
        transition={{ duration: 1.32, times: [0, 0.18, 0.72, 1] }}
      />
      {[-22, 22].map((x, i) => (
        <motion.span
          key={i}
          className="fx-infinflame-pillar"
          style={{ left: `calc(50% + ${x}vmin)` }}
          initial={{ scaleY: 0, opacity: 0 }}
          animate={{ scaleY: [0, 1.08, 1.16], opacity: [0, 0.92, 0] }}
          transition={{ delay: i * 0.07, duration: 1.02, times: [0, 0.3, 1], ease: [0.16, 0.88, 0.22, 1] }}
        />
      ))}
      <motion.span
        className="fx-infinflame-seal"
        initial={{ scale: 0.42, rotate: -90, opacity: 0 }}
        animate={{ scale: [0.42, 1.12, 1.28], rotate: [-90, 28, 70], opacity: [0, 0.9, 0] }}
        transition={{ duration: 1.24, times: [0, 0.34, 1], ease: "easeOut" }}
      />
      {INFIN_EMBERS.map((e, i) => (
        <motion.span
          key={i}
          className="fx-infinflame-ember"
          style={{ left: `calc(50% + ${e.x}vmin)` }}
          initial={{ x: 0, y: "0vmin", opacity: 0, scale: 0.6 }}
          animate={{ x: `${e.dx}vmin`, y: `${e.dy}vmin`, opacity: [0, 1, 0], scale: [0.6, 1.25, 0.4] }}
          transition={{ delay: e.d, duration: 0.96, times: [0, 0.26, 1], ease: "easeOut" }}
        />
      ))}
      <motion.img
        src={rinUrl}
        alt=""
        className="fx-infinflame-mark"
        initial={{ opacity: 0, scale: 0.56 }}
        animate={{ opacity: [0, 0.98, 0.86, 0], scale: [0.56, 1.12, 1.06, 1.24] }}
        transition={{ duration: 1.22, times: [0, 0.24, 0.68, 1], ease: "easeOut" }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ 공용 고출력 빔 컴포넌트 (1:1 실제 픽셀, 흐르는 플라즈마, 코어 펄스, 충격 링, 십자 폭발)

type BeamTone = "starlight" | "cyan" | "gold";

const BEAM_SPARK_ANGLES = [-150, -112, -70, -28, 22, 68, 114, 152] as const;

function SuperBeam({
  x1,
  y1,
  x2,
  y2,
  thickness = 58,
  delay = 0.2,
  arrive = 0.16,
  hold = 0.3,
  fade = 0.24,
  tone = "cyan",
  rings = true,
  muzzleStar = true,
  impactStar = true,
}: {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  thickness?: number;
  delay?: number;
  arrive?: number;
  hold?: number;
  fade?: number;
  tone?: BeamTone;
  rings?: boolean;
  muzzleStar?: boolean;
  impactStar?: boolean;
}) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.max(12, Math.hypot(dx, dy));
  const deg = (Math.atan2(dy, dx) * 180) / Math.PI;
  const total = arrive + hold + fade;
  const tArr = arrive / total;
  const tHold = (arrive + hold) / total;
  const tMid = (arrive + hold * 0.48) / total;
  const hitDelay = delay + arrive;

  return (
    <div className={`fx-sbeam is-${tone}`}>
      {/* 1:1 픽셀 회전 빔 샤프트 (화면 비율 왜곡 제로!) */}
      <div
        className="fx-sbeam-shaft"
        style={
          {
            left: x1,
            top: y1,
            width: len,
            height: thickness,
            rotate: `${deg}deg`,
            "--beam-len": `${len}px`,
            "--beam-h": `${thickness}px`,
          } as CSSProperties
        }
      >
        <motion.span
          className="fx-sbeam-bloom"
          initial={{ scaleX: 0, scaleY: 0.45, opacity: 0 }}
          animate={{
            scaleX: [0, 1, 1, 1],
            scaleY: [0.45, 1.38, 1.06, 0.08],
            opacity: [0, 0.95, 0.85, 0],
          }}
          transition={{ delay, duration: total, times: [0, tArr, tHold, 1], ease: [0.12, 0.92, 0.22, 1] }}
        />
        <motion.span
          className="fx-sbeam-body"
          initial={{ scaleX: 0, scaleY: 0.35, opacity: 0 }}
          animate={{
            scaleX: [0, 1, 1, 1],
            scaleY: [0.35, 1.24, 0.9, 1.12, 0.06],
            opacity: [0, 1, 0.96, 0.88, 0],
          }}
          transition={{ delay, duration: total, times: [0, tArr, tMid, tHold, 1], ease: [0.12, 0.92, 0.22, 1] }}
        />
        <motion.span
          className="fx-sbeam-stream"
          initial={{ scaleX: 0, opacity: 0 }}
          animate={{
            scaleX: [0, 1, 1, 1],
            opacity: [0, 0.92, 0.84, 0],
          }}
          transition={{ delay, duration: total, times: [0, tArr, tHold, 1], ease: [0.12, 0.92, 0.22, 1] }}
        />
        <motion.span
          className="fx-sbeam-core"
          initial={{ scaleX: 0, scaleY: 0.4, opacity: 0 }}
          animate={{
            scaleX: [0, 1, 1, 1],
            scaleY: [0.4, 1.4, 0.82, 1.22, 0.04],
            opacity: [0, 1, 1, 0.94, 0],
          }}
          transition={{ delay, duration: total, times: [0, tArr, tMid, tHold, 1], ease: [0.12, 0.92, 0.22, 1] }}
        />
        {/* 발사구 → 피격 지점으로 훑고 나가는 수직 충격파 링 */}
        {rings &&
          [0, 0.09].map((rd, i) => (
            <motion.span
              key={i}
              className="fx-sbeam-ring"
              initial={{ x: 10, scaleY: 0.42, opacity: 0 }}
              animate={{ x: len * 0.96, scaleY: [0.42, 1.48, 1.85], opacity: [0, 0.98, 0] }}
              transition={{ delay: delay + rd, duration: arrive + 0.22, ease: [0.22, 0.78, 0.36, 1] }}
            />
          ))}
      </div>

      {/* 발사구 십자 광휘 */}
      {muzzleStar && (
        <motion.span
          className="fx-sbeam-star is-muzzle"
          style={{ left: x1, top: y1, width: thickness * 2.5, height: thickness * 2.5 }}
          initial={{ scale: 0.2, rotate: -18, opacity: 0 }}
          animate={{ scale: [0.2, 1.32, 0.92, 0.28], rotate: [-18, 12, 24, 38], opacity: [0, 1, 0.86, 0] }}
          transition={{ delay: Math.max(0, delay - 0.06), duration: total + 0.06, times: [0, 0.22, 0.68, 1], ease: "easeOut" }}
        />
      )}

      {/* 착탄 지점: 십자 폭발 + 충격 링 + 방사 스파크 */}
      {impactStar && (
        <>
          <motion.span
            className="fx-sbeam-impact-core"
            style={{ left: x2, top: y2, width: thickness * 2.4, height: thickness * 2.4 }}
            initial={{ scale: 0.16, opacity: 0 }}
            animate={{ scale: [0.16, 1.38, 1.85], opacity: [0, 1, 0] }}
            transition={{ delay: hitDelay, duration: hold + fade + 0.06, times: [0, 0.2, 1], ease: "easeOut" }}
          />
          <motion.span
            className="fx-sbeam-star is-impact"
            style={{ left: x2, top: y2, width: thickness * 3.2, height: thickness * 3.2 }}
            initial={{ scale: 0.2, rotate: 14, opacity: 0 }}
            animate={{ scale: [0.2, 1.4, 0.72], rotate: [14, 4, -12], opacity: [0, 1, 0] }}
            transition={{ delay: hitDelay, duration: hold + fade, times: [0, 0.24, 1], ease: "easeOut" }}
          />
          <motion.span
            className="fx-sbeam-shockring"
            style={{ left: x2, top: y2, width: thickness * 2.6, height: thickness * 2.6 }}
            initial={{ scale: 0.22, opacity: 0 }}
            animate={{ scale: [0.22, 1.48, 2.2], opacity: [0, 0.96, 0] }}
            transition={{ delay: hitDelay, duration: hold + fade + 0.04, times: [0, 0.24, 1], ease: "easeOut" }}
          />
          {BEAM_SPARK_ANGLES.map((ang, i) => {
            const rad = (ang * Math.PI) / 180;
            const dist = thickness * (1.7 + (i % 2) * 0.75);
            return (
              <motion.span
                key={i}
                className="fx-sbeam-spark"
                style={{ left: x2, top: y2, rotate: `${ang}deg`, width: Math.max(18, thickness * 0.56) }}
                initial={{ x: 0, y: 0, scaleX: 0.4, opacity: 0 }}
                animate={{ x: Math.cos(rad) * dist, y: Math.sin(rad) * dist, scaleX: [0.4, 1.35, 0.2], opacity: [0, 1, 0] }}
                transition={{ delay: hitDelay + (i % 3) * 0.02, duration: 0.34, ease: "easeOut" }}
              />
            );
          })}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 리타 일반 기술: 스타라이트 (거대 백·청·분홍 성광 빔)

/** 실제 보드 위 시전 카드 중심 → 상대 명치(bodyRect) 중심의 화면 비율 좌표(0~1)를 측정한다. */
function useBeamEndpoints(cutin: CutIn) {
  return useState(() => {
    const rivalSide = cutin.side === "p1" ? "p2" : "p1";
    const fieldSel = cutin.mine ? ".field-me .battle-zone" : ".field-opp .battle-zone";
    const cardEl =
      (cutin.card?.instance_id ? cardRectAnywhere(cutin.card.instance_id) : null) ??
      document.querySelector<HTMLElement>(fieldSel)?.getBoundingClientRect() ??
      null;
    const targetEl = bodyRect(rivalSide);
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const sx = cardEl ? (cardEl.left + cardEl.width / 2) / vw : 0.5;
    const sy = cardEl ? (cardEl.top + cardEl.height / 2) / vh : cutin.mine ? 0.62 : 0.38;
    const tx = targetEl ? (targetEl.left + targetEl.width / 2) / vw : 0.5;
    const ty = targetEl ? (targetEl.top + targetEl.height / 2) / vh : cutin.mine ? 0.08 : 0.92;
    return { sx, sy, tx, ty };
  })[0];
}

function StarlightBeamCue({ cutin }: { cutin: CutIn }) {
  const { sx, sy, tx, ty } = useBeamEndpoints(cutin);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 720;
  const x1 = sx * vw;
  const y1 = sy * vh;
  const x2 = tx * vw;
  const y2 = ty * vh;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  // 1:1 실제 픽셀 법선 벡터로 나선형 청·분홍 리본을 왜곡 없이 매끄럽게 감는다
  const nx = -dy / len;
  const ny = dx / len;
  const amp = Math.min(82, Math.max(46, len * 0.14));
  const pt = (t: number, off: number) => `${(x1 + dx * t + nx * off).toFixed(1)} ${(y1 + dy * t + ny * off).toFixed(1)}`;
  const blueRibbon = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${pt(0.22, -amp)}, ${pt(0.48, amp)}, ${pt(0.72, -amp * 0.66)} S ${pt(0.92, amp * 0.28)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  const pinkRibbon = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${pt(0.22, amp)}, ${pt(0.48, -amp)}, ${pt(0.72, amp * 0.66)} S ${pt(0.92, -amp * 0.28)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  return (
    <div
      className="fx-sig-starbeam"
      style={
        {
          "--beam-start-x": `${sx * 100}%`,
          "--beam-start-y": `${sy * 100}%`,
          "--beam-end-x": `${tx * 100}%`,
          "--beam-end-y": `${ty * 100}%`,
        } as CSSProperties
      }
    >
      <motion.div
        className="fx-starbeam-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.68, 0.5, 0] }}
        transition={{ duration: 0.98, times: [0, 0.24, 0.68, 1] }}
      />
      {/* 회전하는 이중 금빛·분홍 마법진 포구(응축 → 발사) */}
      <motion.span
        className="fx-starbeam-muzzle"
        initial={{ scale: 1.5, rotate: -40, opacity: 0 }}
        animate={{ scale: [1.5, 0.88, 1.38, 1.05], rotate: [-40, 28, 72, 120], opacity: [0, 1, 0.92, 0] }}
        transition={{ duration: 0.92, times: [0, 0.22, 0.54, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-starbeam-muzzle-core"
        initial={{ scale: 0.16, opacity: 0 }}
        animate={{ scale: [0.16, 1.48, 1.12, 0.2], opacity: [0, 1, 0.94, 0] }}
        transition={{ duration: 0.9, times: [0, 0.22, 0.62, 1], ease: "easeOut" }}
      />
      {/* 메인 고출력 성광 빔 (1:1 픽셀, 0.20s 발사 → 0.36s 착탄) */}
      <SuperBeam
        x1={x1}
        y1={y1}
        x2={x2}
        y2={y2}
        thickness={Math.min(82, Math.max(54, Math.min(vw, vh) * 0.095))}
        delay={0.2}
        arrive={0.16}
        hold={0.3}
        fade={0.26}
        tone="starlight"
        rings
        muzzleStar
        impactStar
      />
      {/* 1:1 실제 픽셀 나선형 청·분홍 리본 */}
      <svg className="fx-starbeam-svg" viewBox={`0 0 ${vw} ${vh}`}>
        <motion.path
          d={blueRibbon}
          className="fx-starbeam-ribbon is-blue"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: [0, 0, 1, 1], opacity: [0, 0, 0.96, 0] }}
          transition={{ duration: 0.96, times: [0, 0.22, 0.4, 1], ease: [0.12, 0.9, 0.22, 1] }}
        />
        <motion.path
          d={pinkRibbon}
          className="fx-starbeam-ribbon is-pink"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: [0, 0, 1, 1], opacity: [0, 0, 0.96, 0] }}
          transition={{ duration: 0.96, times: [0, 0.22, 0.4, 1], ease: [0.12, 0.9, 0.22, 1] }}
        />
      </svg>
    </div>
  );
}

// ------------------------------------------------------------------ 리타 일반 기술: 슈팅스타 (다중 마법진 + 곡선 광선 일제 사출)

const SHOOT_CIRCLES = [
  { dx: -0.28, dy: -0.02, bend: -0.14, d: 0.16 },
  { dx: -0.21, dy: -0.12, bend: -0.1, d: 0.2 },
  { dx: -0.135, dy: 0.055, bend: -0.08, d: 0.24 },
  { dx: 0.28, dy: -0.02, bend: 0.14, d: 0.18 },
  { dx: 0.21, dy: -0.12, bend: 0.1, d: 0.22 },
  { dx: 0.135, dy: 0.055, bend: 0.08, d: 0.26 },
] as const;

function ShootingStarVolleyCue({ cutin }: { cutin: CutIn }) {
  const { sx, sy, tx, ty } = useBeamEndpoints(cutin);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 720;
  const baseX = sx * vw;
  const baseY = sy * vh;
  const endX = tx * vw;
  const endY = ty * vh;
  const dir = cutin.mine ? -1 : 1;
  const clampedX = (v: number) => Math.max(vw * 0.06, Math.min(vw * 0.94, v));
  const clampedY = (v: number) => Math.max(vh * 0.08, Math.min(vh * 0.92, v));
  return (
    <div
      className="fx-sig-shootvolley"
      style={{ "--shoot-end-x": `${tx * 100}%`, "--shoot-end-y": `${ty * 100}%` } as CSSProperties}
    >
      <motion.div
        className="fx-shootvolley-wash"
        initial={{ opacity: 0 }}
        animate={{ opacity: [0, 0.56, 0.42, 0] }}
        transition={{ duration: 1.04, times: [0, 0.22, 0.68, 1] }}
      />
      {/* 공중 마법진 6개 (실제 카드 주변에 배치, 비율 왜곡 없는 정원 HTML 레이어) */}
      {SHOOT_CIRCLES.map((c, i) => {
        const cx = clampedX(baseX + c.dx * vw);
        const cy = clampedY(baseY - dir * c.dy * vh);
        return (
          <motion.span
            key={`circle-${i}`}
            className="fx-shoot-circle-disc"
            style={{ left: cx, top: cy }}
            initial={{ scale: 0.2, rotate: -40, opacity: 0 }}
            animate={{ scale: [0.2, 1.18, 1, 0.68], rotate: [-40, 28, 72, 110], opacity: [0, 0.98, 0.9, 0] }}
            transition={{ delay: i * 0.025, duration: 0.86, times: [0, 0.24, 0.72, 1], ease: "easeOut" }}
          />
        );
      })}
      {/* 1:1 실제 픽셀 곡선 광선 (왜곡 없는 둥근 끝 + 흐르는 플라즈마 대시) */}
      <svg className="fx-shootvolley-svg" viewBox={`0 0 ${vw} ${vh}`}>
        {SHOOT_CIRCLES.map((c, i) => {
          const cx = clampedX(baseX + c.dx * vw);
          const cy = clampedY(baseY - dir * c.dy * vh);
          const ctrlX = cx + c.bend * vw * 0.58;
          const ctrlY = cy + (endY - cy) * 0.48;
          const beamD = `M ${cx.toFixed(1)} ${cy.toFixed(1)} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)}, ${endX.toFixed(1)} ${endY.toFixed(1)}`;
          const totalDur = 0.56 - c.d + 0.34;
          const arrFrac = (0.56 - c.d) / totalDur;
          return (
            <g key={i}>
              <motion.path
                d={beamD}
                className="fx-shoot-beam-glow"
                initial={{ pathLength: 0, opacity: 0 }}
                animate={{ pathLength: [0, 1, 1], opacity: [0, 0.95, 0] }}
                transition={{ delay: c.d, duration: totalDur, times: [0, arrFrac, 1], ease: [0.2, 0.72, 0.32, 1] }}
              />
              <motion.path
                d={beamD}
                className="fx-shoot-beam-pink"
                initial={{ pathLength: 0, opacity: 0 }}
                animate={{ pathLength: [0, 1, 1], opacity: [0, 0.84, 0] }}
                transition={{ delay: c.d + 0.015, duration: totalDur - 0.04, times: [0, arrFrac, 1], ease: [0.2, 0.72, 0.32, 1] }}
              />
              <motion.path
                d={beamD}
                className="fx-shoot-beam-stream"
                initial={{ pathLength: 0, opacity: 0 }}
                animate={{ pathLength: [0, 1, 1], opacity: [0, 0.96, 0] }}
                transition={{ delay: c.d, duration: totalDur - 0.04, times: [0, arrFrac, 1], ease: [0.2, 0.72, 0.32, 1] }}
              />
              <motion.path
                d={beamD}
                className="fx-shoot-beam-core"
                initial={{ pathLength: 0, opacity: 0 }}
                animate={{ pathLength: [0, 1, 1], opacity: [0, 1, 0] }}
                transition={{ delay: c.d, duration: totalDur - 0.06, times: [0, arrFrac, 1], ease: [0.2, 0.72, 0.32, 1] }}
              />
            </g>
          );
        })}
      </svg>
      {/* 0.56s 상대 명치 착탄 십자광 + 충격파 링 + 방사 스파크 */}
      <motion.span
        className="fx-shoot-impact"
        initial={{ scale: 0.16, opacity: 0 }}
        animate={{ scale: [0.16, 1.65, 2.4], opacity: [0, 1, 0] }}
        transition={{ delay: 0.56, duration: 0.5, times: [0, 0.22, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-sbeam-star is-impact is-starlight"
        style={{ left: endX, top: endY, width: 176, height: 176 }}
        initial={{ scale: 0.2, rotate: 18, opacity: 0 }}
        animate={{ scale: [0.2, 1.38, 0.68], rotate: [18, 0, -18], opacity: [0, 1, 0] }}
        transition={{ delay: 0.56, duration: 0.48, times: [0, 0.24, 1], ease: "easeOut" }}
      />
      <motion.span
        className="fx-shoot-ring"
        initial={{ scale: 0.2, opacity: 0 }}
        animate={{ scale: [0.2, 1.55, 2.35], opacity: [0, 0.96, 0] }}
        transition={{ delay: 0.56, duration: 0.52, times: [0, 0.24, 1], ease: "easeOut" }}
      />
      {BEAM_SPARK_ANGLES.map((ang, i) => {
        const rad = (ang * Math.PI) / 180;
        const dist = 104 + (i % 2) * 44;
        return (
          <motion.span
            key={`sspark-${i}`}
            className="fx-sbeam-spark is-starlight"
            style={{ left: endX, top: endY, rotate: `${ang}deg`, width: 34 }}
            initial={{ x: 0, y: 0, scaleX: 0.4, opacity: 0 }}
            animate={{ x: Math.cos(rad) * dist, y: Math.sin(rad) * dist, scaleX: [0.4, 1.35, 0.2], opacity: [0, 1, 0] }}
            transition={{ delay: 0.56 + (i % 3) * 0.02, duration: 0.34, ease: "easeOut" }}
          />
        );
      })}
    </div>
  );
}

// ------------------------------------------------------------------ 니아 전용: 라이! & 레피! 로봇 팔 연출 (오프라인 3D 셀셰이딩 렌더링 스프라이트)

type RaiRefiMode = "gatling" | "cannon" | "rush" | "screw" | "drill" | "chop" | "rocket" | "catch" | "bounce" | "nyang" | "bomber" | "blast" | "sorry" | "burst_ray" | "fire_rail";
type RaiRefiPose = "fist" | "screw" | "shield" | "cannon" | "blast" | "chop" | "grab" | "drill";

/** 오프라인 3D 셀셰이딩 스튜디오(scripts/nia_3d_studio.html)에서 추출한 투명 WebP 스프라이트 */
function RaiSprite({ pose, size = 148, flip = false, spin = false }: { pose: RaiRefiPose; size?: number; flip?: boolean; spin?: boolean }) {
  return (
    <span className="fx-rai-flip" style={flip ? { transform: "scaleX(-1)" } : undefined}>
      <img
        src={effectUrl(`refined/cut_nia_${pose}`)}
        alt=""
        className={`fx-rai-sprite ${spin ? "is-spin" : ""}`}
        width={size}
        height={size}
        draggable={false}
      />
    </span>
  );
}

function RaiRefiCue({ cutin, mode }: { cutin: CutIn; mode: RaiRefiMode }) {
  const { sx, sy, tx, ty } = useBeamEndpoints(cutin);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 720;
  const startX = sx * vw;
  const startY = sy * vh;
  const endX = tx * vw;
  const endY = ty * vh;
  const dx = endX - startX;
  const dy = endY - startY;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI + 90;

  useEffect(() => {
    const timers: number[] = [];
    if (mode === "gatling") {
      [80, 170, 260, 350, 440].forEach((ms) => timers.push(window.setTimeout(() => playFxSound("wpn_pierce", { gain: 0.42 }), ms)));
      timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.6 }), 500));
    } else if (mode === "cannon") {
      timers.push(window.setTimeout(() => playFxSound("wpn_magic", { gain: 0.62 }), 60));
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.66 }), 300));
    } else if (mode === "rush") {
      [140, 290, 440].forEach((ms) => timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.64 }), ms)));
    } else if (mode === "drill" || mode === "screw") {
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.56 }), 80));
      timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.66 }), mode === "drill" ? 400 : 360));
    } else if (mode === "rocket") {
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.68 }), 80));
      timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.72 }), 460));
    } else if (mode === "chop") {
      timers.push(window.setTimeout(() => playFxSound("wpn_heavy_slash", { gain: 0.62 }), 160));
    } else if (mode === "catch") {
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.68 }), 360));
    } else if (mode === "bounce") {
      timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.68 }), 340));
    } else if (mode === "nyang") {
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.56 }), 80));
    } else if (mode === "bomber") {
      timers.push(window.setTimeout(() => playFxSound("wpn_punch", { gain: 0.62 }), 220));
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.72 }), 360));
    } else if (mode === "blast") {
      timers.push(window.setTimeout(() => playFxSound("wpn_magic", { gain: 0.58 }), 60));
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.64 }), 320));
    } else if (mode === "sorry") {
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.42 }), 60));
    } else if (mode === "burst_ray") {
      [40, 110, 180].forEach((ms) => timers.push(window.setTimeout(() => playFxSound("wpn_magic", { gain: 0.44 }), ms)));
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.54 }), 380));
    } else if (mode === "fire_rail") {
      timers.push(window.setTimeout(() => playFxSound("wpn_fire", { gain: 0.62 }), 60));
    }
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [mode]);

  return (
    <div className="fx-sig-rairefi">
      {/* 1) 라이! 개틀링!: 포구 그래픽 없이 총구 섬광과 7연사 탄환만 발사 (카드는 제자리에) */}
      {mode === "gatling" && (
        <>
          <motion.span
            className="fx-rai-muzzle"
            style={{ left: startX, top: startY }}
            initial={{ scale: 0.3, opacity: 0 }}
            animate={{ scale: [0.3, 1.35, 0.6, 1.4, 0.7, 1.35, 0], opacity: [0, 1, 0.5, 1, 0.5, 1, 0] }}
            transition={{ delay: 0.08, duration: 0.54 }}
          />
          {[0, 1, 2, 3, 4, 5, 6].map((i) => {
            const ox = (i % 3 - 1) * 26;
            const d = 0.09 + i * 0.06;
            return (
              <motion.span
                key={`bullet-${i}`}
                className="fx-rai-tracer"
                style={{ left: startX, top: startY, rotate: `${angle}deg` }}
                initial={{ x: ox * 0.3, y: 0, opacity: 0, scaleY: 0.5 }}
                animate={{ x: dx + ox, y: dy, opacity: [0, 1, 1, 0], scaleY: [0.5, 1.5, 1.2, 0.4] }}
                transition={{ delay: d, duration: 0.18, ease: "easeIn" }}
              />
            );
          })}
          <motion.span
            className="fx-rai-impact is-fire"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.55, 2.2], opacity: [0, 0.96, 0] }}
            transition={{ delay: 0.48, duration: 0.4, ease: "easeOut" }}
          />
        </>
      )}

      {/* 2) 라이! 레피! 캐논!: 쌍둥이 오픈 팜에서 고출력 시안 쌍광선 발사 */}
      {mode === "cannon" && (
        <>
          {[-68, 68].map((ox, i) => (
            <motion.div
              key={`can-${i}`}
              className="fx-rai-arm"
              style={{ left: startX + ox, top: startY, rotate: `${angle}deg` }}
              initial={{ scale: 0.52, opacity: 0 }}
              animate={{ scale: [0.52, 1.08, 1, 0.85], opacity: [0, 1, 1, 0] }}
              transition={{ duration: 0.92, times: [0, 0.2, 0.72, 1] }}
            >
              <RaiSprite pose="cannon" size={142} flip={i === 1} />
            </motion.div>
          ))}
          {[-68, 68].map((ox, i) => (
            <SuperBeam
              key={`cbeam-${i}`}
              x1={startX + ox}
              y1={startY}
              x2={endX}
              y2={endY}
              thickness={42}
              delay={0.26}
              arrive={0.18}
              hold={0.26}
              fade={0.22}
              tone="cyan"
              rings
              muzzleStar
              impactStar={i === 0}
            />
          ))}
        </>
      )}

      {/* 3) 라이! 레피! 러시!: 좌우 사선 펀치 후 중앙 피니시 3연타 돌진 */}
      {mode === "rush" &&
        [
          { ox: -56, d: 0.04, flip: false, pose: "screw" as const, size: 154 },
          { ox: 56, d: 0.17, flip: true, pose: "screw" as const, size: 154 },
          { ox: 0, d: 0.3, flip: false, pose: "fist" as const, size: 192 },
        ].map((fist, i) => (
          <motion.div
            key={`rush-${i}`}
            className="fx-rai-arm"
            style={{ left: startX + fist.ox, top: startY, rotate: `${angle}deg` }}
            initial={{ x: 0, y: 0, scale: 0.65, opacity: 0 }}
            animate={{ x: dx - fist.ox * 0.65, y: dy, scale: [0.65, 1.12, 1.24, 0.95], opacity: [0, 1, 1, 0] }}
            transition={{ delay: fist.d, duration: 0.28, ease: [0.22, 0.86, 0.28, 1] }}
          >
            <RaiSprite pose={fist.pose} size={fist.size} flip={fist.flip} />
          </motion.div>
        ))}

      {/* 4) 레피! 스크류! / 라이! 레피! 로켓!: 거대 로봇 팔 돌진 + 회전/화염 꼬리 */}
      {(mode === "screw" || mode === "rocket") && (
        <>
          {(mode === "rocket" ? [-52, 52] : [0]).map((ox, i) => (
            <motion.div
              key={`arm-${i}`}
              className="fx-rai-arm"
              style={{ left: startX + ox, top: startY, rotate: `${angle}deg` }}
              initial={{ x: 0, y: 0, scale: 0.6, opacity: 0 }}
              animate={{ x: dx - ox * 0.5, y: dy, scale: [0.6, 1.2, 1.38, 1.05], opacity: [0, 1, 1, 0] }}
              transition={{ delay: i * 0.05, duration: mode === "rocket" ? 0.54 : 0.48, ease: [0.24, 0.82, 0.26, 1] }}
            >
              {mode === "rocket" && <span className="fx-rai-thruster" />}
              <RaiSprite pose={mode === "rocket" ? "fist" : "screw"} size={mode === "rocket" ? 164 : 186} flip={i === 1} />
            </motion.div>
          ))}
          <motion.span
            className={`fx-rai-impact ${mode === "rocket" ? "is-fire" : ""}`}
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.85, 2.6], opacity: [0, 1, 0] }}
            transition={{ delay: mode === "rocket" ? 0.44 : 0.36, duration: 0.46, ease: "easeOut" }}
          />
        </>
      )}

      {/* 5) 레피! 드릴!: 초대형 은백색 나선 드릴 돌진 */}
      {mode === "drill" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY, rotate: `${angle}deg` }}
            initial={{ x: 0, y: 0, scale: 0.58, opacity: 0 }}
            animate={{ x: dx, y: dy, scale: [0.58, 1.24, 1.34, 1.05], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.52, ease: [0.2, 0.84, 0.26, 1] }}
          >
            <RaiSprite pose="drill" size={184} spin />
          </motion.div>
          <motion.span
            className="fx-rai-impact"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.7, 2.4], opacity: [0, 0.98, 0] }}
            transition={{ delay: 0.4, duration: 0.44, ease: "easeOut" }}
          />
        </>
      )}

      {/* 6) 라이! 촙!: 내 카드 쪽에서 출발해 상대를 내리치는 수도 */}
      {mode === "chop" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY, rotate: `${angle}deg` }}
            initial={{ x: 0, y: 0, scale: 0.72, opacity: 0 }}
            animate={{ x: dx, y: dy, scale: [0.72, 1.24, 1.32, 1.04], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.46, ease: [0.18, 0.92, 0.26, 1] }}
          >
            <RaiSprite pose="chop" size={196} />
          </motion.div>
          <motion.span
            className="fx-rai-impact"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.55, 2.2], opacity: [0, 0.96, 0] }}
            transition={{ delay: 0.3, duration: 0.4, ease: "easeOut" }}
          />
        </>
      )}

      {/* 7) 라이! 레피! 캐치!: 내 카드 좌우에서 동시에 뻗어 나와 상대를 붙잡는 협공 클램프 */}
      {mode === "catch" && (
        <>
          {[-1, 1].map((side) => (
            <motion.div
              key={side}
              className="fx-rai-arm"
              style={{ left: startX + side * 66, top: startY, rotate: `${angle + side * 22}deg` }}
              initial={{ x: 0, y: 0, opacity: 0, scale: 0.68 }}
              animate={{
                x: [0, side * 120, dx - side * 18],
                y: [0, dy * 0.45, dy],
                opacity: [0, 1, 1, 0],
                scale: [0.68, 1.08, 1.24, 0.98],
              }}
              transition={{ duration: 0.56, times: [0, 0.42, 0.72, 1], ease: [0.2, 0.88, 0.28, 1] }}
            >
              <RaiSprite pose="grab" size={178} flip={side > 0} />
            </motion.div>
          ))}
          <motion.span
            className="fx-rai-impact"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.6, 2.3], opacity: [0, 0.96, 0] }}
            transition={{ delay: 0.36, duration: 0.42, ease: "easeOut" }}
          />
        </>
      )}

      {/* 8) 라이! 바운스! (ST1-003): 화이트 손등 코어가 보이는 거대 주먹 내리찍기 */}
      {mode === "bounce" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY, rotate: `${angle + 18}deg` }}
            initial={{ x: -24, y: -40, scale: 0.66, opacity: 0 }}
            animate={{ x: dx, y: dy, scale: [0.66, 1.24, 1.38, 1.06], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.46, ease: [0.18, 0.88, 0.24, 1] }}
          >
            <RaiSprite pose="fist" size={196} />
          </motion.div>
          <motion.span
            className="fx-rai-impact"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.75, 2.45], opacity: [0, 0.98, 0] }}
            transition={{ delay: 0.34, duration: 0.44, ease: "easeOut" }}
          />
        </>
      )}

      {/* 9) 니야아앙 (ST1-010): 거대 손등 방패벽 (트윈 하늘색 8자 코어 정면 전개) */}
      {mode === "nyang" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY + (cutin.mine ? -28 : 28) }}
            initial={{ y: cutin.mine ? 70 : -70, scale: 0.68, opacity: 0 }}
            animate={{ y: [cutin.mine ? 70 : -70, 0, 0], scale: [0.68, 1.12, 1.06, 0.96], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.82, times: [0, 0.22, 0.72, 1], ease: [0.18, 0.88, 0.28, 1] }}
          >
            <RaiSprite pose="shield" size={236} />
          </motion.div>
          <motion.span
            className="fx-rai-impact"
            style={{ left: startX, top: startY + (cutin.mine ? -28 : 28) }}
            initial={{ scale: 0.35, opacity: 0 }}
            animate={{ scale: [0.35, 1.4, 1.9], opacity: [0, 0.72, 0] }}
            transition={{ delay: 0.14, duration: 0.52, ease: "easeOut" }}
          />
        </>
      )}

      {/* 10) 라이! 레피! 봄버! (ST1-007): 주먹 충돌 직후 초대형 화염 폭발 */}
      {mode === "bomber" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY, rotate: `${angle}deg` }}
            initial={{ x: 0, y: 0, scale: 0.6, opacity: 0 }}
            animate={{ x: dx, y: dy, scale: [0.6, 1.24, 1.38, 1.08], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.44, ease: [0.22, 0.86, 0.26, 1] }}
          >
            <RaiSprite pose="fist" size={188} />
          </motion.div>
          <motion.span
            className="fx-rai-impact is-fire"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.22, opacity: 0 }}
            animate={{ scale: [0.22, 2.35, 3.2], opacity: [0, 1, 0] }}
            transition={{ delay: 0.32, duration: 0.58, ease: "easeOut" }}
          />
        </>
      )}

      {/* 11) 라이! 레피! 블래스트! (PMP-AT-013): 손가락 5개 끝 포구에서 고출력 시안 5연사 빔 */}
      {mode === "blast" && (
        <>
          <motion.div
            className="fx-rai-arm"
            style={{ left: startX, top: startY, rotate: `${angle}deg` }}
            initial={{ scale: 0.56, opacity: 0 }}
            animate={{ scale: [0.56, 1.12, 1.06, 0.88], opacity: [0, 1, 1, 0] }}
            transition={{ duration: 0.96, times: [0, 0.2, 0.72, 1] }}
          >
            <RaiSprite pose="blast" size={186} />
          </motion.div>
          {[-78, -36, 0, 36, 78].map((ox, i) => (
            <SuperBeam
              key={`bbeam-${i}`}
              x1={startX + ox}
              y1={startY}
              x2={endX + ox * 0.22}
              y2={endY}
              thickness={22}
              delay={0.22 + i * 0.025}
              arrive={0.16}
              hold={0.22}
              fade={0.22}
              tone="cyan"
              rings={i === 2}
              muzzleStar
              impactStar={i === 2}
            />
          ))}
        </>
      )}

      {/* 12) 죄송합니다아아아앗! (UNC-AT-013): 회피 시 등 뒤에서 펼쳐지는 쌍둥이 오픈 팜 */}
      {mode === "sorry" &&
        [-1, 1].map((side) => (
          <motion.div
            key={`sorry-${side}`}
            className="fx-rai-arm"
            style={{ left: startX + side * 96, top: startY, rotate: `${side * -20}deg` }}
            initial={{ y: 24, scale: 0.54, opacity: 0 }}
            animate={{ y: [24, -10, -18], scale: [0.54, 1.02, 0.9], opacity: [0, 0.92, 0] }}
            transition={{ duration: 0.58, times: [0, 0.28, 1], ease: "easeOut" }}
          >
            <RaiSprite pose="grab" size={146} flip={side > 0} />
          </motion.div>
        ))}

      {/* 13) 버스트 레이 (ST1-006): 카드 주변 여러 광원에서 상대에게 일제 발사하는 황금·시안 고출력 레이저 */}
      {mode === "burst_ray" && (() => {
        const emitters = [
          { ox: -155, oy: -40, d: 0.04 },
          { ox: -95, oy: -115, d: 0.08 },
          { ox: 0, oy: -140, d: 0.12 },
          { ox: 95, oy: -115, d: 0.09 },
          { ox: 155, oy: -40, d: 0.05 },
        ];
        const dir = cutin.mine ? 1 : -1;
        return (
          <>
            {emitters.map((em, i) => (
              <motion.span
                key={`em-${i}`}
                className="fx-rai-emitter"
                style={{ left: startX + em.ox, top: startY + em.oy * dir }}
                initial={{ scale: 0.2, opacity: 0 }}
                animate={{ scale: [0.2, 1.28, 1.05, 0.36], opacity: [0, 1, 0.96, 0] }}
                transition={{ delay: em.d, duration: 0.74, times: [0, 0.22, 0.72, 1], ease: "easeOut" }}
              />
            ))}
            {emitters.map((em, i) => (
              <SuperBeam
                key={`bray-${i}`}
                x1={startX + em.ox}
                y1={startY + em.oy * dir}
                x2={endX}
                y2={endY}
                thickness={24}
                delay={0.18 + em.d}
                arrive={0.16}
                hold={0.2}
                fade={0.22}
                tone="gold"
                rings={i === 2}
                muzzleStar
                impactStar={i === 2}
              />
            ))}
          </>
        );
      })()}

      {/* 14) 레피! 파이어! (ST1-008): 카드 아래를 가로지르는 화이트-시안 팔 레일 + 추진 화염 궤적 */}
      {mode === "fire_rail" && (
        <>
          <svg className="fx-shootvolley-svg" viewBox="0 0 1000 1000" preserveAspectRatio="none">
            <motion.path
              d={`M ${((startX / vw) * 1000).toFixed(1)} ${((startY / vh) * 1000).toFixed(1)} L ${((endX / vw) * 1000).toFixed(1)} ${((endY / vh) * 1000).toFixed(1)}`}
              className="fx-rai-fire-rail"
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1], opacity: [0, 0.94, 0] }}
              transition={{ duration: 0.62, times: [0, 0.36, 1], ease: "easeOut" }}
            />
          </svg>
          <motion.span
            className="fx-rai-impact is-fire"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.24, opacity: 0 }}
            animate={{ scale: [0.24, 1.95, 2.8], opacity: [0, 1, 0] }}
            transition={{ delay: 0.16, duration: 0.48, ease: "easeOut" }}
          />
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 비올라 전용: 일러스트 기반 투사체·충격파·가시·무대 춤 연출

type ViolaMode =
  | "dart"
  | "prelude"
  | "fortissimo"
  | "adagio"
  | "accent"
  | "needles"
  | "prison"
  | "arabesque"
  | "shadow_cut"
  | "crescent"
  | "mirror_kick"
  | "divertissement"
  | "pirouette"
  | "battement"
  | "bad_catch"
  | "prep"
  | "nocturne";

const VIOLA_SHARDS = [
  { dx: -118, dy: -66, rot: -32, s: 1.1 },
  { dx: 124, dy: -52, rot: 26, s: 1.25 },
  { dx: -96, dy: 72, rot: 48, s: 0.95 },
  { dx: 108, dy: 64, rot: -38, s: 1.05 },
  { dx: -14, dy: -108, rot: 14, s: 0.9 },
  { dx: 26, dy: 96, rot: -20, s: 1.0 },
] as const;

function ViolaCue({ cutin, mode }: { cutin: CutIn; mode: ViolaMode }) {
  const { sx, sy, tx, ty } = useBeamEndpoints(cutin);
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 720;
  const startX = sx * vw;
  const startY = sy * vh;
  const endX = tx * vw;
  const endY = ty * vh;
  const dx = endX - startX;
  const dy = endY - startY;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI;
  const selfSpot = mode === "prep" || mode === "nocturne";
  const cx = selfSpot ? startX : endX;
  const cy = selfSpot ? startY : endY;

  useEffect(() => {
    const timers: number[] = [];
    if (mode === "dart") {
      [40, 110, 180].forEach((ms) => timers.push(window.setTimeout(() => playFxSound("wpn_pierce", { gain: 0.44 }), ms)));
    } else if (mode === "prelude") {
      timers.push(window.setTimeout(() => playFxSound("wpn_magic", { gain: 0.56 }), 50));
      timers.push(window.setTimeout(() => playFxSound("wpn_pierce", { gain: 0.52 }), 280));
    } else if (mode === "fortissimo" || mode === "adagio") {
      timers.push(window.setTimeout(() => playFxSound("wpn_magic", { gain: 0.58 }), 60));
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.52 }), 140));
    } else if (mode === "needles" || mode === "prison") {
      timers.push(window.setTimeout(() => playFxSound("wpn_pierce", { gain: 0.58 }), 160));
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.56 }), 340));
    } else if (mode === "shadow_cut" || mode === "crescent") {
      timers.push(window.setTimeout(() => playFxSound("wpn_slash", { gain: 0.56 }), 60));
    } else if (mode === "bad_catch") {
      timers.push(window.setTimeout(() => playFxSound("wpn_clash", { gain: 0.56 }), 140));
    }
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [mode]);

  return (
    <div className="fx-sig-viola">
      {/* 1) 블랙 다트 (ST6-004): 암자색 오브/다트 3발 비행 투사체 */}
      {mode === "dart" && (
        <>
          {[-42, 0, 42].map((ox, i) => (
            <motion.span
              key={`dart-${i}`}
              className="fx-viola-dart"
              style={{ left: startX, top: startY, rotate: `${angle}deg` }}
              initial={{ x: ox * 0.4, y: 0, scale: 0.5, opacity: 0 }}
              animate={{
                x: [ox * 0.4, dx * 0.52 + ox * 1.4, dx],
                y: [0, dy * 0.48 - ox * 0.28, dy],
                scale: [0.5, 1.28, 0.72],
                opacity: [0, 1, 1, 0],
              }}
              transition={{ delay: i * 0.06, duration: 0.34, times: [0, 0.48, 0.9, 1], ease: [0.22, 0.78, 0.3, 1] }}
            />
          ))}
          <motion.span
            className="fx-viola-burst"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.45, 2.05], opacity: [0, 0.95, 0] }}
            transition={{ delay: 0.34, duration: 0.42, ease: "easeOut" }}
          />
        </>
      )}

      {/* 2) 프렐류드 (RFS-AT-035): 손끝에서 뻗는 은자색 음파 링 + 화살 투사체 */}
      {mode === "prelude" && (
        <>
          <motion.span
            className="fx-viola-ring is-silver"
            style={{ left: startX, top: startY, width: 108, height: 108 }}
            initial={{ scale: 0.28, opacity: 0 }}
            animate={{ scale: [0.28, 1.15, 1.6], opacity: [0, 0.96, 0] }}
            transition={{ duration: 0.54, ease: "easeOut" }}
          />
          <motion.span
            className="fx-viola-arrow"
            style={{ left: startX, top: startY, rotate: `${angle}deg` }}
            initial={{ x: 0, y: 0, scaleX: 0.4, opacity: 0 }}
            animate={{ x: dx, y: dy, scaleX: [0.4, 1.35, 0.9], opacity: [0, 1, 1, 0] }}
            transition={{ delay: 0.14, duration: 0.28, ease: [0.16, 0.88, 0.28, 1] }}
          />
          <motion.span
            className="fx-viola-ring is-silver"
            style={{ left: endX, top: endY, width: 164, height: 164 }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.4, 2.05], opacity: [0, 0.98, 0] }}
            transition={{ delay: 0.38, duration: 0.46, ease: "easeOut" }}
          />
        </>
      )}

      {/* 3) 포르티시모 (AWL-AT-043) / 블랑 아다지오 (LMI-AT-032) / 퀵 악센트 (UNC-AT-038): 동심원 음파·충격파 */}
      {(mode === "fortissimo" || mode === "adagio" || mode === "accent") && (
        <>
          {(mode === "accent" ? [0, 0.08] : [0, 0.09, 0.18]).map((d, i) => (
            <motion.span
              key={`sw-${i}`}
              className={`fx-viola-ring ${mode === "adagio" ? "is-silver" : mode === "accent" ? "is-pink" : ""}`}
              style={{
                left: cx,
                top: cy,
                width: mode === "accent" ? 112 + i * 36 : 138 + i * 54,
                height: mode === "accent" ? 112 + i * 36 : 138 + i * 54,
              }}
              initial={{ scale: 0.24, opacity: 0 }}
              animate={{ scale: [0.24, 1.32, 2.15], opacity: [0, 0.98, 0] }}
              transition={{ delay: d, duration: mode === "accent" ? 0.42 : 0.62, times: [0, 0.28, 1], ease: "easeOut" }}
            />
          ))}
          <motion.span
            className="fx-viola-burst"
            style={{ left: cx, top: cy }}
            initial={{ scale: 0.22, opacity: 0 }}
            animate={{ scale: [0.22, 1.3, 1.8], opacity: [0, 0.86, 0] }}
            transition={{ duration: 0.46, ease: "easeOut" }}
          />
        </>
      )}

      {/* 4) 니들 스파이크 (AWL-AT-042): 아래에서 솟구치는 5줄기 보랏빛 수정 가시 */}
      {mode === "needles" && (
        <>
          {[-96, -48, 0, 48, 96].map((ox, i) => (
            <motion.span
              key={`nd-${i}`}
              className="fx-viola-spike"
              style={{ left: endX + ox, top: endY + 56, height: i === 2 ? 210 : i % 2 === 1 ? 168 : 136, rotate: `${(ox / 96) * 14}deg` }}
              initial={{ scaleY: 0, opacity: 0 }}
              animate={{ scaleY: [0, 1.12, 1, 0.2], opacity: [0, 1, 0.92, 0] }}
              transition={{ delay: 0.08 + Math.abs(i - 2) * 0.045, duration: 0.56, times: [0, 0.34, 0.72, 1], ease: [0.18, 0.9, 0.28, 1] }}
            />
          ))}
          <motion.span
            className="fx-viola-burst"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.2, opacity: 0 }}
            animate={{ scale: [0.2, 1.5, 2.0], opacity: [0, 0.9, 0] }}
            transition={{ delay: 0.32, duration: 0.42, ease: "easeOut" }}
          />
        </>
      )}

      {/* 5) 페인 프리즌 (ST6-009): 사방에서 교차해 좁혀 오는 그림자 가시 감옥 */}
      {mode === "prison" && (
        <>
          {[
            { ox: -130, oy: 120, rot: 46, d: 0.06 },
            { ox: 130, oy: 120, rot: -46, d: 0.1 },
            { ox: -130, oy: -120, rot: 134, d: 0.14 },
            { ox: 130, oy: -120, rot: -134, d: 0.18 },
            { ox: 0, oy: 140, rot: 0, d: 0.2 },
          ].map((b, i) => (
            <motion.span
              key={`pr-${i}`}
              className="fx-viola-bar"
              style={{ left: endX + b.ox * 0.65, top: endY + b.oy * 0.65, rotate: `${b.rot}deg` }}
              initial={{ scaleY: 0, opacity: 0 }}
              animate={{ scaleY: [0, 1.15, 1, 0.15], opacity: [0, 1, 0.94, 0] }}
              transition={{ delay: b.d, duration: 0.62, times: [0, 0.32, 0.74, 1], ease: [0.16, 0.88, 0.24, 1] }}
            />
          ))}
          <motion.span
            className="fx-viola-ring"
            style={{ left: endX, top: endY, width: 176, height: 176 }}
            initial={{ scale: 1.5, opacity: 0 }}
            animate={{ scale: [1.5, 0.72, 1.35], opacity: [0, 0.95, 0] }}
            transition={{ delay: 0.26, duration: 0.56, ease: "easeOut" }}
          />
        </>
      )}

      {/* 6) 메르헨 아라베스크 (PMP-AT-029): 세로 무대 조명 + 가시 리본 */}
      {mode === "arabesque" && (
        <>
          {[-90, -30, 30, 90].map((ox, i) => (
            <motion.span
              key={`spot-${i}`}
              className="fx-viola-beam-strip"
              style={{ left: endX + ox, top: endY }}
              initial={{ scaleY: 0, opacity: 0 }}
              animate={{ scaleY: [0, 1, 1], opacity: [0, 0.72, 0] }}
              transition={{ delay: i * 0.04, duration: 0.74, times: [0, 0.28, 1], ease: "easeOut" }}
            />
          ))}
          <motion.span
            className="fx-viola-ring is-pink"
            style={{ left: endX, top: endY, width: 158, height: 158 }}
            initial={{ scale: 0.3, opacity: 0 }}
            animate={{ scale: [0.3, 1.25, 1.85], opacity: [0, 0.94, 0] }}
            transition={{ delay: 0.1, duration: 0.64, ease: "easeOut" }}
          />
        </>
      )}

      {/* 7) 쉐도우 컷 (ST6-001): 쌍둥이 자색 리본 사선 참격 */}
      {mode === "shadow_cut" &&
        [-28, 28].map((rot, i) => (
          <motion.span
            key={`sc-${i}`}
            className="fx-viola-slash"
            style={{ left: endX, top: endY, rotate: `${rot}deg` }}
            initial={{ scaleX: 0, opacity: 0 }}
            animate={{ scaleX: [0, 1.25, 1.4], opacity: [0, 1, 0] }}
            transition={{ delay: i * 0.06, duration: 0.44, times: [0, 0.3, 1], ease: [0.14, 0.9, 0.24, 1] }}
          />
        ))}

      {/* 8) 그랑 크레센도 (AWL-AT-044): 거대 보랏빛 초승달 발차기 호 */}
      {mode === "crescent" && (
        <motion.span
          className="fx-viola-crescent"
          style={{ left: endX, top: endY }}
          initial={{ scale: 0.35, rotate: -65, opacity: 0 }}
          animate={{ scale: [0.35, 1.26, 1.42], rotate: [-65, 22, 62], opacity: [0, 1, 0] }}
          transition={{ duration: 0.62, times: [0, 0.36, 1], ease: [0.16, 0.88, 0.28, 1] }}
        />
      )}

      {/* 9) 템포 드 두 (CB02-AT-026): 거울 파편 흩어짐 + 2연타 킥 호 */}
      {mode === "mirror_kick" && (
        <>
          {VIOLA_SHARDS.map((s, i) => (
            <motion.span
              key={`ms-${i}`}
              className="fx-viola-shard"
              style={{ left: endX, top: endY, rotate: `${s.rot}deg` }}
              initial={{ x: 0, y: 0, scale: 0.3, opacity: 0 }}
              animate={{ x: s.dx, y: s.dy, scale: [0.3, s.s, 0.5], opacity: [0, 0.95, 0] }}
              transition={{ delay: 0.04 + i * 0.025, duration: 0.54, ease: "easeOut" }}
            />
          ))}
          {[-24, 24].map((rot, i) => (
            <motion.span
              key={`mk-${i}`}
              className="fx-viola-slash is-pink"
              style={{ left: endX, top: endY, rotate: `${rot}deg` }}
              initial={{ scaleX: 0, opacity: 0 }}
              animate={{ scaleX: [0, 1.2, 1.3], opacity: [0, 0.95, 0] }}
              transition={{ delay: i * 0.12, duration: 0.38, ease: "easeOut" }}
            />
          ))}
        </>
      )}

      {/* 10) 디베르티스망 / 푸에테 앙 루멘 / 아리나 바트망 / 쉐프레파라시옹 / 씬 녹턴: 무대 스포트라이트 + 리본 호 */}
      {(mode === "divertissement" || mode === "pirouette" || mode === "battement" || mode === "prep" || mode === "nocturne") && (
        <>
          <motion.span
            className={`fx-viola-spotlight ${mode === "divertissement" ? "is-silver" : ""}`}
            style={{ left: cx, top: cy }}
            initial={{ scale: 0.3, opacity: 0 }}
            animate={{ scale: [0.3, 1.15, 1.35], opacity: [0, 0.72, 0] }}
            transition={{ duration: 0.72, times: [0, 0.3, 1], ease: "easeOut" }}
          />
          <motion.span
            className={`fx-viola-crescent ${mode === "divertissement" || mode === "nocturne" ? "is-silver" : "is-pink"}`}
            style={{ left: cx, top: cy }}
            initial={{ scale: 0.42, rotate: -110, opacity: 0 }}
            animate={{ scale: [0.42, 1.18, 1.32], rotate: [-110, 40, 130], opacity: [0, 0.96, 0] }}
            transition={{ duration: 0.68, times: [0, 0.34, 1], ease: "easeOut" }}
          />
          <motion.span
            className="fx-viola-ring is-silver"
            style={{ left: cx, top: cy, width: 156, height: 156 }}
            initial={{ scale: 0.35, opacity: 0 }}
            animate={{ scale: [0.35, 1.28, 1.85], opacity: [0, 0.88, 0] }}
            transition={{ delay: 0.08, duration: 0.62, ease: "easeOut" }}
          />
        </>
      )}

      {/* 11) 배드 캐쳐 (ST6-005): 그림자 속박 링 + 교차 락 */}
      {mode === "bad_catch" && (
        <>
          <motion.span
            className="fx-viola-ring"
            style={{ left: endX, top: endY, width: 196, height: 196 }}
            initial={{ scale: 1.45, opacity: 0 }}
            animate={{ scale: [1.45, 0.64, 0.72], opacity: [0, 0.98, 0] }}
            transition={{ duration: 0.64, times: [0, 0.38, 1], ease: [0.16, 0.9, 0.24, 1] }}
          />
          <motion.span
            className="fx-viola-burst"
            style={{ left: endX, top: endY }}
            initial={{ scale: 0.22, opacity: 0 }}
            animate={{ scale: [0.22, 1.28, 1.7], opacity: [0, 0.88, 0] }}
            transition={{ delay: 0.16, duration: 0.44, ease: "easeOut" }}
          />
        </>
      )}
    </div>
  );
}
