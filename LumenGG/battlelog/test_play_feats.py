"""캐릭터 도전의 게임 기록(battlelog.play_feats)."""

from django.test import TestCase

from battlelog.play_feats import (
    CALLING_CARDS, ENDLESS_BALLARE, FEATS, LIGHT_LUMEN, NABI, NEW_SINGLE, NIGHT_OF_EXECUTION, OVERWHELMING_RELEASE, SPIDER,
    STORMBRINGER, character_feats, play_marks,
)
from battlelog.play_highlights import game_highlights
from card.models import Card, Character
from common.achievements import ACHIEVEMENTS


def card(instance, code='', character=2, type='공격', **fields):
    return {'instance_id': instance, 'code': code, 'character_id': character, 'type': type, **fields}


def view(character, *events, turn=1, hp=(5000, 5000), **zones):
    """p1이 본 장면. ``zones``는 내(p1) 존, ``foe_battle``은 상대 배틀 존."""
    foe = {'battle': zones.pop('foe_battle', [])}
    return {'p1': {
        'state': {'turn': turn, 'players': {
            'p1': {'character': {'id': character}, 'hp': hp[0], 'zones': zones},
            'p2': {'character': {'id': 1}, 'hp': hp[1], 'zones': foe},
        }},
        'events': [{'type': kind, 'actor': actor, 'payload': payload} for kind, actor, payload in events],
    }}


def turn(number, phase='lumen'):
    return 'phase_started', 'system', {'phase': phase, 'turn': number}


def move(instance, code, origin, target, side='p1'):
    return 'card_moved', side, {
        'card_instance_id': instance, 'card_code': code, 'from_player': side, 'from_zone': origin, 'to_player': side, 'to_zone': target,
    }


def damage(target='p2', amount=100, actor='p1'):
    return 'damage_dealt', actor, {'target': target, 'amount': amount}


def judged(code='', result='hit', card_type='공격', speed=(8, 7), foe='p2-card-1', foe_result='none', foe_id=None, foe_type='공격'):
    return 'battle_judged', 'system', {
        'result': {'p1': result, 'p2': foe_result}, 'speed': {'p1': speed[0], 'p2': speed[1]},
        'cards': {'p1': {'card_code': code, 'card_type': card_type}, 'p2': {'card_instance_id': foe, 'card_type': foe_type, 'card_id': foe_id}},
    }


def state(kind, key, side='p1', **payload):
    return kind, side, {'state': key, **payload}


class FeatTests(TestCase):
    def feat(self, character, *frames, winner='p1'):
        """그 캐릭터의 기록 값. 다른 key는 남지 않는다."""
        found = character_feats(frames, 'p1', winner)
        self.assertLessEqual(set(found), {FEATS[character][0]})
        return found.get(FEATS[character][0], 0)

    def test_every_challenge_has_an_achievement_and_a_counter(self):
        self.assertEqual(sorted(key for key, _ in FEATS.values()), sorted(item.key for item in ACHIEVEMENTS.values() if item.feat))
        self.assertEqual(ACHIEVEMENTS['calling_cards'].tiers[0].goal, len(CALLING_CARDS))

    def test_over_max_sees_a_peak_that_is_gone_when_the_frame_ends(self):
        # 리커버리에 두 장이 올라가 10장이 된 직후 루멘 페이즈에 모두 리스트로 간다. 한 장면에서 일어난다.
        mine = [card(f'p1-card-{n}') for n in range(10)]
        others = [card('p1-card-20', character=1), card('p1-card-21', type='토큰')]
        start = view(2, lumen=mine[:8] + others, hand=mine[8:])
        over = view(
            2, move('p1-card-8', '', 'hand', 'lumen'), move('p1-card-9', '', 'hand', 'lumen'), turn(2),
            *(move(item['instance_id'], '', 'lumen', 'list') for item in mine), list=mine,
        )
        self.assertEqual(self.feat(2, start), 8)
        self.assertEqual(self.feat(2, start, over), 10)

    def test_battle_judgment_of_one_technique(self):
        for character, code in ((3, STORMBRINGER), (8, OVERWHELMING_RELEASE)):
            for result, expected in (('hit', 1), ('counter', 1), ('guarded', 0), ('countered', 0), ('clash', 0)):
                self.assertEqual(self.feat(character, view(character, judged(code, result))), expected, (code, result))
            self.assertEqual(self.feat(character, view(character, judged('OTHER', 'hit'))), 0)
            # 콤보로 쓴 것은 배틀 판정이 아니다.
            self.assertEqual(self.feat(character, view(character, move('p1-card-1', code, 'hand', 'battle'), damage())), 0)

    def test_down_stance_counts_each_direction_within_a_turn(self):
        gain, lose = state('state_gained', 'down_stance'), state('state_lost', 'down_stance')
        self.assertEqual(self.feat(4, view(4, gain, lose, gain, lose, gain)), 3)
        self.assertEqual(self.feat(4, view(4, lose, gain, lose, gain, lose)), 3)
        self.assertEqual(self.feat(4, view(4, gain, lose, gain, turn(2), lose, gain)), 2)
        self.assertEqual(self.feat(4, view(4, gain, state('state_gained', 'down_stance', reapplied=True), state('state_gained', 'down_stance', side='p2'))), 1)

    def test_calling_cards_are_collected_by_kind(self):
        frames = [
            view(5, lumen=[card('a', 'ST4-SS1', 5, '특수')]),
            view(5, move('b', 'ST4-SS2', 'side', 'lumen'), move('b', 'ST4-SS2', 'lumen', 'side'), move('c', 'ST4-005', 'hand', 'lumen')),
        ]
        self.assertEqual(self.feat(5, *frames), ['ST4-SS1', 'ST4-SS2'])

    def test_night_of_execution_needs_the_highest_hp_and_a_win_that_turn(self):
        def use(hp, *after, winner='p1'):
            opened = view(6, hp=(3000, hp))
            return self.feat(6, opened, view(6, move('x', NIGHT_OF_EXECUTION, 'ultimate', 'break'), *after, hp=(3000, 0)), winner=winner)

        self.assertEqual(use(2500), 1)
        self.assertEqual(use(2400), 0)
        self.assertEqual(use(2500, winner='p2'), 0)
        self.assertEqual(self.feat(
            6, view(6, hp=(3000, 2500)), view(6, move('x', NIGHT_OF_EXECUTION, 'ultimate', 'break'), hp=(3000, 1500)), view(6, turn(2), turn=2),
        ), 0)

    def test_endless_show_counts_battles_joined_by_endless_ballare(self):
        use, reveal = move('e', ENDLESS_BALLARE, 'hand', 'battle'), ('battle_revealed', 'system', {})
        again = ('phase_restarted', 'system', {'phase': 'ready', 'turn': 1})
        self.assertEqual(self.feat(7, view(7, *([use, reveal, again] * 4), use, reveal)), 5)
        # 다시 진행한 레디 페이즈에서 배틀을 하기 전이면 아직 네 번이다.
        self.assertEqual(self.feat(7, view(7, *([use, reveal, again] * 4))), 4)
        self.assertEqual(self.feat(7, view(7, use, reveal, again, reveal, again, reveal)), 2)
        self.assertEqual(self.feat(7, view(7, use, reveal, turn(2), use, reveal)), 0)

    def test_light_lumen_must_be_in_play_while_recovering(self):
        heal = ('hp_changed', 'p1', {'before': 2800, 'after': 3000, 'amount': 200})
        light = card('l', LIGHT_LUMEN, 9, '특수')
        self.assertEqual(self.feat(9, view(9, lumen=[light], hp=(900, 5000)), view(9, heal, lumen=[light], hp=(2700, 5000))), 3000)
        self.assertEqual(self.feat(9, view(9, side=[light]), view(9, heal, side=[light])), 0)

    def test_blackout_counts_positions_that_reve_clashed(self):
        def clash(position, instance, **options):
            return view(
                10, judged(result='clash', foe_result='clash', foe=instance, **options), foe_battle=[card(instance, pos=position)],
            )

        high, mid, low = clash('상단', 'h'), clash('중단', 'm', card_type='수비', speed=(1, 7)), clash('하단', 'l')
        self.assertEqual(self.feat(10, high, mid, low), 3)
        self.assertEqual(self.feat(10, high, high, mid), 2)
        # 더 빠른 쪽과, 상대 수비에 막힌 공격은 상쇄당한 쪽이다.
        self.assertEqual(self.feat(10, clash('상단', 'h', speed=(6, 7))), 0)
        self.assertEqual(self.feat(10, clash('상단', 'h', speed=(7, 1), foe_type='수비')), 0)

    def test_blackout_reads_the_card_when_it_never_stayed_face_up(self):
        character = Character.objects.create(name='상대', description='', datas={})
        hidden = Card.objects.create(name='숨은 기술', code='T-1', pos='중단', type='공격', character=character)
        self.assertEqual(self.feat(10, view(10, judged(result='clash', foe_result='clash', foe_id=hidden.id))), 1)

    def test_furnace_keeps_the_peak(self):
        def ember(count, side='p1'):
            return 'counter_changed', side, {'counter': 'ember', 'count': count}

        self.assertEqual(self.feat(11, view(11, ember(29), ember(30), ember(26), ember(40, 'p2'))), 30)

    def test_russian_roulette_counts_one_use(self):
        def guess(correct, use='n', code=NABI, side='p1'):
            return 'card_guess_resolved', side, {
                'controller': side, 'correct': correct, 'source_card_instance_id': use, 'source_card': {'code': code},
            }

        self.assertEqual(self.feat(12, view(12, *[guess(True)] * 6)), 6)
        self.assertEqual(self.feat(12, view(12, *[guess(True)] * 5, guess(False))), 5)
        self.assertEqual(self.feat(12, view(12, *[guess(True)] * 3, turn(2), *[guess(True)] * 3)), 3)
        self.assertEqual(self.feat(12, view(12, guess(True, code='CB02-AT-041'), guess(True, side='p2'))), 0)

    def test_spawning_pool_follows_created_and_deleted_tokens(self):
        made = [move(f't{n}', SPIDER, 'side', 'lumen') for n in range(30)]
        self.assertEqual(self.feat(13, view(13, *made, ('token_deleted', 'p1', {'card_instance_id': 't0', 'zone': 'lumen'}))), 30)
        gone = ('token_vanished', 'p1', {'card_instance_id': 't0', 'zone': 'break'})
        self.assertEqual(self.feat(13, view(13, *made[:29], gone, made[29])), 29)

    def test_ignored_damage_scaling(self):
        def use(**payload):
            return 'combo_card_used', 'p1', {'card_instance_id': 'c', 'damage': 400, **payload}

        start = ('combo_started', 'p1', {})
        self.assertEqual(self.feat(14, view(14, start, use(penalty_ignored=True), use(penalty_ignored=False), use(penalty_ignored=True))), 2)
        # 예전 기록: 특성대로 3콤보까지 무시한 것으로 본다.
        self.assertEqual(self.feat(14, view(14, start, use(), use(), use(), start, use())), 3)
        self.assertEqual(self.feat(14, view(14, ('combo_card_used', 'p2', {'penalty_ignored': True}))), 0)

    def test_dragon_balls_count_printed_marks_without_neutral(self):
        broken = [card(str(n), character=n) for n in (1, 2, 2, 3)] + [card('t', character=9, type='토큰'), card('o', character=15, original_character_id=4)]
        self.assertEqual(self.feat(15, view(15, **{'break': broken})), 3)

    def test_oni_flash_counts_hits_of_a_turn(self):
        self.assertEqual(self.feat(16, view(16, *[damage()] * 6, turn(2), *[damage()] * 2)), 6)
        self.assertEqual(self.feat(16, view(16, *[damage()] * 3, turn(2), *[damage()] * 3)), 3)
        # 상대가 스스로 받은 데미지, 내가 받은 데미지, 보호막이 모두 막은 데미지는 세지 않는다.
        self.assertEqual(self.feat(16, view(16, damage(), damage(actor='p2'), damage('p1', actor='p2'), damage(amount=0))), 1)

    def test_missiles_count_from_the_hit_that_opened_the_combo(self):
        reveal, start, end = ('battle_revealed', 'system', {}), ('combo_started', 'p1', {}), ('combo_ended', 'p1', {})
        self.assertEqual(self.feat(17, view(17, reveal, damage(), start, *[damage()] * 14, end, damage())), 15)
        self.assertEqual(self.feat(17, view(17, reveal, damage(), start, *[damage()] * 9, end, damage(), start, *[damage()] * 5)), 10)
        self.assertEqual(self.feat(17, view(17, reveal, *[damage()] * 15)), 0)

    def test_album_sells_out_only_with_a_win(self):
        def singles(count):
            return view(19, **{'break': [card(str(n), NEW_SINGLE, 19, '토큰') for n in range(count)]})

        self.assertEqual(self.feat(19, singles(10)), 1)
        self.assertEqual(self.feat(19, singles(9)), 0)
        self.assertEqual(self.feat(19, singles(10), winner='p2'), 0)

    def test_high_tension_must_come_back_every_turn(self):
        gain = state('state_gained', 'high_tension')

        def turns(*numbers):
            return view(20, *(event for number in numbers for event in (turn(number), gain)))

        self.assertEqual(self.feat(20, turns(*range(2, 12))), 10)
        self.assertEqual(self.feat(20, turns(1, 2, 3, 5, 6)), 3)

    def test_frost_must_not_end_in_between(self):
        gain, lose = state('state_gained', 'frost', 'p2'), state('state_lost', 'frost', 'p2')
        self.assertEqual(self.feat(24, view(24, gain, turn(2), turn(3), turn(4), turn(5))), 5)
        self.assertEqual(self.feat(24, view(24, gain, turn(2), lose, turn(3), gain, turn(4))), 2)
        self.assertEqual(self.feat(24, view(24, state('state_gained', 'frost'), turn(2))), 0)

    def test_full_frame_catch_needs_thirteen_fp_and_a_speed_thirteen_card(self):
        def catch(fp, frame, source='catch_declared', side='p1'):
            technique = card(f'{side}-card-1', frame=frame)
            zones = {'hand': [technique]} if side == 'p1' else {'foe_battle': [technique]}
            _, _, payload = move(technique['instance_id'], '', 'hand', 'battle', side)
            return play_marks([view(2, **zones), view(
                2, ('fp_changed', side, {'before': fp, 'after': 0, 'source': source}), ('card_moved', side, {**payload, 'reason': 'catch'}),
            )], 'p1').get('full_frame', 0)

        self.assertEqual(catch(13, 13), 1)
        self.assertEqual([catch(12, 13), catch(14, 13), catch(13, 12), catch(13, None), catch(13, 13, 'effect'), catch(13, 13, side='p2')], [0] * 6)

    def test_mind_control_needs_every_guess_right_and_a_win(self):
        def guess(correct, side='p1'):
            return 'card_guess_resolved', side, {'controller': side, 'correct': correct}

        def marks(*events, character=12, winner='p1'):
            return play_marks([view(character, *events)], 'p1', winner).get('mind_control', 0)

        self.assertEqual(marks(guess(True), guess(True), guess(False, 'p2')), 1)
        self.assertEqual([marks(), marks(guess(True), guess(False)), marks(guess(True), winner='p2'), marks(guess(True), character=13)], [0] * 4)

    def test_scene_stealer_counts_combos_that_were_played(self):
        def start(instance, special=True, side='p1'):
            return 'combo_started', side, {'source_card_instance_id': instance, 'special': special}

        use, end = ('combo_card_used', 'p1', {}), ('combo_ended', 'p1', {})
        zones = {'hand': [card('n', 'UNC-AT-036', 7, '수비'), card('c', 'ST6-010', 7, '수비'), card('x', 'OTHER', 7)]}

        def scenes(*events):
            return play_marks([view(7, *events, **zones)], 'p1').get('scenes', 0)

        self.assertEqual(scenes(start('n'), use, use, use, end, start('c'), use, use, end), 2)
        self.assertEqual([scenes(start('n'), end, use), scenes(start('x'), use), scenes(start('n', False), use), scenes(start('n', side='p2'), use)], [0] * 4)

    def test_totals_of_a_game(self):
        heal = 'hp_changed', 'p1', {'before': 3000, 'after': 3400, 'amount': 400, 'source': 'effect'}
        shield = 'shield_absorbed', 'p1', {'amount': 300}
        facts = game_highlights([view(2, damage(), damage(actor='p2', amount=50), heal, heal, shield, shield, damage('p1', 70, 'p2'))])
        self.assertEqual({key: facts['p1'].get(key) for key in ('dealt', 'healed', 'blocked', 'taken')}, {'dealt': 100, 'healed': 800, 'blocked': 600, 'taken': 70})
        self.assertEqual((facts['p2']['dealt'], facts['p2']['taken']), (70, 150))
        self.assertNotIn('healed', facts['p2'])

    def test_highlights_keep_only_what_the_seat_saw(self):
        frames = [view(16, damage())]
        self.assertEqual(game_highlights(frames, 'p1')['p1']['feats'], {'oni_flash_spam': 1})
        self.assertNotIn('feats', game_highlights(frames, 'p1')['p2'])
        self.assertEqual(character_feats([view(1, damage())], 'p1'), {})
