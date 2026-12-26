"""AI 덱의 카드 구성을 파일대로 바꾼다. 기본은 미리보기이고 ``--apply``를 줘야 저장한다.

    manage.py replace_ai_decks 교체.json                                # 미리보기(DB는 그대로)
    manage.py replace_ai_decks 교체.json --apply --backup 되돌리기.json
    manage.py replace_ai_decks 되돌리기.json --restore [--apply]         # 예전 덱과 설정으로 되돌린다

교체 파일은 ``[{"ai_deck": 2, "trait_code": ..., "ultimate_code": ..., "entries": [{"code", "count", "hand", "side"}, ...], "note": "이유"}, ...]``.

- AI가 가리키던 덱은 고치지 않는다(다른 사람의 덱일 수 있다). 운영자의 비공개 덱을 새로 만들어 그 덱을 가리키게 한다.
- AI 설정(TOML)에서는 새 덱에 없는 카드를 가리키는 규칙만 뺀다. 남은 규칙과 주석은 그대로다.
- 하나라도 덱 규칙·규정·설정 검사에 걸리면 아무것도 저장하지 않는다.
- 진행 중인 대전은 시작할 때의 덱과 설정을 문서에 담아 두므로 바뀌지 않는다.
"""
import json
import re
import tomllib
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from battlelog.game.ai_profile import ProfileError, parse_profile_text
from battlelog.models import SimulatorAIDeck
from card.models import Card
from deck.models import CardInDeck, Deck, RegulationVersion
from deck.validation import snapshot_deck, validate

HEADER = re.compile(r'^\s*\[\[?\s*([\w.]+)\s*\]\]?')
INLINE_PREFER = re.compile(r'^(\s*prefer\s*=\s*)\{[^}]*\}', re.M)
INLINE_HOLD = re.compile(r'i_hold\s*=\s*(\[[^\]]*\]|"[^"]*")')


def _blocks(text):
    """설정 본문을 표 단위로 나눈다. 표 바로 위에 붙은 주석은 그 표의 것이다."""
    blocks = [[]]
    for line in (text or '').splitlines():
        if HEADER.match(line):
            above = []
            while blocks[-1] and blocks[-1][-1].lstrip().startswith('#'):
                above.insert(0, blocks[-1].pop())
            blocks.append(above)
        blocks[-1].append(line)
    return blocks


def prune_profile_text(text, codes):
    """``codes``에 없는 카드를 가리키는 규칙을 뺀 설정과, 뺀 것의 설명 목록."""
    kept, dropped = [], []
    for block in _blocks(text):
        header = next((HEADER.match(line).group(1) for line in block if HEADER.match(line)), None)
        body = '\n'.join(block)
        if header == 'prefer':
            lines = []
            for line in block:
                name = re.match(r'\s*"([^"]+)"\s*=', line)
                if name and name.group(1) not in codes:
                    dropped.append(f'선호 {name.group(1)}')
                else:
                    lines.append(line)
            kept.append('\n'.join(lines))
            continue
        if header not in ('situation', 'combo', 'effect'):
            kept.append(body)
            continue
        item = tomllib.loads(body)[header][0]
        name = item.get('name') or header
        hold = (item.get('when') or {}).get('i_hold')
        if hold is not None:
            hold = hold if isinstance(hold, list) else [hold]
            left = [code for code in hold if code in codes]
            if not left:
                dropped.append(f'{header} "{name}"')
                continue
            if left != hold:
                body = INLINE_HOLD.sub(f'i_hold = {json.dumps(left)}', body)
                dropped.append(f'{header} "{name}"의 조건 일부')
        if header == 'combo' and not set(item.get('cards') or []) <= set(codes):
            dropped.append(f'콤보 "{name}"')
            continue
        prefer = item.get('prefer') or {}
        left = {code: value for code, value in prefer.items() if code in codes}
        if header == 'situation' and left != prefer:
            if not left and not item.get('weights'):
                dropped.append(f'상황 "{name}"')
                continue
            table = ', '.join(f'{json.dumps(code)} = {value}' for code, value in left.items())
            body = INLINE_PREFER.sub(lambda m: f'{m.group(1)}{{ {table} }}', body)
            dropped.append(f'상황 "{name}"의 ' + '·'.join(code for code in prefer if code not in left))
        kept.append(body)
    return '\n'.join(kept).rstrip() + '\n', dropped


class _Rows(list):
    """저장하지 않은 덱의 카드 목록. ``snapshot_deck``이 읽는 모양만 맞춘다."""

    def select_related(self, *_names):
        return self


class Command(BaseCommand):
    help = 'AI 덱의 카드 구성을 파일대로 바꾼다(기본은 미리보기).'

    def add_arguments(self, parser):
        parser.add_argument('file')
        parser.add_argument('--apply', action='store_true', help='실제로 저장한다')
        parser.add_argument('--backup', default='', help='되돌릴 때 쓸 파일을 남긴다(--apply에 필요)')
        parser.add_argument('--restore', action='store_true', help='file이 --backup으로 만든 파일이다')
        parser.add_argument('--owner', default='', help='새 덱을 가질 계정 아이디. 기본은 지금 AI 덱을 가진 운영자')
        parser.add_argument('--regulation', type=int, help='검사할 규정 버전 id. 기본은 켜진 AI 덱들이 가장 많이 쓰는 것')

    def handle(self, *args, **options):
        items = json.loads(Path(options['file']).read_text(encoding='utf-8'))
        if options['restore']:
            plans = [self.back(item) for item in items]
        else:
            if options['apply'] and not options['backup']:
                raise CommandError('--apply에는 --backup 파일을 함께 주세요. 되돌릴 때 씁니다.')
            owner, regulation = self.owner(options['owner']), self.regulation(options['regulation'])
            self.stdout.write(f'새 덱의 주인 {owner.username}, 검사할 규정 {regulation}')
            plans = [self.plan(item, owner, regulation) for item in items]
        if not options['apply']:
            self.stdout.write('\n미리보기입니다. DB에는 아무것도 쓰지 않았습니다. 저장하려면 --apply를 붙이세요.')
            return
        with transaction.atomic():
            backup = [self.save(plan) for plan in plans]
        if options['backup']:
            Path(options['backup']).write_text(json.dumps(backup, ensure_ascii=False, indent=1), encoding='utf-8')
        self.stdout.write(self.style.SUCCESS('\n저장했습니다.'))

    def owner(self, username):
        if username:
            return User.objects.get(username=username)
        owners = User.objects.filter(is_superuser=True, decks__ai_profiles__isnull=False).distinct()
        if len(owners) != 1:
            raise CommandError('새 덱을 가질 계정을 --owner로 알려 주세요.')
        return owners[0]

    def regulation(self, pk):
        if pk:
            return RegulationVersion.objects.get(pk=pk)
        used = Counter(SimulatorAIDeck.objects.filter(is_active=True).exclude(deck__regulation_version=None).values_list('deck__regulation_version', flat=True))
        if not used:
            raise CommandError('검사할 규정을 --regulation으로 알려 주세요.')
        return RegulationVersion.objects.get(pk=used.most_common(1)[0][0])

    def plan(self, item, owner, regulation):
        """검사와 비교만 한다. DB는 읽기만 한다."""
        ai = SimulatorAIDeck.objects.select_related('deck', 'deck__character').get(pk=item['ai_deck'])
        old, label = ai.deck, f'{ai.deck.character.name} {ai.name}({ai.pk})'
        ultimate, note = item.get('ultimate_code') or None, ' '.join(str(item.get('note') or '').split())
        codes = {*(row['code'] for row in item['entries']), item['trait_code'], *([ultimate] if ultimate else [])}
        cards = {card.code: card for card in Card.objects.filter(code__in=codes)}
        if codes - set(cards):
            raise CommandError(f'{label}: 없는 카드입니다: {", ".join(sorted(codes - set(cards)))}')
        rows = [{'card': cards[row['code']], 'count': row['count'], 'hand': row.get('hand') or 0, 'side': row.get('side') or 0} for row in item['entries']]
        rows += [{'card': cards[ultimate], 'count': 1, 'hand': 0, 'side': 0}] if ultimate else []
        fields = {
            'name': f'{ai.name} AI 덱 {timezone.localdate().isoformat()}', 'character': old.character, 'trait_card': cards[item['trait_code']],
            'regulation_version': old.regulation_version, 'schema_version': old.schema_version, 'version': old.version,
        }
        draft = SimpleNamespace(pk=None, character_id=old.character_id, reserve_entries=_Rows([]), cids=_Rows([SimpleNamespace(card_id=r['card'].id, **r) for r in rows]), **fields)
        report = validate(snapshot_deck(draft, regulation), stage='setup')
        if not report['is_valid']:
            raise CommandError(f'{label}: 덱 검사에 걸렸습니다: ' + ' / '.join(i['message'] for i in report['issues'] if i['severity'] == 'error'))
        text, dropped = prune_profile_text(ai.profile_text, codes)
        try:
            parse_profile_text(text, allowed_codes=codes)
        except ProfileError as exc:
            raise CommandError(f'{label}: AI 설정 검사에 걸렸습니다: {exc}') from None
        self.report(label, old, draft, dropped)
        return {'ai': ai, 'fields': {**fields, 'author': owner, 'visibility': Deck.VISIBILITY_PRIVATE, 'description': note}, 'rows': rows, 'text': text, 'note': note}

    def back(self, item):
        ai, deck = SimulatorAIDeck.objects.get(pk=item['ai_deck']), Deck.objects.get(pk=item['deck'])
        self.stdout.write(f'{ai.name}({ai.pk}): 덱 {ai.deck_id} → {deck.pk}(으)로 되돌림')
        return {'ai': ai, 'deck': deck, 'text': item['profile_text']}

    def save(self, plan):
        ai = plan['ai']
        before = {'ai_deck': ai.pk, 'deck': ai.deck_id, 'profile_text': ai.profile_text}
        deck, text = plan.get('deck'), plan['text']
        if deck is None:
            deck = Deck.objects.create(**plan['fields'])
            CardInDeck.objects.bulk_create([CardInDeck(deck=deck, **row) for row in plan['rows']])
            text = f'# {timezone.localdate().isoformat()} 덱 {ai.deck_id} → {deck.pk}. {plan["note"]}'.rstrip() + '\n' + text
        ai.deck, ai.profile_text = deck, text
        ai.full_clean()
        ai.save()
        return {**before, 'new_deck': deck.pk}

    def report(self, label, old, new, dropped):
        table = lambda deck: {row.card.code: (row.card.name, row.count, row.hand, row.side, row.card.ultimate) for row in deck.cids.select_related('card')}
        a, b = table(old), table(new)
        places = lambda row: '얼티밋' if row[4] else '·'.join(f'{name} {n}' for name, n in (('손패', row[2]), ('사이드', row[3]), ('리스트', row[1] - row[2] - row[3])) if n)
        self.stdout.write(f'\n{label}: 지금 덱 {old.pk}')
        self.stdout.write('  뺌: ' + (', '.join(a[c][0] for c in a if c not in b) or '없음'))
        self.stdout.write('  넣음: ' + (', '.join(f'{b[c][0]}({places(b[c])})' for c in b if c not in a) or '없음'))
        self.stdout.write('  자리·장수: ' + (', '.join(f'{b[c][0]} {places(a[c])} → {places(b[c])}' for c in b if c in a and a[c][1:] != b[c][1:]) or '그대로'))
        self.stdout.write('  설정에서 뺀 규칙: ' + (' / '.join(dropped) or '없음'))
