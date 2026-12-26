"""관리자 화면의 "업적 목록": 정의된 모든 업적과 조건, 보상, 이룬 사람의 수. 주소는 ``common.admin_site``.

사이트의 업적 화면과 달리 히든·비전서처럼 이룬 사람에게만 보이는 것도 모두 보이고, 그림을 아직 넣지 않아 사이트에
나오지 않는 보상도 "그림 준비 중"으로 알린다.
"""
from django.contrib.auth.models import User
from django.db.models import Count

from .achievements import (
    ACHIEVEMENTS, GROUPS, HUNT, KIND_LABELS, MISSION, TUTOR, WIN, _character_spec, _spec, characters_with_cosmetics, has_sleeve,
    number_notes, ratio_text,
)
from .cosmetics import BOARDS, CHARACTER_COLORS, FRAMES, PANELS, PICTURE_PANELS, PICTURES, hunt_key, hunt_panel_key
from .models import UserAchievement


def _waiting_pictures():
    """단계 key → 그림이 없어 아직 나오지 않는 보상 ``[(종류 이름, 이름, 그림 파일 이름)]``"""
    waiting = {}
    for panel in PICTURE_PANELS:
        if panel.key not in PANELS:
            waiting.setdefault(panel.achievement, []).append((KIND_LABELS['panel'], panel.name, f'panel_{panel.key}'))
    for picture in PICTURES:
        if picture.key not in (BOARDS if picture.kind == 'board' else FRAMES):
            waiting.setdefault(picture.achievement, []).append((KIND_LABELS[picture.kind], picture.name, f'{picture.kind}_{picture.key}'))
    for character_id in CHARACTER_COLORS:
        if hunt_key(character_id) not in PANELS:
            waiting.setdefault(hunt_panel_key(character_id), []).append((KIND_LABELS['panel'], '수배서', 'hunt_poster'))
    return waiting


def _specs():
    """``(업적 모양, 일반 업적의 정의)``. 캐릭터 업적은 정의가 없다."""
    for item in ACHIEVEMENTS.values():
        yield _spec(item, 'ko'), item
    characters = characters_with_cosmetics()
    for kind in (TUTOR, WIN, MISSION, HUNT):
        for character in characters:
            if kind in (TUTOR, HUNT) or has_sleeve(kind, character.pk):
                yield _character_spec(kind, character, 'ko'), None


def achievements(request):
    people = User.objects.filter(is_active=True).count()
    counts = dict(
        UserAchievement.objects.filter(user__is_active=True).order_by().values_list('key').annotate(n=Count('id')),
    )
    query = ' '.join(str(request.GET.get('q') or '').split())[:40]
    waiting, groups, known = _waiting_pictures(), {key: [] for key, _, _ in GROUPS}, set()
    for spec, item in _specs():
        stages = []
        for number, stage in enumerate(spec['stages'], start=1):
            known.add(stage['key'])
            count = counts.get(stage['key'], 0)
            stages.append({
                **stage, 'number': number, 'count': count, 'waiting': waiting.get(stage['key'], ()),
                'ratio': count / people if people else 0, 'ratio_text': ratio_text(count * 100 / people if people else 0, 'ko'),
            })
        text = ' '.join([
            spec['key'], spec['name'], *(stage['description'] for stage in stages),
            *(reward['name'] for stage in stages for reward in stage['rewards']), *(row[1] for stage in stages for row in stage['waiting']),
        ])
        if query.casefold() in text.casefold():
            groups[spec['group']].append({**spec, 'stages': stages, 'limited': bool(item and item.limited), 'notes': spec.get('notes', ())})
    shown = [
        {
            'key': key, 'title': title, 'rows': groups[key], 'stage_count': sum(len(row['stages']) for row in groups[key]),
            'footnotes': number_notes(groups[key], 'ko'),
        }
        for key, title, _ in GROUPS if groups[key]
    ]
    return 'achievements', {
        'title': '업적 목록', 'query': query, 'groups': shown, 'people': people,
        'achievement_count': sum(len(group['rows']) for group in shown), 'stage_count': sum(group['stage_count'] for group in shown),
        # 정의가 사라진 달성 기록(key가 바뀐 업적)
        'unknown': sorted((key, count) for key, count in counts.items() if key not in known),
    }
