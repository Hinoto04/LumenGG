"""튜토리얼 단원 정의 (docs/TUTORIAL.md).

단원은 각본(단계·문구)과 카드 배정(setup)으로 나뉜다. 각본은 카드를 역할 이름
(A, B, D …)으로만 부르고, 실제 카드는 setup이 정한다. setup은 운영진이 고르므로
코드 대신 ``settings.LUMEN_TUTORIAL_SETUP[lesson_id]``로도 줄 수 있다(그쪽이 우선).

setup 모양::

    {
        'characters': {'p1': <Character id>, 'p2': <Character id>},
        'cards': {'A': '<카드 코드>', 'B': ..., ...},   # 각본의 모든 역할
    }

각 단계의 ``allow``는 p1이, ``opponent``는 각본 상대(p2)가 그 단계에 해야 할 행동이다.
둘 다 끝나면 다음 단계로 넘어간다. 항목은 ``(행동, 카드 역할)``이고, 선택 창(``submit_decision``)에 역할을 주면
그 카드만 고를 수 있다. 세 번째 값 ``'optional'``은 카드 효과에 따라 생길 수도 있는 행동이다(없어도 단계가 끝난다). ``expect``는 그 단계를 끝낸 명령에서 나와야 할
판정이다(p1 기준 ``battle_judged`` 결과, 승자). 다르면 튜토리얼을 실패로 끝낸다.
``allow``가 빈 단계는 상대 행동(상대 캐치 등)만 기다린다.
세 번째 값은 dict로도 준다: ``{'optional': True, 'speed': 8, 'ability': '<효과 id>', 'option': 'break'}``.
``speed``는 여러 속도로 쓸 수 있는 콤보 카드의 속도, ``ability``는 먼저 해결할 효과를 고르는
창의 답, ``option``은 카드가 아닌 선택지(예: 브레이크한다)의 id다. 여러 개를 한 번에 고르는 창이면 id를 묶어 준다.
단계의 ``scene``은 그 단계 앞에서 보드를 새로 차린다(``board``, ``hp``, ``fp``, ``priority``, ``counters``, ``phase``).

단원 설정

- ``board``: 시작 손패·리스트(역할 이름). ``hp``: 시작 체력(``{'p1': 4200}``),
  ``priority``: 시작 우선권(기본 p1), ``p2_hp_from_damage``: 상대 체력을 이 카드들의 데미지 합으로.
- ``counters``: 시작 카운터(``{'p1': {'hidden_bond': 2}}``), ``phase``: 시작 페이즈(기본 lumen, 'get' 등).
  캐릭터 특성은 ``board``의 ``passive``에 특성 카드를 두어야 적용된다.
- ``finish``: ``'win'``(기본, 마지막 단계에서 p1이 이겨야 완료) 또는 ``'concede'``
  (마지막 단계를 마치면 완료하고 각본 상대가 기권해 게임을 끝낸다. 짧은 단원용).

문구 자리 표시자

- 카드: ``{A}`` 카드명, ``{A.frame}`` 속도, ``{A.damage}`` 데미지, ``{A.pos}`` 위치, ``{A.body}`` 손/발,
  ``{A.fp_hit}``·``{A.fp_guard}``·``{A.fp_counter}`` 판정 결과 FP(+1처럼 부호를 붙인다),
  ``{B.special}`` 특수 판정, ``{D.guard}`` 수비 카드가 방어하는 위치, ``{D.defense}`` 위치별 수비 판정 전체.
- 계산: ``{B.frame-p1.fp}``(두 값의 차. 앞은 카드, 뒤는 카드나 현재 상태).
- 현재 상태: ``{p1.hp}``, ``{p1.fp}``, ``{p1.hand}`` 손패 장수, ``{p1.limit}`` 손패 상한, ``{p1.bond}`` 은연 카운터(p2도 같다).

``focus``: ``{'kind': 'action'}`` 허용 행동, ``{'kind': 'card', 'card': 'A'}``,
``{'kind': 'zone', 'zone': 'p1.hand'}``, ``{'kind': 'hud', 'hud': 'p2.hp'}``
(``p1.fp``, ``priority``, ``p1.hand-count``, ``phase``, 상태창의 카운터·상태 ``p1.passive.<키>`` 포함),
``{'kind': 'anatomy', 'card': 'A', 'part': 'speed'}`` 카드를 크게 띄우고 한 부분을 비춘다
(``ANATOMY_PARTS``). 화면에는 카드 디자인(``card_design``)을 함께 보내 디자인별 자리를 비춘다.
"""

from django.conf import settings


def _text(ko, en, ja):
    return {'ko': ko, 'en': en, 'ja': ja}


def _message(ko, en, ja, focus=None):
    return {'text': _text(ko, en, ja), 'focus': focus}


def _anatomy(card, part):
    return {'kind': 'anatomy', 'card': card, 'part': part}


ACTION = {'kind': 'action'}
# 카드 이미지에서 비출 수 있는 부분(play/src/components/TutorialCoach.tsx의 ANATOMY_BOXES와 같다).
ANATOMY_PARTS = ('name', 'speed', 'pos', 'body', 'damage', 'fp', 'special', 'text', 'guard')
# 예전 카드 디자인을 쓰는 팩(카드 코드 앞부분). 그 밖의 팩은 신규 디자인이다.
# 예전: 속도는 왼쪽 위 동그라미, 위치 마크는 오른쪽 위, 손/발은 이름 아래.
# 신규: 속도를 감싼 마름모의 빛나는 꼭짓점이 위치, 이름 아래 대사, 손/발 아이콘은 오른쪽 위,
#       특수 판정은 효과 글 위의 띠.
CLASSIC_DESIGN_SETS = ('ST1', 'ST2', 'ST3', 'ST4', 'ST5', 'ST6', 'AWL', 'UNC')


def card_design(code):
    """카드 코드로 본 인쇄 디자인: 'classic'(예전) 또는 'current'(신규)."""
    return 'classic' if str(code or '').split('-')[0] in CLASSIC_DESIGN_SETS else 'current'


BASIC_1 = {
    'id': 'basic-1',
    'version': 1,
    'title': _text('한 턴의 흐름', 'The flow of a turn', 'ターンの流れ'),
    'summary': _text(
        '레디·배틀·겟으로 한 판을 끝까지 해 봅니다.',
        'Play a whole match: Ready, Battle and Get.',
        'レディ・バトル・ゲットで1ゲームを最後まで遊びます。',
    ),
    # 운영진이 고를 카드(docs/TUTORIAL.md 2절 조건). 비어 있으면 튜토리얼을 열지 않는다.
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'A': 'ST2-001',
            'B': 'ST2-002',
            'D': 'ST2-010',
            'P1_EXTRA': 'ST2-005',
            'X': 'ST1-006',
            'Y': 'ST1-002',
            'Z': 'ST1-010',
            'P2_EXTRA_1': 'ST1-007',
            'P2_EXTRA_2': 'ST1-008',
        },
    },
    'roles': ('A', 'B', 'D', 'P1_EXTRA', 'X', 'Y', 'Z', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['A', 'B'], 'list': ['D', 'P1_EXTRA']},
        'p2': {'hand': ['X', 'Y', 'Z'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    # 상대 체력 = 이 카드들의 데미지 합. 1턴 카운터와 3턴 히트로 정확히 0이 된다.
    'p2_hp_from_damage': ('A', 'B'),
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '루멘콘덴서에 오신 것을 환영합니다! 공격과 수비를 주고받아 상대 체력을 0으로 만들면 이깁니다.',
                    'Welcome to Lumen Condenser! Trade attacks and defenses, and bring your opponent\'s HP to 0 to win.',
                    'ルーメンコンデンサーへようこそ！攻撃と守備を応酬し、相手の体力を0にすれば勝利です。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '한 턴은 루멘 → 레디 → 배틀 → 겟 → 리커버리 순서로 진행됩니다. 지금은 레디 페이즈입니다.',
                    'A turn goes Lumen → Ready → Battle → Get → Recovery. It is now the Ready phase.',
                    '1ターンはルーメン → レディ → バトル → ゲット → リカバリーの順に進みます。今はレディフェイズです。',
                    {'kind': 'hud', 'hud': 'phase'},
                ),
                _message(
                    '손패에서 사용할 카드 1장을 골라 레디합니다. 레디한 카드는 바꿀 수 없어요. {A}를 배틀 존으로 끌어 놓거나 눌러서 레디하세요.',
                    'Pick one card from your hand and Ready it. A readied card cannot be changed. Drag {A} to the battle zone or tap it.',
                    '手札から使うカードを1枚選んでレディします。レディしたカードは変更できません。{A}をバトルゾーンへドラッグするかタップしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'D')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '공격끼리 부딪치면 속도 숫자가 작은 쪽이 빠릅니다. {A}의 속도는 {A.frame}, {X}의 속도는 {X.frame}. 더 빠른 {A}가 카운터! 상대에게 {A.damage} 데미지를 주었습니다.',
                    'When two attacks clash, the lower speed number is faster. {A} (speed {A.frame}) beat {X} (speed {X.frame}) — a Counter! You dealt {A.damage} damage.',
                    '攻撃同士がぶつかると、速度の数字が小さい方が速いです。{A}（速度{A.frame}）が{X}（速度{X.frame}）より速くカウンター！相手に{A.damage}ダメージを与えました。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '배틀에 쓴 카드는 손패로 돌아옵니다. 겟 페이즈에는 리스트에서 카드 1장을 가져올 수 있어요. 수비 카드 {D}를 가져오세요.',
                    'Cards used in battle return to your hand. In the Get phase you take one card from your list. Take the defense card {D}.',
                    'バトルで使ったカードは手札に戻ります。ゲットフェイズではリストからカードを1枚手札に加えます。守備カード{D}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'Y')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '턴이 끝나면 다시 루멘 페이즈부터 시작합니다. 2턴 레디 페이즈입니다.',
                    'When a turn ends, the next one starts again from the Lumen phase. This is the Ready phase of turn 2.',
                    'ターンが終わると、再びルーメンフェイズから始まります。2ターン目のレディフェイズです。',
                    {'kind': 'hud', 'hud': 'phase'},
                ),
                _message(
                    '상대는 {Y}로 {Y.pos}을 노리는 것 같습니다. 수비 카드는 적힌 위치의 공격을 막습니다. {D}는 {D.guard}을 방어해요.',
                    'Your opponent seems to be aiming at {Y.pos} with {Y}. A defense card stops attacks at the positions printed on it. {D} guards {D.guard}.',
                    '相手は{Y}で{Y.pos}を狙っているようです。守備カードは書かれた位置への攻撃を防ぎます。{D}は{D.guard}を防御します。',
                    {'kind': 'card', 'card': 'D'},
                ),
                _message(
                    '{D}를 레디하세요.',
                    'Ready {D}.',
                    '{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'P1_EXTRA')],
            'opponent': [('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '수비 위치가 공격 위치와 맞아 방어! 방어하면 상대 공격의 데미지를 받지 않습니다.',
                    'The defense position matched the attack — a Guard! A guarded attack deals no damage.',
                    '守備の位置が攻撃の位置と一致して防御！防御すると相手の攻撃のダメージを受けません。',
                    {'kind': 'hud', 'hud': 'p1.hp'},
                ),
                _message(
                    '이번 겟 페이즈에도 리스트에서 1장을 가져오세요.',
                    'Take one card from your list again in this Get phase.',
                    'このゲットフェイズでもリストから1枚手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'B')],
            'opponent': [('ready_card', 'Z')],
            'expect': {'battle': 'hit', 'winner': 'p1'},
            'messages': [
                _message(
                    '상대 체력은 {B.damage} 남았습니다. 이번에는 직접 골라 보세요. {B}의 공격 위치는 {B.pos}입니다.',
                    'Your opponent has {B.damage} HP left. This time, choose on your own. {B} attacks {B.pos}.',
                    '相手の体力は残り{B.damage}です。今度は自分で選んでみましょう。{B}の攻撃位置は{B.pos}です。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '상대가 수비했지만 {B.pos}은 막지 못해 히트! 상대 체력이 0이 되어 승리했습니다.',
            'Your opponent defended, but could not cover {B.pos} — a Hit! Their HP reached 0 and you win.',
            '相手は守備しましたが{B.pos}は防げずヒット！相手の体力が0になり勝利しました。',
            {'kind': 'hud', 'hud': 'p2.hp'},
        ),
        _message(
            '배운 것: ① 한 턴은 다섯 페이즈 ② 공격끼리는 속도가 빠른 쪽이 카운터 ③ 수비는 위치가 맞으면 방어, 아니면 히트.',
            'You learned: ① a turn has five phases ② between attacks the faster one counters ③ a defense guards a matching position, otherwise it gets hit.',
            '学んだこと：① 1ターンは5つのフェイズ ② 攻撃同士は速い方がカウンター ③ 守備は位置が合えば防御、合わなければヒット。',
        ),
    ],
}


BASIC_2 = {
    'id': 'basic-2',
    'version': 2,
    'title': _text('카드 읽는 법', 'Reading a card', 'カードの読み方'),
    'summary': _text(
        '속도·위치·데미지·FP·수비 판정이 카드 어디에 있는지 봅니다. 예전 디자인 카드도 함께.',
        'Find speed, position, damage, FP and defense marks on a card — old card designs included.',
        '速度・位置・ダメージ・FP・守備判定がカードのどこにあるかを見ます。旧デザインのカードも一緒に。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 14, 'p2': 2},
        'cards': {
            'A': 'CB02-AT-003',
            'B': 'CB02-AT-007',
            'D': 'CB02-AT-012',
            'P1_EXTRA': 'CB02-AT-005',
            'W': 'ST1-010',
            'X': 'ST1-006',
            'P2_EXTRA_1': 'ST1-002',
        },
    },
    # A·B·D·P1_EXTRA는 신규 디자인 카드, 상대 리스트의 P2_EXTRA_1은 예전 디자인 카드로 고른다.
    # A: 손/발 판정이 있는 상단·하단 공격, B: 특수 판정(회피·상쇄 등)이 있는 공격, D: 수비,
    # W: A의 위치를 막지 못하는 상대 수비.
    'roles': ('A', 'B', 'D', 'P1_EXTRA', 'W', 'X', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['A', 'B'], 'list': ['D', 'P1_EXTRA']},
        'p2': {'hand': ['W', 'X'], 'list': ['P2_EXTRA_1']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'W')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '카드에는 배틀에 필요한 정보가 모두 적혀 있습니다. 손패의 공격 카드 {A}를 함께 읽어 봅시다.',
                    'A card shows everything you need for a battle. Let\'s read the attack card {A} in your hand.',
                    'カードにはバトルに必要な情報がすべて書かれています。手札の攻撃カード{A}を一緒に読んでみましょう。',
                    {'kind': 'card', 'card': 'A'},
                ),
                _message(
                    '왼쪽 위 마름모 안의 숫자는 속도입니다. 숫자가 작을수록 빠릅니다. {A}의 속도는 {A.frame}.',
                    'The number in the diamond at the top left is the speed. The lower the number, the faster. {A} has speed {A.frame}.',
                    '左上のひし形の中の数字は速度です。数字が小さいほど速くなります。{A}の速度は{A.frame}です。',
                    _anatomy('A', 'speed'),
                ),
                _message(
                    '마름모에서 빛나는 꼭짓점이 공격 위치입니다. 위는 상단, 양옆은 중단, 아래는 하단. {A}는 {A.pos} 공격이에요.',
                    'The lit corner of the diamond is the attack position: top for High, both sides for Mid, bottom for Low. {A} attacks {A.pos}.',
                    'ひし形の光っている角が攻撃位置です。上は上段、左右は中段、下は下段。{A}は{A.pos}攻撃です。',
                    _anatomy('A', 'pos'),
                ),
                _message(
                    '맨 위 가운데는 기술 이름, 그 아래는 기술의 대사입니다.',
                    'The top centre shows the technique name, with the technique\'s quote below it.',
                    '上の中央は技の名前、その下は技のセリフです。',
                    _anatomy('A', 'name'),
                ),
                _message(
                    '오른쪽 위 아이콘은 손/발 판정입니다. {A}는 {A.body} 기술이에요. 손/발 표시가 없는 기술도 있습니다.',
                    'The icon at the top right is the Hand/Foot mark. {A} is a {A.body} technique. Some techniques have no Hand/Foot mark.',
                    '右上のアイコンは手/足の判定です。{A}は{A.body}の技です。手/足の表示がない技もあります。',
                    _anatomy('A', 'body'),
                ),
                _message(
                    '아래쪽 큰 숫자는 데미지입니다. 공격이 히트하거나 카운터하면 상대 체력이 이만큼 줄어듭니다. {A}는 {A.damage}.',
                    'The big number at the bottom is the damage. When the attack hits or counters, the opponent loses this much HP. {A} deals {A.damage}.',
                    '下の大きな数字はダメージです。攻撃がヒットかカウンターすると、相手の体力がこの分減ります。{A}は{A.damage}です。',
                    _anatomy('A', 'damage'),
                ),
                _message(
                    '왼쪽 아이콘 세 개는 판정 결과에 따라 얻는 FP입니다. {A}는 히트 {A.fp_hit}, 가드(방어당함) {A.fp_guard}, 카운터 {A.fp_counter}. FP는 다음 단원에서 배웁니다.',
                    'The three icons on the left are the FP you gain for each result. {A}: Hit {A.fp_hit}, Guarded {A.fp_guard}, Counter {A.fp_counter}. FP comes in the next lesson.',
                    '左の3つのアイコンは判定結果で得るFPです。{A}はヒット{A.fp_hit}、ガード（防御された）{A.fp_guard}、カウンター{A.fp_counter}。FPは次の単元で学びます。',
                    _anatomy('A', 'fp'),
                ),
                _message(
                    '특수 판정이 있는 기술은 효과 글 위의 띠에 적혀 있습니다. 손패의 {B}는 {B.special}.',
                    'A technique with a special judgment shows it on the band above the effect text. {B} in your hand has {B.special}.',
                    '特殊判定がある技は、効果文の上の帯に書かれています。手札の{B}は{B.special}です。',
                    _anatomy('B', 'special'),
                ),
                _message(
                    '그 아래 글은 카드 효과입니다. 대전 중 카드를 누르면(PC는 오른쪽 클릭도) 크게 보고 효과 설명을 읽을 수 있어요.',
                    'The text below it is the card\'s effect. During a match, tap a card (or right-click on PC) to see it large with the effect explained.',
                    'その下の文章はカードの効果です。対戦中にカードを押すと（PCは右クリックも）大きく表示して効果の説明を読めます。',
                    _anatomy('B', 'text'),
                ),
                _message(
                    '{A}를 레디하세요.',
                    'Ready {A}.',
                    '{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'D')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '상대의 수비 {W}는 {W.guard}만 막아서 {A.pos} 공격이 히트했습니다! {A.damage} 데미지.',
                    'Your opponent\'s {W} only guards {W.guard}, so your {A.pos} attack hit! {A.damage} damage.',
                    '相手の守備{W}は{W.guard}しか防げないので、{A.pos}攻撃がヒットしました！{A.damage}ダメージ。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '이번에는 수비 카드를 읽어 봅시다. 리스트의 {D}입니다. 수비 카드에는 속도와 데미지가 없습니다.',
                    'Now let\'s read a defense card: {D} in your list. Defense cards have no speed or damage.',
                    '今度は守備カードを読んでみましょう。リストの{D}です。守備カードには速度とダメージがありません。',
                    {'kind': 'card', 'card': 'D'},
                ),
                _message(
                    '왼쪽 아이콘이 수비 판정입니다. 위에서부터 상단·중단·하단에 방어·회피·상쇄 중 무엇을 하는지 적혀 있어요. {D}: {D.defense}.',
                    'The icons on the left are its defense marks: from the top, what it does against High, Mid and Low — Guard, Dodge or Clash. {D}: {D.defense}.',
                    '左のアイコンが守備判定です。上から上段・中段・下段に対してガード・回避・相殺のどれをするかが書かれています。{D}：{D.defense}。',
                    _anatomy('D', 'guard'),
                ),
                _message(
                    '상대 리스트는 언제나 공개되어 있습니다. 상대 카드도 같은 방법으로 읽고 다음 수를 짐작할 수 있어요.',
                    'Your opponent\'s list is always face up. Read their cards the same way to guess what they will do next.',
                    '相手のリストは常に公開されています。相手のカードも同じように読んで、次の手を予想できます。',
                    {'kind': 'zone', 'zone': 'p2.list'},
                ),
                _message(
                    '상대 리스트의 카드 「{P2_EXTRA_1}」처럼 스타터 덱 등 초기 카드는 예전 디자인입니다. 속도는 왼쪽 위 동그라미 안에 있고, 공격 위치는 오른쪽 위에 따로 마크로 표시됩니다. 이 카드는 속도 {P2_EXTRA_1.frame}, 위치 {P2_EXTRA_1.pos}.',
                    '{P2_EXTRA_1} in your opponent\'s list uses the old card design, found on starter decks and other early cards. The speed is in the circle at the top left, and the attack position has its own mark at the top right. {P2_EXTRA_1}: speed {P2_EXTRA_1.frame}, {P2_EXTRA_1.pos}.',
                    '相手のリストの{P2_EXTRA_1}は旧デザインのカードです。スターターデッキなど初期のカードはこのデザインです。速度は左上の円の中にあり、攻撃位置は右上に別のマークで表示されます。{P2_EXTRA_1}は速度{P2_EXTRA_1.frame}、{P2_EXTRA_1.pos}です。',
                    _anatomy('P2_EXTRA_1', 'pos'),
                ),
                _message(
                    '예전 디자인은 손/발 판정이 이름 바로 아래에 글자로 적혀 있습니다. 데미지·FP·효과의 자리는 신규 디자인과 같아요.',
                    'On the old design, Hand/Foot is written right under the name. Damage, FP and the effect are in the same places as on the new design.',
                    '旧デザインでは手/足の判定が名前のすぐ下に文字で書かれています。ダメージ・FP・効果の位置は新デザインと同じです。',
                    _anatomy('P2_EXTRA_1', 'body'),
                ),
                _message(
                    '겟 페이즈입니다. {D}를 가져오세요.',
                    'It is the Get phase. Take {D}.',
                    'ゲットフェイズです。{D}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 왼쪽 위 마름모는 속도, 빛나는 꼭짓점은 위치 ② 아래 큰 숫자는 데미지, 왼쪽 아이콘은 공격이면 결과별 FP, 수비면 위치별 수비 판정 ③ 예전 디자인은 위치 마크가 오른쪽 위, 손/발이 이름 아래.',
            'You learned: ① the top-left diamond is the speed, and its lit corner the position ② the big number at the bottom is damage; the left icons are FP per result on attacks and defense marks per position on defenses ③ the old design puts the position mark at the top right and Hand/Foot under the name.',
            '学んだこと：① 左上のひし形は速度、光っている角は位置 ② 下の大きな数字はダメージ、左のアイコンは攻撃なら結果ごとのFP、守備なら位置ごとの守備判定 ③ 旧デザインは位置マークが右上、手/足は名前の下。',
        ),
    ],
}


BASIC_3 = {
    'id': 'basic-3',
    'version': 1,
    'title': _text('FP와 우선권', 'FP and priority', 'FPと優先権'),
    'summary': _text(
        'FP로 공격을 빠르게 하고, 우선권이 어떻게 정해지는지 봅니다.',
        'Speed up an attack with FP and see how priority is decided.',
        'FPで攻撃を速くし、優先権の決まり方を見ます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'A': 'ST2-009',
            'B': 'ST2-005',
            'P1_EXTRA': 'ST2-007',
            'W': 'ST1-010',
            'X': 'ST1-002',
            'P2_EXTRA_1': 'ST1-007',
        },
    },
    'roles': ('A', 'B', 'P1_EXTRA', 'W', 'X', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['A', 'B'], 'list': ['P1_EXTRA']},
        'p2': {'hand': ['W', 'X'], 'list': ['P2_EXTRA_1']},
    },
    # 처음 우선권은 상대에게 두고, FP를 얻은 뒤 겟 페이즈에서 넘어오는 것을 보여 준다.
    'priority': 'p2',
    'p2_hp_from_damage': ('A', 'B'),
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'W')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    'FP는 공격의 속도를 바꾸는 수치입니다. 캐릭터 옆에 표시되며, 지금은 둘 다 0입니다.',
                    'FP is a value that changes the speed of your attacks. It is shown by your character; right now both players have 0.',
                    'FPは攻撃の速度を変える数値です。キャラクターの横に表示され、今はどちらも0です。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    'FP는 배틀 결과로 얻습니다. 공격 카드 왼쪽 아이콘을 보세요. {A}는 히트하면 {A.fp_hit} FP를 얻습니다.',
                    'You gain FP from battle results. Look at the icons on the left of an attack card: {A} gains {A.fp_hit} FP on a Hit.',
                    'FPはバトルの結果で得ます。攻撃カードの左のアイコンを見てください。{A}はヒットすると{A.fp_hit}FPを得ます。',
                    _anatomy('A', 'fp'),
                ),
                _message(
                    '{A}를 레디하세요.',
                    'Ready {A}.',
                    '{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'P1_EXTRA')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '히트! {A.damage} 데미지를 주고 FP를 {A.fp_hit} 얻어 지금 FP는 {p1.fp}입니다.',
                    'A Hit! You dealt {A.damage} damage and gained {A.fp_hit} FP. Your FP is now {p1.fp}.',
                    'ヒット！{A.damage}ダメージを与え、FPを{A.fp_hit}得て今のFPは{p1.fp}です。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '우선권은 양쪽이 같은 때 행동할 때 먼저 하는 권리입니다. 겟 페이즈마다 FP → 체력 → 손패 장수 순으로 비교해 높은 쪽이 갖습니다.',
                    'Priority decides who acts first when both players act at the same time. Every Get phase it goes to the player with more FP, then more HP, then more cards in hand.',
                    '優先権は両者が同じタイミングで行動するときに先に行動する権利です。ゲットフェイズごとにFP → 体力 → 手札の枚数の順に比べ、高い方が持ちます。',
                    {'kind': 'hud', 'hud': 'priority'},
                ),
                _message(
                    '처음에는 상대에게 있었지만, 이제 FP가 더 높은 당신에게 넘어왔습니다. 그래서 겟도 당신이 먼저 합니다. 리스트에서 {P1_EXTRA}를 가져오세요.',
                    'Your opponent had it at first, but now it is yours because your FP is higher — so you take your Get card first. Take {P1_EXTRA} from your list.',
                    '最初は相手が持っていましたが、FPが高いあなたに移りました。だからゲットもあなたが先です。リストから{P1_EXTRA}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'B')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter', 'winner': 'p1'},
            'messages': [
                _message(
                    '상대는 속도 {X.frame}인 {X}를 낼 것 같습니다. {B}의 속도는 {B.frame}. 원래대로라면 더 느립니다.',
                    'Your opponent looks set to use {X} (speed {X.frame}). {B} has speed {B.frame}, so normally it would be slower.',
                    '相手は速度{X.frame}の{X}を出しそうです。{B}の速度は{B.frame}なので、本来は遅いです。',
                    _anatomy('B', 'speed'),
                ),
                _message(
                    '하지만 배틀에서는 공격의 속도 숫자에서 FP만큼 뺍니다. {B.frame} − {p1.fp} = {B.frame-p1.fp}. 이제 {X}보다 빠릅니다! {B}를 레디하세요.',
                    'But in battle, your FP is subtracted from your attack\'s speed: {B.frame} − {p1.fp} = {B.frame-p1.fp}. Now it is faster than {X}! Ready {B}.',
                    'しかしバトルでは攻撃の速度の数字からFPを引きます。{B.frame} − {p1.fp} = {B.frame-p1.fp}。これで{X}より速くなります！{B}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            'FP 덕분에 {B}가 카운터! 배틀에서는 가지고 있던 FP를 모두 씁니다(수비 카드를 내도 사라져요). 그리고 판정 결과로 FP를 새로 얻습니다. 이번에는 카운터 {B.fp_counter}.',
            'Thanks to FP, {B} countered! A battle spends all the FP you had (even if you play a defense card), and then the result gives you new FP — this time Counter {B.fp_counter}.',
            'FPのおかげで{B}がカウンター！バトルでは持っていたFPをすべて使います（守備カードを出してもなくなります）。そして判定結果でFPを新しく得ます。今回はカウンター{B.fp_counter}。',
            {'kind': 'hud', 'hud': 'p1.fp'},
        ),
        _message(
            '배운 것: ① 공격 결과로 FP를 얻는다 ② 배틀에서는 속도 숫자 − FP로 판정하고 가진 FP를 모두 쓴다 ③ 우선권은 FP → 체력 → 손패 순으로 겟 페이즈마다 다시 정한다.',
            'You learned: ① attack results give FP ② in battle, speed − FP is compared and all your FP is spent ③ priority is decided each Get phase by FP, then HP, then hand size.',
            '学んだこと：① 攻撃の結果でFPを得る ② バトルでは速度 − FPで判定し、持っているFPをすべて使う ③ 優先権はFP → 体力 → 手札の順でゲットフェイズごとに決め直す。',
        ),
    ],
}


BASIC_4 = {
    'id': 'basic-4',
    'version': 1,
    'title': _text('손패와 겟', 'Your hand and the Get phase', '手札とゲット'),
    'summary': _text(
        '손패 상한이 체력에 따라 바뀌는 것과 겟을 건너뛰는 때를 봅니다.',
        'See how your hand limit follows your HP, and when you may skip a Get.',
        '手札の上限が体力で変わることと、ゲットを飛ばせるときを見ます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'A': 'ST2-005',
            'D': 'ST2-010',
            'H1': 'ST2-001',
            'H2': 'ST2-002',
            'H3': 'ST2-003',
            'H4': 'ST2-006',
            'E': 'ST2-007',
            'L1': 'ST2-009',
            'X': 'ST1-002',
            'P2_EXTRA_1': 'ST1-007',
            'P2_EXTRA_2': 'ST1-008',
        },
    },
    'roles': ('A', 'D', 'H1', 'H2', 'H3', 'H4', 'E', 'L1', 'X', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['A', 'D', 'H1', 'H2', 'H3', 'H4'], 'list': ['E', 'L1']},
        'p2': {'hand': ['X'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    # 상한이 한 장 늘어나는 경계(4000) 바로 위에서 시작한다. 카드 배정 시 X의 데미지로 경계를 넘어야 한다.
    'hp': {'p1': 4200},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'countered'},
            'messages': [
                _message(
                    '손패 옆 숫자는 "지금 장수 / 손패 상한"입니다. 지금은 {p1.hand}장 / {p1.limit}장으로 꽉 차 있어요.',
                    'The numbers by your hand read "cards now / hand limit". You have {p1.hand} of {p1.limit} — a full hand.',
                    '手札の横の数字は「今の枚数 / 手札の上限」です。今は{p1.hand}枚 / {p1.limit}枚で満杯です。',
                    {'kind': 'hud', 'hud': 'p1.hand-count'},
                ),
                _message(
                    '손패 상한은 캐릭터 카드에 체력 구간별로 적혀 있습니다. 체력이 줄수록 상한이 늘어나 선택지가 많아집니다.',
                    'The hand limit is printed on your character card for each HP range. The lower your HP, the higher the limit, giving you more options.',
                    '手札の上限はキャラクターカードに体力の区間ごとに書かれています。体力が減るほど上限が増え、選択肢が多くなります。',
                    {'kind': 'hud', 'hud': 'p1.hp'},
                ),
                _message(
                    '이번 턴에는 일부러 속도 {A.frame}인 느린 {A}를 내서 공격을 맞아 봅시다. {A}를 레디하세요.',
                    'This turn, play the slow {A} (speed {A.frame}) on purpose and take a hit. Ready {A}.',
                    'このターンはわざと遅い{A}（速度{A.frame}）を出して攻撃を受けてみましょう。{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'E')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '상대의 더 빠른 {X}에 카운터당해 체력이 {p1.hp}가 되었습니다. 그 대신 손패 상한이 {p1.limit}장으로 늘었어요.',
                    'The faster {X} countered you and your HP is now {p1.hp}. In exchange, your hand limit rose to {p1.limit}.',
                    '相手のより速い{X}にカウンターされ、体力が{p1.hp}になりました。その代わり手札の上限が{p1.limit}枚に増えました。',
                    {'kind': 'hud', 'hud': 'p1.hand-count'},
                ),
                _message(
                    '배틀에 쓴 {A}는 손패로 돌아와 손패는 {p1.hand}장. 상한보다 적으면 겟 페이즈에 반드시 1장을 가져와야 합니다. {E}를 가져오세요.',
                    '{A} came back to your hand, so you hold {p1.hand} cards. Below the limit, you must take one card in the Get phase. Take {E}.',
                    'バトルで使った{A}は手札に戻り、手札は{p1.hand}枚。上限より少ないとゲットフェイズに必ず1枚加えなければなりません。{E}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '이제 손패가 {p1.hand}장 / {p1.limit}장으로 다시 꽉 찼습니다. 상대가 또 {X}로 {X.pos}을 노리니 {D}로 막아 봅시다. {D}를 레디하세요.',
                    'Your hand is full again: {p1.hand} of {p1.limit}. Your opponent is going for {X.pos} with {X} again, so block it with {D}. Ready {D}.',
                    'これで手札は{p1.hand}枚 / {p1.limit}枚で再び満杯です。相手はまた{X}で{X.pos}を狙うので、{D}で防ぎましょう。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('pass_phase', None)],
            'opponent': [('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '방어 성공! 손패가 상한에 닿아 있을 때는 겟을 건너뛸 수 있습니다. 리스트에 카드를 남겨 두고 싶을 때 쓰는 선택이에요.',
                    'Guarded! When your hand is at its limit, you may skip the Get. Use this when you would rather keep cards in your list.',
                    '防御成功！手札が上限に達しているときはゲットを飛ばせます。リストにカードを残しておきたいときの選択です。',
                    {'kind': 'hud', 'hud': 'p1.hand-count'},
                ),
                _message(
                    '"획득하지 않음"을 눌러 이번 겟을 건너뛰세요.',
                    'Press "Take nothing" to skip this Get.',
                    '「獲得しない」を押して今回のゲットを飛ばしましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 손패 옆 숫자는 장수 / 상한 ② 체력이 줄면 상한이 늘어난다 ③ 상한보다 적으면 겟은 필수, 상한이면 건너뛸 수 있다.',
            'You learned: ① the numbers by your hand are count / limit ② lower HP raises the limit ③ below the limit the Get is required; at the limit you may skip it.',
            '学んだこと：① 手札の横の数字は枚数 / 上限 ② 体力が減ると上限が増える ③ 上限より少なければゲットは必須、上限なら飛ばせる。',
        ),
    ],
}


BASIC_5 = {
    'id': 'basic-5',
    'version': 1,
    'title': _text('콤보와 캐치', 'Combos and Catches', 'コンボとキャッチ'),
    'summary': _text(
        '콤보 타임에 공격을 잇는 법과, 배틀 끝에 FP로 캐치하는 법을 배웁니다.',
        'Learn to chain attacks in Combo Time and to Catch with FP at the end of a battle.',
        'コンボタイムで攻撃をつなぐ方法と、バトルの最後にFPでキャッチする方法を学びます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'A': 'ST2-004',
            'C1': 'ST2-001',
            'C2': 'ST2-002',
            'T': 'ST2-009',
            'K': 'UNC-AT-018',
            'L1': 'ST2-007',
            'W': 'ST1-008',
            'Z': 'ST1-010',
            'P2_EXTRA_1': 'ST1-002',
            'P2_EXTRA_2': 'ST1-007',
        },
    },
    'roles': ('A', 'C1', 'C2', 'T', 'K', 'L1', 'W', 'Z', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['A', 'C1', 'C2', 'T', 'K'], 'list': ['L1']},
        'p2': {'hand': ['W', 'Z'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'W')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '{A}의 판정 결과 FP를 보세요. 히트·카운터 자리에 숫자 대신 "콤보"가 적혀 있습니다.',
                    'Look at the result FP of {A}. Its hit and counter slots say "Combo" instead of a number.',
                    '{A}の判定結果FPを見てください。ヒット・カウンターの欄に数字ではなく「コンボ」と書かれています。',
                    _anatomy('A', 'fp'),
                ),
                _message(
                    '이런 콤보 판정 공격이 히트하거나 카운터하면 그 공격이 1콤보가 되고 콤보 타임이 시작됩니다.',
                    'When an attack with a Combo result hits or counters, it becomes Combo 1 and Combo Time begins.',
                    'このようなコンボ判定の攻撃がヒットかカウンターすると、その攻撃が1コンボになりコンボタイムが始まります。',
                ),
                _message(
                    '상대는 속도 {W.frame}인 느린 {W}를 냅니다. 속도 {A.frame}인 {A}를 레디하세요.',
                    'Your opponent plays the slow {W} (speed {W.frame}). Ready {A}, speed {A.frame}.',
                    '相手は遅い{W}（速度{W.frame}）を出します。速度{A.frame}の{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-combo',
            'allow': [('select_combo_first', 'C1'), ('select_combo_followup', 'C2')],
            'opponent': [],
            'messages': [
                _message(
                    '카운터! {A}가 1콤보가 되어 콤보 타임이 시작되었습니다.',
                    'Counter! {A} is Combo 1, and Combo Time has begun.',
                    'カウンター！{A}が1コンボになり、コンボタイムが始まりました。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '콤보를 이으려면 손패의 공격 2장을 함께 냅니다. 두 번째 카드는 첫 카드보다 속도 숫자가 정확히 1 커야 해요. 속도 {C1.frame}인 {C1} 다음에 속도 {C2.frame}인 {C2}를 이을 수 있습니다.',
                    'To continue, put out two attacks from your hand together. The second must have a speed exactly 1 higher than the first: {C1} (speed {C1.frame}) can be followed by {C2} (speed {C2.frame}).',
                    'コンボを続けるには手札の攻撃2枚を一緒に出します。2枚目は1枚目より速度の数字がちょうど1大きくなければなりません。{C1}（速度{C1.frame}）の次に{C2}（速度{C2.frame}）をつなげます。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '콤보 카드는 판정 없이 바로 데미지를 줍니다. 대신 이어질수록 데미지가 줄어, 2콤보는 −100, 3콤보는 −200입니다.',
                    'Combo cards deal damage right away, with no judgment. But damage drops the longer the chain: −100 at Combo 2, −200 at Combo 3.',
                    'コンボのカードは判定なしでそのままダメージを与えます。その代わりつなぐほどダメージが減り、2コンボは−100、3コンボは−200です。',
                ),
                _message(
                    '첫 카드로 {C1}를 고른 뒤, 이어서 {C2}를 고르세요.',
                    'Choose {C1} as the first card, then choose {C2}.',
                    '1枚目に{C1}を選び、続けて{C2}を選んでください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-combo-end',
            'allow': [('end_combo', None)],
            'opponent': [],
            'messages': [
                _message(
                    '3콤보까지 들어갔습니다! 이 뒤로는 직전 카드보다 속도 숫자가 1 큰 공격(효과로 이을 수 있는 카드 포함)을 한 장씩 더 이을 수 있어요. 4콤보는 −300입니다.',
                    'That is Combo 3! After this you may add one attack at a time whose speed is 1 higher than the last card (or one whose effect lets it follow). Combo 4 is −300.',
                    '3コンボまで入りました！この後は直前のカードより速度の数字が1大きい攻撃（効果でつなげるカードを含む）を1枚ずつつなげます。4コンボは−300です。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '{T}는 다음 턴에 쓸 테니 여기서 끝냅시다. 콤보 타임이 끝나면 콤보에 쓴 카드는 모두 리스트로 가고, 양쪽 FP는 0이 되며, 배틀 페이즈가 바로 끝납니다. "콤보 종료"를 누르세요.',
                    'Save {T} for next turn and stop here. When Combo Time ends, every card used in the combo goes to the list, both FP become 0, and the Battle phase ends at once. Press "End combo".',
                    '{T}は次のターンに使うので、ここで終えましょう。コンボタイムが終わると、コンボに使ったカードはすべてリストへ行き、双方のFPは0になり、バトルフェイズはすぐ終わります。「コンボ終了」を押してください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'L1')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '콤보에 쓴 {A}·{C1}·{C2}가 리스트로 갔습니다. 콤보는 강하지만 쓴 카드가 손패를 떠나요.',
                    '{A}, {C1} and {C2} went to the list. Combos hit hard, but the cards you use leave your hand.',
                    'コンボに使った{A}・{C1}・{C2}がリストへ行きました。コンボは強力ですが、使ったカードは手札を離れます。',
                    {'kind': 'zone', 'zone': 'p1.list'},
                ),
                _message(
                    '{L1}를 가져오세요.',
                    'Take {L1}.',
                    '{L1}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'T')],
            'opponent': [('ready_card', 'Z')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '이번에는 캐치입니다. 캐치는 배틀이 끝날 때 FP로 거는 추가 공격이에요.',
                    'Now for the Catch: an extra attack you make with FP at the end of a battle.',
                    '今度はキャッチです。キャッチはバトルの最後にFPで仕掛ける追加の攻撃です。',
                ),
                _message(
                    '상대는 {Z.guard}만 막는 {Z}를 냅니다. {T.pos} 공격인 {T}는 히트해서 FP {T.fp_hit}를 얻어요. {T}를 레디하세요.',
                    'Your opponent plays {Z}, which only guards {Z.guard}. {T}, a {T.pos} attack, will hit and gain {T.fp_hit} FP. Ready {T}.',
                    '相手は{Z.guard}しか防がない{Z}を出します。{T.pos}攻撃の{T}はヒットしてFP{T.fp_hit}を得ます。{T}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-catch',
            'allow': [('play_catch_card', 'K')],
            'opponent': [],
            'messages': [
                _message(
                    '히트! 내 FP는 {p1.fp}, 상대 FP는 {p2.fp}. 내 FP가 0보다 크고 상대 FP가 0이면 캐치할 수 있습니다.',
                    "Hit! Your FP is {p1.fp} and your opponent's is {p2.fp}. With your FP above 0 and theirs at 0, you can Catch.",
                    'ヒット！自分のFPは{p1.fp}、相手のFPは{p2.fp}。自分のFPが0より大きく相手のFPが0ならキャッチできます。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '캐치에는 속도가 내 FP({p1.fp}) 이하인 공격을 씁니다. {K}의 속도는 {K.frame}. 조건에 맞아 쓸 수 있어요.',
                    'A Catch uses an attack whose speed is at most your FP ({p1.fp}). {K} has speed {K.frame}, so it qualifies.',
                    'キャッチには速度が自分のFP（{p1.fp}）以下の攻撃を使います。{K}は速度{K.frame}なので使えます。',
                    {'kind': 'card', 'card': 'K'},
                ),
                _message(
                    '캐치하면 먼저 양쪽 FP가 0이 되고, 캐치 공격은 자동으로 히트합니다. 방어·회피·상쇄로 막을 수 없어요. {K}로 캐치하세요.',
                    'A Catch first sets both FP to 0, then hits automatically. It cannot be guarded, dodged or clashed. Catch with {K}.',
                    'キャッチするとまず双方のFPが0になり、キャッチの攻撃は自動でヒットします。防御・回避・相殺で防げません。{K}でキャッチしましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 판정 결과 FP가 "콤보"인 공격이 히트·카운터하면 콤보 타임 ② 속도 숫자가 1씩 커지는 공격을 이어 붙이고, 이어질수록 데미지 −100씩 ③ 콤보에 쓴 카드는 리스트로, FP는 0 ④ 내 FP > 0·상대 FP = 0이면 내 FP 이하 속도의 공격으로 캐치(자동 히트). 내 FP가 0이고 상대 FP가 음수일 때도 상대가 잃은 만큼의 속도까지 캐치할 수 있습니다.',
            'You learned: ① an attack with a "Combo" result that hits or counters starts Combo Time ② chain attacks whose speed rises by 1 each; damage drops by 100 per step ③ combo cards go to the list and FP becomes 0 ④ with your FP above 0 and theirs at 0, Catch with an attack no faster than your FP (it hits automatically). If your FP is 0 and theirs is negative, you may Catch with speed up to the FP they lost.',
            '学んだこと：① 判定結果FPが「コンボ」の攻撃がヒット・カウンターするとコンボタイム ② 速度の数字が1ずつ大きい攻撃をつなぎ、つなぐほどダメージ−100ずつ ③ コンボに使ったカードはリストへ、FPは0 ④ 自分のFP > 0・相手のFP = 0なら自分のFP以下の速度の攻撃でキャッチ（自動ヒット）。自分のFPが0で相手のFPがマイナスのときも、相手が失った分の速度までキャッチできます。',
        ),
    ],
}

BASIC_6 = {
    'id': 'basic-6',
    'version': 1,
    'title': _text('특수 판정과 브레이크', 'Special judgments and Break', '特殊判定とブレイク'),
    'summary': _text(
        '그랩·상쇄·회피를 직접 겪고, 카드를 브레이크해 그랩을 무효로 하고 사이드 덱에서 보충합니다.',
        'Experience Grab, Clash and Dodge, break a card to negate a Grab, and refill from the side deck.',
        'グラブ・相殺・回避を体験し、カードをブレイクしてグラブを無効にし、サイドデッキから補充します。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials·브라우저로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'S': 'ST2-007',
            'G': 'CB01-AT-010',
            'V': 'CB02-AT-015',
            'R': 'ST2-006',
            'L1': 'ST2-008',
            'SD': 'ST2-003',
            'GR': 'CB01-AT-007',
            'Y': 'ST1-001',
            'E4': 'ST1-004',
            'P2_EXTRA_1': 'ST1-002',
            'P2_EXTRA_2': 'ST1-003',
        },
    },
    'roles': ('S', 'G', 'V', 'R', 'L1', 'SD', 'GR', 'Y', 'E4', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['S', 'G', 'V', 'R'], 'list': ['L1'], 'side': ['SD']},
        'p2': {'hand': ['GR', 'Y', 'E4'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'S')],
            'opponent': [('ready_card', 'GR')],
            # 그랩 무효 선택 창은 판정 결과를 적용하기 전에 열린다(판정 이벤트 없음).
            'messages': [
                _message(
                    '특수 판정은 카드에 적힌 특별한 판정으로, 회피·상쇄·그랩이 있습니다. {G}의 특수 판정은 {G.special}입니다.',
                    'Special judgments are extra rules printed on a card: Dodge, Clash and Grab. The special judgment of {G} is {G.special}.',
                    '特殊判定はカードに書かれた特別な判定で、回避・相殺・グラブがあります。{G}の特殊判定は{G.special}です。',
                    _anatomy('G', 'special'),
                ),
                _message(
                    '그랩 공격은 보통 공격처럼 판정하지만, 맞을 때 손패의 그랩 기술 1장을 브레이크하면 무효로 할 수 있습니다.',
                    'A Grab is judged like any attack, but when it lands you may break a Grab from your hand to negate it.',
                    'グラブ攻撃は普通の攻撃のように判定しますが、受けるときに手札のグラブ技1枚をブレイクすれば無効にできます。',
                ),
                _message(
                    '상대가 속도 {GR.frame}인 그랩 기술 {GR}를 냅니다. 일부러 속도 {S.frame}인 느린 {S}를 레디해 그랩을 맞아 봅시다.',
                    'Your opponent plays the Grab {GR} (speed {GR.frame}). Ready the slow {S} (speed {S.frame}) on purpose and take the Grab.',
                    '相手はグラブ技{GR}（速度{GR.frame}）を出します。わざと遅い{S}（速度{S.frame}）をレディしてグラブを受けてみましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-grab',
            'allow': [('submit_decision', 'G')],
            'opponent': [],
            'messages': [
                _message(
                    '상대 그랩이 카운터로 들어오려 합니다! 판정을 적용하기 직전, 손패의 그랩 기술 {G}를 브레이크해 무효로 할 수 있어요.',
                    'The Grab is about to counter you! Right before it is applied, you may break the Grab {G} from your hand to negate it.',
                    '相手のグラブがカウンターで入ろうとしています！判定を適用する直前に、手札のグラブ技{G}をブレイクして無効にできます。',
                    {'kind': 'card', 'card': 'G'},
                ),
                _message(
                    '브레이크한 카드는 브레이크 존으로 가서 그 게임에서 다시 쓸 수 없습니다. 카드 효과나, 리스트가 14장일 때 리스트로 가려던 카드도 브레이크돼요. {G}를 골라 그랩을 무효로 하세요.',
                    'A broken card goes to the Break zone and cannot be used again this game. Card effects can break cards too, as can a card moving to a list that already holds 14. Choose {G} to negate the Grab.',
                    'ブレイクしたカードはブレイクゾーンへ行き、そのゲームでは二度と使えません。カード効果や、リストが14枚のときにリストへ行こうとしたカードもブレイクされます。{G}を選んでグラブを無効にしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-replenish',
            'allow': [('submit_decision', 'SD')],
            'opponent': [],
            'messages': [
                _message(
                    '그랩 무효! 공격·수비 기술이 브레이크되면 사이드 덱의 공격·수비 기술 1장을 리스트에 보충할 수 있습니다.',
                    'Grab negated! When an attack or defense card is broken, you may put one attack or defense card from your side deck into your list.',
                    'グラブ無効！攻撃・守備技がブレイクされると、サイドデッキの攻撃・守備技1枚をリストに補充できます。',
                    {'kind': 'zone', 'zone': 'p1.list'},
                ),
                _message(
                    '{SD}를 골라 리스트에 보충하세요.',
                    'Choose {SD} to add it to your list.',
                    '{SD}を選んでリストに補充しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-reready',
            'allow': [('ready_card', 'V')],
            'opponent': [('ready_card', 'Y')],
            'expect': {'battle': 'clash'},
            'messages': [
                _message(
                    '그랩을 무효로 하면 양쪽 레디 카드가 손패로 돌아가고, 같은 턴의 레디 페이즈를 다시 합니다.',
                    'Negating a Grab returns both ready cards to hand and repeats the Ready phase of the same turn.',
                    'グラブを無効にすると双方のレディカードが手札に戻り、同じターンのレディフェイズをやり直します。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '{V}의 특수 판정은 {V.special}입니다. 상대 공격이 그 위치이고 내 공격보다 빠르면 서로 상쇄되어, 데미지가 낮은 쪽이 차이만큼만 체력을 잃어요.',
                    'The special judgment of {V} is {V.special}. If the opposing attack is at that position and faster than yours, the two clash: the side with less damage loses only the difference.',
                    '{V}の特殊判定は{V.special}です。相手の攻撃がその位置で自分の攻撃より速いと互いに相殺され、ダメージの低い側が差の分だけ体力を失います。',
                    _anatomy('V', 'special'),
                ),
                _message(
                    '상대는 속도 {Y.frame}인 빠른 {Y.pos} 공격 {Y}를 냅니다. {V}를 레디하세요.',
                    'Your opponent plays the fast {Y.pos} attack {Y} (speed {Y.frame}). Ready {V}.',
                    '相手は速い{Y.pos}攻撃{Y}（速度{Y.frame}）を出します。{V}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'L1')],
            # Y에 사용 후 효과(랩 캐츠: 리스트 카드 1장을 루멘 존에)가 있으면 상대가 먼저 고른다.
            'opponent': [('submit_decision', 'P2_EXTRA_1', 'optional'), ('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '상쇄! 데미지 {V.damage}와 {Y.damage}의 차이 {V.damage-Y.damage}만큼만 상대 체력이 줄었습니다.',
                    'Clash! Your opponent lost only the difference between {V.damage} and {Y.damage}: {V.damage-Y.damage}.',
                    '相殺！ダメージ{V.damage}と{Y.damage}の差{V.damage-Y.damage}だけ相手の体力が減りました。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '{L1}를 가져오세요.',
                    'Take {L1}.',
                    '{L1}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'R')],
            'opponent': [('ready_card', 'E4')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '{R}의 특수 판정은 {R.special}입니다. 상대 공격이 그 위치면 피해서 데미지를 받지 않아요. 효과 글에 회피할 수 있는 속도 같은 조건이 붙기도 합니다.',
                    'The special judgment of {R} is {R.special}. An attack at that position is dodged and deals no damage. The effect text may add conditions, such as which speeds it can dodge.',
                    '{R}の特殊判定は{R.special}です。相手の攻撃がその位置なら避けてダメージを受けません。効果文に回避できる速度などの条件が付くこともあります。',
                    _anatomy('R', 'special'),
                ),
                _message(
                    '상대는 속도 {E4.frame}인 {E4.pos} 공격 {E4}를 냅니다. {R}가 더 느려도, 회피하면서 공격하면 카운터가 됩니다. {R}를 레디하세요.',
                    'Your opponent plays the {E4.pos} attack {E4} (speed {E4.frame}). Even though {R} is slower, dodging while attacking counts as a counter. Ready {R}.',
                    '相手は{E4.pos}攻撃{E4}（速度{E4.frame}）を出します。{R}のほうが遅くても、回避しながら攻撃すればカウンターになります。{R}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 특수 판정은 카드에 적힌 회피·상쇄·그랩 ② 회피: 그 위치의 공격을 피하고, 피하면서 공격하면 카운터 ③ 상쇄: 그 위치의 더 빠른 공격과 상쇄해 데미지 차이만 받는다 ④ 그랩: 맞을 때 손패의 그랩을 브레이크해 무효로 하고 레디를 다시 한다 ⑤ 브레이크한 카드는 다시 쓸 수 없고, 공격·수비 기술이면 사이드 덱에서 1장 보충한다.',
            'You learned: ① special judgments are Dodge, Clash and Grab printed on a card ② Dodge avoids an attack at that position; dodging while attacking is a counter ③ Clash meets a faster attack at that position and only the damage difference applies ④ Grab: break a Grab from your hand to negate it, then Ready again ⑤ a broken card cannot be used again; for an attack or defense card, refill one from your side deck.',
            '学んだこと：① 特殊判定はカードに書かれた回避・相殺・グラブ ② 回避：その位置の攻撃を避け、避けながら攻撃するとカウンター ③ 相殺：その位置のより速い攻撃と相殺し、ダメージの差だけ受ける ④ グラブ：受けるときに手札のグラブをブレイクして無効にし、レディをやり直す ⑤ ブレイクしたカードは二度と使えず、攻撃・守備技ならサイドデッキから1枚補充する。',
        ),
    ],
}


BASIC_7 = {
    'id': 'basic-7',
    'version': 1,
    'title': _text('겟 선택', 'Choosing your Get', 'ゲットの選び方'),
    'summary': _text(
        '손패에 수비가 없으면 수비를, 있으면 상대 수비가 막지 못하는 공격을 리스트에서 가져옵니다.',
        "Take a defense when your hand has none; once it does, take the attack your opponent's defense cannot stop.",
        '手札に守備がなければ守備を、あれば相手の守備が防げない攻撃をリストから加えます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    # A1·A2: 상단 공격, D: X를 막는 수비, D2: X를 막지 못하는 수비, H: 또 다른 상단 공격,
    # L: Z가 막지 못하는 하단 공격, X: A1보다 빠른 상대 공격, Z: 상단·중단만 막는 상대 수비.
    'setup': {
        'characters': {'p1': 1, 'p2': 2},
        'cards': {
            'A1': 'UNC-AT-047', 'A2': 'UNC-AT-046', 'D': 'ST1-011', 'L': 'AWL-AT-048', 'H': 'AWL-AT-050', 'D2': 'ST1-012',
            'X': 'ST1-002', 'Z': 'UNC-AT-013', 'P2_EXTRA_1': 'ST1-007', 'P2_EXTRA_2': 'ST1-008',
        },
    },
    'roles': ('A1', 'A2', 'D', 'L', 'H', 'D2', 'X', 'Z', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['A1', 'A2'], 'list': ['D', 'L', 'H', 'D2']},
        'p2': {'hand': ['X', 'Z'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'A1')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'countered'},
            'messages': [
                _message(
                    '겟 페이즈에 무엇을 가져올지 고르는 법을 배웁니다. 가져온 카드는 손패에 남아 앞으로의 선택지가 됩니다.',
                    'This lesson is about choosing what to take in the Get phase. The card you take stays in your hand and shapes your options from then on.',
                    'ゲットフェイズで何を加えるかの選び方を学びます。加えたカードは手札に残り、これからの選択肢になります。',
                ),
                _message(
                    '지금 손패는 {p1.hand_cards}. 모두 상단 공격이고 수비 카드는 한 장도 없어요.',
                    'Your hand is {p1.hand_cards}: all high attacks, and not a single defense.',
                    '今の手札は{p1.hand_cards}。すべて上段攻撃で、守備カードは1枚もありません。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '이번 턴은 그대로 {A1}로 공격해 봅시다. {A1}를 레디하세요.',
                    'This turn, just attack with {A1}. Ready {A1}.',
                    'このターンはそのまま{A1}で攻撃してみましょう。{A1}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'D')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '더 빠른 {X}에 카운터당했습니다. 손패가 공격뿐이면 상대가 빠른 공격을 낼 때 막을 방법이 없어요.',
                    'Countered by the faster {X}. With only attacks in hand, you have nothing against a faster attack.',
                    'より速い{X}にカウンターされました。手札が攻撃だけだと、相手が速い攻撃を出したときに防ぐ手段がありません。',
                ),
                _message(
                    '리스트: {p1.list_cards}. 손패에 수비가 없으면 먼저 수비를 가져옵니다.',
                    'Your list: {p1.list_cards}. When your hand has no defense, take a defense first.',
                    'リスト：{p1.list_cards}。手札に守備がなければ、まず守備を加えます。',
                    {'kind': 'zone', 'zone': 'p1.list'},
                ),
                _message(
                    '수비도 막는 위치가 다릅니다. 상대 공격 {X}는 {X.pos}입니다. {D2}({D2.defense})로는 막지 못하고, {D}({D.defense})는 막을 수 있어요. {D}를 가져오세요.',
                    "Defenses cover different positions. Your opponent's {X} is {X.pos}. {D2} ({D2.defense}) cannot stop it, but {D} ({D.defense}) can. Take {D}.",
                    '守備も防ぐ位置が違います。相手の攻撃{X}は{X.pos}です。{D2}（{D2.defense}）では防げず、{D}（{D.defense}）なら防げます。{D}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '상대는 FP {p2.fp}로 유리하고, 또 {X}를 낼 것 같습니다. 가져온 {D}로 막아 봅시다. {D}를 레디하세요.',
                    'Your opponent is ahead with {p2.fp} FP and will likely play {X} again. Stop it with the {D} you took. Ready {D}.',
                    '相手はFP{p2.fp}で有利で、また{X}を出しそうです。加えた{D}で防いでみましょう。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'L')],
            'opponent': [('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '방어! {D}의 효과로 200 데미지를 받았지만, 카운터당할 때보다 훨씬 적습니다.',
                    "Guarded! {D}'s effect cost you 200 damage, far less than being countered.",
                    '防御！{D}の効果で200ダメージを受けましたが、カウンターされるよりずっと少ないです。',
                ),
                _message(
                    '이제 손패에 수비가 있으니 공격을 늘릴 차례입니다. 상대 손패의 수비 {Z}는 {Z.defense}. 상단·중단 공격은 피해 버려요.',
                    "Now that you hold a defense, it is time to add attacks. Your opponent's defense {Z} is {Z.defense}: it dodges high and mid attacks.",
                    'もう手札に守備があるので、攻撃を増やす番です。相手の手札の守備{Z}は{Z.defense}。上段・中段の攻撃はかわされます。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '리스트의 {H}는 또 {H.pos}이라 손패와 겹칩니다. 손패에 없는 {L.pos} 공격 {L}를 가져오세요.',
                    '{H} in your list is another {H.pos} attack, the same as your hand. Take {L}, a {L.pos} attack your hand lacks.',
                    'リストの{H}はまた{H.pos}で、手札と重なります。手札にない{L.pos}攻撃の{L}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'L')],
            'opponent': [('ready_card', 'Z')],
            'expect': {'battle': 'hit'},
            'unbeatable': True,
            'messages': [
                _message(
                    '상대 손패: {p2.hand_cards}. {Z}는 {L.pos}을 막지 못하고, 상대 FP는 {p2.fp}라 상대 공격은 모두 느립니다.',
                    "Your opponent's hand: {p2.hand_cards}. {Z} cannot stop a {L.pos} attack, and at {p2.fp} FP all their attacks are slow.",
                    '相手の手札：{p2.hand_cards}。{Z}は{L.pos}を防げず、相手のFPは{p2.fp}なので相手の攻撃はどれも遅いです。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{L}를 레디하세요.',
                    'Ready {L}.',
                    '{L}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 겟으로 가져온 카드는 손패에 남아 앞으로의 선택지가 된다 ② 손패에 수비가 없으면 상대 공격 위치를 막는 수비부터 ③ 수비가 있으면 손패에 없는 위치의 공격을 더해 상대 수비를 뚫는다.',
            "You learned: ① the card you Get stays in your hand and shapes your future options ② with no defense in hand, first take one that covers your opponent's attack position ③ once you have a defense, add attacks at positions your hand lacks to get past their defense.",
            '学んだこと：① ゲットで加えたカードは手札に残り、これからの選択肢になる ② 手札に守備がなければ、相手の攻撃位置を防ぐ守備から ③ 守備があれば、手札にない位置の攻撃を足して相手の守備を崩す。',
        ),
    ],
}


# ---------------------------------------------------------------------------
# 중급: 어느 덱에서나 쓰는 생각법. 유리·불리 판단 다음에, 이득을 보는 법과 같은 상황을 당하는 쪽에서 막는 법을 짝지어 둔다.

MID_FRAME = {
    'id': 'mid-frame',
    'version': 1,
    'level': 'intermediate',
    'title': _text('유리·불리 판단', 'Reading advantage', '有利・不利の判断'),
    'summary': _text(
        'FP로 다음 배틀에서 누가 빠른지 계산해, 공격할지 수비할지 정합니다.',
        'Use FP to work out who is faster next battle, and decide whether to attack or defend.',
        'FPで次のバトルでどちらが速いかを計算し、攻撃か守備かを決めます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    # 상대 FP 4에서 시작. X: 상대의 가장 빠른 공격(가드 FP가 A의 속도보다 작아 캐치 창이 열리지 않는다),
    # D: X·Y의 위치를 막는 수비, A: FP가 음수인 상대의 모든 공격보다 빠른 공격,
    # B: A의 카운터 FP를 더하면 X보다 빨라지는 느린 공격.
    'setup': {
        'characters': {'p1': 1, 'p2': 3},
        'cards': {
            'A': 'UNC-AT-046', 'D': 'ST1-011', 'B': 'ST3-018', 'L1': 'LMI-AT-052',
            'X': 'ST2-003', 'Y': 'ST2-006', 'P2_EXTRA_1': 'ST2-007', 'P2_EXTRA_2': 'ST2-009',
        },
    },
    'roles': ('A', 'D', 'B', 'L1', 'X', 'Y', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['A', 'D'], 'list': ['B', 'L1']},
        'p2': {'hand': ['X', 'Y'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    # 앞선 배틀로 상대가 FP를 벌어 둔 상황에서 시작한다.
    'fp': {'p2': 4},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '중급에서는 어느 덱에서나 쓰는 생각법을 배웁니다. 첫째는 유리·불리 판단, 곧 FP 읽기입니다.',
                    'The intermediate lessons teach ways of thinking that work with any deck. First up: reading advantage from FP.',
                    '中級ではどのデッキでも使える考え方を学びます。最初は有利・不利の判断、つまりFPの読み方です。',
                ),
                _message(
                    '배틀에서는 속도 숫자에서 FP를 뺍니다. FP가 높은 쪽의 공격이 더 빨라지니 그쪽이 "유리"합니다. 지금 내 FP는 {p1.fp}, 상대는 {p2.fp}.',
                    'In battle, FP is subtracted from the speed number, so whoever has more FP attacks faster: they have the advantage. Your FP is {p1.fp}; theirs is {p2.fp}.',
                    'バトルでは速度の数字からFPを引きます。FPが高い側の攻撃が速くなるので、その側が「有利」です。今の自分のFPは{p1.fp}、相手は{p2.fp}。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '상대의 가장 빠른 공격 {X}는 {X.frame} − {p2.fp} = {X.frame-p2.fp}. 내 가장 빠른 공격 {A}는 {A.frame}. 공격하면 카운터당합니다.',
                    "Their fastest attack, {X}, runs at {X.frame} − {p2.fp} = {X.frame-p2.fp}. Your fastest, {A}, is {A.frame}. Attack now and you get countered.",
                    '相手の最速の攻撃{X}は{X.frame} − {p2.fp} = {X.frame-p2.fp}。自分の最速の攻撃{A}は{A.frame}。攻撃するとカウンターされます。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '불리할 때는 수비입니다. 상대 공격 {X}·{Y}는 모두 {X.pos}이라 {D}({D.defense})로 막을 수 있어요. {D}를 레디하세요.',
                    'When behind, defend. Their attacks {X} and {Y} are both {X.pos}, so {D} ({D.defense}) stops them. Ready {D}.',
                    '不利なときは守備です。相手の攻撃{X}・{Y}はどちらも{X.pos}なので、{D}（{D.defense}）で防げます。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'B')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '방어! 상대 FP는 {p2.fp}가 되었습니다. 가진 FP는 배틀이 시작될 때 모두 쓰고, 판정 결과로 새로 정해집니다. 가드당한 상대는 {X.fp_guard}를 받았어요.',
                    'Guarded! Their FP is now {p2.fp}. All FP you hold is spent when a battle starts, and the result sets the new value. Being guarded gave them {X.fp_guard}.',
                    '防御！相手のFPは{p2.fp}になりました。持っているFPはバトル開始時にすべて使い、判定結果で新しく決まります。ガードされた相手は{X.fp_guard}を受けました。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '그래서 유리·불리는 배틀마다 바뀝니다. FP가 음수인 상대는 공격이 그만큼 느려지니, 다음 배틀은 내가 유리해요.',
                    'So advantage changes every battle. With negative FP their attacks get that much slower: next battle, you are ahead.',
                    'だから有利・不利はバトルごとに変わります。FPがマイナスの相手は攻撃がその分遅くなるので、次のバトルは自分が有利です。',
                ),
                _message(
                    '유리할 때 쓸 기술을 준비합시다. 속도 {B.frame}로 느리지만 데미지가 {B.damage}인 {B}를 가져오세요.',
                    'Prepare something for when you are ahead. Take {B}: slow at speed {B.frame}, but {B.damage} damage.',
                    '有利なときに使う技を準備しましょう。速度{B.frame}と遅いがダメージ{B.damage}の{B}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'unbeatable': True,
            'messages': [
                _message(
                    '상대의 가장 빠른 {X}는 이제 {X.frame} − ({p2.fp}) = {X.frame-p2.fp}. 속도 {A.frame}인 내 {A}가 더 빠릅니다.',
                    "Their fastest, {X}, is now {X.frame} − ({p2.fp}) = {X.frame-p2.fp}. Your {A} at speed {A.frame} is faster.",
                    '相手の最速の{X}は今や{X.frame} − （{p2.fp}） = {X.frame-p2.fp}。速度{A.frame}の自分の{A}のほうが速いです。',
                ),
                _message(
                    '상대 손패: {p2.hand_cards}. 수비 카드도 없으니, 유리할 때는 빠른 공격으로 상대의 어떤 공격도 이길 수 있어요. {A}를 레디하세요.',
                    "Their hand: {p2.hand_cards}. No defenses either, so while ahead, a fast attack beats anything they play. Ready {A}.",
                    '相手の手札：{p2.hand_cards}。守備カードもないので、有利なときは速い攻撃で相手のどの攻撃にも勝てます。{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'L1')],
            'opponent': [('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '카운터! 카운터 FP {A.fp_counter}를 얻어 내 FP는 {p1.fp}. 다음 배틀도 내가 유리합니다.',
                    'Counter! You gained {A.fp_counter} FP and now have {p1.fp}. You are ahead next battle too.',
                    'カウンター！カウンターFP{A.fp_counter}を得て、自分のFPは{p1.fp}。次のバトルも自分が有利です。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '{L1}를 가져오세요.',
                    'Take {L1}.',
                    '{L1}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'B')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'unbeatable': True,
            'messages': [
                _message(
                    '유리할 때는 느리지만 강한 기술도 쓸 수 있습니다. {B}는 속도 {B.frame}로 {X}({X.frame})보다 느리지만, FP {p1.fp}를 빼면 {B.frame-p1.fp}가 됩니다.',
                    'When ahead, even a slow, strong technique works. {B} (speed {B.frame}) is slower than {X} ({X.frame}), but minus your {p1.fp} FP it runs at {B.frame-p1.fp}.',
                    '有利なときは遅いが強い技も使えます。{B}は速度{B.frame}で{X}（{X.frame}）より遅いですが、FP{p1.fp}を引くと{B.frame-p1.fp}になります。',
                    _anatomy('B', 'speed'),
                ),
                _message(
                    '상대 손패: {p2.hand_cards}. 상대 FP는 {p2.fp}이니 어떤 공격도 {B}보다 느려요. {B}를 레디하세요.',
                    "Their hand: {p2.hand_cards}. With their FP at {p2.fp}, every attack they have is slower than {B}. Ready {B}.",
                    '相手の手札：{p2.hand_cards}。相手のFPは{p2.fp}なので、どの攻撃も{B}より遅いです。{B}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 속도 숫자 − FP로 서로의 가장 빠른 공격을 비교한다 ② 내가 느리면(불리) 수비, 빠르면(유리) 공격 ③ FP는 배틀마다 모두 쓰고 결과로 새로 정해지니 유리·불리는 배틀마다 다시 계산한다 ④ 유리할 때는 느리지만 강한 기술도 빨라진다.',
            "You learned: ① compare both players' fastest attacks as speed − FP ② if you are slower (behind), defend; if faster (ahead), attack ③ FP is spent every battle and reset by the result, so recalculate advantage every battle ④ when ahead, even slow, strong techniques become fast.",
            '学んだこと：① 速度の数字 − FPで互いの最速の攻撃を比べる ② 自分が遅ければ（不利）守備、速ければ（有利）攻撃 ③ FPはバトルごとにすべて使い、結果で新しく決まるので、有利・不利はバトルごとに計算し直す ④ 有利なときは遅いが強い技も速くなる。',
        ),
    ],
}


MID_COUNTING = {
    'id': 'mid-counting',
    'version': 1,
    'level': 'intermediate',
    'title': _text('카드 카운팅', 'Card counting', 'カードカウンティング'),
    'summary': _text(
        '상대 손패를 기억하고 분석해, 상대가 막을 방법이 없는 기술을 찾아 씁니다.',
        "Remember and analyse your opponent's hand to find the technique they have no answer to.",
        '相手の手札を覚えて分析し、相手が防ぐ手段のない技を見つけて使います。',
    ),
    # 검증한 배정(2026.11.16-CB04). 각 레디 단계는 check_tutorials가 상대 손패 전부와 붙여 본다(unbeatable).
    'setup': {
        'characters': {'p1': 1, 'p2': 2},
        'cards': {
            'CS': 'CRS-AT-051', 'DG': 'UNC-AT-046', 'SL': 'UNC-AT-051', 'L1': 'LMI-AT-052', 'L2': 'AWL-AT-048',
            'Z1': 'ST1-010', 'Z2': 'UNC-AT-013', 'Y1': 'ST1-007', 'Y2': 'ST1-008',
            'P2_EXTRA_1': 'ST1-006', 'P2_EXTRA_2': 'ST1-002',
        },
    },
    'roles': ('CS', 'DG', 'SL', 'L1', 'L2', 'Z1', 'Z2', 'Y1', 'Y2', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['CS', 'DG', 'SL'], 'list': ['L1', 'L2']},
        'p2': {'hand': ['Z1', 'Z2', 'Y1', 'Y2'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'CS')],
            'opponent': [('ready_card', 'Z2')],
            'expect': {'battle': 'hit'},
            'unbeatable': True,
            'messages': [
                _message(
                    '이번에는 카드 카운팅, 곧 상대 손패 분석입니다.',
                    'Next up: card counting — analysing your opponent\'s hand.',
                    '今回はカードカウンティング、つまり相手の手札の分析です。',
                ),
                _message(
                    '실전에서는 게임 시작 때 서로의 시작 패를 확인하고, 겟은 공개된 리스트에서 가져오며, 배틀에 낸 카드는 손패로 돌아옵니다. 기억해 두면 상대 손패를 거의 다 알 수 있어요.',
                    'In a real game both players see each other\'s opening hand, Gets come from the public list, and cards played in battle return to hand. If you keep track, you know almost all of your opponent\'s hand.',
                    '実戦ではゲーム開始時に互いの初期手札を確認し、ゲットは公開されたリストから加え、バトルに出したカードは手札に戻ります。覚えておけば相手の手札はほぼすべて分かります。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '지금 상대 손패: {p2.hand_cards}.',
                    "Your opponent's hand right now: {p2.hand_cards}.",
                    '今の相手の手札：{p2.hand_cards}。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '수비부터 정리합니다. {Z1}({Z1.defense}), {Z2}({Z2.defense}). 하단을 막는 카드가 하나도 없습니다.',
                    'Start with their defenses: {Z1} ({Z1.defense}) and {Z2} ({Z2.defense}). Nothing covers the low position.',
                    'まず守備を整理します。{Z1}（{Z1.defense}）、{Z2}（{Z2.defense}）。下段を防ぐカードが1枚もありません。',
                ),
                _message(
                    '다음은 공격입니다. 상대 공격은 속도 {Y1.frame}, {Y2.frame}으로 모두 속도 {CS.frame}인 {CS}보다 느립니다.',
                    'Now their attacks: speeds {Y1.frame} and {Y2.frame}, both slower than your {CS} at speed {CS.frame}.',
                    '次は攻撃です。相手の攻撃は速度{Y1.frame}と{Y2.frame}で、どちらも速度{CS.frame}の{CS}より遅いです。',
                ),
                _message(
                    '하단 공격 {CS}는 상대가 무엇을 내도 막히지 않습니다. 이런 카드를 찾는 것이 카드 카운팅의 목표예요. {CS}를 레디하세요.',
                    'Whatever your opponent plays, the low attack {CS} cannot be stopped. Finding a card like this is the point of card counting. Ready {CS}.',
                    '下段攻撃の{CS}は、相手が何を出しても止められません。こういうカードを見つけるのがカードカウンティングの目的です。{CS}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'L1')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '히트! {CS}의 효과로 상대가 낸 수비 카드({Z2})는 손패로 돌아오지 못했습니다. 상대 손패에서 지워 두세요.',
                    'Hit! Thanks to the effect of {CS}, the defense {Z2} did not return to their hand. Cross it off your list.',
                    'ヒット！{CS}の効果で、相手が出した守備{Z2}は手札に戻れませんでした。相手の手札から消しておきましょう。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{L1}를 가져오세요. 상대가 겟으로 무엇을 가져가는지도 꼭 보세요. 리스트에서 가져가는 카드는 공개됩니다.',
                    'Take {L1}. Also watch what your opponent takes in the Get — cards taken from the list are public.',
                    '{L1}を加えましょう。相手がゲットで何を加えるかも必ず見てください。リストから加えるカードは公開されます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'DG')],
            'opponent': [('ready_card', 'Y1')],
            'expect': {'battle': 'counter'},
            'unbeatable': True,
            'messages': [
                _message(
                    '두 번째 상황. 상대는 겟으로 {P2_EXTRA_1}를 가져갔습니다. 지금 상대 손패: {p2.hand_cards}.',
                    'Second situation. Your opponent took {P2_EXTRA_1}. Their hand now: {p2.hand_cards}.',
                    '2つ目の状況。相手はゲットで{P2_EXTRA_1}を加えました。今の相手の手札：{p2.hand_cards}。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '남은 수비는 {Z1}({Z1.defense})뿐이라 상단은 막을 수 없습니다. 상대 공격 중 가장 빠른 것은 속도 {P2_EXTRA_1.frame}.',
                    'Their only defense left is {Z1} ({Z1.defense}), so the high position is open. Their fastest attack is speed {P2_EXTRA_1.frame}.',
                    '残る守備は{Z1}（{Z1.defense}）だけなので上段は防げません。相手の攻撃で一番速いのは速度{P2_EXTRA_1.frame}です。',
                ),
                _message(
                    '내 FP는 {p1.fp}이니 상단 공격 {DG}는 속도 {DG.frame} − {p1.fp} = {DG.frame-p1.fp}. 상대가 무엇을 내도 지지 않습니다. {DG}를 레디하세요.',
                    'Your FP is {p1.fp}, so the high attack {DG} runs at speed {DG.frame} − {p1.fp} = {DG.frame-p1.fp}. Nothing your opponent has can beat it. Ready {DG}.',
                    '自分のFPは{p1.fp}なので、上段攻撃の{DG}は速度{DG.frame} − {p1.fp} = {DG.frame-p1.fp}。相手が何を出しても負けません。{DG}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'L2')],
            'opponent': [('select_get_card', 'P2_EXTRA_2')],
            'messages': [
                _message(
                    '카운터! 상대가 낸 공격 카드는 손패로 돌아갔습니다. 낸 카드가 돌아오는 것도 기억해야 할 정보예요.',
                    'Counter! The attack your opponent played went back to their hand. Cards returning to hand are part of what you track.',
                    'カウンター！相手が出した攻撃カードは手札に戻りました。出したカードが戻ることも覚えておく情報です。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '이번에도 상대의 겟을 지켜보세요. {L2}를 가져오세요.',
                    "Watch your opponent's Get again. Take {L2}.",
                    '今回も相手のゲットを見てください。{L2}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'DG')],
            'opponent': [('ready_card', 'P2_EXTRA_2')],
            'expect': {'battle': 'counter'},
            'unbeatable': True,
            'messages': [
                _message(
                    '세 번째 상황. 상대가 속도 {P2_EXTRA_2.frame}인 빠른 공격 {P2_EXTRA_2}를 가져갔습니다! 지금 상대 손패: {p2.hand_cards}.',
                    'Third situation. Your opponent took {P2_EXTRA_2}, a fast attack at speed {P2_EXTRA_2.frame}! Their hand now: {p2.hand_cards}.',
                    '3つ目の状況。相手が速度{P2_EXTRA_2.frame}の速い攻撃{P2_EXTRA_2}を加えました！今の相手の手札：{p2.hand_cards}。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '새 카드까지 넣어 다시 계산합니다. 내 FP는 {p1.fp}이라 {DG}는 속도 {DG.frame-p1.fp}. 여전히 상대 누구보다 빠르고, 상단을 막는 수비도 없습니다.',
                    'Recalculate with the new card included. Your FP is {p1.fp}, so {DG} runs at speed {DG.frame-p1.fp}: still faster than anything they have, and nothing guards high.',
                    '新しいカードも入れて計算し直します。自分のFPは{p1.fp}なので{DG}は速度{DG.frame-p1.fp}。相変わらず相手のどのカードより速く、上段を防ぐ守備もありません。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '상대 손패가 바뀔 때마다 이렇게 다시 따져 봅니다. {DG}를 레디하세요.',
                    'Re-check like this every time their hand changes. Ready {DG}.',
                    '相手の手札が変わるたびに、こうして考え直します。{DG}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 상대 손패는 시작 패 확인·공개 겟·배틀에서 돌아온 카드로 알 수 있다 ② 수비가 막는 위치와 공격 속도(FP 포함)를 정리해 "어떤 카드로도 막을 수 없는" 내 기술을 찾는다 ③ 겟·브레이크·FP로 상황이 바뀔 때마다 다시 계산한다.',
            "You learned: ① you can know your opponent's hand from the opening reveal, public Gets and cards returning from battle ② list which positions their defenses cover and how fast their attacks are (FP included) to find a technique nothing can stop ③ recalculate whenever Gets, breaks or FP change the picture.",
            '学んだこと：① 相手の手札は初期手札の確認・公開ゲット・バトルから戻ったカードで分かる ② 守備が防ぐ位置と攻撃の速度（FP込み）を整理し、「どのカードでも止められない」自分の技を見つける ③ ゲット・ブレイク・FPで状況が変わるたびに計算し直す。',
        ),
    ],
}

MID_CATCH = {
    'id': 'mid-catch',
    'version': 1,
    'level': 'intermediate',
    'title': _text('고프레임 캐치', 'High-frame catches', '高フレームキャッチ'),
    'summary': _text(
        '불리할 때 수비로 막고, 미리 가져온 느리지만 강한 기술로 캐치해 큰 데미지를 넣습니다.',
        'When behind, guard and then Catch with a slow but powerful technique you took in advance.',
        '不利なときは守備で防ぎ、先に加えておいた遅いが強い技でキャッチして大ダメージを与えます。',
    ),
    'setup': {
        'characters': {'p1': 1, 'p2': 3},
        'cards': {
            'LK': 'AWL-AT-048', 'DG': 'UNC-AT-046', 'D': 'ST1-011', 'SK': 'ST1-018', 'L2': 'LMI-AT-052',
            'EV': 'ST2-003', 'ST': 'ST2-005', 'P2H': 'ST2-006', 'P2_EXTRA_1': 'ST2-008',
        },
    },
    'roles': ('LK', 'DG', 'D', 'SK', 'L2', 'EV', 'ST', 'P2H', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['LK', 'DG', 'D'], 'list': ['SK', 'L2']},
        'p2': {'hand': ['EV', 'ST', 'P2H'], 'list': ['P2_EXTRA_1']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'LK')],
            'opponent': [('ready_card', 'EV')],
            'expect': {'battle': 'countered'},
            'messages': [
                _message(
                    '고프레임 캐치를 배웁니다. 속도 숫자가 큰, 느리지만 강한 기술로 캐치하는 방법이에요.',
                    'This lesson is about high-frame catches: catching with a technique whose speed number is large — slow, but strong.',
                    '高フレームキャッチを学びます。速度の数字が大きい、遅いが強い技でキャッチする方法です。',
                ),
                _message(
                    '먼저 상대가 유리한 상황을 만들어 봅시다. {LK}를 레디하세요.',
                    'First, let your opponent get ahead. Ready {LK}.',
                    'まずは相手が有利な状況を作ってみましょう。{LK}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'SK')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '회피당하며 카운터! 상대는 FP {p2.fp}를 얻어 다음 배틀에서 훨씬 빠릅니다. 상대가 유리한 상황이에요.',
                    'Dodged and countered! Your opponent gained {p2.fp} FP and will be much faster next battle. They have the advantage.',
                    '回避されてカウンター！相手はFP{p2.fp}を得て、次のバトルではずっと速くなります。相手が有利な状況です。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '이럴 때 공격으로 맞서면 카운터당하기 쉽습니다. 다행히 손에는 수비 {D}({D.defense})가 있어요.',
                    'Attacking back now would likely get you countered. Luckily you hold the defense {D} ({D.defense}).',
                    'こういうときに攻撃で応じるとカウンターされやすいです。幸い手札には守備{D}（{D.defense}）があります。',
                    {'kind': 'card', 'card': 'D'},
                ),
                _message(
                    '막으면 상대는 가드 FP만큼 FP를 잃습니다. 내 FP가 0이고 상대 FP가 음수이면, 상대가 잃은 FP 이하 속도의 기술로 캐치할 수 있어요. 많이 잃게 할수록 느리고 강한 기술을 쓸 수 있습니다.',
                    'A successful guard makes them lose FP equal to their guard value. With your FP at 0 and theirs negative, you may Catch with a technique whose speed is at most the FP they lost. The more they lose, the slower and stronger the technique you can use.',
                    '防げば相手はガードFPの分だけFPを失います。自分のFPが0で相手のFPがマイナスなら、相手が失ったFP以下の速度の技でキャッチできます。多く失わせるほど遅くて強い技が使えます。',
                ),
                _message(
                    '그러니 지금은 캐치용 고프레임 기술을 손에 들고 옵니다. 속도 {SK.frame}·데미지 {SK.damage}에 히트 판정이 콤보인 {SK}를 가져오세요.',
                    'So take a high-frame technique for the Catch now. Take {SK}: speed {SK.frame}, {SK.damage} damage, and a Combo hit result.',
                    'だから今のうちにキャッチ用の高フレーム技を手札に加えます。速度{SK.frame}・ダメージ{SK.damage}でヒット判定がコンボの{SK}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'ST')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '상대 손패: {p2.hand_cards}. 공격은 모두 상단·중단이라 {D}로 막을 수 있습니다.',
                    "Your opponent's hand: {p2.hand_cards}. All their attacks are high or mid, so {D} can guard them.",
                    '相手の手札：{p2.hand_cards}。攻撃はすべて上段・中段なので{D}で防げます。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{D}를 레디하세요. 방어 시 효과로 나도 데미지를 조금 받지만, 그 대가로 큰 캐치를 노립니다.',
                    'Ready {D}. Its guard effect costs you a little damage, but in return you set up a big Catch.',
                    '{D}をレディしてください。防御時の効果で自分も少しダメージを受けますが、その代わりに大きなキャッチを狙います。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-catch',
            'allow': [('play_catch_card', 'SK')],
            'opponent': [],
            'messages': [
                _message(
                    '방어! 상대 FP는 {p2.fp}. 상대가 잃은 {p2.fp_lost} 이하 속도의 기술로 캐치할 수 있습니다.',
                    'Guarded! Their FP is {p2.fp}. You can Catch with any technique of speed {p2.fp_lost} or lower.',
                    '防御！相手のFPは{p2.fp}。相手が失った{p2.fp_lost}以下の速度の技でキャッチできます。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '{LK}나 {DG}로도 캐치할 수 있지만, 가져온 {SK}는 데미지가 크고 히트 판정이 콤보라 캐치에서 콤보로 이어집니다.',
                    '{LK} or {DG} could also Catch, but the {SK} you took deals more damage and its Combo hit result turns the Catch into a combo.',
                    '{LK}や{DG}でもキャッチできますが、加えておいた{SK}はダメージが大きく、ヒット判定がコンボなのでキャッチからコンボにつながります。',
                    {'kind': 'card', 'card': 'SK'},
                ),
                _message(
                    '{SK}로 캐치하세요. 이 기술은 쓰고 나면 브레이크되지만 그만한 값을 합니다.',
                    'Catch with {SK}. It breaks after use, but it is worth it.',
                    '{SK}でキャッチしましょう。この技は使うとブレイクされますが、それだけの価値があります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-combo',
            'allow': [('select_combo_first', 'LK'), ('select_combo_followup', 'DG')],
            'opponent': [],
            'messages': [
                _message(
                    '캐치가 콤보로 이어졌습니다! 속도 {LK.frame}인 {LK} 다음에 속도 {DG.frame}인 {DG}를 이어 마무리하세요.',
                    'The Catch became a combo! Follow with {LK} (speed {LK.frame}) and then {DG} (speed {DG.frame}).',
                    'キャッチがコンボにつながりました！速度{LK.frame}の{LK}の次に速度{DG.frame}の{DG}をつないで締めましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 상대가 유리할 때는 수비로 버틴다 ② 수비가 손에 있으면 겟에서 캐치용 고프레임 기술을 미리 가져온다 ③ 막으면 상대가 잃은 FP 이하 속도로 캐치 — 많이 잃게 할수록 강한 기술로 ④ 히트 판정이 콤보인 기술로 캐치하면 콤보까지 이어진다.',
            'You learned: ① when your opponent is ahead, hold on with a defense ② if you hold a defense, take a high-frame Catch technique in the Get ③ after a guard, Catch with speed up to the FP they lost — the more they lose, the stronger your technique ④ catching with a Combo-result technique continues into a combo.',
            '学んだこと：① 相手が有利なときは守備で耐える ② 守備が手札にあれば、ゲットでキャッチ用の高フレーム技を先に加える ③ 防いだら相手が失ったFP以下の速度でキャッチ — 多く失わせるほど強い技で ④ ヒット判定がコンボの技でキャッチするとコンボまでつながる。',
        ),
    ],
}

MID_ANTICATCH = {
    'id': 'mid-anticatch',
    'version': 1,
    'level': 'intermediate',
    'title': _text('캐치 당하지 않기', 'Avoiding catches', 'キャッチされない'),
    'summary': _text(
        '막혔을 때 잃는 FP와 상대 손패의 캐치 후보를 비교해, 캐치를 내주지 않는 공격을 고릅니다.',
        "Compare the FP you lose when guarded with the Catch candidates in your opponent's hand, and pick attacks that give no Catch.",
        '防がれたときに失うFPと相手の手札のキャッチ候補を比べ、キャッチを許さない攻撃を選びます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    # ST: 가드 FP가 큰 강한 공격, G: 가드 FP가 K2의 속도보다 작은 강한 공격, SG: ST·G의 위치를 막는 상대 수비,
    # K1: ST가 막혔을 때 상대가 캐치할 공격, K2: 상대 손패에 남는 가장 빠른 캐치 후보.
    'setup': {
        'characters': {'p1': 3, 'p2': 1},
        'cards': {
            'ST': 'ST2-005', 'F': 'ST2-002', 'G': 'ST2-009', 'L1': 'ST2-007',
            'SG': 'ST1-011', 'K1': 'UNC-AT-047', 'K2': 'AWL-AT-048', 'P2_EXTRA_1': 'UNC-AT-051', 'P2_EXTRA_2': 'LMI-AT-052',
        },
    },
    'roles': ('ST', 'F', 'G', 'L1', 'SG', 'K1', 'K2', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['ST', 'F'], 'list': ['G', 'L1']},
        'p2': {'hand': ['SG', 'K1', 'K2'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'ST')],
            'opponent': [('ready_card', 'SG')],
            'expect': {'battle': 'guarded'},
            'messages': [
                _message(
                    '고프레임 캐치를 이번에는 당하는 쪽에서 봅니다. 강한 공격이 막히면 어떻게 될까요?',
                    'Now look at high-frame catches from the receiving end. What happens when a strong attack gets guarded?',
                    '高フレームキャッチを今度はされる側から見ます。強い攻撃が防がれるとどうなるでしょうか？',
                ),
                _message(
                    '{ST}는 데미지 {ST.damage}로 강하지만 가드 FP가 {ST.fp_guard}입니다. 막히면 FP를 그만큼 잃어요.',
                    '{ST} deals {ST.damage} damage, but its guard FP is {ST.fp_guard}. If it is guarded, you lose that much FP.',
                    '{ST}はダメージ{ST.damage}と強いですが、ガードFPは{ST.fp_guard}です。防がれるとその分FPを失います。',
                    _anatomy('ST', 'fp'),
                ),
                _message(
                    '상대 손패에는 수비 {SG}({SG.defense})가 있습니다. 일부러 {ST}로 공격해 봅시다. {ST}를 레디하세요.',
                    'Your opponent holds the defense {SG} ({SG.defense}). Attack with {ST} anyway, on purpose. Ready {ST}.',
                    '相手の手札には守備{SG}（{SG.defense}）があります。あえて{ST}で攻撃してみましょう。{ST}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [],
            # 각본 상대는 바로 캐치하므로 이 단계의 글은 잠깐만 보인다. 설명은 다음 단계에서 한다.
            'opponent': [('play_catch_card', 'K1')],
            'messages': [
                _message('상대가 캐치합니다!', 'Your opponent Catches!', '相手がキャッチします！'),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'G')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '막히면서 내 FP는 {ST.fp_guard}가 되었습니다. 상대 FP가 0이고 내 FP가 음수이면, 상대는 내가 잃은 FP 이하 속도의 기술로 캐치할 수 있어요. 그래서 {K1}(속도 {K1.frame})에 캐치당해 {K1.damage} 데미지를 받았습니다.',
                    'Being guarded left your FP at {ST.fp_guard}. With their FP at 0 and yours negative, they may Catch with any technique of speed up to the FP you lost — so {K1} (speed {K1.frame}) caught you for {K1.damage} damage.',
                    '防がれて自分のFPは{ST.fp_guard}になりました。相手のFPが0で自分のFPがマイナスなら、相手は自分が失ったFP以下の速度の技でキャッチできます。だから{K1}（速度{K1.frame}）にキャッチされ、{K1.damage}ダメージを受けました。',
                ),
                _message(
                    '강한 공격이 막히면 데미지를 못 줄 뿐 아니라 캐치까지 내줍니다.',
                    'A guarded strong attack not only misses, it also hands over a Catch.',
                    '強い攻撃が防がれると、ダメージを与えられないだけでなくキャッチまで許します。',
                ),
                _message(
                    '캐치를 피하려면, 막혔을 때 잃는 FP가 상대 캐치 후보의 속도보다 작아야 합니다. 상대 손패에 남은 가장 빠른 공격은 {K2}(속도 {K2.frame}).',
                    "To avoid a Catch, the FP you lose when guarded must be less than the speed of their Catch candidates. The fastest attack left in their hand is {K2} (speed {K2.frame}).",
                    'キャッチを避けるには、防がれたときに失うFPが相手のキャッチ候補の速度より小さくなければいけません。相手の手札に残った最速の攻撃は{K2}（速度{K2.frame}）。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '리스트의 {G}는 데미지 {G.damage}로 강하면서도 가드 FP가 {G.fp_guard}입니다. 막혀도 {K2.frame}보다 적게 잃어요. {G}를 가져오세요.',
                    '{G} in your list deals {G.damage} damage yet has a guard FP of only {G.fp_guard}: even when guarded you lose less than {K2.frame}. Take {G}.',
                    'リストの{G}はダメージ{G.damage}と強いうえに、ガードFPは{G.fp_guard}です。防がれても{K2.frame}より少なく失うだけです。{G}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'G')],
            'opponent': [('ready_card', 'SG')],
            'expect': {'battle': 'guarded'},
            'messages': [
                _message(
                    '상대는 이번에도 {SG}로 수비할 것 같습니다. 상대 손패: {p2.hand_cards}.',
                    'Your opponent will probably defend with {SG} again. Their hand: {p2.hand_cards}.',
                    '相手は今回も{SG}で守りそうです。相手の手札：{p2.hand_cards}。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{G}는 막혀도 FP {G.fp_guard}. 상대의 가장 빠른 캐치 후보 {K2}(속도 {K2.frame})로도 캐치할 수 없습니다. {G}를 레디하세요.',
                    'Even if {G} is guarded, you only take {G.fp_guard}. Not even their fastest Catch candidate, {K2} (speed {K2.frame}), can Catch you. Ready {G}.',
                    '{G}は防がれてもFP{G.fp_guard}。相手の最速のキャッチ候補{K2}（速度{K2.frame}）でもキャッチできません。{G}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 공격이 막히면 가드 FP만큼 잃고, 상대는 내가 잃은 FP 이하 속도로 캐치할 수 있다 ② 상대가 수비할 것 같으면 상대 손패의 가장 빠른 캐치 후보를 세어 둔다 ③ 그보다 적게 잃는 공격(가드 FP가 작은 기술)이나 상대 수비가 막지 못하는 위치의 공격을 고른다.',
            "You learned: ① a guarded attack loses its guard FP, and your opponent may Catch at speeds up to what you lost ② when they are likely to defend, count the fastest Catch candidate in their hand ③ choose an attack that loses less than that (a small guard FP) or one at a position their defense cannot cover.",
            '学んだこと：① 攻撃が防がれるとガードFPの分だけ失い、相手は自分が失ったFP以下の速度でキャッチできる ② 相手が守りそうなら、相手の手札の最速のキャッチ候補を数えておく ③ それより少なく失う攻撃（ガードFPが小さい技）か、相手の守備が防げない位置の攻撃を選ぶ。',
        ),
    ],
}

MID_MIND = {
    'id': 'mid-mind',
    'version': 1,
    'level': 'intermediate',
    'title': _text('심리전', 'Mind games', '心理戦'),
    'summary': _text(
        '그랩과 대쉬로 수비를 벌해, 불리한 상대도 공격할 수밖에 없게 만듭니다.',
        'Punish defending with Grabs and Dashes so that even a losing opponent has to attack.',
        'グラブとダッシュで守備を咎め、不利な相手にも攻撃させるように仕向けます。',
    ),
    'setup': {
        'characters': {'p1': 1, 'p2': 3},
        'cards': {
            'GB': 'ST1-019', 'DS': 'ST1-015', 'DG': 'UNC-AT-046', 'LK': 'AWL-AT-048', 'L1': 'LMI-AT-052',
            'CB': 'ST2-010', 'Y1': 'ST2-007', 'Y2': 'ST2-009', 'GRB': 'CB01-AT-010', 'P2_EXTRA_1': 'ST2-008',
        },
    },
    'roles': ('GB', 'DS', 'DG', 'LK', 'L1', 'CB', 'Y1', 'Y2', 'GRB', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['GB', 'DS', 'DG', 'LK'], 'list': ['L1']},
        'p2': {'hand': ['CB', 'Y1', 'Y2'], 'list': ['GRB', 'P2_EXTRA_1']},
    },
    # 앞선 배틀로 내가 FP를 벌어 둔 상황에서 시작한다.
    'fp': {'p1': 4},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'GB')],
            'opponent': [('ready_card', 'CB')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '심리전입니다. 내 FP는 {p1.fp}, 상대는 {p2.fp}. 내가 유리하니 상대는 공격하면 카운터당할까 봐 수비를 고르기 쉽습니다.',
                    'Mind games. Your FP is {p1.fp}, theirs {p2.fp}. You are ahead, so your opponent, afraid of being countered, is likely to defend.',
                    '心理戦です。自分のFPは{p1.fp}、相手は{p2.fp}。こちらが有利なので、相手はカウンターを恐れて守備を選びがちです。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '상대 손패: {p2.hand_cards}. 수비 {CB}는 {CB.defense}로 상·중·하단을 모두 막습니다. 중단·하단을 섞어서는 뚫을 수 없어요.',
                    "Your opponent's hand: {p2.hand_cards}. The defense {CB} covers every position ({CB.defense}). Mixing mid and low will not get through.",
                    '相手の手札：{p2.hand_cards}。守備の{CB}は{CB.defense}で上・中・下段をすべて防ぎます。中段・下段を混ぜても崩せません。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{GB}의 특수 판정은 {GB.special}. 효과 글대로 상대는 이 기술을 방어도 상쇄도 할 수 없습니다. 수비만 하는 상대를 잡는 기술이에요.',
                    'The special judgment of {GB} is {GB.special}. As its text says, it cannot be guarded or clashed: it punishes an opponent who only defends.',
                    '{GB}の特殊判定は{GB.special}。効果文の通り、相手はこの技を防御も相殺もできません。守ってばかりの相手を捕まえる技です。',
                    _anatomy('GB', 'special'),
                ),
                _message(
                    '상대 손패에 그랩이 없으니 그랩 무효도 당하지 않습니다. {GB}를 레디하세요.',
                    'Your opponent holds no Grab, so they cannot negate yours. Ready {GB}.',
                    '相手の手札にグラブがないので、グラブ無効もされません。{GB}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [('play_catch_card', 'LK')],
            'opponent': [],
            'messages': [
                _message(
                    '그랩 히트! 내 FP {p1.fp}, 상대 FP {p2.fp}이니 캐치까지 넣읍시다. {LK}로 캐치하세요.',
                    'The Grab hits! Your FP is {p1.fp} and theirs {p2.fp}, so add a Catch. Catch with {LK}.',
                    'グラブがヒット！自分のFP{p1.fp}、相手のFP{p2.fp}なのでキャッチも入れましょう。{LK}でキャッチしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'L1')],
            'opponent': [('select_get_card', 'GRB')],
            'messages': [
                _message(
                    '{L1}를 가져오세요. 상대가 무엇을 가져가는지도 지켜보세요.',
                    'Take {L1}, and watch what your opponent takes.',
                    '{L1}を加えましょう。相手が何を加えるかも見ておいてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'DS')],
            'opponent': [('ready_card', 'CB')],
            'expect': {'battle': 'none'},
            'messages': [
                _message(
                    '상대가 그랩 기술 {GRB}를 가져갔습니다. 이제 내가 그랩을 쓰면 상대는 손패의 그랩을 브레이크해 무효로 할 수 있어요.',
                    'Your opponent took the Grab {GRB}. If you Grab now, they can break it from their hand to negate yours.',
                    '相手がグラブ技{GRB}を加えました。今グラブを使うと、相手は手札のグラブをブレイクして無効にできます。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '그래도 상대는 공격하기 무섭습니다. 다시 {CB}로 수비할 가능성이 커요. 이번엔 {DS}를 씁니다.',
                    'Still, attacking is scary for them, so they will probably defend with {CB} again. This time use {DS}.',
                    'それでも相手は攻撃するのが怖いので、また{CB}で守る可能性が高いです。今回は{DS}を使います。',
                ),
                _message(
                    '{DS}는 수비 기술입니다. 판정 후 데미지를 받지 않았다면 FP 6을 얻고, 서로의 배틀 존 카드를 리스트로 보낸 뒤 레디를 다시 합니다.',
                    '{DS} is a defense. If you took no damage after judgment, you gain 6 FP, both battle-zone cards go to the lists, and the Ready phase starts again.',
                    '{DS}は守備技です。判定後にダメージを受けていなければFP6を得て、互いのバトルゾーンのカードをリストに送り、レディをやり直します。',
                    _anatomy('DS', 'text'),
                ),
                _message(
                    '상대가 수비하면 대쉬로 FP를 공짜로 벌고 그 수비 카드까지 손패에서 치웁니다. {DS}를 레디하세요.',
                    'If they defend, the Dash earns free FP and clears that defense out of their hand. Ready {DS}.',
                    '相手が守れば、ダッシュでFPをただで稼ぎ、その守備カードも手札から消せます。{DS}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-reready',
            'allow': [('ready_card', 'DG')],
            'opponent': [('ready_card', 'Y1')],
            'expect': {'battle': 'counter'},
            'unbeatable': True,
            'messages': [
                _message(
                    'FP {p1.fp}! 상대의 {CB}는 리스트로 갔습니다. 상대 손패: {p2.hand_cards}.',
                    'FP {p1.fp}! Their {CB} went to the list. Their hand: {p2.hand_cards}.',
                    'FP{p1.fp}！相手の{CB}はリストへ行きました。相手の手札：{p2.hand_cards}。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '상대 입장에서 보면, 수비하면 그랩이나 대쉬에 당하고 이제 수비 카드도 없습니다. 불리해도 공격할 수밖에 없어요. 이렇게 상대가 공격하도록 몰아가는 것이 심리전입니다.',
                    'From their side: defending loses to Grabs and Dashes, and they have no defense left anyway. Even at a disadvantage they must attack. Pushing them into attacking is the mind game.',
                    '相手から見ると、守ればグラブやダッシュにやられ、もう守備カードもありません。不利でも攻撃するしかありません。こうして相手に攻撃させるのが心理戦です。',
                ),
                _message(
                    '상대 공격은 모두 느립니다. FP {p1.fp}로 속도 {DG.frame-p1.fp}가 되는 {DG}를 레디해 받아치세요.',
                    'All their attacks are slow. Ready {DG}, which runs at speed {DG.frame-p1.fp} with your {p1.fp} FP, and hit back.',
                    '相手の攻撃はどれも遅いです。FP{p1.fp}で速度{DG.frame-p1.fp}になる{DG}をレディして迎え撃ちましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 유리한 쪽이 공격하면 상대는 수비로 버티려 한다 ② 위치를 섞어도 뚫리지 않는 수비는 그랩(방어·상쇄 불가)과 대쉬(데미지가 없으면 FP 6)로 벌한다 ③ 수비가 통하지 않으면 상대는 불리해도 공격해 오고, 그때 빠른 공격으로 받아친다 ④ 상대 손패에 그랩이 있으면 내 그랩은 무효당할 수 있으니 카드 카운팅과 함께 쓴다.',
            'You learned: ① when you are ahead, your opponent tries to hold on by defending ② defenses that mixing positions cannot beat are punished by Grabs (cannot be guarded or clashed) and Dashes (6 FP if you take no damage) ③ once defending stops working, they must attack even when behind — meet it with a fast attack ④ a Grab in their hand can negate yours, so combine this with card counting.',
            '学んだこと：① 有利な側が攻めると、相手は守備で耐えようとする ② 位置を混ぜても崩せない守備は、グラブ（防御・相殺不可）とダッシュ（ダメージがなければFP6）で咎める ③ 守備が通じなければ相手は不利でも攻めてくるので、速い攻撃で迎え撃つ ④ 相手の手札にグラブがあると自分のグラブは無効にされうるので、カードカウンティングと合わせて使う。',
        ),
    ],
}

MID_ANTIGRAB = {
    'id': 'mid-antigrab',
    'version': 1,
    'level': 'intermediate',
    'title': _text('그랩·대쉬 대응', 'Answering Grabs and Dashes', 'グラブ・ダッシュへの対応'),
    'summary': _text(
        '상대가 유리할 때 수비만 하면 그랩·대쉬에 당합니다. 그랩으로 무효를 준비하고 빠른 공격을 섞습니다.',
        'Only defending while your opponent is ahead loses to Grabs and Dashes. Hold a Grab to negate theirs and mix in fast attacks.',
        '相手が有利なときに守ってばかりだとグラブ・ダッシュにやられます。グラブで無効を準備し、速い攻撃を混ぜます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    # 상대 FP 4에서 시작. GB: 무효되면 사용자가 FP를 잃는 상대 그랩, DS: 상대 대쉬,
    # G: GB를 무효로 할 내 그랩, A: 무효 뒤 상대의 모든 공격보다 빠른 공격.
    'setup': {
        'characters': {'p1': 1, 'p2': 1},
        'cards': {
            'D': 'ST1-011', 'A': 'ST1-016', 'F': 'UNC-AT-047', 'G': 'LMI-AT-051', 'L1': 'LMI-AT-052',
            'GB': 'ST1-019', 'DS': 'ST1-015', 'Y': 'UNC-AT-046', 'P2_EXTRA_1': 'ST1-020', 'P2_EXTRA_2': 'UNC-AT-051',
        },
    },
    'roles': ('D', 'A', 'F', 'G', 'L1', 'GB', 'DS', 'Y', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': {'hand': ['D', 'A', 'F'], 'list': ['G', 'L1']},
        'p2': {'hand': ['GB', 'DS', 'Y'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    # 앞선 배틀로 상대가 FP를 벌어 둔 상황에서 시작한다.
    'fp': {'p2': 4},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'GB')],
            'expect': {'battle': 'grabbed'},
            'messages': [
                _message(
                    '심리전을 이번에는 당하는 쪽에서 봅니다. 상대 FP는 {p2.fp}로 상대가 유리해요.',
                    'Now look at mind games from the receiving end. Your opponent has {p2.fp} FP and the advantage.',
                    '心理戦を今度はされる側から見ます。相手のFPは{p2.fp}で、相手が有利です。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '불리하니 수비하고 싶지만, 상대 손패에는 그랩 {GB}와 대쉬 {DS}가 있습니다. 둘 다 수비를 벌하는 기술이에요.',
                    'Being behind, you want to defend, but their hand holds the Grab {GB} and the Dash {DS}, both made to punish defending.',
                    '不利なので守りたいところですが、相手の手札にはグラブ{GB}とダッシュ{DS}があります。どちらも守備を咎める技です。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '먼저 수비만 하면 어떻게 되는지 봅시다. {D}를 레디하세요.',
                    'First, see what happens if you just defend. Ready {D}.',
                    'まずは守ってばかりだとどうなるか見てみましょう。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'G')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '그랩에 잡혔습니다. 그랩은 방어할 수 없고, 상대는 히트 FP까지 얻어 다시 유리합니다(FP {p2.fp}).',
                    'Grabbed. A Grab cannot be guarded, and the hit FP leaves them ahead again ({p2.fp} FP).',
                    'グラブに捕まりました。グラブは防御できず、相手はヒットFPまで得てまた有利です（FP{p2.fp}）。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '기초에서 배운 것처럼, 손패에 그랩 기술이 있으면 상대 그랩을 무효로 할 수 있습니다. 상대가 그랩을 들고 있으면 내 손에도 그랩을 들어 둡니다.',
                    'As in the basics, a Grab in your hand lets you negate theirs. When your opponent holds a Grab, keep one in your hand too.',
                    '基礎で学んだように、手札にグラブ技があれば相手のグラブを無効にできます。相手がグラブを持っているなら、自分の手札にもグラブを持っておきます。',
                ),
                _message(
                    '리스트의 그랩 {G}를 가져오세요.',
                    'Take the Grab {G} from your list.',
                    'リストのグラブ{G}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'GB')],
            'messages': [
                _message(
                    '상대는 여전히 유리합니다. 이번에도 수비하되, 손에 든 {G}로 그랩에 대비합니다. {D}를 레디하세요.',
                    'They are still ahead. Defend again, but this time with {G} in hand against the Grab. Ready {D}.',
                    '相手はまだ有利です。今回も守りますが、手札の{G}でグラブに備えます。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-negate',
            'allow': [('submit_decision', 'G')],
            'opponent': [],
            'messages': [
                _message(
                    '또 그랩입니다! {GB}의 효과 글을 보세요. 그랩 무효되면 사용자가 FP를 잃습니다.',
                    'A Grab again! Read the text of {GB}: if it is negated, its user loses FP.',
                    'またグラブです！{GB}の効果文を見てください。グラブ無効されると使用者がFPを失います。',
                    _anatomy('GB', 'text'),
                ),
                _message(
                    '손패의 {G}를 브레이크해 무효로 하세요.',
                    'Break {G} from your hand to negate it.',
                    '手札の{G}をブレイクして無効にしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-reready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'DS')],
            'expect': {'battle': 'hit'},
            'unbeatable': True,
            'messages': [
                _message(
                    '그랩 무효! 상대 FP는 {p2.fp}. 이제 내가 유리합니다.',
                    'Grab negated! Their FP is {p2.fp}. Now you are ahead.',
                    'グラブ無効！相手のFPは{p2.fp}。今度は自分が有利です。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '{DS}는 수비 위치가 없어, 공격을 맞으면 데미지를 받고 FP도 얻지 못합니다. 그랩·대쉬를 노리는 상대에게는 공격이 답이에요.',
                    '{DS} covers no position: if an attack lands, they take damage and gain no FP. Against an opponent fishing with Grabs and Dashes, attacking is the answer.',
                    '{DS}には守備位置がなく、攻撃を受けるとダメージを受けてFPも得られません。グラブ・ダッシュを狙う相手には攻撃が答えです。',
                    _anatomy('DS', 'text'),
                ),
                _message(
                    '상대 공격은 FP {p2.fp} 때문에 모두 느립니다. 가장 빠른 {Y}도 {Y.frame-p2.fp}. 속도 {A.frame}인 {A}를 레디하세요.',
                    'With {p2.fp} FP all their attacks are slow; even the fastest, {Y}, runs at {Y.frame-p2.fp}. Ready {A} (speed {A.frame}).',
                    '相手の攻撃はFP{p2.fp}のせいでどれも遅いです。最速の{Y}でも{Y.frame-p2.fp}。速度{A.frame}の{A}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 상대가 유리할 때 수비만 하면 그랩·대쉬에 당한다 ② 상대 손패에 그랩이 있으면 내 손패에도 그랩을 들어 무효를 준비한다(무효되면 FP를 잃는 그랩도 있다) ③ 대쉬는 공격을 맞으면 실패하니, 그랩·대쉬를 노리는 상대에게는 빠른 공격을 섞는다.',
            "You learned: ① only defending while your opponent is ahead loses to Grabs and Dashes ② when they hold a Grab, keep one in your hand to negate it (some Grabs cost FP when negated) ③ a Dash fails if an attack lands, so mix fast attacks in against an opponent fishing with Grabs and Dashes.",
            '学んだこと：① 相手が有利なときに守ってばかりだとグラブ・ダッシュにやられる ② 相手の手札にグラブがあれば、自分の手札にもグラブを持って無効に備える（無効されるとFPを失うグラブもある） ③ ダッシュは攻撃を受けると失敗するので、グラブ・ダッシュを狙う相手には速い攻撃を混ぜる。',
        ),
    ],
}

MID_COMBO = {
    'id': 'mid-combo',
    'version': 1,
    'level': 'intermediate',
    'title': _text('콤보 대미지 늘리기', 'Maximising combo damage', 'コンボダメージを伸ばす'),
    'summary': _text(
        '상대 체력이 적을 때, 어떤 기술을 가져와야 콤보 한 번으로 마무리할 수 있는지 계산합니다.',
        'When your opponent is low, work out which card to take so a single combo finishes them.',
        '相手の体力が少ないとき、どの技を加えれば1回のコンボで仕留められるかを計算します。',
    ),
    'setup': {
        'characters': {'p1': 3, 'p2': 2},
        'cards': {
            'A': 'ST2-004', 'C1': 'ST2-001', 'C2': 'ST2-002', 'D': 'AWL-AT-023',
            'T': 'ST2-009', 'NP': 'ST2-003', 'FAR': 'ST2-007',
            'Z': 'ST1-010', 'W': 'ST1-008', 'P2_EXTRA_1': 'ST1-002',
        },
    },
    'roles': ('A', 'C1', 'C2', 'D', 'T', 'NP', 'FAR', 'Z', 'W', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['A', 'C1', 'C2', 'D'], 'list': ['T', 'NP', 'FAR']},
        'p2': {'hand': ['Z', 'W'], 'list': ['P2_EXTRA_1']},
    },
    # 콤보 1번으로 딱 끝나는 체력. T를 가져오면 1400, NP를 가져오면 1300이 들어간다.
    'hp': {'p2': 1400},
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'Z')],
            'expect': {'battle': 'none'},
            'messages': [
                _message(
                    '이번에는 콤보 대미지 늘리기입니다. 상대 체력은 {p2.hp}. 콤보 한 번으로 끝낼 수 있을까요?',
                    'Next up: maximising combo damage. Your opponent has {p2.hp} HP. Can one combo finish them?',
                    '今回はコンボダメージを伸ばす方法です。相手の体力は{p2.hp}。1回のコンボで仕留められるでしょうか？',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '이번 턴은 {D}로 상대를 살피고, 겟 페이즈에서 콤보를 준비합시다. {D}를 레디하세요.',
                    'This turn, play it safe with {D} and prepare the combo in the Get phase. Ready {D}.',
                    'このターンは{D}で様子を見て、ゲットフェイズでコンボの準備をしましょう。{D}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'T')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '지금 손패의 콤보: 시동 {A}(데미지 {A.damage}), 이어서 {C1}(속도 {C1.frame}, 데미지 {C1.damage})과 {C2}(속도 {C2.frame}, 데미지 {C2.damage}).',
                    'Your combo in hand: the starter {A} ({A.damage} damage), then {C1} (speed {C1.frame}, {C1.damage}) and {C2} (speed {C2.frame}, {C2.damage}).',
                    '今の手札のコンボ：始動の{A}（ダメージ{A.damage}）、続けて{C1}（速度{C1.frame}、ダメージ{C1.damage}）と{C2}（速度{C2.frame}、ダメージ{C2.damage}）。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '보정을 넣어 계산하면 {A.damage} + ({C1.damage} − 100) + ({C2.damage} − 200). 상대 체력 {p2.hp}에는 모자랍니다. 4콤보째 카드가 필요해요.',
                    'With the penalties that is {A.damage} + ({C1.damage} − 100) + ({C2.damage} − 200) — not enough for {p2.hp} HP. You need a fourth card.',
                    '補正込みで計算すると{A.damage} + ({C1.damage} − 100) + ({C2.damage} − 200)。相手の体力{p2.hp}には足りません。4コンボ目のカードが必要です。',
                ),
                _message(
                    '리스트 후보: {NP}(속도 {NP.frame}, 데미지 {NP.damage}, 콤보 시 보정 없음), {T}(데미지 {T.damage}, 3콤보 뒤 7~10속도로 이을 수 있음), {FAR}(속도 {FAR.frame}).',
                    'Candidates in your list: {NP} (speed {NP.frame}, {NP.damage} damage, no combo penalty), {T} ({T.damage} damage, can follow Combo 3 at speed 7–10), {FAR} (speed {FAR.frame}).',
                    'リストの候補：{NP}（速度{NP.frame}、ダメージ{NP.damage}、コンボ時補正なし）、{T}（ダメージ{T.damage}、3コンボ後に7〜10速度でつなげる）、{FAR}（速度{FAR.frame}）。',
                    {'kind': 'zone', 'zone': 'p1.list'},
                ),
                _message(
                    '4콤보 보정은 −300입니다. {NP}는 보정이 없어 {NP.damage}, {T}는 {T.damage} − 300. {FAR}는 속도 {C2.frame} 다음에 이을 수 없어요. 보정이 커도 데미지가 큰 기술이 더 많이 남습니다.',
                    'Combo 4 takes −300. {NP} ignores it for {NP.damage}; {T} deals {T.damage} − 300. {FAR} cannot follow speed {C2.frame}. A big-damage technique keeps more even after a large penalty.',
                    '4コンボの補正は−300です。{NP}は補正なしで{NP.damage}、{T}は{T.damage} − 300。{FAR}は速度{C2.frame}の次につなげません。補正が大きくても、ダメージの大きい技のほうが多く残ります。',
                ),
                _message(
                    '상대를 한 번에 끝낼 카드, {T}를 가져오세요.',
                    'Take the card that finishes them in one go: {T}.',
                    '一度で仕留めるカード、{T}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'A')],
            'opponent': [('ready_card', 'W')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '상대는 속도 {W.frame}인 느린 공격을 냅니다. 콤보 시동 {A}를 레디해 카운터하세요.',
                    'Your opponent plays a slow attack at speed {W.frame}. Ready the combo starter {A} and counter it.',
                    '相手は速度{W.frame}の遅い攻撃を出します。コンボ始動の{A}をレディしてカウンターしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-combo',
            'allow': [('select_combo_first', 'C1'), ('select_combo_followup', 'C2'), ('play_combo_card', 'T')],
            'opponent': [],
            'expect': {'winner': 'p1'},
            'messages': [
                _message(
                    '카운터, 1콤보! 첫 카드 {C1}, 이어서 {C2}를 고르고, 마지막으로 {T}를 4콤보로 이으세요.',
                    'Counter — Combo 1! Pick {C1}, then {C2}, and finally chain {T} as Combo 4.',
                    'カウンターで1コンボ！1枚目に{C1}、続けて{C2}を選び、最後に{T}を4コンボ目としてつなげましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 콤보는 이어질수록 −100씩 보정되니 데미지가 큰 기술을 뒤에 둔다 ② 보정 없음, 속도를 바꿔 잇기 같은 효과를 활용한다 ③ 상대 체력이 보이면 겟에서 "콤보 한 번에 끝낼 카드"를 계산해 가져온다.',
            'You learned: ① each combo step costs another −100, so put big-damage techniques later ② use effects such as "no combo penalty" or "follow at a different speed" ③ when your opponent is low, calculate in the Get which card ends it in one combo.',
            '学んだこと：① コンボはつなぐほど−100ずつ補正されるので、ダメージの大きい技を後ろに置く ② 補正なし、速度を変えてつなぐといった効果を活用する ③ 相手の体力が見えたら、ゲットで「1回のコンボで仕留めるカード」を計算して加える。',
        ),
    ],
}

MID_HP = {
    'id': 'mid-hp',
    'version': 1,
    'level': 'intermediate',
    'title': _text('체력 관리', 'Managing your HP', '体力の管理'),
    'summary': _text(
        '상대 콤보 한 번에 끝나는 체력이면, 위험한 수를 줄이고 콤보 시동기만큼은 확실히 막습니다.',
        "When one enemy combo would finish you, cut the risky plays and make sure the combo starter cannot land.",
        '相手のコンボ1回で終わる体力なら、危ない手を減らし、コンボ始動技だけは確実に防ぎます。',
    ),
    # 검증한 배정(2026.11.16-CB04, check_tutorials로 끝까지 진행). 설정 LUMEN_TUTORIAL_SETUP이 우선한다.
    # 내 체력 1300. 상대 콤보 CS → C1 → C2 → T는 1400(mid-combo와 같은 줄)이라 맞으면 진다.
    # BIG이 CS에 카운터당하면 그대로 콤보로 지는 것도 엔진으로 확인했다.
    # D: CS의 위치를 막는 수비, X: D가 막지 못하지만 콤보로 이어지지 않는 상대 공격, K: CS 가드 뒤 캐치할 공격.
    'setup': {
        'characters': {'p1': 1, 'p2': 3},
        'cards': {
            'D': 'ST1-011', 'K': 'UNC-AT-047', 'BIG': 'ST1-020', 'L1': 'LMI-AT-052',
            'CS': 'ST2-004', 'C1': 'ST2-001', 'C2': 'ST2-002', 'T': 'ST2-009', 'X': 'ST2-007', 'P2_EXTRA_1': 'ST2-008',
        },
    },
    'roles': ('D', 'K', 'BIG', 'L1', 'CS', 'C1', 'C2', 'T', 'X', 'P2_EXTRA_1'),
    'board': {
        'p1': {'hand': ['D', 'K', 'BIG'], 'list': ['L1']},
        'p2': {'hand': ['CS', 'C1', 'C2', 'T', 'X'], 'list': ['P2_EXTRA_1']},
    },
    'hp': {'p1': 1300},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'D')],
            'opponent': [('ready_card', 'CS')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '콤보 대미지 늘리기를 이번에는 당하는 쪽에서 봅니다. 내 체력은 {p1.hp}. 상대 콤보 한 번이면 끝나는 체력일까요?',
                    'Now look at combo damage from the receiving end. You have {p1.hp} HP. Would one enemy combo finish you?',
                    'コンボダメージを今度は受ける側から見ます。自分の体力は{p1.hp}。相手のコンボ1回で終わる体力でしょうか？',
                    {'kind': 'hud', 'hud': 'p1.hp'},
                ),
                _message(
                    '상대 손패: {p2.hand_cards}. 히트 판정이 콤보인 시동기는 {CS}({CS.pos}) 하나입니다.',
                    "Your opponent's hand: {p2.hand_cards}. The only starter with a Combo hit result is {CS} ({CS.pos}).",
                    '相手の手札：{p2.hand_cards}。ヒット判定がコンボの始動技は{CS}（{CS.pos}）1枚です。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '{CS}가 들어가면 {CS.damage} + {C1}({C1.damage} − 100) + {C2}({C2.damage} − 200) + {T}({T.damage} − 300). 더하면 내 체력 {p1.hp}를 넘습니다.',
                    'If {CS} lands: {CS.damage} + {C1} ({C1.damage} − 100) + {C2} ({C2.damage} − 200) + {T} ({T.damage} − 300). That adds up to more than your {p1.hp} HP.',
                    '{CS}が入ると{CS.damage} + {C1}（{C1.damage} − 100） + {C2}（{C2.damage} − 200） + {T}（{T.damage} − 300）。足すと自分の体力{p1.hp}を超えます。',
                ),
                _message(
                    '{BIG}(데미지 {BIG.damage})로 한 방을 노리고 싶어도, 속도 {BIG.frame}라 {CS}(속도 {CS.frame})에 카운터당하면 그대로 집니다.',
                    'You may want a big hit with {BIG} ({BIG.damage} damage), but at speed {BIG.frame}, being countered by {CS} (speed {CS.frame}) loses the game on the spot.',
                    '{BIG}（ダメージ{BIG.damage}）で一発を狙いたくても、速度{BIG.frame}なので{CS}（速度{CS.frame}）にカウンターされればそのまま負けます。',
                    {'kind': 'card', 'card': 'BIG'},
                ),
                _message(
                    '콤보 시동기만 막으면 됩니다. {X}처럼 콤보로 이어지지 않는 공격은 맞아도 {X.damage}만 받아 버틸 수 있어요. {CS.pos}을 막는 {D}({D.defense})를 레디하세요.',
                    'You only need to stop the combo starter. An attack that does not lead into a combo, like {X}, costs just {X.damage}, which you can survive. Ready {D} ({D.defense}), which covers {CS.pos}.',
                    'コンボ始動技さえ防げば大丈夫です。{X}のようにコンボにつながらない攻撃は受けても{X.damage}だけで耐えられます。{CS.pos}を防ぐ{D}（{D.defense}）をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [('play_catch_card', 'K')],
            'opponent': [],
            'messages': [
                _message(
                    '막았습니다! {D}의 효과로 200을 받았지만 콤보는 피했어요. 상대 FP는 {p2.fp}.',
                    "Guarded! {D}'s effect cost you 200, but you avoided the combo. Their FP is {p2.fp}.",
                    '防ぎました！{D}の効果で200を受けましたが、コンボは避けられました。相手のFPは{p2.fp}。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '상대가 잃은 {p2.fp_lost} 이하 속도의 {K}로 캐치해 되갚으세요.',
                    'Pay them back: Catch with {K}, whose speed is within the {p2.fp_lost} they lost.',
                    '相手が失った{p2.fp_lost}以下の速度の{K}でキャッチしてやり返しましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 내 체력과 상대 콤보(시동기 + 손패·리스트의 이을 카드, 보정 포함)의 최대 데미지를 비교한다 ② 한 번에 끝나는 체력이면 느린 큰 기술 같은 위험한 수를 줄이고 콤보 시동기의 위치를 막는다 ③ 콤보로 이어지지 않는 단발은 맞아도 버틸 수 있으니, 모든 위치를 막으려 하지 않아도 된다.',
            "You learned: ① compare your HP with the maximum damage of your opponent's combo (starter plus follow-ups in hand and list, penalties included) ② if one combo would finish you, cut risky plays such as slow big techniques and cover the combo starter's position ③ single hits that do not combo can be survived, so you need not cover every position.",
            '学んだこと：① 自分の体力と相手のコンボ（始動技＋手札・リストのつなぐカード、補正込み）の最大ダメージを比べる ② 1回で終わる体力なら、遅い大技のような危ない手を減らし、コンボ始動技の位置を防ぐ ③ コンボにつながらない単発は受けても耐えられるので、すべての位置を防ごうとしなくてよい。',
        ),
    ],
}


# --------------------------------------------------------------------------
# 고급: 캐릭터별 단원. 내용은 docs/TUTORIAL_CHARACTER_FORM_*.md 양식에서 옮겼다.

BOND = {'kind': 'hud', 'hud': 'p1.passive.hidden_bond'}

VIOLA_BOND = {
    'id': 'viola-bond',
    'version': 1,
    'level': 'advanced',
    'title': _text('비올라: 은연 획득과 카드 전환', 'VIOLA: Hidden Bond and card cycling', 'ヴィオラ：隠縁の獲得とカードの入れ替え'),
    'summary': _text(
        '첫 콤보로 은연 카운터를 쌓으면서 리스트와 손패를 은연용 카드로 바꿉니다.',
        'Build Hidden Bond Counters with your first combo while turning your list and hand into Hidden Bond cards.',
        '最初のコンボで隠縁カウンターを貯めながら、リストと手札を隠縁用のカードに入れ替えます。',
    ),
    # 비올라 대 루트. X는 FP 3으로도 SG에 막히고 가드 FP가 -8이라 SK(속도 8)로 캐치된다.
    'setup': {
        'characters': {'p1': 7, 'p2': 3},
        'cards': {
            'MT': 'ST6-PS1',
            'SG': 'ST1-011', 'DG': 'ST1-012', 'QA': 'UNC-AT-038', 'PL': 'ST6-003', 'SK': 'ST1-018', 'SC': 'AWL-AT-051',
            'PP': 'ST6-009', 'FE': 'ST6-006', 'NS': 'AWL-AT-042', 'AR': 'ST6-007', 'GP': 'CB01-AT-021',
            'DU': 'CB04-AT-041', 'AS': 'UNC-AT-052', 'FO': 'AWL-AT-043',
            'NJ': 'UNC-AT-037', 'BC': 'ST6-005', 'DV': 'CRS-AT-037',
            'X': 'ST2-005', 'Y': 'ST2-001', 'P2H': 'ST2-006', 'P2_EXTRA_1': 'ST2-008',
        },
    },
    'roles': (
        'MT', 'SG', 'DG', 'QA', 'PL', 'SK', 'SC', 'PP', 'FE', 'NS', 'AR', 'GP', 'DU', 'AS', 'FO',
        'NJ', 'BC', 'DV', 'X', 'Y', 'P2H', 'P2_EXTRA_1',
    ),
    'board': {
        'p1': {
            'passive': ['MT'],
            'hand': ['SG', 'DG', 'QA', 'PL', 'SK', 'SC'],
            'list': ['PP', 'FE', 'NS', 'AR', 'GP', 'DU', 'AS', 'FO'],
            'side': ['NJ', 'BC', 'DV'],
        },
        'p2': {'hand': ['X', 'Y', 'P2H'], 'list': ['P2_EXTRA_1']},
    },
    'fp': {'p2': 3},
    'priority': 'p2',
    'counters': {'p1': {'hidden_bond': 0}},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'SG')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'guard'},
            'messages': [
                _message(
                    '비올라는 은연 카운터를 얻은 뒤부터 강해지는 캐릭터입니다. {NJ}나 {PP}처럼 강한 기술은 은연이 있어야 쓸 수 있어요.',
                    'VIOLA becomes strong once she has Hidden Bond Counters. Powerful techniques such as {PP} and {NJ} can only be used while you have one.',
                    'ヴィオラは隠縁カウンターを得てから強くなるキャラクターです。{PP}や{NJ}のような強い技は、隠縁がないと使えません。',
                ),
                _message(
                    '은연은 특성 {MT}로 얻습니다. 비올라는 콤보에서 속도를 2 건너뛰어 이을 수 있고, 그렇게 이을 때마다 은연을 1개(최대 3개) 얻어요.',
                    'You gain them through the trait {MT}. VIOLA can skip ahead by 2 speed in a combo, and each time she does she gains 1 Hidden Bond (max 3).',
                    '隠縁は特性{MT}で得ます。ヴィオラはコンボで速度を2つ飛ばしてつなげることができ、そうするたびに隠縁を1個（最大3個）得ます。',
                ),
                _message(
                    '게임 초반, 상대가 FP {p2.fp}만큼 유리합니다. 무리해서 공격하지 말고 막은 뒤 캐치로 첫 콤보를 노려 봅시다.',
                    'It is early in the game and your opponent is ahead by {p2.fp} FP. Rather than forcing an attack, guard and aim for your first combo from a Catch.',
                    'ゲーム序盤、相手がFP{p2.fp}だけ有利です。無理に攻撃せず、防いでからキャッチで最初のコンボを狙いましょう。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '상단과 중단을 막는 {SG}를 레디하세요.',
                    'Ready {SG}, which guards high and mid.',
                    '上段と中段を防ぐ{SG}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [('play_catch_card', 'SK')],
            'opponent': [],
            'messages': [
                _message(
                    '{X}를 막아 상대 FP가 {p2.fp}이 되었습니다. 속도 {p2.fp_lost} 이하의 기술로 캐치할 수 있어요.',
                    'You guarded {X}, leaving your opponent at {p2.fp} FP. You can Catch with a technique of speed {p2.fp_lost} or lower.',
                    '{X}を防ぎ、相手のFPは{p2.fp}になりました。速度{p2.fp_lost}以下の技でキャッチできます。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '속도 {SK.frame}이고 히트 판정이 콤보인 {SK}로 캐치해 콤보를 시작하세요.',
                    'Catch with {SK} (speed {SK.frame}), whose hit result is Combo, to start a combo.',
                    'ヒット判定がコンボの{SK}（速度{SK.frame}）でキャッチしてコンボを始めましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-refill',
            'allow': [('submit_decision', 'DV')],
            'opponent': [],
            'messages': [
                _message(
                    '{SK}는 쓰고 나면 브레이크되고, 그 자리를 사이드 덱의 카드로 채울 수 있습니다. 첫 콤보는 리스트를 은연용 카드로 바꿀 기회예요.',
                    '{SK} breaks after use, and you may refill your list from the side deck. Your first combo is a chance to turn your list into Hidden Bond cards.',
                    '{SK}は使うとブレイクされ、その分をサイドデッキのカードで補充できます。最初のコンボは、リストを隠縁用のカードに入れ替えるチャンスです。',
                ),
                _message(
                    '은연 3개일 때 리스트에서 바로 콤보에 쓸 수 있는 {DV}를 보충하세요.',
                    'Refill with {DV}, which can join a combo straight from your list while you have 3 Hidden Bonds.',
                    '隠縁が3個のときにリストから直接コンボに使える{DV}を補充してください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-combo',
            'allow': [('select_combo_first', 'QA', {'speed': 6}), ('select_combo_followup', 'PL', {'speed': 8})],
            'opponent': [],
            'messages': [
                _message(
                    '이제 은연을 쌓습니다. {QA}는 콤보에서 속도 6~9 중 하나로, {PL}는 속도 8로도 쓸 수 있어요.',
                    'Time to build Hidden Bond. In a combo {QA} can be used at any speed from 6 to 9, and {PL} can also be used at speed 8.',
                    'ここから隠縁を貯めます。{QA}はコンボで速度6～9のどれかで、{PL}は速度8でも使えます。',
                    {'kind': 'card', 'card': 'QA'},
                ),
                _message(
                    '6 → 8로 이으면 속도가 2 차이 나서 은연을 얻습니다. {PL}는 속도 8로 써야 리스트의 기술을 가져오는 효과도 발동해요.',
                    'Going 6 → 8 is a gap of 2, so you gain a Hidden Bond. {PL} must also be used at speed 8 for its effect that takes a technique from your list.',
                    '6 → 8とつなぐと速度の差が2になり、隠縁を得ます。{PL}は速度8で使わないと、リストの技を手札に加える効果も発動しません。',
                    {'kind': 'card', 'card': 'PL'},
                ),
                _message(
                    '속도는 카드를 낼 때 직접 고릅니다. 카드를 누르거나 배틀 존으로 끌어 놓으면 쓸 수 있는 속도가 버튼으로 나옵니다. {QA}는 6속도, 이어서 {PL}는 8속도 버튼을 누르세요.',
                    'You choose the speed when you play the card. Tap the card or drag it to the Battle Zone, and the speeds you can use appear as buttons. Press speed 6 for {QA}, then speed 8 for {PL}.',
                    '速度はカードを出すときに自分で選びます。カードを押すかバトルゾーンへドラッグすると、使える速度がボタンで表示されます。{QA}は速度6、続けて{PL}は速度8のボタンを押しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-order',
            'allow': [('submit_decision', None, {'ability': 'st6-003-n1'})],
            'opponent': [],
            'messages': [
                _message(
                    '두 효과가 함께 발동했습니다. {PL}의 효과와, 은연을 얻는 {MT}예요. 이번에는 순서가 결과를 바꾸지 않습니다. {PL}의 효과부터 고르세요.',
                    'Two effects triggered together: {PL} and {MT}, which gives you a Hidden Bond. The order does not matter this time. Choose the effect of {PL} first.',
                    '2つの効果が同時に発動しました。{PL}の効果と、隠縁を得る{MT}です。今回は順番で結果は変わりません。{PL}の効果から選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-refill-2',
            'allow': [('submit_decision', 'NJ')],
            'opponent': [],
            'messages': [
                _message(
                    '{PL}가 브레이크되어 한 번 더 보충할 수 있습니다. 은연이 있으면 쓸 수 있는 강력한 기술, {NJ}를 리스트에 넣으세요.',
                    '{PL} broke, so you may refill once more. Put {NJ}, a powerful technique you can use while you have a Hidden Bond, into your list.',
                    '{PL}がブレイクされたので、もう一度補充できます。隠縁があれば使える強力な技、{NJ}をリストに加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-take',
            'allow': [('submit_decision', 'AR')],
            'opponent': [],
            'messages': [
                _message(
                    '은연을 {p1.bond}개 얻었습니다! 이제 {PL}의 효과로 리스트에서 기술 1장을 가져옵니다.',
                    'You now have {p1.bond} Hidden Bond! Next, {PL} lets you take 1 technique from your list.',
                    '隠縁が{p1.bond}個になりました！次に{PL}の効果で、リストから技を1枚手札に加えます。',
                    BOND,
                ),
                _message(
                    '{AR}은 은연이 있으면 콤보에서 속도 10으로 쓸 수 있습니다. 8 → 10으로 또 2 차이가 나죠. {AR}을 가져오세요.',
                    'With a Hidden Bond, {AR} can be used at speed 10 in a combo. That makes 8 → 10, another gap of 2. Take {AR}.',
                    '{AR}は隠縁があればコンボで速度10で使えます。8 → 10でまた差が2になりますね。{AR}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-finish',
            'allow': [('play_combo_card', 'AR', {'speed': 10})],
            'opponent': [],
            'messages': [
                _message(
                    '{AR}을 속도 10으로 이어 은연을 하나 더 얻으세요.',
                    'Chain {AR} at speed 10 to gain one more Hidden Bond.',
                    '{AR}を速度10でつないで、隠縁をもう1個得ましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'PP')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '콤보 한 번으로 은연 {p1.bond}개를 얻고, 리스트에는 {DV}와 {NJ}까지 들어왔습니다.',
                    'With a single combo you gained {p1.bond} Hidden Bonds and brought {DV} and {NJ} into your list.',
                    'コンボ1回で隠縁を{p1.bond}個得て、リストには{DV}と{NJ}も入りました。',
                    BOND,
                ),
                _message(
                    '이제 은연을 쓸 카드를 손에 넣을 차례입니다. {PP}은 원래 속도 {PP.frame}이지만, 내 FP가 유리하지 않으면 8 빨라져 속도 5가 됩니다.',
                    'Now take a card that uses them. {PP} is normally speed {PP.frame}, but when you are not ahead on FP it becomes 8 faster: speed 5.',
                    '次は隠縁を生かすカードを手札に加えます。{PP}は本来速度{PP.frame}ですが、自分のFPが有利でなければ8速くなり、速度5になります。',
                    {'kind': 'card', 'card': 'PP'},
                ),
                _message(
                    '콤보가 끝나면 서로 FP 0이라 바로 쓰기 좋아요. 속도 5로 콤보를 시작할 수 있으니 상대는 빠른 기술로 맞서기 어렵습니다. {PP}을 가져오세요.',
                    'Both players are at 0 FP after a combo, so it is ready right away. You can start a combo at speed 5, which makes it hard for your opponent to fight back with fast techniques. Take {PP}.',
                    'コンボが終わるとお互いFP0なので、すぐに使いやすい状態です。速度5でコンボを始められるため、相手は速い技で対抗しにくくなります。{PP}を加えましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '배운 것: ① 은연은 콤보에서 속도를 2 차이 나게 이으면 얻는다 ② {PL}는 속도 8로 써서 리스트의 기술을 가져온다 ③ 브레이크 보충과 겟으로 리스트와 손패를 은연용 카드로 바꾼다.',
            'You learned: ① you gain Hidden Bond by chaining with a speed gap of 2 ② use {PL} at speed 8 to take a technique from your list ③ use break refills and the Get to turn your list and hand into Hidden Bond cards.',
            '学んだこと：① 隠縁はコンボで速度の差を2にしてつなぐと得られる ② {PL}は速度8で使い、リストの技を手札に加える ③ ブレイクの補充とゲットで、リストと手札を隠縁用のカードに入れ替える。',
        ),
    ],
}

VIOLA_COMBO = {
    'id': 'viola-combo',
    'version': 1,
    'level': 'advanced',
    'title': _text('비올라: 콤보 카드 사용법', 'VIOLA: using your combo cards', 'ヴィオラ：コンボカードの使い方'),
    'summary': _text(
        '손패를 아끼는 짧은 콤보와, 한 번에 끝내는 풀콤보를 상황에 맞게 씁니다.',
        'Choose between a short combo that saves your hand and a full combo that ends the game.',
        '手札を節約する短いコンボと、一気に決めるフルコンボを状況に合わせて使い分けます。',
    ),
    # 비올라 대 이오몽. A는 속도 5(빨라진 PP와 동시히트). 장면 2의 상대 체력 2500 <= 풀콤보 2600.
    'setup': {
        'characters': {'p1': 7, 'p2': 14},
        'cards': {
            'MT': 'ST6-PS1',
            'PP': 'ST6-009', 'AR': 'ST6-007', 'FO': 'AWL-AT-043', 'NJ': 'UNC-AT-037', 'SG': 'ST1-011', 'DG': 'ST1-012',
            'QA': 'UNC-AT-038', 'BC': 'ST6-005', 'DV': 'CRS-AT-037', 'ZS': 'LMI-AT-050',
            'A': 'CB02-AT-003', 'SG2': 'ST1-011', 'DG2': 'ST1-012', 'P2_EXTRA_1': 'CB02-AT-004',
        },
    },
    'roles': ('MT', 'PP', 'AR', 'FO', 'NJ', 'SG', 'DG', 'QA', 'BC', 'DV', 'ZS', 'A', 'SG2', 'DG2', 'P2_EXTRA_1'),
    'board': {
        'p1': {
            'passive': ['MT'],
            'hand': ['PP', 'AR', 'FO', 'NJ', 'SG', 'DG', 'QA'],
            'list': ['DV', 'ZS'],
            'side': ['BC'],
        },
        'p2': {'hand': ['A', 'SG2', 'DG2'], 'list': ['P2_EXTRA_1']},
    },
    'counters': {'p1': {'hidden_bond': 2}},
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'PP')],
            'opponent': [('ready_card', 'A')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '은연을 모은 비올라의 콤보 두 가지를 배웁니다. 손패를 아끼는 짧은 콤보와, 데미지를 최대로 내는 풀콤보예요.',
                    'You will learn two combos for a VIOLA with Hidden Bonds: a short one that saves your hand and a full one for maximum damage.',
                    '隠縁を貯めたヴィオラのコンボを2つ学びます。手札を節約する短いコンボと、ダメージを最大にするフルコンボです。',
                ),
                _message(
                    '지금 은연은 {p1.bond}개, 서로 FP는 0입니다. FP가 유리하지 않으니 {PP}은 속도 5로 빨라져요.',
                    'You have {p1.bond} Hidden Bonds and both players are at 0 FP. Since you are not ahead, {PP} speeds up to 5.',
                    '今の隠縁は{p1.bond}個、お互いのFPは0です。FPが有利ではないので、{PP}は速度5まで速くなります。',
                    BOND,
                ),
                _message(
                    '{PP}을 레디하세요.',
                    'Ready {PP}.',
                    '{PP}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-combo',
            'allow': [('select_combo_first', 'FO', {'speed': 9}), ('select_combo_followup', 'AR', {'speed': 11})],
            'opponent': [],
            'messages': [
                _message(
                    '상대도 속도 5인 {A}를 내서 동시히트! 서로 데미지를 받았지만, 콤보를 시작하는 쪽은 비올라입니다.',
                    'Your opponent also used a speed 5 technique, {A}, so both hit! You each took damage, but only VIOLA gets to start a combo.',
                    '相手も速度5の{A}を出して同時ヒット！お互いにダメージを受けましたが、コンボを始められるのはヴィオラです。',
                ),
                _message(
                    '{FO}를 내면서 9속도 버튼을, {AR}을 내면서 11속도 버튼을 고르세요. 2 차이가 나므로 은연이 3개가 됩니다.',
                    'Play {FO} and press speed 9, then play {AR} and press speed 11. The gap of 2 brings you to 3 Hidden Bonds.',
                    '{FO}を出して速度9、{AR}を出して速度11のボタンを選びましょう。差が2なので隠縁が3個になります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-list',
            'allow': [('play_combo_card', 'DV')],
            'opponent': [],
            'messages': [
                _message(
                    '은연 {p1.bond}개! 이제 {DV}를 손패가 아니라 리스트에서 바로 쓸 수 있습니다.',
                    '{p1.bond} Hidden Bonds! Now you can use {DV} straight from your list instead of your hand.',
                    '隠縁が{p1.bond}個！これで{DV}を手札ではなくリストから直接使えます。',
                    BOND,
                ),
                _message(
                    '리스트에서 속도 {DV.frame}인 {DV}를 이으세요. 11 → {DV.frame}도 2 차이입니다.',
                    'Chain {DV} (speed {DV.frame}) from your list. 11 → {DV.frame} is also a gap of 2.',
                    'リストの{DV}（速度{DV.frame}）をつなぎましょう。11 → {DV.frame}も差は2です。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-effect',
            'allow': [('submit_decision', None, {'ability': 'crs-at-037-n2'})],
            'opponent': [],
            'messages': [
                _message(
                    '{DV}는 은연 1개를 써서, 이번 콤보에 쓴 손·발 판정 기술 1장을 속도와 상관없이 한 번 더 이을 수 있습니다. 은연을 쓰는 효과를 고르세요.',
                    '{DV} can spend 1 Hidden Bond to chain one Hand or Foot technique you already used in this combo again, ignoring speed. Choose the effect that spends a Hidden Bond.',
                    '{DV}は隠縁を1個使い、このコンボで使った手・足判定の技を1枚、速度に関係なくもう一度つなげられます。隠縁を使う効果を選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-finish',
            'allow': [('play_combo_card', 'FO', {'speed': 8})],
            'opponent': [],
            'messages': [
                _message(
                    '은연 1개를 썼지만 2 차이로 이어서 다시 얻었습니다. 그대로 {p1.bond}개예요.',
                    'You spent 1 Hidden Bond, but the gap of 2 gave it back. You still have {p1.bond}.',
                    '隠縁を1個使いましたが、差を2にしてつないだので取り戻しました。{p1.bond}個のままです。',
                    BOND,
                ),
                _message(
                    '마지막은 {FO}, 꼭 속도 8로! 3콤보 뒤에 속도 9로 쓰면 {FO}가 브레이크됩니다. 속도 8로 쓰면 콤보가 끝난 뒤 손으로 돌아와요.',
                    'Finish with {FO}, and make sure it is speed 8! Used at speed 9 after a 3-combo, {FO} breaks. At speed 8 it returns to your hand when the combo ends.',
                    '最後は{FO}、必ず速度8で！3コンボの後に速度9で使うと{FO}はブレイクされます。速度8なら、コンボの後に手札へ戻ります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            # 양식: "아리나 바트망과 페인 프리즌을 다시 손으로 가져온 상태로 진행, 상대 체력은 2500"
            'scene': {
                'board': {
                    'p1': {
                        'passive': ['MT'],
                        'hand': ['PP', 'AR', 'FO', 'NJ', 'SG', 'DG', 'QA'],
                        'list': ['DV', 'ZS'],
                        'side': ['BC'],
                    },
                    'p2': {'hand': ['A', 'SG2', 'DG2'], 'list': ['P2_EXTRA_1']},
                },
                'hp': {'p2': 2500},
                'counters': {'p1': {'hidden_bond': 3}},
            },
            'allow': [('ready_card', 'NJ')],
            'opponent': [('ready_card', 'DG2')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '짧은 콤보 완성! 은연 3개를 지켰고, {AR}에서 끝낼 때보다 데미지를 200 더 넣었으며, {FO}가 돌아와 손패도 1장 아꼈습니다.',
                    'Short combo complete! You kept 3 Hidden Bonds, dealt 200 more damage than stopping at {AR}, and saved a card because {FO} came back.',
                    '短いコンボの完成！隠縁3個を保ち、{AR}で終えるよりダメージを200多く与え、{FO}が戻ってきたので手札も1枚節約できました。',
                ),
                _message(
                    '이제 상황을 바꿔 봅시다. 손패를 다시 갖췄고, 상대 체력은 {p2.hp}입니다. 풀콤보로 끝낼 수 있어요.',
                    "Now for a different situation. Your hand is full again and your opponent has {p2.hp} HP left. A full combo can end it.",
                    'ここで状況を変えてみましょう。手札がまたそろい、相手の体力は{p2.hp}です。フルコンボで決められます。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '상대는 하단인 {PP}을 의식해 {DG2}를 내기 쉽습니다. {DG2}는 중단을 막지 못하니, 중단 기술인 {NJ}로 노리세요.',
                    'Wary of {PP}, a low attack, your opponent is likely to use {DG2}. It cannot stop mid attacks, so aim for it with {NJ}, a mid technique.',
                    '相手は下段の{PP}を警戒して{DG2}を出しやすい状況です。{DG2}は中段を防げないので、中段技の{NJ}で狙いましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-break',
            'allow': [('submit_decision', None, {'option': 'break'})],
            'opponent': [],
            'messages': [
                _message(
                    '히트! {NJ}가 맞으면 리스트에 있는, 은연을 소모하는 기술로 캐치할 수 있습니다.',
                    'Hit! When {NJ} connects, you can Catch with a technique in your list that spends Hidden Bond.',
                    'ヒット！{NJ}が当たると、リストにある隠縁を消費する技でキャッチできます。',
                ),
                _message(
                    '이때 {NJ}를 브레이크하면 은연이 줄지 않아요. 풀콤보의 마지막에 은연 3개가 필요하니 꼭 아껴야 합니다. 브레이크하세요.',
                    'If you break {NJ}, that Catch spends no Hidden Bond. You need all 3 at the end of the full combo, so save them: break it.',
                    'このとき{NJ}をブレイクすれば隠縁は減りません。フルコンボの最後に隠縁が3個必要なので、必ず残しておきましょう。ブレイクしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-refill',
            'allow': [('submit_decision', 'BC')],
            'opponent': [],
            'messages': [
                _message(
                    '브레이크했으니 사이드 덱에서 리스트로 1장을 보충합니다. 바로 캐치에 쓸 {BC}를 고르세요.',
                    'Since it broke, refill 1 card from your side deck to your list. Choose {BC}, which you will use for the Catch right away.',
                    'ブレイクしたので、サイドデッキからリストに1枚補充します。すぐキャッチに使う{BC}を選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-catch',
            'allow': [('play_catch_card', 'BC')],
            'opponent': [],
            'messages': [
                _message(
                    '방금 리스트에 들어온 {BC}로 캐치하세요. 은연은 {p1.bond}개 그대로 남습니다.',
                    'Catch with the {BC} that just entered your list. You keep all {p1.bond} Hidden Bonds.',
                    'リストに加わったばかりの{BC}でキャッチしましょう。隠縁は{p1.bond}個のまま残ります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-take',
            'allow': [('submit_decision', 'ZS')],
            'opponent': [],
            'messages': [
                _message(
                    '{BC}는 리스트에서 홀수 속도 공격 기술 1장을 가져옵니다. 속도 9와 13 사이를 이어 줄 속도 {ZS.frame}, {ZS}을 고르세요.',
                    '{BC} takes 1 odd-speed attack technique from your list. Choose {ZS}: its speed {ZS.frame} links 9 and 13.',
                    '{BC}はリストから奇数速度の攻撃技を1枚手札に加えます。速度9と13の間をつなぐ速度{ZS.frame}の{ZS}を選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-combo',
            'allow': [('select_combo_first', 'QA', {'speed': 7}), ('select_combo_followup', 'FO', {'speed': 9})],
            'opponent': [],
            'messages': [
                _message(
                    '목표는 {AR}입니다. 5콤보 뒤에 쓰면 데미지 보정을 받지 않아 {AR.damage} 데미지를 그대로 넣어요. 그때까지 7 → 9 → 11 → 13으로 이어 갑니다.',
                    'The goal is {AR}. Used after a 5-combo it ignores damage scaling and deals its full {AR.damage}. Until then, chain 7 → 9 → 11 → 13.',
                    '目標は{AR}です。5コンボの後に使うとダメージ補正を受けず、{AR.damage}ダメージをそのまま与えます。それまで7 → 9 → 11 → 13とつなぎます。',
                    {'kind': 'card', 'card': 'AR'},
                ),
                _message(
                    '{QA}는 7속도, {FO}는 9속도 버튼을 고르세요. 은연이 3개라 {MT}로 쓰는 "속도 무시" 버튼도 보이지만, 지금 쓰면 은연 3개가 사라집니다.',
                    'Press speed 7 for {QA}, then speed 9 for {FO}. With 3 Hidden Bonds you also see extra "ignore speed" buttons from {MT}, but using one now would spend all 3.',
                    '{QA}は速度7、{FO}は速度9のボタンを選びましょう。隠縁が3個あるので{MT}で使う「速度無視」のボタンも表示されますが、今使うと隠縁3個がなくなります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-chain',
            'allow': [('play_combo_card', 'ZS'), ('play_combo_card', 'PP')],
            'opponent': [],
            'messages': [
                _message(
                    '이어서 {ZS}(속도 {ZS.frame}), {PP}(속도 {PP.frame}) 순서로 쓰세요.',
                    'Next use {ZS} (speed {ZS.frame}), then {PP} (speed {PP.frame}).',
                    '続けて{ZS}（速度{ZS.frame}）、{PP}（速度{PP.frame}）の順に使いましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-finish',
            'allow': [('play_combo_card', 'AR', {'speed': 15})],
            'opponent': [],
            'expect': {'winner': 'p1'},
            'messages': [
                _message(
                    '마지막입니다! 은연 3개를 쓰면 {MT}로 손패의 비올라 기술을 원하는 속도로 쓸 수 있어요.',
                    'The last hit! By spending 3 Hidden Bonds, {MT} lets you use a VIOLA technique from your hand at any speed.',
                    'いよいよ最後です！隠縁を3個使うと、{MT}で手札のヴィオラの技を好きな速度で使えます。',
                    BOND,
                ),
                _message(
                    '{AR}을 내면서 15속도 버튼을 골라 마무리하세요. 남은 체력 {p2.hp}보다 큰 {AR.damage} 데미지입니다.',
                    'Play {AR} and press speed 15 to finish. Its {AR.damage} damage is more than the {p2.hp} HP they have left.',
                    '{AR}を出して速度15のボタンを選び、決めましょう。残り体力{p2.hp}を上回る{AR.damage}ダメージです。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '{NJ}부터 {AR}까지 모두 2600 데미지! 풀콤보로 승리했습니다.',
            'From {NJ} to {AR}, that was 2600 damage in total! You won with a full combo.',
            '{NJ}から{AR}まで合計2600ダメージ！フルコンボで勝利しました。',
        ),
        _message(
            '배운 것: ① 상대 체력이 어느 정도 낮아졌다면 풀콤보로 강하게 때린다 ② 그렇지 않다면 짧게 치면서 손패와 은연을 유지한다.',
            "You learned: ① when your opponent's HP is low enough, hit hard with a full combo ② otherwise keep combos short and hold on to your hand and Hidden Bonds.",
            '学んだこと：① 相手の体力がある程度減っていたら、フルコンボで大きく削る ② そうでなければ短くつないで、手札と隠縁を保つ。',
        ),
    ],
}

VIOLA_VERSUS = {
    'id': 'viola-versus',
    'version': 1,
    'level': 'advanced',
    'title': _text('비올라: 상대하는 법', 'VIOLA: how to fight her', 'ヴィオラ：対策'),
    'summary': _text(
        '키스로 비올라를 상대하며, 은연이 없을 때와 있을 때 각각 어떻게 맞설지 배웁니다.',
        'Play KISS against VIOLA and learn how to face her with and without Hidden Bonds.',
        'キスでヴィオラと戦い、隠縁がないときとあるときの立ち回りを学びます。',
    ),
    # 키스 대 비올라. AB(속도 5, 가드 -6)는 막혀도 비올라가 콤보로 캐치할 기술(속도 8 이상)에 닿지 않는다.
    'setup': {
        'characters': {'p1': 5, 'p2': 7},
        'cards': {
            'SH': 'ST4-005', 'SS': 'ST3-018', 'AB': 'ST4-001', 'BJ': 'AWL-AT-031', 'DA': 'ST1-015',
            'RS': 'ST4-006', 'DG': 'ST1-012', 'SG': 'ST1-011',
            'MT': 'ST6-PS1', 'SK': 'ST1-018', 'SC': 'AWL-AT-051', 'QA': 'UNC-AT-038', 'SG2': 'ST1-011', 'PL': 'ST6-003',
            'PP': 'ST6-009', 'NJ': 'UNC-AT-037', 'AR': 'ST6-007',
        },
    },
    'roles': (
        'SH', 'SS', 'AB', 'BJ', 'DA', 'RS', 'DG', 'SG', 'MT', 'SK', 'SC', 'QA', 'SG2', 'PL', 'PP', 'NJ', 'AR',
    ),
    'board': {
        'p1': {'hand': ['SH', 'SS', 'AB', 'BJ'], 'list': ['DA']},
        'p2': {'passive': ['MT'], 'hand': ['SK', 'SC', 'QA'], 'list': ['SG2', 'PL']},
    },
    'phase': 'get',
    'fp': {'p2': -3},
    'counters': {'p2': {'hidden_bond': 0}},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'DA')],
            'opponent': [('select_get_card', 'SG2')],
            'messages': [
                _message(
                    '이번에는 키스가 되어 비올라를 상대합니다. 비올라는 아직 은연이 없고 FP도 {p2.fp}이라, 내가 유리해요.',
                    'This time you play KISS against VIOLA. She has no Hidden Bond yet and her FP is {p2.fp}, so you are ahead.',
                    '今回はキスになってヴィオラと戦います。ヴィオラはまだ隠縁がなく、FPも{p2.fp}なので自分が有利です。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '은연이 없는 비올라에게는 회피 같은 특수 판정으로 받아칠 기술이 거의 없습니다. 불리하면 수비에 기대기 쉬워요.',
                    'Without Hidden Bond, VIOLA has very few techniques that answer you with special judgments such as dodges. When behind, she tends to rely on defenses.',
                    '隠縁がないヴィオラには、回避のような特殊判定で切り返せる技がほとんどありません。不利なときは守備に頼りがちです。',
                ),
                _message(
                    '그 수비를 노리는 카드가 {DA}입니다. 데미지를 받지 않으면 FP 6을 얻고 레디를 다시 하죠. {DA}를 가져와 비올라를 압박하세요.',
                    '{DA} punishes those defenses: if you take no damage you gain 6 FP and both players Ready again. Take {DA} to put pressure on her.',
                    'その守備を狙うカードが{DA}です。ダメージを受けなければFPを6得て、もう一度レディします。{DA}を加えてヴィオラに圧力をかけましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'AB')],
            'opponent': [('ready_card', 'SC')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '비올라는 {DA}가 손에 들어간 것을 봤습니다. 섣불리 수비했다가 {DA}를 당하면 큰 콤보를 맞을 수 있으니, 차라리 공격하고 싶어져요.',
                    'VIOLA saw you take {DA}. If she defends carelessly and gets dashed on, she may eat a big combo, so she is tempted to attack instead.',
                    'ヴィオラは{DA}が手札に入ったのを見ています。うかつに守備をして{DA}を受けると大きなコンボをもらいかねないので、いっそ攻撃したくなります。',
                    {'kind': 'card', 'card': 'DA'},
                ),
                _message(
                    '그 공격을 빠른 기술로 끊습니다. {SH}은 막히면 FP를 9 잃어 캐치 콤보를 맞지만, {AB}는 6만 잃어요. 비올라가 콤보를 시작하는 기술은 속도 8부터라 닿지 않습니다.',
                    'Cut that attack off with something fast. If guarded, {SH} loses 9 FP and gets caught into a combo, but {AB} loses only 6. VIOLA starts combos from speed 8, so she cannot reach you.',
                    'その攻撃を速い技で止めます。{SH}は防がれるとFPを9失い、キャッチコンボを受けますが、{AB}は6だけです。ヴィオラがコンボを始める技は速度8からなので届きません。',
                    {'kind': 'card', 'card': 'SH'},
                ),
                _message(
                    '속도 {AB.frame}인 {AB}를 레디하세요.',
                    'Ready {AB}, speed {AB.frame}.',
                    '速度{AB.frame}の{AB}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            # 양식: "상황을 은연이 있는 비올라로 변경"
            'scene': {
                'board': {
                    'p1': {'hand': ['AB', 'SH', 'RS', 'DG', 'SG'], 'list': ['DA']},
                    'p2': {'passive': ['MT'], 'hand': ['PP', 'NJ', 'QA', 'AR'], 'list': ['SG2']},
                },
                'fp': {'p2': 2},
                'priority': 'p2',
                'counters': {'p2': {'hidden_bond': 2}},
            },
            'allow': [('ready_card', 'AB')],
            'opponent': [('ready_card', 'PP')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '{SC}를 카운터했습니다! 비올라는 수비도 공격도 편하게 고를 수 없어요.',
                    'You countered {SC}! VIOLA has no comfortable choice, whether she defends or attacks.',
                    '{SC}をカウンターしました！ヴィオラは守備も攻撃も気軽には選べません。',
                ),
                _message(
                    '이제 상황을 바꿔, 은연을 {p2.bond}개 가진 비올라를 상대합니다. 이번에는 비올라가 FP {p2.fp}만큼 유리해요.',
                    'Now for a different situation: VIOLA has {p2.bond} Hidden Bonds and is ahead by {p2.fp} FP.',
                    'ここで状況を変え、隠縁を{p2.bond}個持つヴィオラと戦います。今回はヴィオラがFP{p2.fp}だけ有利です。',
                    {'kind': 'hud', 'hud': 'p2.passive.hidden_bond'},
                ),
                _message(
                    '무서워 보이지만, {PP}은 비올라가 유리할 때 빨라지지 않아 속도 {PP.frame} 그대로이고 {NJ}도 속도 {NJ.frame}입니다. FP {p2.fp}를 빼도 내 {AB}(속도 {AB.frame})보다 느려요.',
                    'It looks scary, but {PP} does not speed up while she is ahead, so it stays at speed {PP.frame}, and {NJ} is speed {NJ.frame}. Even minus {p2.fp} FP, both are slower than your {AB} (speed {AB.frame}).',
                    '怖く見えますが、{PP}はヴィオラが有利なときは速くならず速度{PP.frame}のまま、{NJ}も速度{NJ.frame}です。FP{p2.fp}を引いても、自分の{AB}（速度{AB.frame}）より遅いのです。',
                ),
                _message(
                    '{QA}에는 질 수 있지만 큰 콤보로 이어지지는 않습니다. 무서운 건 수비하다가 큰 기술을 맞는 쪽이에요. 수비 대신 {AB}를 레디하세요.',
                    '{QA} can beat you, but it does not lead to a big combo. What you should fear is defending and getting hit by a big technique. Ready {AB} instead of a defense.',
                    '{QA}には負けることもありますが、大きなコンボにはつながりません。怖いのは、守備をして大技を受けることです。守備ではなく{AB}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '{PP}을 카운터했습니다! 조금 유리한 비올라에게 이렇게 맞서면, 비올라는 느린 큰 기술을 꺼내기가 답답해집니다.',
            'You countered {PP}! When you fight back like this against a slightly ahead VIOLA, she struggles to use her slow, heavy techniques.',
            '{PP}をカウンターしました！少し有利なヴィオラにこう立ち向かうと、ヴィオラは遅い大技を出しづらくなります。',
        ),
        _message(
            '배운 것: ① 은연이 없는 비올라는 {DA} 같은 카드로 크게 압박한다 ② 막혀도 FP를 8 이상 잃지 않는 기술을 쓰면 캐치 콤보를 맞지 않는다 ③ 비올라가 조금 유리할 때는 빠른 기술로 맞서 본다.',
            'You learned: ① pressure a VIOLA without Hidden Bond using cards like {DA} ② techniques that lose less than 8 FP when guarded will not be caught into a combo ③ when VIOLA is only slightly ahead, fight back with a fast technique.',
            '学んだこと：① 隠縁のないヴィオラには{DA}のようなカードで大きく圧力をかける ② 防がれてもFPを8以上失わない技なら、キャッチコンボを受けない ③ ヴィオラが少しだけ有利なときは、速い技で立ち向かう。',
        ),
        _message(
            '덤으로, 비올라가 {SK}을 이미 써 버렸다면 캐치로 콤보를 시작할 기술이 보통 없습니다. 그때는 막히면 FP를 8 잃는 큰 기술도 노려볼 만해요.',
            'One more tip: once VIOLA has used {SK}, she usually has nothing left to start a combo from a Catch. Then even big techniques that lose 8 FP when guarded are worth a try.',
            'もうひとつ。ヴィオラが{SK}をすでに使っていれば、キャッチからコンボを始める技はたいてい残っていません。そのときは、防がれるとFPを8失う大技も狙う価値があります。',
        ),
    ],
}

# 키메라 단원이 함께 쓰는 카드. 빌린 기술은 번호 효과가 무효이고 사용 후 브레이크된다(특성 HH).
CHIMERA_CARDS = {
    'HH': 'CB02-PS-001', 'PR': 'CB02-AT-002',
    'LK': 'ST1-001', 'CU': 'ST1-016', 'DM': 'ST3-007', 'RP': 'ST3-008', 'NA': 'CRS-AT-009', 'RO': 'ST1-009',
    'SF': 'ST4-005', 'SD': 'AWL-AT-009', 'SG': 'ST1-011', 'DG': 'ST1-012', 'DS': 'ST1-017', 'MA': 'CB03-AT-006',
    'RA': 'ST3-004', 'RK': 'ST2-004', 'BL': 'CB04-AT-007', 'PS': 'UNC-AT-016',
    'CS1': 'CRS-AT-052', 'CS2': 'CRS-AT-052', 'ZS': 'LMI-AT-050', 'BP': 'RFS-AT-020', 'CF': 'ST5-009',
    'VB': 'CB03-AT-035', 'TD': 'CB02-AT-026', 'CR': 'AWL-AT-005', 'RD': 'CRS-AT-053', 'NR': 'UNC-AT-002',
    'LD': 'ST6-008', 'OM': 'CB02-AT-008', 'CD': 'ST1-019',
}
ACCEPT = ('submit_decision', None, {'option': 'accept'})  # 섭리의 궤·제로-섬의 "발동"

CHIMERA_LIST = ['SG', 'DG', 'CU', 'DS', 'MA', 'RA', 'RK', 'BL', 'PS']
CHIMERA_SIDE = ['CS1', 'CS2', 'ZS', 'BP', 'SD', 'SF', 'CF', 'VB', 'TD', 'CR', 'RD', 'NR', 'LD', 'OM', 'CD']
# 양식의 "상대가 핀프가 아닐 때" 시작 손패와 리스트.
CHIMERA_OPENING = {
    'passive': ['HH'], 'lumen': ['PR'],
    'hand': ['LK', 'DM', 'RP', 'NA', 'RO'], 'list': CHIMERA_LIST, 'side': CHIMERA_SIDE,
}
# 양식의 "상대가 핀프일 때" 시작 손패와 리스트.
CHIMERA_OPENING_PINP = {
    'passive': ['HH'], 'lumen': ['PR'],
    'hand': ['CU', 'SF', 'NA', 'SD', 'RO'], 'list': ['SG', 'DG', 'LK', 'MA', 'DS', 'RA', 'RK', 'BL', 'PS'],
    'side': ['CS1', 'CS2', 'ZS', 'BP', 'CF', 'VB', 'TD', 'CR', 'RD', 'NR', 'LD', 'OM', 'CD', 'DM', 'RP'],
}

CHIMERA_PLAN = {
    'id': 'chimera-plan',
    'version': 1,
    'level': 'advanced',
    'title': _text('키메라: 운영 방법', 'CHIMERA: the game plan', 'キメラ：立ち回り'),
    'summary': _text(
        '빌려 온 기술을 쓰고, 브레이크하고, 섭리의 궤로 다시 손패를 채우는 흐름을 배웁니다.',
        'Learn the cycle of using borrowed techniques, breaking them and refilling your hand with Arc of Providence.',
        '借りた技を使い、ブレイクし、摂理の軌でまた手札を補う流れを学びます。',
    ),
    # 키메라 대 루트. X는 속도 10 이하 하단, Y는 속도 8 이하 상단, Z는 제로-섬(5)보다 느린 중단이어야 한다.
    'setup': {
        'characters': {'p1': 15, 'p2': 3},
        'cards': {
            **CHIMERA_CARDS,
            'X': 'CB02-AT-015', 'Y': 'ST2-003', 'Z': 'AWL-AT-019', 'P2H': 'ST2-004', 'P2_EXTRA_1': 'ST2-007',
        },
    },
    'roles': (*CHIMERA_CARDS, 'X', 'Y', 'Z', 'P2H', 'P2_EXTRA_1'),
    'board': {
        'p1': CHIMERA_OPENING,
        'p2': {'hand': ['X', 'Y', 'P2H'], 'list': ['Z', 'P2_EXTRA_1']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'NA')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '키메라는 다른 캐릭터의 공격 기술을 빌려 씁니다. 빌린 기술은 번호가 붙은 효과(①②…)가 사라지고, 한 번 쓰면 브레이크돼요.',
                    'CHIMERA borrows attack techniques from other characters. Borrowed techniques lose their numbered effects (①②…) and break after one use.',
                    'キメラは他のキャラクターの攻撃技を借りて使います。借りた技は番号付きの効果（①②…）がなくなり、一度使うとブレイクされます。',
                ),
                _message(
                    '대신 번호 효과가 아닌 것은 남습니다. 회피와 상쇄, "방어할 수 없다" 같은 문장은 그대로예요. {RO}은 방어도 상쇄도 되지 않는 {RO.damage} 데미지 기술입니다.',
                    'Anything that is not a numbered effect stays: dodges, parries and lines like "cannot be guarded". {RO} is a {RO.damage} damage technique that cannot be guarded or parried.',
                    'その代わり、番号付きの効果でないものは残ります。回避や相殺、「防御できない」といった文はそのままです。{RO}は防御も相殺もされない{RO.damage}ダメージの技です。',
                    {'kind': 'card', 'card': 'RO'},
                ),
                _message(
                    '첫 턴에는 상대 공격의 위치를 읽습니다. 상단이면 {DM}(상단 회피), 중단이면 {RP}(중단 상쇄), 하단이면 {NA}(하단 회피)이에요.',
                    'On turn 1, read where your opponent will attack: {DM} (high dodge) against high, {RP} (mid parry) against mid, {NA} (low dodge) against low.',
                    '最初のターンは相手の攻撃位置を読みます。上段なら{DM}（上段回避）、中段なら{RP}（中段相殺）、下段なら{NA}（下段回避）です。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '이번에는 하단 공격을 예상했습니다. {NA}을 레디하세요.',
                    'This time you expect a low attack. Ready {NA}.',
                    '今回は下段攻撃を予想しました。{NA}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-refill',
            'allow': [('submit_decision', 'BP')],
            'opponent': [],
            'messages': [
                _message(
                    '{X}를 회피하고 카운터! FP {p1.fp}을 얻었고, 다 쓴 {NA}은 브레이크됐습니다.',
                    'You dodged {X} and countered! You gained {p1.fp} FP, and {NA} broke after use.',
                    '{X}を回避してカウンター！FPを{p1.fp}得て、使い終わった{NA}はブレイクされました。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '기술이 브레이크되면 사이드 덱에서 리스트로 1장을 보충합니다. FP가 {p1.fp}이니 속도 {BP.frame}인 {BP}를 고르세요. 곧바로 캐치에 쓸 거예요.',
                    'When a technique breaks, you refill 1 card from your side deck to your list. With {p1.fp} FP, choose {BP}, speed {BP.frame}: you will Catch with it right away.',
                    '技がブレイクされると、サイドデッキからリストに1枚補充します。FPが{p1.fp}なので、速度{BP.frame}の{BP}を選びましょう。すぐキャッチに使います。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-take',
            'allow': [ACCEPT, ('submit_decision', 'BP')],
            'opponent': [],
            'messages': [
                _message(
                    '여기서 키메라의 핵심, 루멘 존의 {PR}입니다. 콤보 타임이 아닐 때 내 기술이 브레이크되면 리스트에서 1장을 손패로 가져올 수 있어요.',
                    'Now for the heart of CHIMERA: {PR} in your Lumen Zone. Whenever your technique breaks outside combo time, you may take 1 card from your list.',
                    'ここでキメラの要、ルーメンゾーンの{PR}です。コンボタイム以外で自分の技がブレイクされると、リストから1枚を手札に加えられます。',
                    {'kind': 'card', 'card': 'PR'},
                ),
                _message(
                    '발동해서, 방금 리스트에 들어온 {BP}를 가져오세요.',
                    'Activate it and take the {BP} that just entered your list.',
                    '発動して、リストに加わったばかりの{BP}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [('play_catch_card', 'BP')],
            'opponent': [],
            'messages': [
                _message(
                    '사이드 덱에 있던 {BP}가 곧바로 손에 들어왔습니다. 캐치하세요!',
                    '{BP} went from your side deck straight to your hand. Catch with it!',
                    'サイドデッキにあった{BP}がすぐ手札に入りました。キャッチしましょう！',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-cycle',
            'allow': [('submit_decision', 'SD'), ACCEPT, ('submit_decision', 'RK')],
            'opponent': [],
            'messages': [
                _message(
                    '{BP}도 빌린 기술이라 브레이크됐습니다. 또 보충하고, 또 가져옵니다.',
                    '{BP} is borrowed too, so it broke. Refill again, and take a card again.',
                    '{BP}も借りた技なのでブレイクされました。また補充して、また手札に加えます。',
                ),
                _message(
                    '강한 중단 기술인 {SD}를 보충한 뒤, {PR}로 {RK}을 가져오세요. FP {p1.fp}이면 속도 {RK.frame}인 {RK}이 속도 {RK.frame-p1.fp}처럼 나갑니다.',
                    'Refill {SD}, a strong mid technique, then take {RK} with {PR}. With {p1.fp} FP, {RK} (speed {RK.frame}) comes out like speed {RK.frame-p1.fp}.',
                    '強力な中段技の{SD}を補充してから、{PR}で{RK}を手札に加えましょう。FPが{p1.fp}なら、速度{RK.frame}の{RK}が速度{RK.frame-p1.fp}のように出せます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            # 양식: 같은 첫 턴에서 "델드밀 레디, 상대는 8속도 이하 상단"
            'scene': {
                'board': {
                    'p1': CHIMERA_OPENING,
                    'p2': {'hand': ['X', 'Y', 'P2H'], 'list': ['Z', 'P2_EXTRA_1']},
                },
            },
            'allow': [('ready_card', 'DM')],
            'opponent': [('ready_card', 'Y')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '카드 2장을 썼는데 손패는 처음 그대로 5장입니다. 이렇게 쓰고, 브레이크하고, 채우는 것이 키메라의 운영이에요.',
                    'You used 2 cards, yet you still hold 5, the same as at the start. Use, break, refill: that is how CHIMERA plays.',
                    'カードを2枚使ったのに、手札は最初と同じ5枚です。使って、ブレイクして、補う。これがキメラの立ち回りです。',
                ),
                _message(
                    '이제 첫 턴으로 돌아가, 이번에는 상단 공격을 예상해 봅시다. {DM}은 속도 8 이하 상단을 회피하고, 카운터하면 콤보로 이어집니다. 레디하세요.',
                    'Back to turn 1, this time expecting a high attack. {DM} dodges high attacks of speed 8 or less and starts a combo on counter. Ready it.',
                    '最初のターンに戻り、今度は上段攻撃を予想してみましょう。{DM}は速度8以下の上段を回避し、カウンターするとコンボにつながります。レディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-refill',
            'allow': [('submit_decision', 'CS1')],
            'opponent': [],
            'messages': [
                _message(
                    '카운터! 콤보에 쓸 {NA}과 {RO}이 이미 손에 있으니, 이번에는 다음 턴을 준비합니다. {CS1}를 보충하세요. 어디에 쓰는지는 곧 나옵니다.',
                    'Counter! You already hold {NA} and {RO} for the combo, so prepare the next turn instead: refill {CS1}. You will see why soon.',
                    'カウンター！コンボに使う{NA}と{RO}はもう手札にあるので、今回は次のターンの準備をします。{CS1}を補充しましょう。使い道はすぐに分かります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-combo',
            'allow': [('select_combo_first', 'NA'), ('select_combo_followup', 'RO')],
            'opponent': [],
            'messages': [
                _message(
                    '속도 {DM.frame} → {NA.frame} → {RO.frame}으로 이어집니다. {RO}은 원래 콤보에서 데미지가 400 줄지만, 빌린 기술은 그 효과가 사라져 그대로 강력해요.',
                    'Speeds link {DM.frame} → {NA.frame} → {RO.frame}. {RO} normally loses 400 damage in combos, but as a borrowed technique that effect is gone, so it stays powerful.',
                    '速度{DM.frame} → {NA.frame} → {RO.frame}とつながります。{RO}は本来コンボでダメージが400減りますが、借りた技はその効果がなくなるので強力なままです。',
                    {'kind': 'card', 'card': 'RO'},
                ),
                _message(
                    '{NA}, {RO} 순서로 이으세요.',
                    'Chain {NA}, then {RO}.',
                    '{NA}、{RO}の順につなぎましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-prepare',
            'allow': [('submit_decision', 'CS2'), ('submit_decision', 'ZS')],
            'opponent': [],
            'messages': [
                _message(
                    '600 + 400 + 1000, 모두 2000 데미지! 다만 콤보 타임 중에는 {PR}가 발동하지 않아 손패가 {p1.hand}장으로 줄었습니다. 콤보 직후가 키메라의 약한 때예요.',
                    '600 + 400 + 1000: 2000 damage in total! But {PR} does not work during combo time, so you are down to {p1.hand} cards. Right after a combo is when CHIMERA is weak.',
                    '600 + 400 + 1000、合計2000ダメージ！ただしコンボタイム中は{PR}が発動しないので、手札が{p1.hand}枚に減りました。コンボの直後はキメラの弱い時間です。',
                    {'kind': 'hud', 'hud': 'p1.hand-count'},
                ),
                _message(
                    '그래서 보충으로 회복을 준비합니다. 남은 {CS2} 1장과 {ZS}을 차례로 고르세요.',
                    'So use your refills to prepare a recovery. Choose the other {CS2}, then {ZS}.',
                    'そこで補充を使って立て直しの準備をします。残りの{CS2}1枚と{ZS}を順に選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'ZS')],
            'opponent': [('select_get_card', 'Z')],
            'messages': [
                _message(
                    '겟에서는 {ZS}을 가져옵니다. 리스트의 카드를 2장까지 브레이크하고, 1장마다 FP 2를 얻는 기술이에요.',
                    'In the Get Phase, take {ZS}. It can break up to 2 cards in your list and gives 2 FP for each.',
                    'ゲットでは{ZS}を手札に加えます。リストのカードを2枚までブレイクし、1枚につきFPを2得る技です。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'ZS'), ACCEPT],
            'opponent': [('ready_card', 'Z')],
            'messages': [
                _message(
                    '이제 {ZS}과 {LK}로 중단·하단 이지선다가 됩니다. {ZS}은 중단, {LK}는 속도 {LK.frame} 하단이에요. 상대가 {ZS}을 막으려 하면 {LK}가 통합니다.',
                    'Now {ZS} and {LK} make a mid/low mix-up: {ZS} is mid, {LK} is a speed {LK.frame} low. If your opponent tries to stop {ZS}, {LK} gets through.',
                    'これで{ZS}と{LK}の中段・下段の二択になります。{ZS}は中段、{LK}は速度{LK.frame}の下段です。相手が{ZS}を防ごうとすれば{LK}が通ります。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '{ZS}을 레디하고, 효과를 발동하세요.',
                    'Ready {ZS} and activate its effect.',
                    '{ZS}をレディし、効果を発動しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-break',
            'allow': [('submit_decision', ('CS1', 'CS2'))],
            'opponent': [],
            'messages': [
                _message(
                    '브레이크할 카드는 {CS1} 2장입니다. {CS1}는 브레이크되면 FP 1을 더 주므로, 모두 FP 6! 속도 {ZS.frame}인 {ZS}이 속도 5처럼 나갑니다. 2장을 모두 고르세요.',
                    'Break both copies of {CS1}. Each gives 1 more FP when broken, for 6 FP in total! {ZS}, speed {ZS.frame}, comes out like speed 5. Select both.',
                    'ブレイクするのは{CS1}2枚です。{CS1}はブレイクされるとFPをさらに1くれるので、合計FP6！速度{ZS.frame}の{ZS}が速度5のように出せます。2枚とも選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-refill',
            'allow': [('submit_decision', 'SF'), ('submit_decision', 'CF')],
            'opponent': [],
            'messages': [
                _message(
                    '2장이 브레이크됐으니 보충도 2번입니다. 콤보에 쓴 카드의 자리를 채워요. {DM} 대신 상단을 회피하는 {SF}, {NA}과 같은 하단 회피 {CF}을 차례로 고르세요.',
                    'Two cards broke, so you refill twice. Replace what the combo used: {SF}, a high dodge like {DM}, then {CF}, a low dodge like {NA}.',
                    '2枚ブレイクされたので補充も2回です。コンボで使ったカードの穴を埋めます。{DM}の代わりに上段を回避する{SF}、{NA}と同じ下段回避の{CF}を順に選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-take',
            'allow': [('submit_decision', None, {'ability': 'crs-at-052-n1'}), ACCEPT, ('submit_decision', 'SF')],
            'opponent': [],
            'messages': [
                _message(
                    '{CS1}와 {PR}의 효과가 함께 기다리고 있어 순서를 정합니다. FP를 얻는 {CS1}부터 고르고, 이어서 {PR}로 {SF}을 가져오세요.',
                    'The effects of {CS1} and {PR} are both waiting, so you choose the order. Pick {CS1} for the FP first, then take {SF} with {PR}.',
                    '{CS1}と{PR}の効果が同時に待っているので、順番を決めます。FPを得る{CS1}を先に選び、続けて{PR}で{SF}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-take-2',
            'allow': [('submit_decision', None, {'ability': 'crs-at-052-n1'}), ACCEPT, ('submit_decision', 'BL')],
            'opponent': [],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '두 번째 {CS1}도 똑같이 합니다. 이번에는 하단 회피인 {BL}를 가져오세요. 상단 회피와 하단 회피가 다시 갖춰집니다.',
                    'Do the same for the second {CS1}, this time taking the low dodge {BL}. You have a high dodge and a low dodge again.',
                    '2枚目の{CS1}も同じようにします。今度は下段回避の{BL}を加えましょう。上段回避と下段回避がまたそろいます。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '속도 {Z.frame}인 {Z}를 카운터했고, 콤보로 줄었던 손패도 다시 채웠습니다!',
            'You countered {Z}, speed {Z.frame}, and refilled the hand your combo had used up!',
            '速度{Z.frame}の{Z}をカウンターし、コンボで減った手札もまた補いました！',
        ),
        _message(
            '배운 것: ① 빌린 기술은 쓰면 브레이크되지만 {PR}로 손패를 채운다 ② FP를 크게 얻으면 사이드 덱의 카드를 바로 가져와 캐치한다 ③ 콤보 뒤에는 {CS1} 2장과 {ZS}으로 회복한다.',
            'You learned: ① borrowed techniques break, but {PR} refills your hand ② with a big FP gain, take a card from your side deck and Catch at once ③ after a combo, recover with 2 {CS1} and {ZS}.',
            '学んだこと：① 借りた技は使うとブレイクされるが、{PR}で手札を補う ② FPを大きく得たら、サイドデッキのカードをすぐ加えてキャッチする ③ コンボの後は{CS1}2枚と{ZS}で立て直す。',
        ),
        _message(
            '비슷한 역할을 하는 카드는 손패나 리스트에 항상 1장씩 남겨 두세요.',
            'Always keep one card of each role in your hand or list.',
            '似た役割のカードは、手札かリストに常に1枚ずつ残しておきましょう。',
        ),
    ],
}

CHIMERA_ROLES = {
    'id': 'chimera-roles',
    'version': 1,
    'level': 'advanced',
    'title': _text('키메라: 카드별 역할', 'CHIMERA: what each card is for', 'キメラ：カードごとの役割'),
    'summary': _text(
        '핀프를 상대로, 상대가 낼 카드에 맞춰 어떤 기술을 골라야 하는지 배웁니다.',
        'Against PINP, learn which technique answers each card your opponent may use.',
        'ピンプを相手に、相手が出すカードに合わせてどの技を選ぶか学びます。',
    ),
    # 키메라 대 핀프. 파츠(P2A·P2O)는 핀프가 데미지 500 이상을 받을 때마다 1장씩 떨어지고 100 데미지를 더 준다.
    'setup': {
        'characters': {'p1': 15, 'p2': 17},
        'cards': {
            **CHIMERA_CARDS,
            'XS': 'RFS-PS-002', 'P2A': 'RFS-AT-015', 'P2O': 'RFS-AT-017',
            'AP': 'RFS-AT-024', 'BP2': 'RFS-AT-020', 'BX': 'RFS-AT-025', 'DG2': 'ST1-012', 'P2_EXTRA_1': 'RFS-AT-022',
        },
    },
    'roles': (*CHIMERA_CARDS, 'XS', 'P2A', 'P2O', 'AP', 'BP2', 'BX', 'DG2', 'P2_EXTRA_1'),
    'board': {
        'p1': CHIMERA_OPENING_PINP,
        'p2': {
            'passive': ['XS'], 'lumen': ['P2A', 'P2O'], 'hand': ['AP', 'BP2', 'BX', 'DG2'], 'list': ['P2_EXTRA_1'],
        },
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'CU')],
            'opponent': [('ready_card', 'AP')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '키메라의 카드는 저마다 맡은 역할이 있습니다. 핀프를 상대로 한 장씩 써 보며 익혀요. 상대 손패는 {p2.hand_cards}입니다.',
                    'Every card in a CHIMERA deck has a job. Try them one by one against PINP. Your opponent holds {p2.hand_cards}.',
                    'キメラのカードにはそれぞれ役割があります。ピンプを相手に1枚ずつ使って覚えましょう。相手の手札は{p2.hand_cards}です。',
                ),
                _message(
                    '{AP}는 속도 {AP.frame} 중단이고 상쇄할 수 없습니다. 이런 빠른 중단에는 더 빠른 기술이 답이에요.',
                    '{AP} is a speed {AP.frame} mid that cannot be parried. The answer to a fast mid like this is something even faster.',
                    '{AP}は速度{AP.frame}の中段で、相殺できません。こういう速い中段には、もっと速い技で答えます。',
                ),
                _message(
                    '{CU}과 {LK}는 속도 5로 카운터와 캐치를 맡습니다. {CU}은 세츠메이의 공용 기술이라 효과가 살아 있고 브레이크되지도 않아요. {CU}을 레디하세요.',
                    '{CU} and {LK} are your speed 5 cards for counters and Catches. {CU} is a neutral SETSUMEI technique, so its effects still work and it does not break. Ready {CU}.',
                    '{CU}と{LK}は速度5で、カウンターとキャッチを担当します。{CU}はセツメイの共用技なので、効果が生きていてブレイクもされません。{CU}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'RK')],
            'opponent': [('submit_decision', 'P2O'), ('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '카운터로 600 데미지! 게다가 핀프는 한 번에 500 이상 받으면 파츠가 1장 떨어지고 100 데미지를 더 받습니다. 모두 700이에요.',
                    '600 damage on counter! And when PINP takes 500 or more at once, one Part falls off for 100 more damage: 700 in total.',
                    'カウンターで600ダメージ！さらにピンプは一度に500以上受けるとパーツが1枚外れ、100ダメージを追加で受けます。合計700です。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    'FP도 {p1.fp} 앞섭니다. 이럴 때 쓰는 카드가 맞으면 콤보가 되는 {RK}이에요. 가져오세요. {RK}을 이미 썼다면 {CR}가 그 역할을 이어받습니다.',
                    'You are also ahead by {p1.fp} FP. That is when {RK} shines, since it starts a combo on hit. Take it. If {RK} is already gone, {CR} takes over its job.',
                    'FPも{p1.fp}有利です。こういうときに使うのが、当たるとコンボになる{RK}です。手札に加えましょう。{RK}をもう使っていたら、{CR}がその役割を引き継ぎます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            # 양식: 같은 첫 턴에서 "시프 기믹 레디, 상대는 부스터 펀치"
            'scene': {
                'board': {
                    'p1': CHIMERA_OPENING_PINP,
                    'p2': {
                        'passive': ['XS'], 'lumen': ['P2A', 'P2O'],
                        'hand': ['AP', 'BP2', 'BX', 'DG2'], 'list': ['P2_EXTRA_1'],
                    },
                },
            },
            'allow': [('ready_card', 'SF')],
            'opponent': [('ready_card', 'BP2'), ('submit_decision', 'P2A')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '다시 첫 턴입니다. 이번에는 상대가 상단인 {BP2}를 낼 것 같다면 어떨까요?',
                    'Turn 1 again. What if you expect {BP2}, a high attack?',
                    'もう一度最初のターンです。今度は相手が上段の{BP2}を出しそうならどうでしょう？',
                ),
                _message(
                    '상단 회피는 {SF}과 {DM}의 역할입니다. {SF}은 속도 9 이하, {DM}은 속도 8 이하 상단을 피하고, 카운터하면 둘 다 콤보예요. {SF}을 레디하세요.',
                    'High dodges are the job of {SF} and {DM}. {SF} dodges highs of speed 9 or less, {DM} speed 8 or less, and both start a combo on counter. Ready {SF}.',
                    '上段回避は{SF}と{DM}の役割です。{SF}は速度9以下、{DM}は速度8以下の上段を避け、カウンターするとどちらもコンボになります。{SF}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-refill',
            'allow': [('submit_decision', 'ZS')],
            'opponent': [('submit_decision', 'P2O')],
            'messages': [
                _message(
                    '회피 카운터! 콤보에 쓸 카드가 손에 있으니 보충은 콤보 뒤를 위한 {ZS}으로 하세요.',
                    'Dodge and counter! You already hold your combo cards, so refill {ZS} for after the combo.',
                    '回避カウンター！コンボに使うカードは手札にあるので、補充はコンボの後のための{ZS}にしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-combo',
            'allow': [
                ('select_combo_first', 'SD'), ('select_combo_followup', 'RO'),
                ('submit_decision', 'CS1'), ('submit_decision', 'CS2'),
            ],
            'opponent': [],
            'messages': [
                _message(
                    '속도 {SD.frame}인 {SD}, 속도 {RO.frame}인 {RO}과 {CF}은 콤보 부품입니다. 콤보에 성공하려면 12와 13을 손에 갖춰 두는 것이 중요해요.',
                    '{SD} (speed {SD.frame}) and {RO} and {CF} (speed {RO.frame}) are your combo parts. Keep a 12 and a 13 in hand so your combos work.',
                    '速度{SD.frame}の{SD}、速度{RO.frame}の{RO}と{CF}はコンボの部品です。コンボを決めるには、12と13を手札にそろえておくことが大切です。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '{SD} → {RO}으로 잇고, 보충으로는 {ZS}과 함께 쓸 {CS1} 2장을 고르세요.',
                    'Chain {SD} → {RO}, then refill both copies of {CS1} to go with {ZS}.',
                    '{SD} → {RO}とつなぎ、補充では{ZS}と一緒に使う{CS1}2枚を選びましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            # 양식: 같은 첫 턴에서 "사일런트 대거 레디, 상대는 다운 가드"
            'scene': {
                'board': {
                    'p1': CHIMERA_OPENING_PINP,
                    'p2': {
                        'passive': ['XS'], 'lumen': ['P2A', 'P2O'],
                        'hand': ['AP', 'BP2', 'BX', 'DG2'], 'list': ['P2_EXTRA_1'],
                    },
                },
            },
            'allow': [('ready_card', 'SD')],
            'opponent': [('ready_card', 'DG2')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '파츠 데미지까지 2200! 상대가 하단인 {BX}를 낼 것 같았다면, 하단 회피인 {NA}이 답이었습니다.',
                    '2200 damage including the Part! Had you expected {BX}, a low attack, the low dodge {NA} would have been the answer.',
                    'パーツのダメージも含めて2200！相手が下段の{BX}を出しそうなら、下段回避の{NA}が答えでした。',
                ),
                _message(
                    '이렇게 공격마다 답이 있으니 상대는 수비하고 싶어집니다. 흔히 고르는 {DG2}는 상단을 회피하고 하단을 막지만, 중단은 막지 못해요.',
                    'Since you have an answer to every attack, your opponent will want to defend. The usual choice, {DG2}, dodges highs and guards lows, but cannot stop mids.',
                    'このように攻撃ごとに答えがあるので、相手は守備をしたくなります。よく選ばれる{DG2}は上段を回避し下段を防ぎますが、中段は防げません。',
                ),
                _message(
                    '그 심리를 노리는 강한 중단이 {SD}입니다. 레디하세요.',
                    'The strong mid that exploits this is {SD}. Ready it.',
                    'その心理を狙う強力な中段が{SD}です。レディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-take',
            'allow': [('submit_decision', 'DM'), ACCEPT, ('submit_decision', 'MA')],
            'opponent': [('submit_decision', 'P2O')],
            'messages': [
                _message(
                    '히트! FP {p1.fp}을 얻었습니다. 속도 {MA.frame}인 {MA}로 캐치할 수 있어요.',
                    'Hit! You gained {p1.fp} FP, enough to Catch with {MA}, speed {MA.frame}.',
                    'ヒット！FPを{p1.fp}得ました。速度{MA.frame}の{MA}でキャッチできます。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '손에 없는 {DM}을 리스트에 보충한 뒤, {PR}로 {MA}을 가져오세요.',
                    'Refill {DM}, which you do not have yet, then take {MA} with {PR}.',
                    'まだ持っていない{DM}をリストに補充してから、{PR}で{MA}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-catch',
            'allow': [('play_catch_card', 'MA')],
            'opponent': [('submit_decision', 'P2A')],
            'messages': [
                _message(
                    '{MA}로 캐치하세요.',
                    'Catch with {MA}.',
                    '{MA}でキャッチしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-cycle',
            'allow': [('submit_decision', 'RP'), ACCEPT, ('submit_decision', 'DM')],
            'opponent': [],
            'messages': [
                _message(
                    '{MA}도 브레이크됐습니다. 중단 상쇄를 맡는 {RP}를 보충하고, 아까 리스트에 넣어 둔 {DM}을 손으로 가져오세요.',
                    '{MA} broke as well. Refill {RP}, your mid parry, and take the {DM} you put in your list earlier.',
                    '{MA}もブレイクされました。中段相殺を担当する{RP}を補充し、先ほどリストに入れた{DM}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '특수 판정: 상단 회피 {SF}·{DM} / 중단 상쇄 {RP} / 하단 회피 {NA}·{BL}·{CF} / 상단·중단 회피 {PS}. {VB}는 속도 7 이하 상단을 회피합니다.',
            'Special judgments: high dodge {SF}, {DM} / mid parry {RP} / low dodge {NA}, {BL}, {CF} / high and mid dodge {PS}. {VB} dodges highs of speed 7 or less.',
            '特殊判定：上段回避 {SF}・{DM} / 中段相殺 {RP} / 下段回避 {NA}・{BL}・{CF} / 上段・中段回避 {PS}。{VB}は速度7以下の上段を回避します。',
        ),
        _message(
            '캐치: FP 5는 {CU}·{LK}, FP 6은 사이드 덱의 {BP}·{NR}. FP 6에서 하단인 {TD}가 히트하면 FP 8을 얻어 {CR}로 캐치 콤보까지 이어집니다.',
            'Catch: {CU} or {LK} at 5 FP, {BP} or {NR} from your side deck at 6 FP. At 6 FP, landing the low {TD} gives 8 FP, enough to Catch into a combo with {CR}.',
            'キャッチ：FP5なら{CU}・{LK}、FP6ならサイドデッキの{BP}・{NR}。FP6のとき下段の{TD}がヒットすればFPを8得て、{CR}でキャッチコンボまでつながります。',
        ),
        _message(
            '크게 유리할 때: 수비를 굳히는 상대에게는 {LD}, 중단 특수 판정에 기대는 상대에게는 특수 판정으로 회피도 상쇄도 되지 않는 {OM}을 씁니다.',
            'When far ahead: use {LD} on opponents who keep defending, and {OM}, which special judgments cannot dodge or parry, on those relying on mid special judgments.',
            '大きく有利なとき：守備を固める相手には{LD}、中段の特殊判定に頼る相手には、特殊判定で回避も相殺もされない{OM}を使います。',
        ),
    ],
}

CHIMERA_REFILL = {
    'id': 'chimera-refill',
    'version': 1,
    'level': 'advanced',
    'title': _text('키메라: 보충 우선순위', 'CHIMERA: what to refill first', 'キメラ：補充の優先順位'),
    'summary': _text(
        '기술이 브레이크된 뒤, 그 역할을 이어받을 카드를 사이드 덱에서 고르는 순서를 배웁니다.',
        'After a technique breaks, learn which side deck card should take over its job.',
        '技がブレイクされた後、その役割を引き継ぐカードをサイドデッキから選ぶ順番を学びます。',
    ),
    # 키메라 대 루트. Y는 상단이나 중단, DG2는 델드밀(중단), SG2는 나찰대염격(하단)을 막지 못한다.
    'setup': {
        'characters': {'p1': 15, 'p2': 3},
        'cards': {
            **CHIMERA_CARDS,
            'X': 'CB02-AT-015', 'Y': 'ST2-003', 'DG2': 'ST1-012', 'SG2': 'ST1-011',
            'P2_EXTRA_1': 'ST2-007', 'P2_EXTRA_2': 'ST2-001',
        },
    },
    'roles': (*CHIMERA_CARDS, 'X', 'Y', 'DG2', 'SG2', 'P2_EXTRA_1', 'P2_EXTRA_2'),
    'board': {
        'p1': CHIMERA_OPENING,
        'p2': {'hand': ['X', 'Y', 'DG2', 'SG2'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
    },
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'DM')],
            'opponent': [('ready_card', 'DG2')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '강한 기술부터 챙기다 보면, 정작 필요한 카드를 사이드 덱에서 가져오지 못하게 됩니다. 그래서 무엇을 보충할지 순서를 정해 둬요.',
                    'If you always grab the strongest techniques first, you will miss the cards you really need. So decide your refill order in advance.',
                    '強い技から取っていると、本当に必要なカードをサイドデッキから持ってこられなくなります。だから何を補充するか順番を決めておきます。',
                ),
                _message(
                    '원칙은 하나, "방금 쓴 카드와 같은 역할의 카드로 채운다"입니다. 상단 공격을 예상해 {DM}을 레디하세요.',
                    'There is one rule: replace the card you just used with one that does the same job. Expecting a high attack, ready {DM}.',
                    '原則はひとつ、「今使ったカードと同じ役割のカードで補う」です。上段攻撃を予想して{DM}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-refill',
            'allow': [('submit_decision', 'SF')],
            'opponent': [],
            'messages': [
                _message(
                    '상대는 {DG2}였습니다. 히트했지만 카운터가 아니라서 콤보는 없고, 상단 회피인 {DM}을 잃었어요.',
                    'Your opponent used {DG2}. You hit, but it was not a counter, so there is no combo, and your high dodge {DM} is gone.',
                    '相手は{DG2}でした。ヒットしましたがカウンターではないのでコンボはなく、上段回避の{DM}を失いました。',
                ),
                _message(
                    '{DM}의 다음은 {SF}입니다. 같은 상단 회피예요. {SF}까지 썼다면 그다음은 {VB}입니다. {SF}을 보충하세요.',
                    'After {DM} comes {SF}, another high dodge. Once {SF} is used too, {VB} is next. Refill {SF}.',
                    '{DM}の次は{SF}です。同じ上段回避です。{SF}も使ったら、その次は{VB}です。{SF}を補充しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-take',
            'allow': [ACCEPT, ('submit_decision', 'CU')],
            'opponent': [],
            'messages': [
                _message(
                    '{PR}로는 지금 당장 쓸 카드를 가져옵니다. FP를 {p1.fp} 얻었으니 속도 {CU.frame}인 {CU}으로 확정 캐치할 수 있어요. {SF}은 잠시 뒤 겟에서 가져오면 됩니다.',
                    'Use {PR} for what you need right now. With {p1.fp} FP, {CU} (speed {CU.frame}) is a guaranteed Catch. You can take {SF} in the Get Phase in a moment.',
                    '{PR}では今すぐ使うカードを加えます。FPが{p1.fp}なら、速度{CU.frame}の{CU}で確定キャッチできます。{SF}はこの後のゲットで加えれば大丈夫です。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-catch',
            'allow': [('play_catch_card', 'CU')],
            'opponent': [],
            'messages': [
                _message(
                    '{CU}으로 캐치하세요. 공용 기술이라 브레이크되지 않고 리스트로 돌아갑니다.',
                    'Catch with {CU}. As a neutral technique, it returns to your list instead of breaking.',
                    '{CU}でキャッチしましょう。共用技なのでブレイクされず、リストに戻ります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'SF')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '이제 겟에서 {SF}을 가져오세요. 상단 회피가 다시 손에 들어옵니다.',
                    'Now take {SF} in the Get Phase. You have a high dodge in hand again.',
                    'それではゲットで{SF}を加えましょう。上段回避がまた手札に入ります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'scene': {
                'board': {
                    'p1': CHIMERA_OPENING,
                    'p2': {'hand': ['X', 'Y', 'DG2', 'SG2'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
                },
            },
            'allow': [('ready_card', 'NA')],
            'opponent': [('ready_card', 'SG2')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '손패를 처음으로 되돌렸습니다. 이번에는 하단 회피인 {NA}이 콤보나 캐치로 이어지지 않는 경우예요. 레디하세요.',
                    'Your hand is back to the start. This time, see what happens when the low dodge {NA} leads to neither a combo nor a Catch. Ready it.',
                    '手札を最初に戻しました。今度は、下段回避の{NA}がコンボにもキャッチにもつながらない場合です。レディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-refill',
            'allow': [('submit_decision', 'CF')],
            'opponent': [],
            'messages': [
                _message(
                    '{NA}의 순서는 {BL} → {CF}입니다. 그런데 리스트를 보세요. {BL}는 이미 있습니다.',
                    'For {NA}, the order is {BL} → {CF}. But look at your list: {BL} is already there.',
                    '{NA}の順番は{BL} → {CF}です。でもリストを見てください。{BL}はもうあります。',
                    {'kind': 'card', 'card': 'BL'},
                ),
                _message(
                    '이럴 때는 그다음 순서인 {CF}을 보충합니다. 손패와 리스트에 같은 역할이 끊기지 않게 하는 거예요.',
                    'In that case refill the next in line, {CF}. This way the role never runs out in your hand and list.',
                    'こういうときは次の順番の{CF}を補充します。手札とリストで同じ役割が途切れないようにするのです。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-take',
            'allow': [ACCEPT, ('submit_decision', 'BL')],
            'opponent': [],
            'messages': [
                _message(
                    'FP {p1.fp}으로 캐치할 만큼 빠른 기술은 없으니, {PR}로는 다음 턴에 쓸 {BL}를 가져오세요.',
                    'Nothing is fast enough to Catch with {p1.fp} FP, so use {PR} to take {BL} for the next turn.',
                    'FP{p1.fp}でキャッチできるほど速い技はないので、{PR}では次のターンに使う{BL}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-get',
            'allow': [('select_get_card', 'PS')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '콤보로 이어지지 않았을 때 겟에서 가져오기 좋은 카드는 {PS}입니다. 상단과 중단을 속도와 상관없이 모두 회피해, 들고만 있어도 상대를 압박해요.',
                    'When you did not get a combo, {PS} is a good card to take. It dodges every high and mid regardless of speed, so just holding it puts pressure on your opponent.',
                    'コンボにつながらなかったとき、ゲットで加えるのに良いカードは{PS}です。上段と中段を速度に関係なくすべて回避するので、持っているだけで相手に圧力をかけます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            # 양식: "상대의 FP가 유리한 상황에서의 레디"
            'scene': {
                'board': {
                    'p1': {
                        'passive': ['HH'], 'lumen': ['PR'],
                        'hand': ['LK', 'DM', 'RP', 'PS', 'SG'],
                        'list': ['DG', 'CU', 'DS', 'MA', 'RA', 'RK', 'BL', 'NA', 'RO'], 'side': CHIMERA_SIDE,
                    },
                    'p2': {'hand': ['X', 'Y', 'DG2', 'SG2'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2']},
                },
                'fp': {'p2': 3},
                'priority': 'p2',
            },
            'allow': [('ready_card', 'PS')],
            'opponent': [('ready_card', 'Y')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '그 {PS}이 빛나는 장면입니다. 이번에는 상대가 FP {p2.fp}만큼 유리해요.',
                    'Here is where {PS} shines. This time your opponent is ahead by {p2.fp} FP.',
                    'その{PS}が輝く場面です。今回は相手がFP{p2.fp}だけ有利です。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '유리한 상대는 공격하고 싶어집니다. 상단이나 중단이라면 {PS}으로 피하면서 역전할 수 있어요. 레디하세요.',
                    'An opponent who is ahead wants to attack. If it is a high or a mid, {PS} dodges it and turns the tables. Ready it.',
                    '有利な相手は攻撃したくなります。上段か中段なら、{PS}で避けながら逆転できます。レディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-refill',
            'allow': [('submit_decision', 'BP'), ACCEPT, ('submit_decision', 'BP')],
            'opponent': [],
            'messages': [
                _message(
                    '역전! 이제 내가 FP {p1.fp}입니다. 여기서는 순서보다 확정 캐치가 먼저예요. FP 6이면 사이드 덱의 {BP}를 떠올리세요.',
                    'Turned around! Now you have {p1.fp} FP. Here a guaranteed Catch comes before the usual order. At 6 FP, think of {BP} in your side deck.',
                    '逆転！今度は自分がFP{p1.fp}です。ここでは順番より確定キャッチが先です。FP6ならサイドデッキの{BP}を思い出しましょう。',
                    {'kind': 'hud', 'hud': 'p1.fp'},
                ),
                _message(
                    '{BP}를 보충하고, {PR}로 바로 가져오세요.',
                    'Refill {BP} and take it right away with {PR}.',
                    '{BP}を補充し、{PR}ですぐ手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-catch',
            'allow': [('play_catch_card', 'BP')],
            'opponent': [],
            'messages': [
                _message(
                    '{BP}로 캐치하세요.',
                    'Catch with {BP}.',
                    '{BP}でキャッチしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-cycle',
            'allow': [('submit_decision', 'TD'), ACCEPT, ('submit_decision', 'RK')],
            'opponent': [],
            'messages': [
                _message(
                    '{BP}가 브레이크됐으니 다시 보충합니다. 다음에 FP 6을 얻었을 때 쓸 {TD}를 리스트에 넣고, 지금 FP {p1.fp}에 어울리는 {RK}을 손에 가져오세요.',
                    '{BP} broke, so refill again. Put {TD} in your list for the next time you gain 6 FP, and take {RK}, which suits your current {p1.fp} FP.',
                    '{BP}がブレイクされたのでまた補充します。次にFP6を得たときに使う{TD}をリストに入れ、今のFP{p1.fp}に合う{RK}を手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '특수 판정의 순서: {DM} → {SF} → {VB} / {NA} → {BL} → {CF} / {RP} → {SD} → {RD} / {PS} → {RD}.',
            'Order for special judgments: {DM} → {SF} → {VB} / {NA} → {BL} → {CF} / {RP} → {SD} → {RD} / {PS} → {RD}.',
            '特殊判定の順番：{DM} → {SF} → {VB} / {NA} → {BL} → {CF} / {RP} → {SD} → {RD} / {PS} → {RD}。',
        ),
        _message(
            '공격의 순서: {RK} → {CR} → {LD} 또는 {OM} / {RA} → {CD} / {TD} → {DS} / {RO} → {CF}.',
            'Order for attacks: {RK} → {CR} → {LD} or {OM} / {RA} → {CD} / {TD} → {DS} / {RO} → {CF}.',
            '攻撃の順番：{RK} → {CR} → {LD}または{OM} / {RA} → {CD} / {TD} → {DS} / {RO} → {CF}。',
        ),
        _message(
            '배운 것: ① 브레이크된 카드와 같은 역할로 보충한다 ② 그 카드가 이미 있으면 다음 순서로 넘어간다 ③ 확정 캐치가 있으면 그것부터 챙긴다.',
            'You learned: ① refill with a card that does the same job ② if you already have it, move to the next in line ③ if a guaranteed Catch is available, take that first.',
            '学んだこと：① ブレイクされたカードと同じ役割で補充する ② そのカードがもうあれば次の順番に進む ③ 確定キャッチがあれば、それを優先する。',
        ),
    ],
}


# 리타 단원이 함께 쓰는 카드. 특성 LG의 성녀는 게임 시작 때 받는 상태라 runtime이 보드에 넣어 준다.
LITA_CARDS = {
    'LG': 'LMI-PS-001', 'SO': 'LMI-AT-002', 'BS': 'LMI-AT-004', 'ST': 'LMI-AT-006', 'FS': 'LMI-AT-009',
    'TR': 'RFS-AT-041', 'SG': 'ST1-011', 'DG': 'ST1-012',
}


def _bless(legion):
    """루멘 페이즈의 축복 창에서 레기온을 고르는 항목(guardian, assassin, paladin)."""
    return ('submit_decision', None, {'option': legion})


LITA_BLESS = {
    'id': 'lita-bless',
    'version': 1,
    'level': 'advanced',
    'title': _text('리타: 축복과 리턴 변화', 'LITA: blessings and what you gain', 'リタ：祝福とリターンの変化'),
    'summary': _text(
        '같은 기술로 같은 공격을 카운터해도, 축복한 레기온에 따라 얻는 것이 달라집니다.',
        'Counter the same attack with the same technique, and see how the blessed Legion changes what you gain.',
        '同じ技で同じ攻撃をカウンターしても、祝福したレギオンによって得られるものが変わります。',
    ),
    # 리타 대 세츠메이(공격기만 든 상대). X는 SO와 속도가 같아 FP +1로 카운터된다.
    'setup': {
        'characters': {'p1': 9, 'p2': 1},
        'cards': {
            **LITA_CARDS,
            'VS': 'CRS-AT-047', 'X': 'ST1-016', 'P2H1': 'ST1-018', 'P2H2': 'AWL-AT-051', 'P2_EXTRA_1': 'UNC-AT-047',
        },
    },
    'roles': (*LITA_CARDS, 'VS', 'X', 'P2H1', 'P2H2', 'P2_EXTRA_1'),
    'board': {
        'p1': {
            'passive': ['LG'],
            'hand': ['SG', 'DG', 'SO', 'VS', 'BS', 'TR'],
            'list': ['ST', 'FS'],
        },
        'p2': {'hand': ['X', 'P2H1', 'P2H2'], 'list': ['P2_EXTRA_1']},
    },
    'fp': {'p1': 1},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-bless',
            'allow': [_bless('assassin')],
            'opponent': [],
            'messages': [
                _message(
                    '리타는 루멘 페이즈마다 세 레기온 중 하나를 축복합니다. 축복한 턴에는 그 레기온의 효과가 켜지고, 글에 그 레기온이 적힌 기술도 강해져요.',
                    'In every Lumen Phase, LITA blesses one of three Legions. For that turn the Legion gives its bonus, and techniques that name it grow stronger.',
                    'リタはルーメンフェイズごとに、3つのレギオンから1つを祝福します。そのターンはレギオンの効果が有効になり、そのレギオンが書かれた技も強くなります。',
                ),
                _message(
                    '어쌔신은 카운터(100 데미지 추가), 팔라딘은 콤보(리스트에서 기술 1장 획득), 가디언은 방어와 상쇄(FP 2 획득)를 돕습니다.',
                    'Assassin helps counters (100 extra damage), Paladin helps combos (take 1 technique from your list), and Guardian helps guards and parries (gain 2 FP).',
                    'アサシンはカウンター（追加で100ダメージ）、パラディンはコンボ（リストから技1枚を獲得）、ガーディアンは防御と相殺（FPを2獲得）を助けます。',
                ),
                _message(
                    '지금 내 FP는 {p1.fp}, 조금 유리합니다. 유리하거나 상대가 느린 기술을 낼 것 같으면 카운터를 노리는 어쌔신이 좋아요. 어쌔신을 축복하세요.',
                    'You are slightly ahead with {p1.fp} FP. When you are ahead, or expect a slow technique, Assassin is a good choice for going after a counter. Bless Assassin.',
                    '今のFPは{p1.fp}で、少し有利です。有利なときや、相手が遅い技を出しそうなときは、カウンターを狙うアサシンが向いています。アサシンを祝福しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'SO')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '{SO}은 속도 {SO.frame}의 빠른 공격입니다. 어쌔신을 축복한 턴에 카운터하면 상대 FP를 3 깎는 효과가 켜져요.',
                    '{SO} is a fast attack, speed {SO.frame}. On an Assassin turn, countering with it also makes your opponent lose 3 FP.',
                    '{SO}は速度{SO.frame}の速い攻撃です。アサシンを祝福したターンにカウンターすると、相手のFPを3減らす効果が有効になります。',
                    {'kind': 'card', 'card': 'SO'},
                ),
                _message(
                    '상대가 똑같이 속도 5인 공격을 내도 FP {p1.fp} 덕분에 내가 먼저입니다. {SO}을 레디하세요.',
                    'Even against another speed 5 attack, your {p1.fp} FP lets you strike first. Ready {SO}.',
                    '相手が同じ速度5の攻撃を出しても、FP{p1.fp}のおかげで自分が先です。{SO}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('pass_phase', None)],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '{X}을 카운터! {SO.damage} 데미지에 어쌔신의 100이 더해져 모두 500 데미지입니다.',
                    'You countered {X}! {SO.damage} damage plus 100 from Assassin makes 500 in total.',
                    '{X}をカウンター！{SO.damage}ダメージにアサシンの100が加わり、合計500ダメージです。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '내 FP는 {p1.fp}, 상대 FP는 {p2.fp}. 차이가 4나 됩니다. 다음 턴에는 속도 {BS.frame}인 {BS}도 상대의 속도 5 공격보다 빨라요.',
                    'You have {p1.fp} FP and your opponent has {p2.fp}: a gap of 4. Next turn even {BS}, speed {BS.frame}, is faster than a speed 5 attack from them.',
                    '自分のFPは{p1.fp}、相手のFPは{p2.fp}。差は4もあります。次のターンは速度{BS.frame}の{BS}でも、相手の速度5の攻撃より速くなります。',
                    {'kind': 'hud', 'hud': 'p2.fp'},
                ),
                _message(
                    '손패는 {p1.limit}장으로 이미 가득합니다. 이번 겟은 건너뛰세요.',
                    'Your hand is already full at {p1.limit} cards. Skip this Get Phase.',
                    '手札はすでに上限の{p1.limit}枚です。今回のゲットはスキップしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-bless',
            'allow': [_bless('paladin')],
            'opponent': [],
            'messages': [
                _message(
                    '다시 루멘 페이즈입니다. 방금 축복한 어쌔신은 고를 수 없어요. 같은 레기온을 2턴 연속으로 축복할 수 없기 때문입니다.',
                    'It is the Lumen Phase again. Assassin is not available: you cannot bless the same Legion two turns in a row.',
                    '再びルーメンフェイズです。さっき祝福したアサシンは選べません。同じレギオンを2ターン続けて祝福することはできないからです。',
                ),
                _message(
                    '그래서 번갈아 축복합니다. 유리할 때는 어쌔신 다음에 팔라딘, 불리할 때는 가디언 다음에 상황에 맞는 하나. 이번에는 팔라딘을 축복하세요.',
                    'So you alternate. When ahead, go Assassin then Paladin; when behind, Guardian first, then whichever fits. This time, bless Paladin.',
                    'そこで交互に祝福します。有利なときはアサシンの次にパラディン、不利なときはガーディアンの次に状況に合う1つ。今回はパラディンを祝福しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-ready',
            'allow': [('ready_card', 'SO')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '이제 비교해 봅시다. 팔라딘을 축복한 턴에 똑같이 {SO}으로 카운터하면 무엇이 달라질까요? {SO}을 레디하세요.',
                    'Now compare. What changes if you counter with the same {SO} on a Paladin turn? Ready {SO}.',
                    '比べてみましょう。パラディンを祝福したターンに、同じ{SO}でカウンターすると何が変わるでしょうか？{SO}をレディしてください。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '이번에도 카운터했지만 데미지는 {SO.damage}뿐이고, 상대 FP도 깎이지 않아 {p2.fp}입니다. 같은 카드인데 얻은 것이 훨씬 적어요.',
            'You countered again, but for only {SO.damage} damage, and your opponent lost no FP: they are at {p2.fp}. The same card gave you much less.',
            '今回もカウンターしましたが、ダメージは{SO.damage}だけで、相手のFPも減らず{p2.fp}です。同じカードなのに、得たものはずっと少なくなりました。',
        ),
        _message(
            '배운 것: ① 같은 레기온을 연속으로 축복할 수 없다 ② 축복에 따라 카드의 성능이 바뀐다. 그러니 다음에 축복할 레기온까지 생각해서 손패를 고르세요.',
            'You learned: ① you cannot bless the same Legion twice in a row ② the blessing changes how strong your cards are. So pick your hand with your next blessing in mind too.',
            '学んだこと：① 同じレギオンを続けて祝福することはできない ② 祝福によってカードの性能が変わる。次に祝福するレギオンまで考えて手札を選びましょう。',
        ),
        _message(
            '덤으로, 성녀 효과 카드와 중립 카드는 축복과 상관없이 성능이 일정합니다. 손패 일부를 이런 카드로 채워 두면 축복이 맞지 않을 때 차선책이 돼요.',
            'One more tip: Saintess cards and neutral cards perform the same under any blessing. Keep a few in hand as a fallback for turns when your blessing does not fit.',
            'もうひとつ。聖女効果のカードと中立カードは、祝福に関係なく性能が一定です。手札の一部をこうしたカードにしておくと、祝福が合わないときの次善策になります。',
        ),
    ],
}

LITA_HAND = {
    'id': 'lita-hand',
    'version': 1,
    'level': 'advanced',
    'title': _text('리타: 패를 구성하는 방법', 'LITA: building your hand', 'リタ：手札の組み立て方'),
    'summary': _text(
        '서로 다른 레기온의 카드를 모아 콤보를 잇고, 그랜드 레기온즈로 손패를 되찾습니다.',
        'Gather cards of different Legions to run a combo, then win your hand back with Grand Legions.',
        '異なるレギオンのカードを集めてコンボをつなぎ、グランド・レギオンズで手札を取り戻します。',
    ),
    # 리타 대 세츠메이. 체력 4000에서 손패 상한이 7이 된다. X는 중단을 막지 못해야 한다.
    'setup': {
        'characters': {'p1': 9, 'p2': 1},
        'cards': {
            **LITA_CARDS,
            'PV': 'LMI-AT-008', 'SC': 'DFR-AT-026', 'GL': 'PMP-AT-043', 'DA': 'ST1-015',
            'X': 'ST1-012', 'P2H1': 'ST1-016', 'P2H2': 'ST1-018', 'P2_EXTRA_1': 'UNC-AT-047',
        },
    },
    'roles': (*LITA_CARDS, 'PV', 'SC', 'GL', 'DA', 'X', 'P2H1', 'P2H2', 'P2_EXTRA_1'),
    'board': {
        'p1': {
            'passive': ['LG'],
            'hand': ['SO', 'FS', 'TR', 'ST', 'BS', 'SC', 'PV'],
            'list': ['GL', 'DA', 'SG', 'DG'],
        },
        'p2': {'hand': ['X', 'P2H1', 'P2H2'], 'list': ['P2_EXTRA_1']},
    },
    'hp': {'p1': 4000},
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-bless',
            'allow': [_bless('paladin')],
            'opponent': [],
            'messages': [
                _message(
                    '리타의 핵심 카드는 다른 종류의 카드를 요구합니다. {BS}는 성녀, {PV}는 가디언과 어쌔신 카드를 버려야 강해지고, {SC}은 손에 든 팔라딘·성녀 카드 수만큼 FP를 줘요.',
                    'LITA\'s key cards ask for other kinds of cards. {BS} wants a Saintess card to discard, {PV} wants Guardian and Assassin cards, and {SC} gives FP for each Paladin or Saintess card you hold.',
                    'リタの要となるカードは、別の種類のカードを求めます。{BS}は聖女、{PV}はガーディアンとアサシンのカードを捨てると強くなり、{SC}は手札のパラディン・聖女カードの枚数だけFPをくれます。',
                    {'kind': 'zone', 'zone': 'p1.hand'},
                ),
                _message(
                    '그래서 손패는 한 종류로 채우지 않고 골고루 섞습니다. 만능 카드는 {TR}예요. 성녀 카드이면서, 리타 기술의 효과로 버리면 세 레기온이 모두 있는 카드로 칩니다.',
                    'So mix your hand instead of filling it with one kind. {TR} is the wild card: it is a Saintess card, and when a LITA technique discards it, it counts as all three Legions.',
                    'だから手札は1種類で埋めず、まんべんなく混ぜます。万能なのは{TR}。聖女カードでありながら、リタの技の効果で捨てると3つのレギオンすべてを持つ扱いになります。',
                    {'kind': 'card', 'card': 'TR'},
                ),
                _message(
                    '이번 턴은 콤보를 노립니다. 팔라딘을 축복하세요.',
                    'This turn you are going for a combo. Bless Paladin.',
                    'このターンはコンボを狙います。パラディンを祝福しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'BS')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'hit'},
            'messages': [
                _message(
                    '콤보를 시작할 카드는 {BS}입니다. 팔라딘을 축복한 턴에는 카운터가 아니라 히트만 해도, 성녀 카드 1장을 버려 콤보로 바꿀 수 있어요.',
                    '{BS} will start the combo. On a Paladin turn you do not even need a counter: on a plain hit, discard 1 Saintess card to turn it into a combo.',
                    'コンボを始めるカードは{BS}です。パラディンを祝福したターンは、カウンターでなくヒットするだけで、聖女カード1枚を捨ててコンボに変えられます。',
                    {'kind': 'card', 'card': 'BS'},
                ),
                _message(
                    '{BS}를 레디하세요.',
                    'Ready {BS}.',
                    '{BS}をレディしてください。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-start',
            'allow': [ACCEPT, ('submit_decision', 'ST')],
            'opponent': [],
            'messages': [
                _message(
                    '상대의 {X}는 중단을 막지 못해 히트했습니다. 효과를 발동하고, 성녀 카드 중 {ST}를 버려 콤보를 시작하세요. {TR}는 더 좋은 곳에 쓸 거예요.',
                    'Your opponent\'s {X} does not stop mid attacks, so you hit. Activate the effect and discard {ST} to start the combo. Save {TR} for something better.',
                    '相手の{X}は中段を防げず、ヒットしました。効果を発動し、聖女カードのうち{ST}を捨ててコンボを始めましょう。{TR}はもっと良い使い道があります。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-take',
            'allow': [('submit_decision', None, {'ability': 'lmi-ps-001-paladin-blessing'}), ('submit_decision', 'GL')],
            'opponent': [],
            'messages': [
                _message(
                    '콤보가 시작되어 두 효과가 기다립니다. 팔라딘의 축복은 리스트에서 기술 1장을 가져오는 효과예요.',
                    'The combo has started and two effects are waiting. Paladin\'s blessing takes 1 technique from your list.',
                    'コンボが始まり、2つの効果が待っています。パラディンの祝福は、リストから技1枚を獲得する効果です。',
                ),
                _message(
                    '{LG}의 팔라딘 축복을 먼저 고르고, {GL}를 가져오세요. 속도 {PV.frame}인 {PV} 다음에 속도 {GL.frame}인 {GL}를 이을 수 있습니다.',
                    'Choose the Paladin blessing of {LG} first, then take {GL}. {PV} (speed {PV.frame}) links into {GL} (speed {GL.frame}).',
                    '{LG}のパラディンの祝福を先に選び、{GL}を加えましょう。速度{PV.frame}の{PV}の次に、速度{GL.frame}の{GL}をつなげられます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-combo',
            'allow': [('select_combo_first', 'PV'), ('select_combo_followup', 'GL')],
            'opponent': [],
            'messages': [
                _message(
                    '{BS}로 시작한 콤보는 3콤보째 기술에 데미지 보정이 없습니다. 그래서 데미지가 늘어나는 {GL}를 3콤보에 둡니다.',
                    'In a combo started with {BS}, the 3rd technique takes no damage reduction. That is why {GL}, which can raise its own damage, goes third.',
                    '{BS}で始めたコンボは、3コンボ目の技にダメージ補正がかかりません。だから、ダメージが増える{GL}を3コンボ目に置きます。',
                ),
                _message(
                    '{PV}, {GL} 순서로 이으세요.',
                    'Chain {PV}, then {GL}.',
                    '{PV}、{GL}の順につなぎましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-skip',
            'allow': [('submit_decision', None, {'option': 'decline'})],
            'opponent': [],
            'messages': [
                _message(
                    '{PV}에는 콤보 중에 리스트의 성녀 기술 1장을 쓸 수 있게 하는 효과도 있습니다. 이번에는 이을 카드가 없으니 "발동하지 않기"를 누르세요.',
                    '{PV} can also let you use 1 Saintess technique from your list during the combo. Nothing there links this time, so press "Don\'t activate".',
                    '{PV}には、コンボ中にリストの聖女の技1枚を使えるようにする効果もあります。今回はつながるカードがないので、「発動しない」を押しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-grand',
            'allow': [
                ACCEPT, ('submit_decision', 'TR'),
                ('submit_decision', None, {'option': ('saintess', 'guardian', 'paladin', 'assassin')}),
            ],
            'opponent': [],
            'messages': [
                _message(
                    '{GL}는 버린 카드에 적힌 효과마다 보너스를 하나씩 줍니다. 원래는 여러 장을 버려야 하지만, {TR}는 1장으로 네 가지를 모두 채워요.',
                    '{GL} gives one bonus for each kind of effect on the cards you discard. Normally that takes several cards, but a single {TR} covers all four.',
                    '{GL}は、捨てたカードに書かれた効果ごとにボーナスを1つずつくれます。本来は何枚も捨てる必要がありますが、{TR}なら1枚で4つすべてを満たします。',
                    {'kind': 'card', 'card': 'TR'},
                ),
                _message(
                    '효과를 발동해 {TR} 1장만 버리고, 네 가지 효과를 모두 고르세요. 데미지 +200, 기술 2장 획득, 리커버리 페이즈의 FP 2가 핵심입니다.',
                    'Activate it, discard only {TR}, and select all four effects. What matters here is +200 damage, 2 techniques from your list, and 2 FP in the Recovery Phase.',
                    '効果を発動して{TR}1枚だけを捨て、4つの効果をすべて選びましょう。大事なのはダメージ+200、技2枚の獲得、リカバリーフェイズのFP2です。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-gain',
            'allow': [('submit_decision', ('DA', 'ST'))],
            'opponent': [],
            'messages': [
                _message(
                    '500 + 400 + 600, 모두 1500 데미지! 이제 콤보에 쓴 손패를 되찾습니다.',
                    '500 + 400 + 600: 1500 damage in total! Now win back the cards you spent.',
                    '500 + 400 + 600、合計1500ダメージ！次はコンボで使った手札を取り戻します。',
                    {'kind': 'hud', 'hud': 'p2.hp'},
                ),
                _message(
                    '{DA}와, 아까 버린 {ST}를 함께 고르세요. {BS}로 버린 카드는 이번 겟에서만 가져올 수 없고, 이런 효과로는 가져올 수 있어요.',
                    'Select {DA} and the {ST} you discarded earlier. A card discarded for {BS} is only barred from this turn\'s Get Phase, so an effect like this can still take it.',
                    '{DA}と、さっき捨てた{ST}を一緒に選びましょう。{BS}で捨てたカードは今回のゲットで取れないだけで、こうした効果でなら取れます。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'TR')],
            'opponent': [('select_get_card', 'P2_EXTRA_1')],
            'messages': [
                _message(
                    '{GL}로 버린 {TR}는 겟에서도 가져올 수 있습니다. 만능 카드를 다시 손에 넣으세요.',
                    'The {TR} you discarded for {GL} can be taken in the Get Phase too. Pick your wild card back up.',
                    '{GL}で捨てた{TR}は、ゲットでも取れます。万能カードをもう一度手札に加えましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '콤보에 5장을 썼는데 손패는 {p1.hand}장, FP는 {p1.fp}입니다! {GL}가 패 소모를 메워 준 덕분이에요.',
            'You spent 5 cards on the combo, yet you hold {p1.hand} cards and have {p1.fp} FP! {GL} made up for the cost.',
            'コンボに5枚使ったのに、手札は{p1.hand}枚、FPは{p1.fp}です！{GL}が手札の消耗を埋めてくれました。',
        ),
        _message(
            '다음 턴은 중단 {ST}와 하단 {SC}의 이지선다입니다. 지금 손패라면 어느 쪽이 히트해도 FP 5를 얻어, 속도 5인 {SO}이나 {TR}(캐치할 때 속도 5)로 캐치할 수 있어요.',
            'Next turn you threaten a mid/low mix-up: {ST} (mid) or {SC} (low). With this hand either one gives 5 FP on hit, enough to Catch with {SO} at speed 5, or {TR}, which can Catch at speed 5.',
            '次のターンは中段の{ST}と下段の{SC}の二択です。今の手札ならどちらがヒットしてもFPを5得て、速度5の{SO}か{TR}（キャッチ時は速度5）でキャッチできます。',
        ),
        _message(
            '공격이 실패해도 괜찮습니다. {SG}를 가져오고 가디언을 축복하면, {SG}가 상단과 중단을, {FS}이 하단과 속도 8 이상의 중단을 받아 줍니다.',
            'It is fine if the attack fails. Take {SG} and bless Guardian: {SG} covers high and mid, while {FS} parries low attacks and mid attacks of speed 8 or slower.',
            '攻撃が失敗しても大丈夫です。{SG}を加えてガーディアンを祝福すれば、{SG}が上段と中段を、{FS}が下段と速度8以上の中段を受け止めます。',
        ),
        _message(
            '다만 방어할 수 없는 상단, 상쇄할 수 없는 하단 공격은 조심하세요. 상대에게 그런 기술이 있다면 {FS} 대신 {DG}를 들고 가는 편이 좋습니다.',
            'Beware of high attacks that cannot be guarded and low attacks that cannot be parried. If your opponent has them, carry {DG} instead of {FS}.',
            'ただし、防御できない上段と相殺できない下段には注意してください。相手がそうした技を持っているなら、{FS}の代わりに{DG}を持っておくとよいでしょう。',
        ),
    ],
}

# 양식의 "리타 체력 1400, FP -2" 장면. 상대 손패 6장 중 무엇이 와도 카운터이거나 체력이 1000 남는다.
LITA_LUMEN_BOARD = {
    'p1': {
        'passive': ['LG'], 'ultimate': ['SJ'], 'side': ['LL'],
        'hand': ['SO', 'ST', 'SG', 'DG', 'FS', 'BW'], 'list': ['MS', 'BS', 'TR'],
    },
    'p2': {
        'passive': ['MT'],
        'hand': ['X', 'Y', 'P2H1', 'P2H2', 'P2H3', 'P2H4'], 'list': ['P2_EXTRA_1', 'P2_EXTRA_2'],
    },
}

LITA_LUMEN = {
    'id': 'lita-lumen',
    'version': 1,
    'level': 'advanced',
    'title': _text('리타: 빛의 루멘 심리전', 'LITA: Light Lumen mind games', 'リタ：光のルーメンの駆け引き'),
    'summary': _text(
        '상대의 데미지를 계산해, 맞아도 되는 공격은 맞으면서 빛의 루멘을 켭니다.',
        'Work out your opponent\'s damage, take the hits you can afford, and turn on Light Lumen.',
        '相手のダメージを計算し、受けてもよい攻撃は受けながら光のルーメンを発動します。',
    ),
    # 리타 대 비올라. X는 SO를 카운터하며 데미지 400, Y는 FP -2에서도 SO보다 느려야 한다.
    'setup': {
        'characters': {'p1': 9, 'p2': 7},
        'cards': {
            **LITA_CARDS,
            'LL': 'LMI-AT-001', 'SJ': 'CB01-AT-028', 'BW': 'PMP-AT-042', 'MS': 'LMI-AT-010',
            'CH': 'DFR-AT-027', 'NS': 'PMP-AT-050', 'SD': 'CB03-AT-034',
            'MT': 'ST6-PS1', 'X': 'UNC-AT-038', 'Y': 'ST1-018',
            'P2H1': 'AWL-AT-051', 'P2H2': 'ST6-003', 'P2H3': 'ST6-007', 'P2H4': 'UNC-AT-052',
            'P2_EXTRA_1': 'ST6-001', 'P2_EXTRA_2': 'ST6-002',
        },
    },
    # CH·NS·SD는 보드에 없고 완료 글에서 이름만 쓴다.
    'roles': (
        *LITA_CARDS, 'LL', 'SJ', 'BW', 'MS', 'CH', 'NS', 'SD', 'MT', 'X', 'Y',
        'P2H1', 'P2H2', 'P2H3', 'P2H4', 'P2_EXTRA_1', 'P2_EXTRA_2',
    ),
    'board': LITA_LUMEN_BOARD,
    'hp': {'p1': 1400},
    'fp': {'p1': -2},
    'priority': 'p2',
    'finish': 'concede',
    'steps': [
        {
            'id': 't1-bless',
            'allow': [_bless('assassin')],
            'opponent': [],
            'messages': [
                _message(
                    '{LL}은 체력이 1000 이하일 때 루멘 페이즈에 사이드 덱에서 루멘 존에 놓는 카드입니다. 세 레기온이 모두 적용되고, 받는 데미지는 100 줄고, 성녀 기술의 데미지는 100 늘어요.',
                    '{LL} goes from your side deck to your Lumen Zone in a Lumen Phase when your HP is 1000 or less. All three Legions apply, you take 100 less damage, and Saintess techniques deal 100 more.',
                    '{LL}は、体力が1000以下のときのルーメンフェイズに、サイドデッキからルーメンゾーンに置くカードです。3つのレギオンがすべて適用され、受けるダメージは100減り、聖女の技のダメージは100増えます。',
                ),
                _message(
                    '체력이 많이 남을수록 오래 활용할 수 있으니, 가장 좋은 것은 체력 1000에서 켜는 것입니다. 지금 체력은 {p1.hp}. 딱 400만 맞으면 돼요.',
                    'The more HP you have left, the longer you can use it, so the ideal is to turn it on at exactly 1000. You are at {p1.hp} HP: just 400 damage away.',
                    '体力が多く残るほど長く活用できるので、一番良いのは体力1000で発動することです。今の体力は{p1.hp}。ちょうど400だけ受ければよいのです。',
                    {'kind': 'hud', 'hud': 'p1.hp'},
                ),
                _message(
                    '내 FP는 {p1.fp}으로 불리하지만, 이번에는 막지 않고 맞붙습니다. 어쌔신을 축복하세요.',
                    'You are behind at {p1.fp} FP, but this time you will fight instead of guarding. Bless Assassin.',
                    '自分のFPは{p1.fp}で不利ですが、今回は防がずに立ち向かいます。アサシンを祝福しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-ready',
            'allow': [('ready_card', 'SO')],
            'opponent': [('ready_card', 'X')],
            'expect': {'battle': 'countered'},
            'messages': [
                _message(
                    '상대 손패는 {p2.hand_cards}입니다.',
                    'Your opponent holds {p2.hand_cards}.',
                    '相手の手札は{p2.hand_cards}です。',
                    {'kind': 'zone', 'zone': 'p2.hand'},
                ),
                _message(
                    '지금 FP는 {p1.fp}. 그래서 내 {SO}은 속도 7처럼 나갑니다. 상대 손패에서 이보다 빠른 것은 {X}(속도 {X.frame}), 같은 것은 {P2H2}(속도 {P2H2.frame})뿐이고 둘 다 데미지는 {X.damage}이에요.',
                    'At {p1.fp} FP your {SO} comes out like speed 7. Only {X} (speed {X.frame}) is faster and only {P2H2} (speed {P2H2.frame}) ties, and both deal {X.damage} damage.',
                    'FPが{p1.fp}なので、自分の{SO}は速度7のように出ます。相手の手札でこれより速いのは{X}（速度{X.frame}）、同じなのは{P2H2}（速度{P2H2.frame}）だけで、どちらもダメージは{X.damage}です。',
                    {'kind': 'card', 'card': 'SO'},
                ),
                _message(
                    '즉, 맞아도 체력은 정확히 1000. 나머지 공격은 전부 내가 카운터합니다. 자신 있게 {SO}을 레디하세요.',
                    'So even if you are hit, you end at exactly 1000 HP, and you counter everything else. Ready {SO} with confidence.',
                    'つまり、受けても体力はちょうど1000。残りの攻撃はすべて自分がカウンターします。自信を持って{SO}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't1-get',
            'allow': [('select_get_card', 'MS')],
            'opponent': [('pass_phase', None)],
            'messages': [
                _message(
                    '{X}에 카운터당해 체력이 {p1.hp}이 되었습니다. 계산한 그대로예요!',
                    '{X} countered you, leaving you at {p1.hp} HP. Exactly as calculated!',
                    '{X}にカウンターされ、体力が{p1.hp}になりました。計算どおりです！',
                    {'kind': 'hud', 'hud': 'p1.hp'},
                ),
                _message(
                    '이제 {LL}과 함께 쓸 {MS} 카드를 준비합니다. 상단·중단·하단을 모두 막고, {LL}이 있으면 방어한 뒤 리스트에 있는 속도 10 이하의 성녀 기술로 캐치할 수 있어요.',
                    'Now prepare {MS} to go with {LL}. It guards high, mid and low, and with {LL} in place a guard lets you Catch with a Saintess technique of speed 10 or less from your list.',
                    '次は{LL}と一緒に使う{MS}を準備します。上段・中段・下段をすべて防ぎ、{LL}があれば、防御した後にリストにある速度10以下の聖女の技でキャッチできます。',
                    {'kind': 'card', 'card': 'MS'},
                ),
                _message(
                    '그 캐치는 데미지가 200 늘고, 쓴 기술은 패로 돌아옵니다. 대신 레기온 효과가 있는 기술 2장을 버려야 하고, 쓴 턴에는 겟을 건너뛰어요. {MS} 카드를 가져오세요.',
                    'That Catch deals 200 more damage and the technique comes to your hand. In return, you must discard 2 techniques with Legion effects, and you skip your Get Phase that turn. Take {MS}.',
                    'そのキャッチはダメージが200増え、使った技は手札に加わります。その代わり、レギオン効果のある技を2枚捨てる必要があり、使ったターンはゲットをスキップします。{MS}を加えましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't2-lumen',
            'allow': [_bless('guardian'), ACCEPT],
            'opponent': [],
            'messages': [
                _message(
                    '루멘 페이즈입니다. 축복은 가디언을 고르세요. 어차피 {LL}이 놓이면 세 레기온이 모두 적용됩니다.',
                    'It is the Lumen Phase. Choose Guardian for the blessing. Once {LL} is in place, all three Legions apply anyway.',
                    'ルーメンフェイズです。祝福はガーディアンを選びましょう。どのみち{LL}が置かれれば、3つのレギオンがすべて適用されます。',
                ),
                _message(
                    '가디언을 축복한 뒤, {LL}의 배치를 발동하세요!',
                    'Bless Guardian, then activate {LL} to place it!',
                    'ガーディアンを祝福したら、{LL}の配置を発動しましょう！',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-bless',
            # 양식의 "시간 되돌리기": 같은 장면에서 상대가 느린 공격을 낸다.
            'scene': {
                'board': LITA_LUMEN_BOARD, 'hp': {'p1': 1400}, 'fp': {'p1': -2}, 'priority': 'p2',
            },
            'allow': [_bless('assassin')],
            'opponent': [],
            'messages': [
                _message(
                    '체력 1000, 가장 좋은 조건으로 {LL}을 켰습니다! 그럼 시간을 되돌려, 상대가 빠른 {X}가 아닌 다른 공격을 냈다면 어땠을지 봅시다.',
                    'You turned on {LL} at 1000 HP, the best possible point! Now rewind, and see what happens if your opponent does not choose the fast {X}.',
                    '体力1000という一番良い条件で{LL}を発動できました！では時間を戻して、相手が速い{X}以外の攻撃を出していたらどうなるか見てみましょう。',
                ),
                _message(
                    '체력 {p1.hp}, FP {p1.fp}의 같은 장면입니다. 이번에도 어쌔신을 축복하세요.',
                    'It is the same scene: {p1.hp} HP and {p1.fp} FP. Bless Assassin again.',
                    '体力{p1.hp}、FP{p1.fp}の同じ場面です。今回もアサシンを祝福しましょう。',
                    ACTION,
                ),
            ],
        },
        {
            'id': 't3-ready',
            'allow': [('ready_card', 'SO')],
            'opponent': [('ready_card', 'Y')],
            'expect': {'battle': 'counter'},
            'messages': [
                _message(
                    '상대도 고민입니다. 빠른 {X}를 내면 {LL}이 켜지고, 그게 싫어서 다른 공격을 내면 내 {SO}이 먼저 닿아요. 다시 {SO}을 레디하세요.',
                    'Your opponent has a dilemma. The fast {X} turns on {LL}, but if they avoid that with another attack, your {SO} lands first. Ready {SO} again.',
                    '相手も悩みどころです。速い{X}を出せば{LL}が発動し、それを嫌って別の攻撃を出せば自分の{SO}が先に届きます。もう一度{SO}をレディしましょう。',
                    ACTION,
                ),
            ],
        },
    ],
    'completed': [
        _message(
            '{Y}을 카운터! 불리한 FP였지만 {LL} 덕분에 자신 있게 맞붙을 수 있었습니다.',
            'You countered {Y}! You were behind on FP, but {LL} let you fight with confidence.',
            '{Y}をカウンター！FPは不利でしたが、{LL}のおかげで自信を持って立ち向かえました。',
        ),
        _message(
            '배운 것: ① {LL}은 되도록 높은 체력(최대 1000)에서 켠다 ② 상대 손패의 데미지를 미리 계산한다 ③ 맞아도 되는 데미지는 허용하면서 공격한다.',
            'You learned: ① turn on {LL} with as much HP as possible, up to 1000 ② work out the damage in your opponent\'s hand beforehand ③ attack while accepting the damage you can afford.',
            '学んだこと：① {LL}はなるべく高い体力（最大1000）で発動する ② 相手の手札のダメージをあらかじめ計算する ③ 受けてもよいダメージは許しながら攻撃する。',
        ),
        _message(
            '얼티밋이 {CH}인 덱은 체력 2500 이하에서 {LL}이 놓이므로 이런 계산이 덜 필요합니다. 이 단원은 {SJ}을 쓰는 덱의 싸움법이에요.',
            'Decks whose Ultimate is {CH} place {LL} at 2500 HP or less, so they need this less. This lesson is how decks with {SJ} fight.',
            'アルティメットが{CH}のデッキは体力2500以下で{LL}が置かれるので、こうした計算はあまり必要ありません。このレッスンは{SJ}を使うデッキの戦い方です。',
        ),
        _message(
            '{NS}이나 {SD} 같은 카드의 도움을 받으면 받을 데미지를 더 섬세하게 조절할 수 있습니다.',
            'Cards such as {NS} and {SD} let you control the damage you take even more precisely.',
            '{NS}や{SD}のようなカードの助けを借りれば、受けるダメージをさらに細かく調整できます。',
        ),
    ],
}


LESSONS = {
    lesson['id']: lesson
    for lesson in (
        BASIC_1, BASIC_2, BASIC_3, BASIC_4, BASIC_5, BASIC_6, BASIC_7,
        MID_FRAME, MID_COUNTING, MID_CATCH, MID_ANTICATCH, MID_MIND, MID_ANTIGRAB, MID_COMBO, MID_HP,
        VIOLA_BOND, VIOLA_COMBO, VIOLA_VERSUS,
        CHIMERA_PLAN, CHIMERA_ROLES, CHIMERA_REFILL,
        LITA_BLESS, LITA_HAND, LITA_LUMEN,
    )
}

FAILED_MESSAGE = _message(
    '튜토리얼을 이어 갈 수 없습니다. 카드 규칙이 바뀌어 각본과 다른 결과가 나왔습니다. 운영진에게 알렸습니다.',
    'The tutorial cannot continue: card rules changed and the result differs from the script. The team has been notified.',
    'チュートリアルを続行できません。カードのルールが変わり、台本と異なる結果になりました。運営に通知しました。',
)


def get_lesson(lesson_id):
    return LESSONS.get(str(lesson_id or ''))


def next_lesson_id(lesson_id):
    """목록에서 다음 단원(마지막이면 None)."""
    ids = list(LESSONS)
    try:
        index = ids.index(str(lesson_id or ''))
    except ValueError:
        return None
    return ids[index + 1] if index + 1 < len(ids) else None


def lesson_setup(lesson):
    configured = (getattr(settings, 'LUMEN_TUTORIAL_SETUP', None) or {}).get(lesson['id'])
    return configured or lesson.get('setup')
