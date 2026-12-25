"""만료된 대전 세션을 압축해 원격 저장소에 백업하고, 백업이 확인된 것만 DB에서 지운다(docs/SESSION_ARCHIVE.md).

세션 문서는 한 줄에 1MB가 넘어 쌓이면 DB와 디스크를 채운다. 순서는 늘 이렇다.

1. 세션을 한 줄에 하나씩 JSON으로 적은 xz 파일을 만든다(문서는 DB에 있는 글자 그대로).
2. 파일을 다시 풀어 모든 줄이 온전한지 본다.
3. rclone으로 올리고, 원격 저장소가 계산한 MD5가 이 파일과 같은지 본다.
4. 그동안 바뀌지 않은 세션만 지운다.

앞 단계가 하나라도 실패하면 ``ArchiveError``를 내고 아무것도 지우지 않는다.
"""

import hashlib
import json
import lzma
import subprocess
from collections import defaultdict
from datetime import datetime

from django.db import transaction
from django.db.models import TextField
from django.db.models.expressions import RawSQL

from .models import AutomaticIssueReport, LumenSimulatorSession, SimulatorGameRecord

# 문서끼리 카드 정보가 되풀이된다. 3은 사전이 4MB라 앞 세션의 내용을 다시 쓰면서도 느린 서버에서 버틸 만하다.
XZ_PRESET = 3
DELETE_BATCH = 50
RCLONE_TIMEOUT_SECONDS = 1800


class ArchiveError(RuntimeError):
    """백업을 확인하지 못했을 때. 세션은 지우지 않은 상태다."""


def archivable_ids(cutoff):
    """``cutoff`` 전에 만료되고 그 뒤로 움직이지 않은 세션 번호.

    미해결 제보가 가리키는 세션과 끝나지 않은 대회의 세션은 아직 쓰이므로 남긴다.
    """
    from tournament.models import TournamentMatch

    reported = AutomaticIssueReport.objects.filter(
        status=AutomaticIssueReport.STATUS_OPEN, session__isnull=False,
    ).values('session_id')
    in_tournament = TournamentMatch.objects.filter(
        simulator_session__isnull=False,
    ).exclude(round__tournament__status='finished').values('simulator_session_id')
    return list(
        LumenSimulatorSession.objects.filter(expires_at__lte=cutoff, updated_at__lte=cutoff)
        .exclude(id__in=reported).exclude(id__in=in_tournament)
        .order_by('id').values_list('id', flat=True)
    )


def _plain(value):
    # DjangoJSONEncoder는 시각을 밀리초까지만 적어, 되살린 세션이 원본과 달라진다.
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f'{type(value).__name__}은(는) 백업할 수 없는 값입니다.')


def _links(ids):
    """지우면 끊어지는 연결. 되살릴 때 다시 잇는다."""
    from tournament.models import TournamentMatch

    links = defaultdict(dict)
    for name, rows in (
        ('game_records', SimulatorGameRecord.objects.filter(session_id__in=ids).order_by('id').values_list('session_id', 'id')),
        ('issue_reports', AutomaticIssueReport.objects.filter(session_id__in=ids).order_by('id').values_list('session_id', 'id')),
        ('tournament_matches', TournamentMatch.objects.filter(simulator_session_id__in=ids).order_by('id').values_list('simulator_session_id', 'id')),
    ):
        for session_id, linked_id in rows:
            links[session_id].setdefault(name, []).append(linked_id)
    return links


def write_archive(path, ids):
    """세션들을 ``path``에 적는다. ``(적은 세션 [(id, version, updated_at)], 압축 전 SHA-256)``을 돌려준다."""
    fields = [field.attname for field in LumenSimulatorSession._meta.concrete_fields if field.attname != 'document']
    # JSONField로 읽으면 풀었다가 다시 적게 된다. DB의 글자를 그대로 옮긴다.
    raw_document = RawSQL(f'{LumenSimulatorSession._meta.db_table}.document', (), output_field=TextField())
    links = _links(ids)
    written = []
    digest = hashlib.sha256()
    with lzma.open(path, 'wb', preset=XZ_PRESET) as stream:
        for session_id in ids:
            row = (
                LumenSimulatorSession.objects.filter(id=session_id)
                .annotate(raw_document=raw_document).values(*fields, 'raw_document').first()
            )
            if row is None:
                continue
            document = row.pop('raw_document')
            if isinstance(document, bytes):
                document = document.decode()
            head = json.dumps({**row, 'links': links.get(session_id, {})}, default=_plain, ensure_ascii=False)
            # 올바른 JSON의 줄바꿈은 글자 사이 공백뿐이라 빈칸으로 바꿔도 내용은 같다.
            document = (document or '{}').replace('\r', ' ').replace('\n', ' ')
            line = f'{head[:-1]}, "document": {document}}}\n'.encode()
            stream.write(line)
            digest.update(line)
            written.append((row['id'], row['version'], row['updated_at']))
    return written, digest.hexdigest()


def read_archive(path):
    """백업 파일의 세션을 하나씩 돌려준다."""
    with lzma.open(path, 'rb') as stream:
        for line in stream:
            yield json.loads(line)


def verify_archive(path, written, sha256):
    """파일을 처음부터 다시 풀어, 적은 내용이 모두 그대로 들어 있는지 본다."""
    digest = hashlib.sha256()
    ids = []
    try:
        with lzma.open(path, 'rb') as stream:
            for line in stream:
                digest.update(line)
                row = json.loads(line)
                if not isinstance(row['document'], dict):
                    raise ArchiveError(f"세션 {row['id']}의 문서가 온전하지 않습니다.")
                ids.append(row['id'])
    except (lzma.LZMAError, EOFError, OSError, ValueError, KeyError) as exc:
        raise ArchiveError(f'백업 파일을 다시 읽지 못했습니다: {exc}') from exc
    if ids != [row[0] for row in written] or digest.hexdigest() != sha256:
        raise ArchiveError('백업 파일의 내용이 DB에서 읽은 것과 다릅니다.')


def _rclone(*args):
    """rclone을 실행해 표준 출력을 돌려준다."""
    try:
        result = subprocess.run(
            ['rclone', *args], capture_output=True, text=True, encoding='utf-8', timeout=RCLONE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ArchiveError(f'rclone을 실행하지 못했습니다: {exc}') from exc
    if result.returncode:
        raise ArchiveError(f'rclone {args[0]} 실패: {result.stderr.strip()[-500:]}')
    return result.stdout


def upload(path, target):
    """``target``(예: ``gdrive:LumenGG/sessions/파일``)에 올리고 원격의 MD5가 같은지 본다."""
    with open(path, 'rb') as stream:
        local = hashlib.file_digest(stream, 'md5').hexdigest()
    _rclone('copyto', str(path), target)
    remote = (_rclone('md5sum', target).split() or [''])[0].lower()
    if remote != local:
        raise ArchiveError(f'올린 파일이 원본과 다릅니다({target}: {remote or "해시 없음"}, 원본 {local}).')


def delete_archived(written):
    """백업한 뒤 바뀌지 않은 세션만 지운다. 지운 수를 돌려준다."""
    from .simulator_services import delete_simulator_sessions

    deleted = 0
    for start in range(0, len(written), DELETE_BATCH):
        expected = {row[0]: row[1:] for row in written[start:start + DELETE_BATCH]}
        with transaction.atomic():
            current = LumenSimulatorSession.objects.select_for_update().filter(
                id__in=expected,
            ).order_by('id').values_list('id', 'version', 'updated_at')
            unchanged = [row[0] for row in current if expected[row[0]] == row[1:]]
            deleted += delete_simulator_sessions(unchanged)
    return deleted


def restore(row):
    """백업한 세션 하나를 같은 번호로 되살리고 끊어진 연결을 다시 잇는다."""
    from tournament.models import TournamentMatch

    row = dict(row)
    links = row.pop('links', None) or {}
    # 사라진 룰셋·AI 정책을 가리키면 저장할 수 없으므로 비운다.
    for field in LumenSimulatorSession._meta.concrete_fields:
        if field.is_relation and row.get(field.attname) is not None:
            if not field.related_model.objects.filter(pk=row[field.attname]).exists():
                row[field.attname] = None
    with transaction.atomic():
        if LumenSimulatorSession.objects.filter(id=row['id']).exists():
            raise ArchiveError(f"세션 {row['id']}이(가) 이미 있습니다.")
        LumenSimulatorSession.objects.bulk_create([LumenSimulatorSession(**row)])
        # auto_now 필드는 저장할 때 지금 시각이 되므로 원래 시각으로 되돌린다.
        sessions = LumenSimulatorSession.objects.filter(id=row['id'])
        sessions.update(created_at=row['created_at'], updated_at=row['updated_at'])
        SimulatorGameRecord.objects.filter(id__in=links.get('game_records', []), session__isnull=True).update(session_id=row['id'])
        AutomaticIssueReport.objects.filter(id__in=links.get('issue_reports', []), session__isnull=True).update(session_id=row['id'])
        TournamentMatch.objects.filter(
            id__in=links.get('tournament_matches', []), simulator_session__isnull=True,
        ).update(simulator_session_id=row['id'])
    return sessions.get()
