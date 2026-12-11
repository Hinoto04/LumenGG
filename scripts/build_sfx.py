"""대전 효과음: 구입·내려받은 음원 라이브러리에서 잘라 play/public/sfx/에 mp3로 만든다.

기본 효과음(sfx.ts의 SOUND_NAMES)과 카드 연출 소리(FX_SOUND_NAMES)를 함께 만든다.
manifest.json에서 이름을 지우면 그 소리는 다시 합성음으로 돌아간다.

원본 라이브러리는 크고(Sonniss GDC 번들 약 7.5GB) 라이선스상 묶어서 다시 배포할 수 없으므로 저장소에 넣지 않는다.
여기에는 어느 파일의 어느 구간을 어떻게 섞었는지만 적어 두고, 결과 mp3만 커밋한다.
mp3를 쓰는 이유: iOS WebView에서 ogg(Vorbis)를 못 읽는 버전이 있다.

  .venv\\Scripts\\python.exe scripts\\build_sfx.py F:\\LumenAudio\\Sonniss            # 전부
  .venv\\Scripts\\python.exe scripts\\build_sfx.py F:\\LumenAudio\\Sonniss viola_dart_hit

ffmpeg가 PATH에 있거나 --ffmpeg로 경로를 준다. 결과는 manifest.json에도 적는다.
소리 이름과 쓰는 자리: play/src/sound/sfx.ts의 FX_SOUND_NAMES, 문서 docs/PLAY_SOUND.md
"""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'play' / 'public' / 'sfx'

# 소리 이름: 층(layer) 목록. 층마다 (원본 상대 경로, 시작 초, 길이 초, 겹칠 시각 초, 음량 배수)
# 페이드 인·아웃은 끝에서 공통으로 건다. 모두 섞은 뒤 최고 음량을 peak(기본 -2dBFS)로 맞춘다.
# 자주 나는 작은 소리(카드 이동·버튼·틱·FP)는 peak를 낮춰 큰 소리에 묻히지 않고 거슬리지 않게 한다.
# 타격·판정·승패 같은 부딪히는 소리는 음원으로 바꿔 보니 너무 격해서 합성음으로 둔다(2026-12-11 사용자 검토).
CARDS = '344 Audio - Casino Cards Vol. 1'
UI = 'Cinematic Sound Design - System & UI Feedback Elements'

SOUNDS = {
    # ---------------------------------------------------------------- 기본 효과음
    'card_move': {
        'layers': [('Epic Stock Media - Board Game - Sound Set Kit for Tabletop and Digital Games/PAPRHndl_Game Play Cards Dry Show Flip Toss Disgard Near 12_ESM_BG.wav', 0.0, 0.17, 0.0, 1.0)],
        'fade_out': 0.04, 'peak': -9.0,
    },
    'card_ready': {
        'layers': [(f'{CARDS}/GAMECas_Dealing 3_344 Audio_Casino Cards Vol 1.wav', 0.15, 0.3, 0.0, 1.0)],
        'fade_out': 0.08, 'peak': -6.0,
    },
    'card_reveal': {
        'layers': [('Cinematic Sound Design - Paper Foley/Encyclopedia Glossy Page Turn Muted.wav', 0.05, 0.45, 0.0, 1.0)],
        'fade_out': 0.12, 'peak': -5.0,
    },
    'shuffle': {
        'layers': [('Epic Stock Media - Fantasy Game 2 - Sound Kit for Enchanted Realms/GAMEMisc_Source Card Tarot Deck Generic Neutral Dry Heavy Shuffle 01_ESM_FG2.wav', 0.45, 1.3, 0.0, 1.0)],
        'fade_out': 0.4, 'peak': -5.0,
    },
    'heal': {
        'layers': [('CB_Sounddesign - Applicable Sounds - Organic UI and Building Games SFX/UIMisc_Kalimba 3 Up_CB Sounddesign_APPlicable Sounds.wav', 0.0, 0.55, 0.0, 1.0)],
        'fade_out': 0.15, 'peak': -5.0,
    },
    'fp_up': {
        'layers': [('Cinematic Sound Design - User Interface/Interface Plucks Happy.wav', 0.0, 0.3, 0.0, 1.0)],
        'fade_out': 0.1, 'peak': -9.0,
    },
    'fp_down': {
        'layers': [(f'{UI}/Interface Sci-Fi Ping Down.wav', 0.0, 0.45, 0.0, 1.0)],
        'fade_out': 0.15, 'peak': -9.0,
    },
    'effect': {
        'layers': [('CB_Sounddesign - Applicable Sounds - Organic UI and Building Games SFX/GAMEMisc_Magic Creation 23_CB Sounddesign_APPlicable Sounds.wav', 0.58, 0.85, 0.0, 1.0)],
        'fade_in': 0.02, 'fade_out': 0.35, 'peak': -5.0,
    },
    'prompt': {
        'layers': [('Cinematic Sound Design - Hybrid Game & UI Elements/Game Entry Happy Short.wav', 0.0, 0.6, 0.0, 1.0)],
        'fade_out': 0.2, 'peak': -6.0,
    },
    'tick': {
        'layers': [("344 Audio - Antique Clocks/CLOCKTick_You're Running Late _344 Audio_Antique Clocks.wav", 0.0, 0.22, 0.0, 1.0)],
        'fade_out': 0.06, 'peak': -6.0,
    },
    'ui': {
        'layers': [('Epic Stock Media - Board Game - Sound Set Kit for Tabletop and Digital Games/UIClick_UI Button Analog Vintage Double Click Neutral Dry Press 11_ESM_BG.wav', 0.0, 0.17, 0.0, 1.0)],
        'fade_out': 0.04, 'peak': -10.0,
    },
    # 블랙 다트: 다트가 날아간다
    'viola_dart_throw': {
        'layers': [
            ('Cinematic Sound Design - Ultra Transitions & Impacts/Woosh Sweep Slide Infographics Basic.wav', 0.0, 0.5, 0.0, 1.0),
        ],
        'fade_out': 0.08,
    },
    # 블랙 다트: 꽂힘(화살 박히는 소리) + 균열(얼음 금 가는 소리를 낮게)
    'viola_dart_hit': {
        'layers': [
            ('Cinematic Sound Design - Cartoon Bloopers/Arrow Hit Rattle.wav', 0.08, 0.9, 0.0, 1.0),
            ('Alexander Kopeikin - 100 kHz Designed Ice/ice, crack, ice block snapping-001.wav', 0.55, 0.32, 0.02, 0.55),
        ],
        'fade_out': 0.2,
    },
    # 니들 스파이크: 가시 하나가 솟는 짧은 얼음 금(4번 연달아 난다)
    'viola_needle_spike': {
        'layers': [
            # 얼음 금·유리 딸깍 대신 악기 케이스를 내려놓는 짧고 둔탁한 소리(2026-12-11 사용자 지정)
            ('InMotionAudio - Instrument Case/OBJLug_CaseDown_Concrete12_InMotionAudio_InstrumentCase.wav', 0.01, 0.25, 0.0, 1.0),
        ],
        'fade_out': 0.1,
        'peak': -9.0,
    },
    # 니들 스파이크: 마지막 가시가 뚫고 파편이 튄다
    'viola_needle_pierce': {
        'layers': [
            # 가시와 같은 케이스 소리를 꼬리까지 길게, 조금 더 크게
            ('InMotionAudio - Instrument Case/OBJLug_CaseDown_Concrete12_InMotionAudio_InstrumentCase.wav', 0.0, 0.6, 0.0, 1.0),
        ],
        'fade_out': 0.3,
        'peak': -4.0,
    },
    # 매혹: 하트 연기가 피어오른다(밝은 마법 소리의 부풀어 오르는 구간)
    'viola_charm': {
        'layers': [
            ('Epic Stock Media - Fantasy Game 2 - Sound Kit for Enchanted Realms/MAGAngl_Magic Light Spell Enchantment Potion Effect Tonal Bright 03_ESM_FG2.wav', 0.9, 1.7, 0.0, 1.0),
        ],
        'fade_in': 0.12,
        'fade_out': 0.5,
    },
    # 은연 등불이 하나 꺼진다(작게 톡)
    'viola_bond_out': {
        'layers': [
            ('Cinematic Sound Design - Cartoon Impacts/Cartoon Pops Random Sequence Reverb.wav', 0.2, 0.45, 0.0, 1.0),
        ],
        'fade_out': 0.2,
    },
}

PEAK_DB = -2.0


def run(ffmpeg: str, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', *args], capture_output=True, text=True, encoding='utf-8', errors='replace', check=True)


def max_volume(ffmpeg: str, path: Path) -> float:
    result = subprocess.run(
        [ffmpeg, '-hide_banner', '-i', str(path), '-af', 'volumedetect', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
    )
    match = re.search(r'max_volume: (-?[\d.]+) dB', result.stderr)
    return float(match.group(1)) if match else 0.0


def build(ffmpeg: str, library: Path, name: str, spec: dict, temp: Path) -> Path:
    inputs: list[str] = []
    filters: list[str] = []
    labels: list[str] = []
    for index, (source, start, length, at, gain) in enumerate(spec['layers']):
        path = library / source
        if not path.exists():
            raise FileNotFoundError(path)
        inputs += ['-i', str(path)]
        delay = round(at * 1000)
        filters.append(
            f'[{index}:a]atrim=start={start}:duration={length},asetpts=PTS-STARTPTS,'
            f'aformat=sample_rates=44100:channel_layouts=stereo,volume={gain},adelay={delay}|{delay}[l{index}]'
        )
        labels.append(f'[l{index}]')
    total = max(at + length for _, _, length, at, _ in spec['layers'])
    fade_in = spec.get('fade_in', 0.004)
    fade_out = spec.get('fade_out', 0.1)
    if len(labels) == 1:
        filters[-1] = filters[-1].rsplit('[', 1)[0] + '[mix]'
    else:
        filters.append(f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest[mix]')
    filters.append(
        f'[mix]atrim=duration={total},afade=t=in:d={fade_in},afade=t=out:st={max(0.0, total - fade_out)}:d={fade_out}[out]'
    )
    raw = temp / f'{name}.wav'
    run(ffmpeg, ['-y', *inputs, '-filter_complex', ';'.join(filters), '-map', '[out]', str(raw)])
    gain_db = spec.get('peak', PEAK_DB) - max_volume(ffmpeg, raw)
    target = OUT / f'{name}.mp3'
    run(ffmpeg, ['-y', '-i', str(raw), '-af', f'volume={gain_db:.2f}dB', '-codec:a', 'libmp3lame', '-b:a', '128k', str(target)])
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('library', type=Path, help='음원 라이브러리 폴더(예: F:\\LumenAudio\\Sonniss)')
    parser.add_argument('names', nargs='*', help='만들 소리 이름. 비우면 전부')
    parser.add_argument('--ffmpeg', default=shutil.which('ffmpeg') or 'ffmpeg')
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    temp = ROOT / '.temp' / 'sfx'
    temp.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    for name in args.names or list(SOUNDS):
        if name not in SOUNDS:
            print(f'모르는 이름: {name}')
            continue
        target = build(args.ffmpeg, args.library, name, SOUNDS[name], temp)
        manifest[name] = target.name
        print(f'{name} → {target.relative_to(ROOT)} ({target.stat().st_size // 1024}KB)')
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
