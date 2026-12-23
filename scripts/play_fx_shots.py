"""캐릭터별 연출 스크린샷 표를 만든다 → docs/fx-shots/<묶음>.jpg

개발 서버(play-vite, 주소 --origin)가 떠 있어야 한다. 카드 목록은 play/fixtures/fx-cards.json을 읽는다
(없으면 .\\scripts\\export-play-fixtures.ps1 -FxCards로 만든다. DB를 읽기만 한다).

  .venv\\Scripts\\python.exe scripts\\play_fx_shots.py 세츠메이 부쿠키
  .venv\\Scripts\\python.exe scripts\\play_fx_shots.py --only ST1-016 세츠메이

카드 한 장이 한 칸이고, 왼쪽부터 맞은 직후·한창·사라질 무렵 세 장면이다. 공용 카드(세츠메이)는 --as로 쓰는 캐릭터를 고른다.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SLUG = {1: 'setsumei', 2: 'nia', 3: 'root', 4: 'delphi', 5: 'kiss', 6: 'wolf', 7: 'viola', 8: 'tao', 9: 'rita', 10: 'rev', 11: 'rin', 12: 'yohan',
        13: 'jezebel', 14: 'iomong', 15: 'chimera', 16: 'muyoung', 17: 'finf', 19: 'cmyk', 20: 'minyeong', 24: 'bukuki'}
LABEL = {'hit': '히트', 'counter': '카운터', 'dodge': '회피', 'guard': '방어', 'clash': '상쇄', 'ability': '효과', 'place': '배치', 'extra': '효과 데미지',
         'healed': '회복', 'backlash': '자신이 데미지', 'right': '맞힘', 'wrong': '빗나감'}


def moments(card):
    zones = ' '.join(str(g) for g in card['g'] if g)
    text = f"{card['sp'] or ''} {zones}"
    special = [m for word, m in (('방어', 'guard'), ('회피', 'dodge'), ('상쇄', 'clash')) if word in text]
    if card['type'] == '공격':
        return ['hit', *[m for m in special if m != 'guard']]
    if card['type'] == '수비':
        return special[:2] or ['dodge']
    return ['ability']


def label(moment):
    if moment.startswith('fx:'):
        key = moment[3:]
        return f"효과 {'①②③④⑤'[int(key[1:]) - 1]}" if re.fullmatch(r'n[1-5]', key) else f'효과 {key}'
    return LABEL.get(moment, moment)


def effect_moments(slug):
    """묶음 파일에서 카드마다 효과 연출이 있는 순간과, 그중 카드가 옮겨지는 효과를 읽는다: {코드: {moments: ['fx:n1', …, 'healed'], moved: ['fx:n1']}}"""
    script = """import { createRequire } from 'node:module'; import { pathToFileURL } from 'node:url';
const { build } = createRequire(pathToFileURL(process.argv[1] + '/play/package.json'))('esbuild');
const out = await build({ entryPoints: [process.argv[1] + '/play/src/fx/packs/' + process.argv[2] + '.ts'], bundle: true, format: 'esm', write: false });
const pack = (await import('data:text/javascript;base64,' + Buffer.from(out.outputFiles[0].text).toString('base64'))).default;
const found = {};
for (const [code, fx] of Object.entries(pack.cards ?? {})) if (fx.effects)
  found[code] = { moved: Object.entries(fx.effects).filter(([, steps]) => steps.some((step) => step.move)).map(([key]) => 'fx:' + key), moments: [...Object.keys(fx.effects).map((key) => 'fx:' + key), ...['healed', 'backlash'].filter((key) => fx[key]), ...['right', 'wrong'].filter((key) => fx.guessed?.[key]?.length)] };
console.log(JSON.stringify(found));"""
    done = subprocess.run(['node', '--input-type=module', '-e', script, str(ROOT), slug], capture_output=True, text=True, encoding='utf8')
    if done.returncode:
        raise SystemExit(done.stderr)
    return json.loads(done.stdout)


# 카드를 옮기는 효과는 발동할 때, 카드가 떠날 때, 도착할 때를 찍는다(연출이 처음 그려진 때부터 ms)
MOVED_AT = [300, 1180, 1480]
# 카운터·토큰을 없애는 효과는 발동할 때, 없어지는 때와 그 직후
SPENT_AT = [300, 1380, 1600]
# 데미지를 주는 효과는 발동할 때, 데미지 숫자가 나온 순간(그림이 닿아 있어야 한다)과 그 직후
HIT_AT = [300, 'hit+0', 'hit+180']


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('characters', nargs='+')
    parser.add_argument('--cards', default=str(ROOT / 'play' / 'fixtures' / 'fx-cards.json'))
    parser.add_argument('--only', nargs='*', help='이 코드만')
    parser.add_argument('--as', dest='user', default='', help='카드를 쓰는 캐릭터(기본: 카드 주인)')
    parser.add_argument('--moments', nargs='*', help='이 순간만 찍는다')
    parser.add_argument('--effects', action='store_true', help='효과 번호마다 발동하는 순간을 찍는다(카드 묶음에 effects가 있는 카드만) → <묶음>-effects.jpg')
    parser.add_argument('--hits', action='store_true', help='데미지를 주는 효과만, 데미지가 들어가는 순간을 찍는다 → <묶음>-hits.jpg')
    parser.add_argument('--at', nargs='*', help='찍는 때 셋(ms). hit+0은 데미지 숫자가 나온 순간')
    parser.add_argument('--states', nargs='*', default=[])
    parser.add_argument('--side', default='me')
    parser.add_argument('--out', default=str(ROOT / 'docs' / 'fx-shots'))
    parser.add_argument('--origin', default='http://localhost:5178')
    parser.add_argument('--tabs', default='4')
    parser.add_argument('--view', default='460x800', help='화면 크기(예: 1280x720)')
    parser.add_argument('--tile', type=int, default=150, help='장면 하나의 너비(px)')
    parser.add_argument('--cols', type=int, default=4)
    args = parser.parse_args()
    data = json.loads(Path(args.cards).read_text(encoding='utf8'))
    names = {c['name']: c['id'] for c in data['chars']}
    metas = {str(c['id']): {'card_id': c['id'], 'name': c['name'], 'code': c['code'], 'type': c['type'], 'pos': c['pos'], 'body': c['body'], 'damage': c['d'], 'frame': c['f'],
                            'special': c['sp'], 'ultimate': c['ult'], 'character_id': c['chid'], 'img': c['img'],
                            'img_sm': c['img'].replace('webpsm', 'webpmin'), 'img_lg': c['img']} for c in data['cards']}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype('malgun.ttf', 13)
    for name in args.characters:
        user = args.user or name
        written = effect_moments(SLUG[names[name]]) if args.effects else {}
        cards = [c for c in data['cards'] if (not args.effects or c['code'] in written) and c['ch'] == name and c['type'] in ('공격', '수비', '특수') and (not args.only or c['code'] in args.only)]
        hits = {c['code']: [f"fx:{e['key']}" for e in c['effects'] if e.get('hits')] for c in data['cards']} if args.hits else {}
        if args.hits:
            cards = [c for c in cards if hits[c['code']]]
        shots = [{'name': f"{c['id']}-{m}", 'card_id': c['id'], 'character': {'id': names[user], 'name': user}, 'moment': m, 'side': args.side, 'states': args.states,
                  'title': f"{c['name']} · {label(m)}"} for c in cards for m in (hits.get(c['code']) or args.moments or (written[c['code']]['moments'] if args.effects else moments(c)))]
        by_id = {c['id']: c for c in cards}
        for shot in shots:
            card = by_id[shot['card_id']]
            effect = next((e for e in card.get('effects', []) if f"fx:{e['key']}" == shot['moment']), {})
            shot['moves'], shot['spends'], shot['hits'] = effect.get('moves') or [], effect.get('spends') or [], effect.get('hits') or []
            if shot['hits']:
                shot['at'] = HIT_AT
            elif shot['spends']:
                shot['at'] = SPENT_AT
            elif shot['moves'] or shot['moment'] in written.get(card['code'], {}).get('moved', []):
                shot['at'] = MOVED_AT
            if args.at:
                shot['at'] = args.at
        folder = Path(tempfile.mkdtemp(prefix='fxshots-'))
        used = {str(s['card_id']) for s in shots}
        (folder / 'job.json').write_text(json.dumps({'cards': {k: v for k, v in metas.items() if k in used}, 'shots': shots}, ensure_ascii=False), encoding='utf8')
        done = subprocess.run(['node', str(ROOT / 'scripts' / 'capture_play_fx.mjs'), str(folder / 'job.json'), str(folder / 'png'), args.origin, args.tabs, args.view], capture_output=True, text=True, encoding='utf8',
                              env={**os.environ, **({'AT': os.environ.get('AT', '230,560,860')} if args.effects else {})})
        print(name, len(shots), done.stdout.strip().splitlines()[-1:] or '', *[line for line in done.stdout.splitlines() if line.startswith('!')], done.stderr.strip()[-600:], sep='\n  ')
        tiles = []
        for shot in shots:
            frames = [Image.open(folder / 'png' / f"{shot['name']}-{k}.jpg") for k in range(3) if (folder / 'png' / f"{shot['name']}-{k}.jpg").exists()]
            if not frames:
                continue
            w, h = frames[0].size
            # 세로 화면은 아래쪽 손패가 비어 있어 자른다. 상대가 치는 장면은 손패까지 다 보인다
            box = (0, 0, w, h if args.effects or args.hits or args.side == 'opp' or w > h else round(h * 0.66))
            small = [f.crop(box).resize((args.tile, round(args.tile * (box[3] - box[1]) / w)), Image.LANCZOS) for f in frames]
            tile = Image.new('RGB', ((args.tile + 1) * len(small) + 5, small[0].height + 20), (14, 16, 24))
            for i, frame in enumerate(small):
                tile.paste(frame, (i * (args.tile + 1), 18))
            ImageDraw.Draw(tile).text((3, 1), shot['title'], fill=(235, 235, 240), font=font)
            tiles.append(tile)
        if tiles:
            cols = min(args.cols, len(tiles))
            tw, th = tiles[0].width + 4, tiles[0].height + 6
            sheet = Image.new('RGB', (cols * tw, -(-len(tiles) // cols) * th), (30, 33, 44))
            for i, tile in enumerate(tiles):
                sheet.paste(tile, (i % cols * tw, i // cols * th))
            target = out / f"{SLUG[names[name]]}{'-' + SLUG[names[user]] if user != name else ''}{'-hits' if args.hits else '-effects' if args.effects else ''}.jpg"
            sheet.save(target, quality=82)
            print(f'  → {target} {sheet.size} {target.stat().st_size // 1024}KB')
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == '__main__':
    main()
