import re
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from common.models import Rule, Rulebook, RuleTranslation
from common.rule_contracts import unresolved_rule_references
from common.rulebooks import ordered_rule_tree


DEFENSE_OVER_TITLE = {
    'ko': '연속된 세 번의 배틀 페이즈가 모두 세 조건을 만족하면 디펜스 오버가 발생한다.',
    'en': 'Defense Over occurs when three consecutive Battle Phases meet all three conditions.',
    'ja': '3回連続のバトルフェイズがすべて3条件を満たすとディフェンスオーバーが発生する。',
}

DEFENSE_OVER_COMPREHENSIVE = {
    'ko': (
        '<p>연속된 세 번의 배틀 페이즈가 모두 다음 세 조건을 만족하면 디펜스 오버가 발생한다.</p>\n'
        '<ul>\n'
        '<li>양 플레이어가 모두 수비 기술을 레디했다.</li>\n'
        '<li>레디한 수비 기술의 효과가 발동하지 않았다.</li>\n'
        '<li>FP 보정을 제외한 방법으로 FP나 체력이 변동하지 않았다.</li>\n'
        '</ul>\n'
        '<p>조건을 하나라도 만족하지 않는 배틀이 있으면 연속 횟수를 0으로 초기화한다. '
        '레디한 수비 기술의 효과는 실제 상태를 바꾸지 않았더라도 발동했다면 초기화한다. '
        '수비 기술 외의 다른 효과(루멘 존의 기술, 패시브 등)는 FP나 체력을 변동시키지 않으면 초기화하지 않는다. '
        '배틀 속도 비교에 사용한 FP가 0이 되는 것은 FP 보정이므로 초기화하지 않는다.</p>'
    ),
    'en': (
        '<p>Defense Over occurs when three consecutive Battle Phases all meet the following three conditions.</p>\n'
        '<ul>\n'
        '<li>Both players readied a Defense Technique.</li>\n'
        '<li>No effect of the readied Defense Techniques was activated.</li>\n'
        '<li>Neither FP nor HP changed by any means other than FP correction.</li>\n'
        '</ul>\n'
        '<p>If any battle fails a condition, the continuation count is reset to 0. '
        'An effect of a readied Defense Technique resets the count once activated, even if it did not change the actual state. '
        'Other effects (Techniques in the Lumen Zone, Passives, and so on) do not reset the count unless they change FP or HP. '
        'FP returning to 0 after being used in the speed comparison is FP correction and does not reset the count.</p>'
    ),
    'ja': (
        '<p>3つの連続したバトルフェイズがすべて次の3つの条件を満たす場合、ディフェンスオーバーが発生します。</p>\n'
        '<ul>\n'
        '<li>両プレイヤーがともに守備技をレディした。</li>\n'
        '<li>レディした守備技の効果が発動しなかった。</li>\n'
        '<li>FP補正以外の方法でFPや体力が変動しなかった。</li>\n'
        '</ul>\n'
        '<p>条件を1つでも満たさないバトルがあれば、連続回数を0に初期化します。'
        'レディした守備技の効果は、実際の状態を変えていなくても発動した場合は初期化します。'
        '守備技以外の効果(ルーメンゾーンの技、パッシブなど)は、FPや体力を変動させなければ初期化しません。'
        'バトル速度の比較に使ったFPが0になるのはFP補正なので、初期化しません。</p>'
    ),
}

DEFENSE_OVER_GUIDE = {
    'ko': (
        '<p>연속된 세 번의 배틀 페이즈가 모두 다음 조건을 만족하면 디펜스 오버가 발생합니다.</p>\n'
        '<ul>\n'
        '<li>양 플레이어가 모두 수비 기술을 레디했다.</li>\n'
        '<li>레디한 수비 기술의 효과가 발동하지 않았다.</li>\n'
        '<li>FP 보정을 제외한 방법으로 FP나 체력이 변동하지 않았다.</li>\n'
        '</ul>\n'
        '<p>하나라도 만족하지 않으면 연속 횟수를 0으로 초기화합니다. '
        '레디한 수비 기술의 효과는 실제 상태를 바꾸지 않았더라도 발동했다면 초기화합니다. '
        '수비 기술 외의 다른 효과는 FP나 체력을 변동시키지 않으면 초기화하지 않습니다. '
        '배틀 속도 비교에 쓴 FP가 0이 되는 것도 초기화하지 않습니다.</p>\n'
        '<p>디펜스 오버가 발생하면 양쪽 배틀 존의 기술을 브레이크합니다. 일반 브레이크 보충 규칙도 적용합니다. '
        '같은 정체 상태가 계속되면 네 번째 이후의 배틀에서도 매번 다시 처리합니다.</p>'
    ),
    'en': (
        '<p>If three successive Battle Phases all meet the following conditions, Defense Over occurs.</p>\n'
        '<ul>\n'
        '<li>Both players readied a Defense Technique.</li>\n'
        '<li>No effect of the readied Defense Techniques was activated.</li>\n'
        '<li>Neither FP nor HP changed by any means other than FP correction.</li>\n'
        '</ul>\n'
        '<p>If even one is not met, the continuation count is reset to 0. '
        'An effect of a readied Defense Technique resets the count once activated, even if it did not change the actual state. '
        'Other effects do not reset the count unless they change FP or HP. '
        'FP returning to 0 after the speed comparison does not reset it either.</p>\n'
        '<p>When Defense Over occurs, both Battle Zone Techniques are broken. The general Break refill rules also apply. '
        'If the same stagnation continues, it repeats on the fourth and every subsequent battle.</p>'
    ),
    'ja': (
        '<p>3つの連続したバトルフェイズがすべて次の条件を満たす場合、ディフェンスオーバーが発生します。</p>\n'
        '<ul>\n'
        '<li>両プレイヤーがともに守備技をレディした。</li>\n'
        '<li>レディした守備技の効果が発動しなかった。</li>\n'
        '<li>FP補正以外の方法でFPや体力が変動しなかった。</li>\n'
        '</ul>\n'
        '<p>1つでも満たさない場合、連続回数を0に初期化します。'
        'レディした守備技の効果は、実際の状態を変えていなくても発動した場合は初期化します。'
        '守備技以外の効果は、FPや体力を変動させなければ初期化しません。'
        'バトル速度の比較に使ったFPが0になることも初期化しません。</p>\n'
        '<p>ディフェンスオーバーが発生した場合は、両方のバトルゾーンの技術をブレイクします。'
        '一般的なブレイク補充規則も適用します。同じ停滞状態が続くと、4回目以降のバトルでも毎回再処理します。</p>'
    ),
}

GUIDE_RELATED_DOCS = {
    'ko': (
        '<ul>\n'
        '<li><a href="/rules/comprehensive/">루멘콘덴서 종합 규칙서</a> — 판정 기준과 조항 인용</li>\n'
        '<li><a href="/rules/tournament/">루멘콘덴서 대회 플로어룰</a> — 경기 시간, 대응 없음, 패널티 기준</li>\n'
        '<li><a href="/qna/">공식 카드 Q&amp;A</a> — 카드별 세부 판정과 FAQ 검색</li>\n'
        '</ul>'
    ),
    'en': (
        '<ul>\n'
        '<li><a href="/rules/comprehensive/">Lumen Condenser Comprehensive Rules</a> — Official ruling reference</li>\n'
        '<li><a href="/rules/tournament/">Tournament Floor Rules</a> — Match time, no-response, and penalties</li>\n'
        '<li><a href="/qna/">Official Card Q&amp;A</a> — Card-specific rulings and FAQs</li>\n'
        '</ul>'
    ),
    'ja': (
        '<ul>\n'
        '<li><a href="/rules/comprehensive/">ルーメンコンデンサー総合ルール</a> — 裁定基準と条項引用</li>\n'
        '<li><a href="/rules/tournament/">大会フロアルール</a> — 試合時間、無応答、ペナルティ基準</li>\n'
        '<li><a href="/qna/">公式カードQ&amp;A</a> — カード別の裁定とFAQ検索</li>\n'
        '</ul>'
    ),
}

COMPREHENSIVE_PLAIN_SUMMARIES = {
    'rule-3-2-3': {
        'ko': '효과 도중에는 패가 상한을 넘어도 괜찮지만, 그 효과 하나가 끝난 직후 바로 초과분을 리스트로 버립니다.',
        'en': 'You may go over your hand limit mid-effect, then immediately discard the excess to your List once that effect finishes.',
        'ja': '効果処理中は上限を超えても構いませんが、その効果が終わった直後に超過分をリストへ捨てます。',
    },
    'rule-2-1-1': {
        'ko': '리스트는 앞면으로 공개된 최대 14장 구역입니다. 14장이 꽉 찬 상태에서 더 들어가려던 카드는 대신 브레이크됩니다.',
        'en': 'The List is face-up and holds up to 14 cards. Any card attempting to enter a full List is broken instead.',
        'ja': 'リストは表向き・最大14枚の公開ゾーンです。満杯の状態で入ろうとしたカードは代わりにブレイクされます。',
    },
    'rule-2-1-2': {
        'ko': '사이드 덱은 매수만 공개되고 내용·순서는 상대에게 비공개입니다. 나는 게임 중 언제든 내용과 순서를 확인할 수 있습니다.',
        'en': 'Only your Side Deck count is public; its contents and order stay hidden from your opponent while you may view them anytime.',
        'ja': 'サイドデッキは枚数のみ公開され、内容と順序は相手には非公開です。自分はいつでも確認できます。',
    },
    'rule-2-1-6': {
        'ko': '레디를 선언한 뒤에는 카드를 바꾸거나 취소할 수 없습니다. 배틀이 끝나면 기본은 패로 돌아가지만, 콤보·캐치 카드는 리스트로 갑니다.',
        'en': 'Once Ready is declared, you cannot swap or cancel the card. Normally it returns to hand after battle (Combo/Catch cards go to List).',
        'ja': 'レディ宣言後の変更・取消はできません。原則手札に戻りますが、コンボ・キャッチ技はリストへ送られます。',
    },
    'rule-2-1-7': {
        'ko': '루멘 존에 배치된 카드는 배치한 효과의 지시에 따라 유지·이동합니다. 별도 명시가 없는 경우 이 초안에서는 앞면 공개로 취급합니다.',
        'en': 'Cards in the Lumen Zone follow the effect that placed them. If unspecified, this draft treats them as face-up and public.',
        'ja': 'ルーメンゾーンのカードは配置した効果の指示に従います。指定がない場合、このドラフトでは表向き公開として扱います。',
    },
    'rule-2-1-9': {
        'ko': '얼티밋은 덱에 0~1장만 넣는 강력한 카드입니다. 공격·수비는 겟 페이즈에 패로 가져온 뒤 일반 기술처럼 쓰며 얼티밋 존으로 자동 복귀하지 않습니다.',
        'en': 'You run 0–1 Ultimate card. Ultimate Attacks/Defenses enter hand via Get Phase and do not automatically return to the Ultimate Zone.',
        'ja': 'アルティメットは0〜1枚採用の強力なカードです。攻/防はゲットフェイズで回収後は通常技と同じ扱いで自動帰還しません。',
    },
    'rule-2-1-3': {
        'ko': '브레이크된 카드는 기본적으로 그 게임에서 다시 못 씁니다. 단, 공격·수비 기술이 브레이크되면 사이드 덱에서 리스트로 1장 보충할 수 있습니다.',
        'en': 'Broken cards generally cannot be reused this game. When an Attack/Defense breaks, you may refill 1 Attack/Defense from Side Deck to List.',
        'ja': 'ブレイクされたカードは原則再利用できません。攻撃・守備技がブレイクされた時はサイドデッキからリストへ1枚補充できます。',
    },
    'rule-2-1-8': {
        'ko': 'FP는 양수면 공격을 빠르게(숫자 감소), 음수면 느리게(숫자 증가) 만듭니다. 배틀에서는 수비·속도 고정이어도 양쪽 FP가 전부 0이 됩니다.',
        'en': 'Positive FP lowers attack speed (faster); negative FP raises it (slower). All FP resets to 0 every battle, even on Defense or fixed speed.',
        'ja': '正FPは攻撃を速く（数値減）、負FPは遅く（数値増）します。防御や速度固定でもバトルで両者FPはすべて0になります。',
    },
    'rule-0-3-1': {
        'ko': '효과 하나를 처음부터 끝까지 처리하는 한 묶음입니다. 도중에 체력이 0이 되어도 중간에 끊지 않고 이 단위가 끝난 뒤 상태를 확인합니다.',
        'en': 'One full effect or simultaneous stat batch. HP hitting 0 mid-effect is checked only after the current processing unit finishes.',
        'ja': '効果1つや同時数値処理のまとまりです。途中で体力が0になっても中断せず、この単位が終わってから確認します。',
    },
    'rule-6-1-2': {
        'ko': '우선권은 ① FP 높은 쪽 → ② 체력 높은 쪽 → ③ 패 많은 쪽 → ④ 모두 같으면 이전 우선권 유지 순서로 정합니다.',
        'en': 'Priority order: 1) higher FP → 2) higher HP → 3) more cards in hand → 4) keep previous holder.',
        'ja': '優先権は ①FPが高い → ②体力が高い → ③手札が多い → ④同値なら前の保持者を維持 の順です。',
    },
    'rule-6-2-1': {
        'ko': '동시에 여러 효과가 터지면 우선권 가진 사람부터 A → B → A → B처럼 한 개씩 번갈아 고르며 처리합니다.',
        'en': 'When multiple effects trigger together, players alternate resolving one at a time starting with the priority holder (A → B → A → B).',
        'ja': '同時に複数の効果が発動したら、優先権保持者から A → B → A → B のように1つずつ交互に処理します。',
    },
    'rule-6-3-1': {
        'ko': '“~한다”는 반드시 처리해야 하고, “~할 수 있다”는 선택입니다. 이번 차례에 넘긴 임의 효과는 같은 타이밍에 다시 못 씁니다.',
        'en': '“Do” is mandatory; “may” is optional. Passing an optional effect forfeits it for that timing window.',
        'ja': '「〜する」は強制、「〜できる」は任意です。見送った任意効果は同じタイミングでは再使用できません。',
    },
    'rule-6-4-1': {
        'ko': '효과끼리 부딪히면 “할 수 없다”(금지)가 항상 우선이고, 그 외에는 우선권 보유자의 효과를 먼저 적용합니다.',
        'en': 'When mandatory texts clash, “cannot” prohibitions always win; otherwise the priority holder’s effect applies first.',
        'ja': '強制効果同士が衝突したら「〜できない」の禁止が最優先、それ以外は優先権保持者の効果を先に適用します。',
    },
    'rule-7-2-1': {
        'ko': '속도는 숫자가 낮을수록 빠릅니다. (예: 속도 6이 속도 8보다 빠름)',
        'en': 'Lower speed numbers are faster (Speed 6 beats Speed 8).',
        'ja': '速度は数字が小さい方が速いです（速度6は速度8より速い）。',
    },
    'rule-7-2-3': {
        'ko': '수비 기술을 내거나 속도 고정 기술이어도, 배틀에 들어가면 양쪽 FP는 무조건 0으로 소모됩니다.',
        'en': 'Even if you play Defense or a fixed-speed card, both players’ FP resets to 0 during battle.',
        'ja': '防御技や速度固定技でも、バトルでは両者のFPは必ず0に消費されます。',
    },
    'rule-7-5-3': {
        'ko': '공격 상쇄는 “위치 일치 + 내 속도가 상대보다 느릴 때”만 발동합니다. 수비 상쇄는 속도 비교 없이 위치만 맞으면 발동합니다.',
        'en': 'Attack Clash requires matching level AND being slower than the opponent. Defense Clash only needs matching level.',
        'ja': '攻撃相殺は「位置一致かつ相手より遅い」時のみ発動します。守備相殺は速度比較なしで位置一致なら発動します。',
    },
    'rule-7-7-2': {
        'ko': '가드 데미지는 상대가 준 피해가 아니라 “내 수비 카드가 나에게 준 피해”로 봅니다.',
        'en': 'Guard damage counts as self-inflicted damage caused by your own Defense card, not damage dealt by the opponent.',
        'ja': 'ガードダメージは相手が与えたものではなく「自分の防御技が自分に与えたダメージ」として扱います。',
    },
    'rule-7-9-3': {
        'ko': '그랩 무효는 배틀 전체 취소가 아닙니다. 이미 처리한 사용 시 효과와 FP는 그대로 두고, 판정 효과와 데미지만 멈춘 뒤 레디를 다시 합니다.',
        'en': 'Grab cancel keeps resolved on-use effects and FP changes; it only stops judgment effects/damage and repeats Ready Phase.',
        'ja': 'グラップ無効は巻き戻しではありません。使用時効果とFP変動は維持し、判定効果・ダメージだけ止めてレディをやり直します。',
    },
    'rule-8-3-1': {
        'ko': '기본 콤보는 2콤보(아무 공격)와 3콤보(2콤보보다 속도 숫자 +1) 두 장을 함께 보여 주어야 이어갈 수 있습니다.',
        'en': 'To continue a basic combo, reveal Combo 2 (any legal attack) and Combo 3 (speed exactly +1) together.',
        'ja': '基本コンボを続けるには、2コンボ（任意）と3コンボ（速度+1）の2枚を同時に提示する必要があります。',
    },
    'rule-8-2-6': {
        'ko': '콤보 타임이 열리면 그 배틀의 캐치는 사라집니다. 콤보가 끝나면 바로 배틀 페이즈가 끝납니다.',
        'en': 'Once Combo Time begins, Catch cannot occur in that battle, and the Battle Phase ends immediately after the combo.',
        'ja': 'コンボタイムに入るとそのバトルのキャッチは消滅し、コンボ終了と同時にバトルフェイズが終わります。',
    },
    'rule-9-1-2': {
        'ko': '내 FP가 양수이고 상대 FP가 0이면, 내 FP 이하의 속도 숫자를 가진 공격으로 자동 히트(캐치)를 넣을 수 있습니다.',
        'en': 'If your FP > 0 and opponent FP = 0, you may Catch with an attack whose speed is ≤ your FP.',
        'ja': '自分FPが正で相手FPが0なら、自分のFP以下の速度の攻撃で自動ヒット（キャッチ）できます。',
    },
    'rule-9-1-3': {
        'ko': '내 FP가 0이고 상대 FP가 음수면, 상대 FP의 절댓값 이하 속도 공격으로 자동 히트(캐치)를 넣을 수 있습니다.',
        'en': 'If your FP = 0 and opponent FP < 0, you may Catch with an attack whose speed is ≤ |opponent FP|.',
        'ja': '自分FPが0で相手FPが負なら、相手FPの絶対値以下の速度の攻撃で自動ヒット（キャッチ）できます。',
    },
    'rule-10-1-2': {
        'ko': '루멘콘덴서에서 “버린다”는 파괴가 아니라 패에서 리스트(앞면)로 옮기는 행동입니다.',
        'en': '“Discard” means moving a card face-up from Hand to List, NOT breaking it.',
        'ja': '「捨てる」は破壊ではなく、手札からリストへ表向きに置くことです。',
    },
    'rule-10-2-1': {
        'ko': '공격·수비 기술이 브레이크되면 바로 사이드 덱에서 공격·수비 1장을 리스트에 보충할 수 있습니다. (특수 기술은 보충 없음)',
        'en': 'Breaking an Attack/Defense lets you refill 1 Attack/Defense from Side Deck to List immediately (not for Special Techniques).',
        'ja': '攻撃・守備技がブレイクされたら即座にサイドデッキからリストへ1枚補充できます（特殊技は補充なし）。',
    },
    'rule-10-3-1': {
        'ko': '특수 기술은 패나 리스트에 갈 수 없습니다. 그리로 이동하려 하면 대신 브레이크 존으로 보냅니다.',
        'en': 'Special Techniques cannot enter Hand or List; attempting to move one there breaks it instead.',
        'ja': '特殊技は手札・リストに置けません。移動しようとすると代わりにブレイクされます。',
    },
    'rule-12-1-1': {
        'ko': '양쪽 수비 레디 + 레디한 수비 효과 미발동 + FP 보정 외 FP·체력 변동 없음이 3번 연속이면 양쪽 배틀 존 카드를 브레이크합니다.',
        'en': '3 consecutive battles of (both Defense + no readied Defense effect + no non-adjustment FP/HP change) break both Battle Zone cards.',
        'ja': '両者防御＋その防御効果不発＋補正外のFP・体力変動なしが3回続くと両者のバトルゾーンをブレイクします。',
    },
    'rule-12-2-1': {
        'ko': '한 처리 단위가 끝날 때 양쪽 체력이 모두 0 이하라면 체력 1000·3턴 제한의 서든 데스를 진행합니다.',
        'en': 'If both players reach 0 HP or less in the same processing unit, play a 3-turn Sudden Death starting at 1000 HP.',
        'ja': '同一の処理単位で両者の体力が0以下になったら、体力1000・3ターン制限のサドンデスを行います。',
    },
}

EXAMPLE_BLOCK_RE = re.compile(
    r'\s*<blockquote>\s*<p>\s*(?:\[!\s*EXAMPLE\]|<span class="v2-rulebook-badge">EXAMPLE</span>)[\s\S]*?</blockquote>',
    re.I,
)


def _find_by_alias_or_title(rules, aliases=(), ko_title=''):
    for alias in aliases:
        for rule in rules:
            if rule.reference_name == alias or alias in (rule.reference_aliases or []):
                return rule
    if ko_title:
        for rule in rules:
            ko = next((t for t in rule.translations.all() if t.language == 'ko'), None)
            if ko and ko.title.strip() == ko_title:
                return rule
    return None


class Command(BaseCommand):
    help = 'DB 룰북의 번호 체계, 최신 디펜스 오버 판정, 오래된 링크, 쉬운 설명을 안전하게 정비합니다.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='DB에 저장하지 않고 변경 예정 항목만 출력합니다.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        changes = []

        with transaction.atomic():
            self._polish_guide(changes)
            self._polish_comprehensive(changes)
            self._polish_tournament(changes)

            for slug in ('guide', 'comprehensive', 'tournament'):
                book = Rulebook.objects.filter(slug=slug).first()
                if not book:
                    continue
                issues = unresolved_rule_references(book)
                if issues:
                    details = ', '.join(f'{i["source"]} -> {i["target"]}' for i in issues[:5])
                    raise CommandError(f'{slug}에 깨진 참조가 있습니다: {details}')

            if dry_run:
                transaction.set_rollback(True)

        for line in changes:
            self.stdout.write(f'- {line}')
        suffix = ' (dry-run, 저장하지 않음)' if dry_run else ''
        self.stdout.write(self.style.SUCCESS(f'총 {len(changes)}건 처리 완료{suffix}'))

    def _set_rule_flags(self, rule, changes, *, show_number=None, number_label=None, show_in_toc=None):
        if rule is None:
            return
        updated_fields = []
        if show_number is not None and rule.show_number != show_number:
            rule.show_number = show_number
            updated_fields.append('show_number')
        if number_label is not None and rule.number_label != number_label:
            rule.number_label = number_label
            updated_fields.append('number_label')
        if show_in_toc is not None and rule.show_in_toc != show_in_toc:
            rule.show_in_toc = show_in_toc
            updated_fields.append('show_in_toc')
        if updated_fields:
            rule.save(update_fields=updated_fields)
            changes.append(f'{rule.rulebook.slug} flag {rule.reference_name}: {updated_fields}')

    def _set_translation_content(self, rule, content_map, changes, label):
        if rule is None:
            return
        for lang, html in content_map.items():
            tr = rule.translations.filter(language=lang).first()
            if tr and tr.content.strip() != html.strip():
                tr.content = html
                tr.save(update_fields=['content'])
                changes.append(f'{rule.rulebook.slug} {label} ({lang}): {rule.reference_name}')

    def _set_plain_summary(self, rule, summary_map, changes):
        if rule is None:
            return
        for lang, summary in summary_map.items():
            tr = rule.translations.filter(language=lang).first()
            if tr and not (tr.plain_summary or '').strip():
                tr.plain_summary = summary
                tr.save(update_fields=['plain_summary'])
                changes.append(f'{rule.rulebook.slug} plain_summary ({lang}): {rule.reference_name}')

    def _polish_guide(self, changes):
        book = Rulebook.objects.filter(slug='guide').first()
        if not book:
            return
        book_changed = False
        if not book.searchable:
            book.searchable = True
            book.save(update_fields=['searchable'])
            changes.append('guide: searchable=True')
            book_changed = True

        rules = list(Rule.objects.filter(rulebook=book).prefetch_related('translations'))
        unnumbered_titles = {
            '루멘콘덴서 처음 플레이 가이드',
            '학습 코스',
            '루멘콘덴서의 특징',
            '격투 게임처럼 끊임없이 오가는 공방',
            '상대 카드의 정보가 공개되어 있다',
            '스타터 덱 구매 즉시 플레이 가능',
            '초급편 — 게임의 기초',
            '중급편 — 게임의 상세 규칙',
            '고급편 — 게임의 심화 규칙',
            '빠른 참조',
            '턴 순서',
            '배틀 순서',
            '자주 헷갈리는 것',
            '관련 문서',
        }
        for rule in rules:
            ko = next((t for t in rule.translations.all() if t.language == 'ko'), None)
            if ko and ko.title.strip() in unnumbered_titles:
                self._set_rule_flags(rule, changes, show_number=False, number_label='')

        defense_over = _find_by_alias_or_title(rules, ko_title='디펜스 오버')
        self._set_translation_content(defense_over, DEFENSE_OVER_GUIDE, changes, '디펜스 오버 동기화')
        self._set_plain_summary(defense_over, COMPREHENSIVE_PLAIN_SUMMARIES['rule-12-1-1'], changes)

        related = _find_by_alias_or_title(rules, ko_title='관련 문서')
        self._set_translation_content(related, GUIDE_RELATED_DOCS, changes, '관련 문서 링크 정비')

        if book_changed or defense_over or related:
            if book.updated_on != date(2026, 12, 26):
                book.updated_on = date(2026, 12, 26)
                book.save(update_fields=['updated_on'])
                changes.append('guide: updated_on=2026-12-26')

    def _polish_comprehensive(self, changes):
        book = Rulebook.objects.filter(slug='comprehensive').first()
        if not book:
            return
        rules = list(Rule.objects.filter(rulebook=book).prefetch_related('translations'))
        unnumbered_titles = {
            '루멘콘덴서 종합 규칙서',
            '이 문서의 사용법',
            '목차',
            '부록 A. 용어집',
            '부록 B. 빠른 참조표',
            '한 턴의 흐름',
            '배틀 처리 순서',
            '카드 조합별 핵심 결과',
            '부록 C. 편집 확인 목록',
            '부록 T. 대회·운영 규정',
            '플로어룰 바로가기',
            '개정 이력',
        }
        for rule in rules:
            ko = next((t for t in rule.translations.all() if t.language == 'ko'), None)
            title = ko.title.strip() if ko else ''
            if title in unnumbered_titles:
                self._set_rule_flags(rule, changes, show_number=False, number_label='')
            elif title == '규칙서를 읽기 전 알아야 할 내용':
                self._set_rule_flags(rule, changes, show_number=True, number_label='0')

        # Hide stale duplicate TOC section from sidebar TOC and refresh its links
        toc_rule = _find_by_alias_or_title(rules, aliases=('rule-of-contents',), ko_title='목차')
        if toc_rule:
            self._set_rule_flags(toc_rule, changes, show_number=False, show_in_toc=False)
            refreshed_rules = list(Rule.objects.filter(rulebook=book).prefetch_related('translations'))
            rows = ordered_rule_tree(refreshed_rules)
            top_links = [
                f'<li>[[{row["rule"].reference_name}|{row["number"]} {(next((t.title for t in row["rule"].translations.all() if t.language == "ko"), row["rule"].reference_name)).strip()}]]</li>'
                if row['number']
                else f'<li>[[{row["rule"].reference_name}|{(next((t.title for t in row["rule"].translations.all() if t.language == "ko"), row["rule"].reference_name)).strip()}]]</li>'
                for row in rows
                if row['depth'] == 0 and row['rule'].show_in_toc and row['rule'].pk != toc_rule.pk
                and (next((t.title for t in row['rule'].translations.all() if t.language == 'ko'), '')).strip() != '루멘콘덴서 종합 규칙서'
            ]
            toc_html = '<ul>\n' + '\n'.join(top_links) + '\n</ul>'
            ko_toc = toc_rule.translations.filter(language='ko').first()
            if ko_toc and ko_toc.content.strip() != toc_html.strip():
                ko_toc.content = toc_html
                ko_toc.save(update_fields=['content'])
                changes.append('comprehensive: 목차 링크 최신화 (ko)')

        # Update usage note about permanent reference keys vs automatic numbering
        usage_rule = _find_by_alias_or_title(rules, aliases=('rule-to-use-this-document',), ko_title='이 문서의 사용법')
        if usage_rule:
            ko_usage = usage_rule.translations.filter(language='ko').first()
            if ko_usage and '규칙 번호는 페이지가 바뀌어도 유지할 수 있도록' in ko_usage.content:
                ko_usage.content = ko_usage.content.replace(
                    '규칙 번호는 페이지가 바뀌어도 유지할 수 있도록 <code>장.절.항</code> 구조로 부여했습니다.',
                    '<code>rule-...</code> 참조 키가 영구 식별자이며, 표시 번호(<code>장.절.항</code>)는 현재 배치에 따라 자동으로 정해집니다.',
                )
                ko_usage.save(update_fields=['content'])
                changes.append('comprehensive: 이 문서의 사용법 문구 정비')

        # Update Defense Over ruling (Q-AUTO-031)
        defense_over = _find_by_alias_or_title(rules, aliases=('rule-12-1-1',))
        self._set_translation_content(defense_over, DEFENSE_OVER_COMPREHENSIVE, changes, '디펜스 오버 동기화')
        if defense_over:
            for lang, new_title in DEFENSE_OVER_TITLE.items():
                tr = defense_over.translations.filter(language=lang).first()
                if tr and tr.title != new_title:
                    tr.title = new_title
                    tr.save(update_fields=['title'])
                    changes.append(f'comprehensive 디펜스 오버 제목 동기화 ({lang}): {defense_over.reference_name}')

        # Move misplaced FP example out of fixed-speed conflict rule (7.2.9) into FP application rule (7.2.2)
        rule_729 = _find_by_alias_or_title(rules, aliases=('rule-7-2-9',))
        rule_722 = _find_by_alias_or_title(rules, aliases=('rule-7-2-2',))
        if rule_729 and rule_722:
            for lang in ('ko', 'en', 'ja'):
                tr_src = rule_729.translations.filter(language=lang).first()
                tr_dst = rule_722.translations.filter(language=lang).first()
                if not tr_src or not tr_dst:
                    continue
                match = EXAMPLE_BLOCK_RE.search(tr_src.content)
                if match and any(marker in match.group(0) for marker in ('속도 8', 'Speed 8', 'speed 8', '速度8', '速度 8')):
                    example_html = match.group(0).strip()
                    tr_src.content = EXAMPLE_BLOCK_RE.sub('', tr_src.content).strip()
                    tr_src.save(update_fields=['content'])
                    if example_html not in tr_dst.content:
                        tr_dst.content = f'{tr_dst.content.strip()}\n{example_html}'
                        tr_dst.save(update_fields=['content'])
                    changes.append(f'comprehensive: 속도·FP 예시 재배치 ({lang}) 7.2.9 -> 7.2.2')

        # Add plain-language summaries where missing
        for alias, summary_map in COMPREHENSIVE_PLAIN_SUMMARIES.items():
            target = _find_by_alias_or_title(rules, aliases=(alias,))
            self._set_plain_summary(target, summary_map, changes)

        if book.updated_on != date(2026, 12, 26):
            book.updated_on = date(2026, 12, 26)
            book.save(update_fields=['updated_on'])
            changes.append('comprehensive: updated_on=2026-12-26')

    def _polish_tournament(self, changes):
        book = Rulebook.objects.filter(slug='tournament').first()
        if not book:
            return
        rules = list(Rule.objects.filter(rulebook=book).select_related('parent').prefetch_related('translations', 'parent__translations'))
        unnumbered_titles = {
            '루멘콘덴서 플로어룰',
            '플로어룰이란',
            '빠른 참조',
            '플레이 중 주요 시간',
            '패널티 누적',
            '목차',
            '개정 이력',
        }
        for rule in rules:
            ko = next((t for t in rule.translations.all() if t.language == 'ko'), None)
            title = ko.title.strip() if ko else ''
            parent_ko = next((t for t in rule.parent.translations.all() if t.language == 'ko'), None) if rule.parent else None
            parent_title = parent_ko.title.strip() if parent_ko else ''
            if title in unnumbered_titles or (title == '기본 경기 시간' and parent_title == '빠른 참조'):
                self._set_rule_flags(rule, changes, show_number=False, number_label='')
            if title == '목차':
                self._set_rule_flags(rule, changes, show_in_toc=False)
