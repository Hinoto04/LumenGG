"""만료된 세션의 백업·삭제·복원(session_archive.py)과, 세션 문서를 읽지 않는 목록 조회."""

import hashlib
import shutil
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from tournament.models import Tournament, TournamentMatch, TournamentParticipant, TournamentRound

from . import session_archive
from .models import AutomaticIssueReport, LumenSimulatorSession, SimulatorGameRecord, SimulatorReplayFrame
from .play_active import active_games
from .play_watch import live_count
from .simulator_services import delete_simulator_sessions

DOCUMENT_COLUMN = '"battlelog_lumensimulatorsession"."document"'


def make_session(name, *, expired_hours=100, document=None, **fields):
    """``expired_hours``시간 전에 만료된 세션(음수면 아직 살아 있다)."""
    then = timezone.now() - timedelta(hours=expired_hours)
    session = LumenSimulatorSession.objects.create(
        view_token=f'{name}-view', player1_token=f'{name}-p1', player2_token=f'{name}-p2', player1_name=name,
        mode='automatic', expires_at=then,
        document=document if document is not None else {'state': {'turn': 3, 'name': f'{name} "한글"\n줄바꿈'}, 'events': [1, 2]},
        **fields,
    )
    LumenSimulatorSession.objects.filter(id=session.id).update(updated_at=then)
    session.refresh_from_db()
    return session


class FakeRemote:
    """rclone 대신 폴더에 복사하는 원격 저장소."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.fail_upload = False
        self.corrupt = False
        self.after_upload = None

    def path(self, target):
        return self.folder / target.replace(':', '/')

    def __call__(self, command, *args):
        if command == 'copyto':
            if self.fail_upload:
                raise session_archive.ArchiveError('rclone copyto 실패: 끊김')
            target = self.path(args[1])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(args[0], target)
            if self.corrupt:
                target.write_bytes(target.read_bytes()[:-1])
            if self.after_upload:
                self.after_upload()
            return ''
        if command == 'md5sum':
            return f'{hashlib.md5(self.path(args[0]).read_bytes()).hexdigest()}  file\n'
        raise AssertionError(command)

    def files(self):
        return sorted(self.folder.rglob('*.xz'))


class SessionArchiveTests(TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.remote = FakeRemote(folder)
        patcher = patch.object(session_archive, '_rclone', self.remote)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_archive(self, *args):
        out = StringIO()
        call_command('archive_simulator_sessions', '--remote', 'gdrive:lumen', *args, stdout=out)
        return out.getvalue()

    def names(self):
        return set(LumenSimulatorSession.objects.values_list('player1_name', flat=True))

    def test_default_run_only_counts(self):
        make_session('old')
        self.assertIn('백업할 세션: 1', self.run_archive())
        self.assertEqual((self.names(), self.remote.files()), ({'old'}, []))

    def test_only_long_expired_sessions_are_backed_up_and_deleted(self):
        old = [make_session(f'old{index}') for index in range(3)]
        make_session('playing', expired_hours=-1)
        make_session('yesterday', expired_hours=24)
        self.run_archive('--apply', '--batch', '2')
        self.assertEqual(self.names(), {'playing', 'yesterday'})
        rows = [row for path in self.remote.files() for row in session_archive.read_archive(path)]
        self.assertEqual(len(self.remote.files()), 2)
        self.assertEqual([row['id'] for row in rows], [session.id for session in old])
        self.assertEqual([row['document'] for row in rows], [session.document for session in old])
        self.assertEqual(rows[0]['player1_token'], old[0].player1_token)

    def test_keep_backs_up_without_deleting(self):
        make_session('old')
        self.run_archive('--apply', '--keep')
        self.assertEqual((self.names(), len(self.remote.files())), ({'old'}, 1))

    def test_nothing_is_deleted_unless_the_upload_is_confirmed(self):
        make_session('old')
        for problem in ('fail_upload', 'corrupt'):
            with self.subTest(problem), patch.object(self.remote, problem, True):
                with self.assertRaises(CommandError):
                    self.run_archive('--apply')
                self.assertEqual(self.names(), {'old'})
        with patch.object(session_archive, 'verify_archive', side_effect=session_archive.ArchiveError('깨짐')):
            with self.assertRaises(CommandError):
                self.run_archive('--apply')
        self.assertEqual(self.names(), {'old'})
        self.run_archive('--apply')  # 다시 돌리면 이어서 한다
        self.assertEqual(self.names(), set())

    def test_a_missing_remote_or_rclone_stops_before_deleting(self):
        make_session('old')
        with self.assertRaises(CommandError):
            call_command('archive_simulator_sessions', '--remote', '', '--apply', stdout=StringIO())
        self.assertEqual(self.names(), {'old'})

    def test_verify_rejects_a_damaged_or_different_file(self):
        ids = [make_session('a').id, make_session('b').id]
        path = Path(self.remote.folder) / 'file.jsonl.xz'
        written, sha256 = session_archive.write_archive(path, ids)
        session_archive.verify_archive(path, written, sha256)
        with self.assertRaises(session_archive.ArchiveError):
            session_archive.verify_archive(path, written[:1], sha256)
        with self.assertRaises(session_archive.ArchiveError):
            session_archive.verify_archive(path, written, '0' * 64)
        path.write_bytes(path.read_bytes()[:-20])
        with self.assertRaises(session_archive.ArchiveError):
            session_archive.verify_archive(path, written, sha256)

    def test_a_session_that_moved_after_the_backup_is_kept(self):
        resumed = make_session('resumed')
        make_session('old')
        self.remote.after_upload = lambda: LumenSimulatorSession.objects.get(id=resumed.id).save()
        self.run_archive('--apply')
        self.assertEqual(self.names(), {'resumed'})

    def test_sessions_still_in_use_are_kept(self):
        report = make_session('open-report')
        AutomaticIssueReport.objects.create(session=report)
        # 세션이 없는 미해결 제보가 있어도 다른 세션은 정상으로 고른다.
        AutomaticIssueReport.objects.create(session=None)
        solved = make_session('solved-report')
        AutomaticIssueReport.objects.create(session=solved, status='resolved')
        user = User.objects.create_user('player')
        for status in ('running', 'finished'):
            tournament = Tournament.objects.create(name=status, status=status, organizer=user)
            player = TournamentParticipant.objects.create(tournament=tournament, user=user)
            TournamentMatch.objects.create(
                round=TournamentRound.objects.create(tournament=tournament, number=1), table_no=1, player1=player,
                simulator_session=make_session(f'tournament-{status}'),
            )
        self.run_archive('--apply')
        self.assertEqual(self.names(), {'open-report', 'tournament-running'})

    def test_records_survive_and_unfinished_ones_are_closed(self):
        session = make_session('old')
        record = SimulatorGameRecord.objects.create(token='record', session=session)
        SimulatorReplayFrame.objects.create(record=record, index=0, data={'p1': {'state': {'turn': 4}}})
        self.assertIn('닫은 전적: 1', self.run_archive('--apply'))
        record.refresh_from_db()
        self.assertEqual((record.session_id, record.status, record.turns), (None, 'abandoned', 4))
        self.assertTrue(record.replay)
        self.assertFalse(SimulatorReplayFrame.objects.exists())

    def test_restore_brings_back_the_same_session_and_its_links(self):
        session = make_session('old', version=7, automation_failure={'code': 'x'})
        record = SimulatorGameRecord.objects.create(token='record', session=session, status='finished')
        report = AutomaticIssueReport.objects.create(session=session, status='resolved')
        before = LumenSimulatorSession.objects.filter(id=session.id).values().get()
        self.run_archive('--apply')
        self.assertFalse(LumenSimulatorSession.objects.exists())

        path = str(self.remote.files()[0])
        listing = StringIO()
        call_command('restore_simulator_session', path, stdout=listing)
        self.assertIn(f'{session.id} ', listing.getvalue())
        self.assertFalse(LumenSimulatorSession.objects.exists())

        call_command('restore_simulator_session', path, '--id', str(session.id), stdout=StringIO())
        self.assertEqual(LumenSimulatorSession.objects.filter(id=session.id).values().get(), before)
        record.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual((record.session_id, report.session_id), (session.id, session.id))
        with self.assertRaises(CommandError):
            call_command('restore_simulator_session', path, '--id', str(session.id), stdout=StringIO())

    def test_deleting_never_reads_documents(self):
        ids = [make_session(f's{index}').id for index in range(3)]
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(delete_simulator_sessions(ids, batch=2), 3)
        self.assertFalse([q['sql'] for q in queries if DOCUMENT_COLUMN in q['sql']])


class SessionListQueryTests(TestCase):
    """문서 열이 든 조회는 번호로 고른 줄만 읽어야 한다(만료된 세션이 쌓여도 느려지지 않게)."""

    def setUp(self):
        self.user = User.objects.create_user('player')
        self.other = User.objects.create_user('other')
        document = {'seat_users': {'p1': self.user.id}, 'preparation': {'status': 'playing'}, 'state': {'turn': 1}}
        self.live = make_session('live', expired_hours=-1, document=document)
        LumenSimulatorSession.objects.filter(id=self.live.id).update(updated_at=timezone.now())
        self.old = make_session('old', document=document)
        for session in (self.live, self.old):
            SimulatorGameRecord.objects.create(token=session.player1_name, session=session, player1_user=self.user)

    def documents_read(self, queries):
        return [q['sql'] for q in queries if DOCUMENT_COLUMN in q['sql']]

    def test_active_games_reads_only_live_sessions(self):
        with CaptureQueriesContext(connection) as queries:
            games = active_games(self.user)
        self.assertEqual([game['view_token'] for game in games], ['live-view'])
        read = self.documents_read(queries)
        self.assertEqual(len(read), 1)
        self.assertIn(f'"id" IN ({self.live.id})', read[0])
        self.assertEqual(active_games(self.other), [])

    def test_live_count_reads_no_document(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(live_count(self.other), 1)
        self.assertEqual(self.documents_read(queries), [])
        self.assertEqual(live_count(self.user), 0)
