"""대전 비교 대기열 모니터(읽기 전용 로컬 웹 페이지).

``profile_ab.py``·``deck_ab.py``가 쓰는 잠금·번호표·대전 로그를 읽어 지금 도는 작업의 진행률과 예상 시간,
대기열 순서와 예상 시작 시각, 최근 끝난 작업, CPU·메모리 점유를 보여 준다.

    .venv\\Scripts\\python.exe scripts\\ai_research\\queue_monitor.py            # http://127.0.0.1:8890/
    .venv\\Scripts\\python.exe scripts\\ai_research\\queue_monitor.py --port 8891

- 잠금(``.running.lock``)·번호표(``.queue/*.ticket``)·로그에는 절대 쓰지 않는다(열기만 한다). 켜고 꺼도 대전에 영향이 없다.
- 127.0.0.1에만 연다. CPU·메모리는 ``psutil``이 있으면 쓰고, 없으면 Windows API(ctypes)로 직접 잰다.
"""

import argparse
import json
import os
import re
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.temp' / 'ai-research' / 'ab'
LOCK = WORK / '.running.lock'
QUEUE = WORK / '.queue'
README = ROOT / 'docs' / 'characters' / 'README.md'
TICKET_STALE_SECONDS = 120  # profile_ab.TICKET_STALE_SECONDS와 같게

# profile_ab.LINE과 같은 판 결과 줄, 그리고 진행 표시 "[n/N]"
LINE = re.compile(r'\] (\d+:\d+) (\d+)\S*: (\S+) \(')
PROGRESS = re.compile(r'^\[(\d+)/(\d+)\] .*\((\d+)초\)\s*$', re.M)
TOTAL = re.compile(r'(\d+)판을 프로세스 (\d+)개로')
ELAPSED = re.compile(r'걸린 시간 (\d+)초')
INTERPRETER = re.compile(r'^대전 Python: (\S+)', re.M)
DIST = re.compile(r'^분산: 판을 (\d+)판 묶음', re.M)
SPLIT = re.compile(r'^분업: PC 판 (\d+)~(\d+), (\S+) 판 (\d+)~(\d+) \(조합 (\d+)개 × (\d+)판 = 전체 (\d+)판\)', re.M)
LABEL = re.compile(r'^(\d+)_g(\d+)-(\d+)_(.+)$')
LOCK_TEXT = re.compile(r'^(.*) \(pid (\d+), (\d\d:\d\d:\d\d) 시작\)')
DEFAULT_PAIRS = 22


# ---------------------------------------------------------------- 파일 읽기(읽기 전용)

def read_text(path, tail=None):
    try:
        with open(path, 'rb') as fh:
            if tail:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - tail))
            return fh.read().decode('utf-8', errors='replace')
    except OSError:
        return None


_deck_cache = {'mtime': None, 'map': {}}


def deck_characters():
    """README 「덱 id」 표에서 개발 덱 id → 캐릭터."""
    try:
        mtime = README.stat().st_mtime
    except OSError:
        return {}
    if _deck_cache['mtime'] != mtime:
        mapping = {}
        text = read_text(README) or ''
        section = text.split('## 덱 id', 1)[-1].split('\n## ', 1)[0]
        for row in section.splitlines():
            cells = [cell.strip() for cell in row.strip().strip('|').split('|')]
            if len(cells) >= 2 and cells[0] and not cells[0].startswith('-'):
                for deck in re.findall(r'(\d+)\s*←', cells[1]):
                    mapping[deck] = cells[0]
        _deck_cache.update(mtime=mtime, map=mapping)
    return _deck_cache['map']


def describe_label(label):
    match = LABEL.match(label or '')
    if not match:
        return {'deck': None, 'character': None, 'games': None, 'first': None, 'variant': label}
    deck, first, games, variant = match.groups()
    character = deck_characters().get(deck)
    return {'deck': deck, 'character': character, 'first': int(first), 'games': int(games), 'variant': variant}


_log_cache = {}


def parse_log(path):
    """대전 로그 요약: 전체 판, 진행, 결과. (mtime, 크기)로 캐시한다."""
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _log_cache.get(path)
    if cached and cached[0] == key:
        return cached[1]
    text = read_text(path) or ''
    total = TOTAL.search(text)
    progress = PROGRESS.findall(text)
    elapsed = ELAPSED.search(text)
    interpreter = INTERPRETER.search(text)
    wins = {'p1': 0, 'p2': 0, 'other': 0}
    games = 0
    for line in text.splitlines():
        match = LINE.search(line)
        if match:
            games += 1
            result = match.group(3)
            wins[result if result in wins else 'other'] += 1
    split = SPLIT.search(text)
    info = {
        'total': int(total.group(1)) if total else None,
        'workers': int(total.group(2)) if total else None,
        'done': int(progress[-1][0]) if progress else 0,
        'last_seconds': int(progress[-1][2]) if progress else None,
        'elapsed': int(elapsed.group(1)) if elapsed else None,
        'games': games,
        'interpreter': interpreter.group(1) if interpreter else None,
        'wins': wins,
        'created': getattr(stat, 'st_birthtime', stat.st_ctime),
        'modified': stat.st_mtime,
        'split': None,
        'dist': bool(DIST.search(text)),
    }
    if info['dist']:
        info['done'] = len(progress)
    if split:
        # 원격 작업자와 나눈 대전: 앞부분(PC 몫)과 "--- 이름 몫 ---" 뒤(원격 결과 또는 PC가 대신 둔 것)
        pc_text, marker, _rest = text.partition('\n--- ')
        pc_progress = PROGRESS.findall(pc_text)
        pairs = int(split.group(6))
        info['split'] = {
            'worker': split.group(3), 'pairs': pairs,
            'pc_total': pairs * (int(split.group(2)) - int(split.group(1)) + 1),
            'remote_total': pairs * (int(split.group(5)) - int(split.group(4)) + 1),
            'pc_done': len(pc_progress), 'pc_last_seconds': int(pc_progress[-1][2]) if pc_progress else None,
            'merged': bool(marker) and len(ELAPSED.findall(text)) >= 2,
        }
        info['total'] = int(split.group(8))
        info['done'] = len(progress)
        info['elapsed'] = int(stat.st_mtime - info['created']) if info['split']['merged'] else None
    _log_cache[path] = (key, info)
    return info


# ---------------------------------------------------------------- 프로세스·시스템(Windows ctypes 또는 psutil)

try:
    import psutil  # noqa: F401
except ImportError:
    psutil = None


class WinProcesses:
    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ctypes, self.wintypes = ctypes, wintypes
        self.k32 = ctypes.WinDLL('kernel32', use_last_error=True)

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                        ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                        ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                        ('szExeFile', ctypes.c_wchar * 260)]

        class PMC(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                    'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD)] + [
                (name, ctypes.c_ulonglong) for name in (
                    'ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile',
                    'ullTotalVirtual', 'ullAvailVirtual', 'ullAvailExtendedVirtual')]

        self.PROCESSENTRY32W, self.PMC, self.MEMORYSTATUSEX = PROCESSENTRY32W, PMC, MEMORYSTATUSEX
        self.k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        self.k32.OpenProcess.restype = wintypes.HANDLE

    def table(self):
        """{pid: (ppid, exe)}"""
        snap = self.k32.CreateToolhelp32Snapshot(0x2, 0)
        result = {}
        if not snap or snap == self.wintypes.HANDLE(-1).value:
            return result
        try:
            entry = self.PROCESSENTRY32W()
            entry.dwSize = self.ctypes.sizeof(entry)
            ok = self.k32.Process32FirstW(snap, self.ctypes.byref(entry))
            while ok:
                result[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
                ok = self.k32.Process32NextW(snap, self.ctypes.byref(entry))
        finally:
            self.k32.CloseHandle(snap)
        return result

    def usage(self, pid):
        """(누적 CPU 초, 작업 집합 바이트) 또는 None(접근 불가·종료)."""
        handle = self.k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            ft = [self.wintypes.FILETIME() for _ in range(4)]
            if not self.k32.GetProcessTimes(handle, *[self.ctypes.byref(f) for f in ft]):
                return None
            code = self.wintypes.DWORD()
            if self.k32.GetExitCodeProcess(handle, self.ctypes.byref(code)) and code.value != 259:
                return None
            cpu = sum((f.dwHighDateTime << 32 | f.dwLowDateTime) for f in ft[2:]) / 1e7
            pmc = self.PMC()
            pmc.cb = self.ctypes.sizeof(pmc)
            mem = pmc.WorkingSetSize if self.k32.K32GetProcessMemoryInfo(handle, self.ctypes.byref(pmc), pmc.cb) else 0
            return cpu, mem
        finally:
            self.k32.CloseHandle(handle)

    def system_times(self):
        idle, kernel, user = (self.wintypes.FILETIME() for _ in range(3))
        self.k32.GetSystemTimes(self.ctypes.byref(idle), self.ctypes.byref(kernel), self.ctypes.byref(user))
        value = lambda f: (f.dwHighDateTime << 32 | f.dwLowDateTime) / 1e7  # noqa: E731
        return value(idle), value(kernel) + value(user)  # kernel에는 idle이 포함된다

    def memory(self):
        status = self.MEMORYSTATUSEX()
        status.dwLength = self.ctypes.sizeof(status)
        self.k32.GlobalMemoryStatusEx(self.ctypes.byref(status))
        return status.ullTotalPhys, status.ullTotalPhys - status.ullAvailPhys


class PsutilProcesses:
    def table(self):
        result = {}
        for proc in psutil.process_iter(['pid', 'ppid', 'name']):
            result[proc.info['pid']] = (proc.info['ppid'] or 0, proc.info['name'] or '')
        return result

    def usage(self, pid):
        try:
            proc = psutil.Process(pid)
            times = proc.cpu_times()
            return times.user + times.system, proc.memory_info().rss
        except (psutil.Error, OSError):
            return None

    def system_times(self):
        times = psutil.cpu_times()
        return times.idle, sum(times)

    def memory(self):
        vm = psutil.virtual_memory()
        return vm.total, vm.total - vm.available


class Sampler(threading.Thread):
    """2초마다 시스템·대전 프로세스 점유를 잰다(CPU %는 앞 표본과의 차이)."""

    def __init__(self, interval=2.0):
        super().__init__(daemon=True)
        self.interval = interval
        self.backend = PsutilProcesses() if psutil else (WinProcesses() if os.name == 'nt' else None)
        self.snapshot = {'available': self.backend is not None}
        self._prev_sys = None
        self._prev_proc = {}
        self.lock = threading.Lock()

    def run(self):
        while True:
            try:
                self.sample()
            except Exception as error:  # 모니터가 죽지 않게
                with self.lock:
                    self.snapshot = {'available': False, 'error': repr(error)}
            time.sleep(self.interval)

    def alive(self, pid):
        return self.backend is not None and self.backend.usage(pid) is not None

    def sample(self):
        backend = self.backend
        if backend is None:
            return
        now = time.time()
        cpus = os.cpu_count() or 1
        idle, total = backend.system_times()
        sys_cpu = None
        if self._prev_sys:
            d_total = total - self._prev_sys[1]
            d_idle = idle - self._prev_sys[0]
            if d_total > 0:
                sys_cpu = max(0.0, min(100.0, 100 * (1 - d_idle / d_total)))
        self._prev_sys = (idle, total)
        mem_total, mem_used = backend.memory()

        table = backend.table()
        lock_pid = read_lock().get('pid')
        group = set()
        if lock_pid and lock_pid in table:
            children = {}
            for pid, (ppid, _exe) in table.items():
                children.setdefault(ppid, []).append(pid)
            stack = [lock_pid]
            while stack:
                pid = stack.pop()
                if pid in group:
                    continue
                group.add(pid)
                stack.extend(children.get(pid, []))
        pythons = {pid for pid, (_p, exe) in table.items() if exe.lower().startswith('python')}

        current = {}
        for pid in group | pythons:
            used = backend.usage(pid)
            if used:
                current[pid] = (now, *used)

        def cpu_pct(pid):
            prev, cur = self._prev_proc.get(pid), current.get(pid)
            if not prev or not cur or cur[0] <= prev[0]:
                return 0.0
            return max(0.0, 100 * (cur[1] - prev[1]) / (cur[0] - prev[0]) / cpus)

        def total_of(pids):
            pids = [pid for pid in pids if pid in current]
            return {'count': len(pids), 'cpu': sum(cpu_pct(pid) for pid in pids),
                    'memory': sum(current[pid][2] for pid in pids)}

        battle, python_all = total_of(group), total_of(pythons)
        self._prev_proc = current
        with self.lock:
            self.snapshot = {
                'available': True,
                'backend': 'psutil' if psutil else 'ctypes',
                'cpus': cpus,
                'cpu': sys_cpu,
                'memory_total': mem_total,
                'memory_used': mem_used,
                'battle': battle,
                'python_all': python_all,
                'sampled': now,
            }


SAMPLER = None


# ---------------------------------------------------------------- 상태 조립

def read_lock():
    text = read_text(LOCK)
    if text is None:
        return {}
    info = {'text': text}
    match = LOCK_TEXT.match(text)
    if match:
        info.update(label=match.group(1), pid=int(match.group(2)), clock=match.group(3))
    try:
        info['since'] = LOCK.stat().st_mtime
    except OSError:
        pass
    return info


def recent_finished(limit=12):
    finished = []
    for path in WORK.glob('*.log'):
        info = parse_log(path)
        if info and info['elapsed'] is not None and info['total']:
            finished.append((path, info))
    finished.sort(key=lambda item: item[1]['modified'], reverse=True)
    return finished


def estimate_model(finished):
    """최근 끝난 대전에서 판당 초와 시작 준비 시간(Django·테스트 DB)을 어림한다."""
    recent = finished[:15]
    per_game = [info['elapsed'] / info['total'] for _p, info in recent if info['total']]
    overheads = []
    for _p, info in recent:
        wall = info['modified'] - info['created']
        extra = wall - info['elapsed']
        if 0 <= extra <= 600:  # 복사된 로그(같은 대전 재사용)는 걸러진다
            overheads.append(extra)
    totals = {}
    for path, info in finished:
        desc = describe_label(path.stem)
        if desc['deck'] and desc['games']:
            totals.setdefault((desc['deck'], desc['games']), info['total'])
    return {
        'per_game': statistics.median(per_game) if per_game else 0.8,
        'overhead': statistics.median(overheads) if overheads else 30.0,
        'totals': totals,
        'job': statistics.median([info['elapsed'] for _p, info in recent]) if recent else 700,
    }


def _share():
    try:
        import remote_share
        return remote_share, remote_share.share_dir()
    except Exception:
        return None, None


def remote_progress(label):
    """공유 폴더에서 이 라벨의 원격 몫 진행: {'state', 'done', 'rate'} 또는 None."""
    module, share = _share()
    if share is None:
        return None
    for folder in ('claimed', 'jobs'):
        for path in (share / folder).glob('*.json'):
            if path.name.endswith('.bundle.json'):
                continue
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if job.get('label') != label:
                continue
            if folder == 'jobs':
                return {'state': 'pending', 'done': 0, 'rate': None}
            text = read_text(share / 'running' / f'{job["id"]}.log') or read_text(share / 'done' / f'{job["id"]}.log') or ''
            done = len(PROGRESS.findall(text))
            claimed = None
            for beat in module.workers(share):
                current = beat.get('current') or {}
                if current.get('id') == job['id']:
                    claimed = current.get('claimed')
            rate = done / (time.time() - claimed) if claimed and done and time.time() - claimed > 20 else None
            return {'state': 'claimed', 'done': done, 'rate': rate}
    return None


def dist_progress(label):
    """나눠 갖기 중인 대전의 기계별 판 수: {'hosts': {이름: 판}, 'batches_left': n} 또는 None."""
    _module, share = _share()
    if share is None:
        return None
    for job_file in (share / 'dist').glob('*/job.json'):
        try:
            job = json.loads(job_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if job.get('label') != label:
            continue
        hosts = {}
        for path in (job_file.parent / 'results').glob('*.jsonl'):
            try:
                with open(path, 'rb') as fh:
                    hosts[path.stem] = sum(1 for _ in fh)
            except OSError:
                pass
        return {'hosts': hosts, 'batches_left': sum(1 for _ in (job_file.parent / 'batches').glob('*.json'))}
    return None


def remote_workers():
    module, share = _share()
    if share is None:
        return None
    try:
        return {'share': str(share), 'workers': module.workers(share, alive_only=False),
                'alive_seconds': module.WORKER_ALIVE_SECONDS, 'local_rate': module.local_rate()}
    except Exception as error:
        return {'share': str(share), 'error': repr(error), 'workers': []}


def is_base(desc):
    variant = desc.get('variant') or ''
    return variant.startswith('base-') or variant.startswith('deckbase-')


def status():
    now = time.time()
    finished = recent_finished()
    model = estimate_model(finished)

    # 지금 도는 작업
    lock = read_lock()
    running = None
    remaining = 0.0
    if lock:
        label = lock.get('label') or lock['text']
        log = parse_log(WORK / f'{label}.log') or {}
        started = lock.get('since') or now
        total = log.get('total')
        done = log.get('done') or 0
        if total and done:
            per = (log['last_seconds'] or 0) / done if log.get('last_seconds') else (now - started) / done
            remaining = max(0.0, per * (total - done) - (now - log['modified']))
            source = 'measured'
        else:
            guess_total = total or model['totals'].get((describe_label(label)['deck'], describe_label(label)['games']))
            guess_total = guess_total or DEFAULT_PAIRS * (describe_label(label)['games'] or 40)
            remaining = max(0.0, model['overhead'] + model['per_game'] * guess_total - (now - started))
            source = 'estimated'
        split = log.get('split')
        dist = dist_progress(label) if log.get('dist') else None
        if split and total:
            # PC 몫은 PC 로그의 속도로, 원격 몫은 공유 폴더의 진행으로 따로 어림하고 늦은 쪽을 남은 시간으로 본다.
            remote = remote_progress(label)
            if split['merged']:
                remote_done = split['remote_total']
            else:
                remote_done = remote['done'] if remote else 0
            pc_done = split['pc_done']
            done = pc_done + remote_done + max(0, (log.get('done') or 0) - pc_done - (split['remote_total'] if split['merged'] else 0))
            pc_left = 0.0
            if pc_done < split['pc_total']:
                per = (split['pc_last_seconds'] / pc_done) if pc_done and split['pc_last_seconds'] else model['per_game']
                since = log['modified'] if pc_done else log['created']
                pc_left = max(0.0, per * (split['pc_total'] - pc_done) - (now - since))
            remote_left = 0.0
            if not split['merged'] and remote_done < split['remote_total']:
                rate = remote.get('rate') if remote else None
                remote_left = (split['remote_total'] - remote_done) / rate if rate else model['per_game'] * 2 * (split['remote_total'] - remote_done)
            remaining = max(pc_left, remote_left)
            source = 'measured'
            split = {**split, 'remote_done': remote_done, 'pc_left': pc_left, 'remote_left': remote_left,
                     'remote_state': remote['state'] if remote else ('merged' if split['merged'] else None)}
        running = {
            'label': label, **describe_label(label), 'pid': lock.get('pid'), 'split': split, 'dist': dist,
            'pid_alive': SAMPLER.alive(lock['pid']) if SAMPLER and lock.get('pid') else None,
            'started': started, 'elapsed': now - started, 'total': total, 'done': done,
            'percent': 100 * done / total if total else 0, 'workers': log.get('workers'),
            'interpreter': log.get('interpreter'),
            'remaining': remaining, 'eta': now + remaining, 'eta_source': source,
            'stale': now - started > 3 * 3600,
        }

    # 대기열(이름순 = 순서)
    queue = []
    seen = {running['label']} if running else set()
    cursor = now + remaining
    for path in sorted(QUEUE.glob('*.ticket'), key=lambda p: p.name):
        try:
            age = now - path.stat().st_mtime
        except OSError:
            continue
        label = (read_text(path) or '').strip()
        stem = path.stem
        arrived_ns, _, pid = stem.partition('-')
        try:
            arrived = int(arrived_ns) / 1e9
        except ValueError:
            arrived = None
        desc = describe_label(label)
        dead = age > TICKET_STALE_SECONDS
        log = parse_log(WORK / f'{label}.log')
        skip = None
        if label in seen:
            skip = '앞 작업과 같은 대전(끝나면 바로 건너뜀)'
        elif log and log['elapsed'] is not None:
            skip = '이미 끝난 대전(바로 건너뜀)'
        if dead:
            duration = 0
        elif skip:
            duration = 5
        else:
            total = model['totals'].get((desc['deck'], desc['games'])) or DEFAULT_PAIRS * (desc['games'] or 40)
            duration = model['overhead'] + model['per_game'] * total
        queue.append({
            'label': label, **desc, 'pid': int(pid) if pid.isdigit() else None,
            'arrived': arrived, 'waited': now - arrived if arrived else None, 'heartbeat_age': age,
            'dead': dead, 'skip': skip, 'duration': duration, 'eta_start': None if dead else cursor,
        })
        if not dead:
            seen.add(label)
            cursor += duration
            queue[-1]['followup'] = is_base(desc)

    # 기준 대전(base·deckbase)이 끝나면 같은 프로세스가 새 대전 번호표를 맨 뒤에 다시 낸다.
    followups = sum(1 for q in queue if q.get('followup'))
    if running and is_base(running):
        followups += 1
        running['followup'] = True
    typical = model['overhead'] + model['per_game'] * DEFAULT_PAIRS * 40
    queue_end_with_followups = cursor + followups * typical

    recent = []
    for path, info in finished[:10]:
        total_games = sum(info['wins'].values())
        recent.append({
            'label': path.stem, **describe_label(path.stem), 'finished': info['modified'],
            'elapsed': info['elapsed'], 'total': info['total'],
            'p1_rate': info['wins']['p1'] / total_games if total_games else None, 'games': total_games,
        })

    with SAMPLER.lock if SAMPLER else threading.Lock():
        system = dict(SAMPLER.snapshot) if SAMPLER else {'available': False}

    return {
        'now': now, 'running': running, 'queue': queue, 'queue_end': cursor,
        'followups': followups, 'queue_end_with_followups': queue_end_with_followups,
        'recent': recent, 'system': system, 'remote': remote_workers(),
        'model': {'per_game': model['per_game'], 'overhead': model['overhead'], 'job': model['job']},
    }


# ---------------------------------------------------------------- 웹

PAGE = r'''<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>대전 비교 대기열</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1d232b;--mute:#6b7480;--line:#e3e6ea;--accent:#2f6fde;--ok:#1f9d55;--warn:#c27c0e;--bad:#c8372d}
@media (prefers-color-scheme:dark){:root{--bg:#14171b;--card:#1c2026;--fg:#e6e9ed;--mute:#8d96a1;--line:#2c323a;--accent:#6a9cf2;--ok:#43c07a;--warn:#e0a43a;--bad:#ec6a60}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,"Malgun Gothic",sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px}
h1{font-size:18px;margin:0 0 2px}h2{font-size:14px;margin:0 0 10px;color:var(--mute);font-weight:600}
.sub{color:var(--mute);font-size:12px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:2fr 1fr;gap:14px}@media(max-width:860px){.grid{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.big{font-size:17px;font-weight:600;word-break:break-all}.who{display:inline-block;padding:1px 8px;border-radius:999px;background:color-mix(in srgb,var(--accent) 15%,transparent);color:var(--accent);font-size:12px;font-weight:600;margin-right:6px;white-space:nowrap}
.bar{height:12px;background:var(--line);border-radius:6px;overflow:hidden;margin:10px 0 6px}.bar>i{display:block;height:100%;background:var(--accent);transition:width .6s}
.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px 16px;margin-top:8px}
.kv div span{display:block;color:var(--mute);font-size:12px}.kv div b{font-size:15px;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:600;font-size:12px}td.n{text-align:right;white-space:nowrap}th.n{text-align:right}
.lbl{word-break:break-all}.mute{color:var(--mute)}.dead{opacity:.45;text-decoration:line-through}.note{color:var(--warn);font-size:12px}
.meter{display:flex;align-items:center;gap:8px;margin:6px 0}.meter span{width:92px;color:var(--mute);font-size:12px}.meter .bar{flex:1;margin:0}.meter b{width:120px;text-align:right;font-variant-numeric:tabular-nums;font-size:13px}
.err{color:var(--bad)}
</style></head><body><main>
<h1>대전 비교 대기열</h1>
<div class="sub" id="sub">불러오는 중…</div>
<div class="grid">
 <div>
  <div class="card" id="running"></div>
  <div class="card"><h2 id="qhead">대기열</h2><table id="queue"></table></div>
 </div>
 <div>
  <div class="card" id="system"></div>
  <div class="card" id="remote"></div>
  <div class="card"><h2>최근 끝난 대전</h2><table id="recent"></table></div>
 </div>
</div>
</main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const clock=t=>t?new Date(t*1000).toLocaleTimeString('ko-KR',{hour:'2-digit',minute:'2-digit',hour12:false}):'–';
const clockS=t=>t?new Date(t*1000).toLocaleTimeString('ko-KR',{hour12:false}):'–';
function dur(s){if(s==null)return'–';s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return h?`${h}시간 ${m}분`:m?`${m}분 ${String(x).padStart(2,'0')}초`:`${x}초`}
function day(t,now){const a=new Date(t*1000),b=new Date(now*1000);return a.toDateString()===b.toDateString()?clock(t):`${a.getMonth()+1}/${a.getDate()} ${clock(t)}`}
const gb=b=>(b/1073741824).toFixed(1)+' GB';
const who=r=>r.character?`<span class="who">${esc(r.character)}</span>`:(r.deck?`<span class="who">덱 ${esc(r.deck)}</span>`:'');
function meter(name,pct,text){pct=Math.max(0,Math.min(100,pct||0));return `<div class="meter"><span>${name}</span><div class="bar"><i style="width:${pct}%"></i></div><b>${text}</b></div>`}
function render(d){
  const now=d.now, live=d.queue.filter(q=>!q.dead);
  $('sub').textContent=`${clockS(now)} 기준 · 3초마다 새로 고침 · 대기 ${live.length}건 · 지금 번호표가 모두 끝나는 예상 ${day(d.queue_end,now)} (${dur(d.queue_end-now)} 뒤), 기준 대전 뒤에 올 새 대전 ${d.followups}건까지 ${day(d.queue_end_with_followups,now)} · 판당 ${d.model.per_game.toFixed(2)}초, 준비 ${Math.round(d.model.overhead)}초로 어림`;
  const r=d.running;
  if(!r){$('running').innerHTML='<h2>지금 도는 대전</h2><div class="mute">없음(잠금 없음)</div>'}
  else{
    $('running').innerHTML=`<h2>지금 도는 대전</h2>
    <div class="big">${who(r)}${esc(r.label)}</div>${r.followup?'<div class="mute" style="font-size:12px">기준 대전 — 끝나면 같은 프로세스가 새 대전 번호표를 맨 뒤에 냄</div>':''}
    <div class="bar"><i style="width:${r.percent.toFixed(1)}%"></i></div>
    <div class="kv">
      <div><span>진행</span><b>${r.total?`${r.percent.toFixed(1)}% (${r.done}/${r.total}판)`:'준비 중'}</b></div>
      <div><span>시작</span><b>${clockS(r.started)}</b></div>
      <div><span>경과</span><b>${dur(r.elapsed)}</b></div>
      <div><span>남은 시간${r.eta_source==='measured'?'':' (어림)'}</span><b>${dur(r.remaining)}</b></div>
      <div><span>끝나는 시각</span><b>${clock(r.eta)}</b></div>
      <div><span>Python</span><b>${esc(r.interpreter||'CPython(표시 전)')}</b></div>
      <div><span>pid · 작업자</span><b>${r.pid??'?'}${r.pid_alive===false?' <span class="err">(없음)</span>':''} · ${r.workers??'?'}</b></div>
    </div>${r.dist?`<div class="mute" style="margin-top:8px;font-size:13px">나눠 갖기 — ${Object.entries(r.dist.hosts).map(([h,n])=>`${esc(h)} ${n}판`).join(' · ')} · 남은 묶음 ${r.dist.batches_left}</div>`:''}${r.split?`<div class="mute" style="margin-top:8px;font-size:13px">분업 — PC ${r.split.pc_done}/${r.split.pc_total}판${r.split.pc_left?` (남은 ${dur(r.split.pc_left)})`:' 끝'} · ${esc(r.split.worker)} ${r.split.remote_done}/${r.split.remote_total}판${r.split.remote_state==='pending'?' (아직 안 집음)':r.split.remote_left?` (남은 ${dur(r.split.remote_left)})`:' 끝'}</div>`:''}${r.stale?'<div class="note">잠금이 3시간 넘었습니다. 다음 대기 프로세스가 지울 수 있습니다.</div>':''}`;
  }
  $('qhead').textContent=`대기열 ${live.length}건`;
  $('queue').innerHTML='<tr><th>#</th><th>캐릭터 · 라벨</th><th class="n">도착</th><th class="n">기다린 시간</th><th class="n">예상 시작</th></tr>'+
   (d.queue.length?'':'<tr><td colspan="5" class="mute">비어 있음</td></tr>')+
   d.queue.map((q,i)=>`<tr class="${q.dead?'dead':''}"><td>${q.dead?'':live.indexOf(q)+1}</td>
     <td class="lbl">${who(q)}${esc(q.label)}${q.skip?`<div class="note">${esc(q.skip)}</div>`:''}${q.followup?'<div class="mute" style="font-size:12px">기준 대전 — 끝나면 같은 프로세스가 새 대전 번호표를 맨 뒤에 냄</div>':''}${q.dead?`<div class="note">${Math.round(q.heartbeat_age)}초 갱신 없음 — 죽은 번호표</div>`:''}</td>
     <td class="n">${clock(q.arrived)}</td><td class="n">${dur(q.waited)}</td>
     <td class="n">${q.eta_start?day(q.eta_start,now):'–'}<div class="mute" style="font-size:12px">${q.eta_start?dur(q.eta_start-now)+' 뒤':''}</div></td></tr>`).join('');
  const s=d.system;
  if(!s.available){$('system').innerHTML=`<h2>시스템</h2><div class="mute">CPU·메모리를 잴 수 없습니다${s.error?': '+esc(s.error):''}</div>`}
  else{
    const b=s.battle||{count:0,cpu:0,memory:0}, p=s.python_all||{count:0,cpu:0,memory:0};
    $('system').innerHTML=`<h2>시스템 (${esc(s.backend)}, 코어 ${s.cpus}개)</h2>
      ${meter('전체 CPU',s.cpu,s.cpu==null?'재는 중':s.cpu.toFixed(0)+'%')}
      ${meter('메모리',100*s.memory_used/s.memory_total,`${gb(s.memory_used)} / ${gb(s.memory_total)}`)}
      ${meter('대전 CPU',b.cpu,`${b.cpu.toFixed(0)}% · ${b.count}개`)}
      ${meter('대전 메모리',100*b.memory/s.memory_total,gb(b.memory))}
      <div class="mute" style="font-size:12px;margin-top:6px">대전 = 잠금 pid와 그 하위 프로세스(audit_simulator_ai·작업자). 모든 python: ${p.count}개, CPU ${p.cpu.toFixed(0)}%, ${gb(p.memory)}</div>`;
  }
  const rm=d.remote;
  if(!rm){$('remote').innerHTML='<h2>원격 작업자</h2><div class="mute" style="font-size:12px">공유 폴더가 설정되지 않았습니다(README 「대전 비교」 참고).</div>'}
  else{
    $('remote').innerHTML=`<h2>원격 작업자</h2><div class="mute" style="font-size:12px;margin-bottom:6px;word-break:break-all">${esc(rm.share)} · PC 초당 ${(rm.local_rate||0).toFixed(2)}판</div>`+
     (rm.workers.length?rm.workers.map(w=>{const alive=w.age<=rm.alive_seconds;const c=w.current;
       return `<div style="margin:6px 0"><b>${esc(w.name)}</b> <span class="${alive?'':'err'}">${alive?'연결됨':Math.round(w.age)+'초 전 끊김'}</span>
       <div class="mute" style="font-size:12px">${esc(w.python||'')} · 작업자 ${w.workers??'?'}개 · ${w.rate?'초당 '+w.rate.toFixed(2)+'판':'속도 모름'}${c?` · ${esc(c.label)} ${w.progress||0}/${c.total}판`:alive?' · 쉬는 중':''}</div></div>`}).join('')
      :'<div class="mute">작업자 없음 — iMac에서 remote_worker.py를 실행하세요.</div>');
  }
  $('recent').innerHTML='<tr><th>라벨</th><th class="n">걸린 시간</th><th class="n">p1 승</th></tr>'+
   d.recent.map(x=>`<tr><td class="lbl">${who(x)}${esc(x.variant||x.label)}<div class="mute" style="font-size:12px">${esc(x.label)} · ${day(x.finished,now)} 끝</div></td>
    <td class="n">${dur(x.elapsed)}</td><td class="n">${x.p1_rate==null?'–':(100*x.p1_rate).toFixed(1)+'%'}<div class="mute" style="font-size:12px">${x.games}판</div></td></tr>`).join('');
}
async function tick(){try{const r=await fetch('api/status',{cache:'no-store'});render(await r.json())}catch(e){$('sub').innerHTML=`<span class="err">모니터 서버에 연결할 수 없습니다: ${esc(e)}</span>`}}
tick();setInterval(tick,3000);
</script></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split('?')[0] in ('/', '/index.html'):
            self._send(200, 'text/html; charset=utf-8', PAGE.encode('utf-8'))
        elif self.path.split('?')[0] == '/api/status':
            try:
                body = json.dumps(status(), ensure_ascii=False).encode('utf-8')
                self._send(200, 'application/json; charset=utf-8', body)
            except Exception as error:
                self._send(500, 'application/json; charset=utf-8', json.dumps({'error': repr(error)}).encode())
        else:
            self._send(404, 'text/plain; charset=utf-8', b'not found')

    def _send(self, code, kind, body):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=8890)
    parser.add_argument('--once', action='store_true', help='상태 JSON을 한 번 출력하고 끝낸다')
    args = parser.parse_args()
    global SAMPLER
    SAMPLER = Sampler()
    if args.once:
        SAMPLER.sample()
        time.sleep(1)
        SAMPLER.sample()
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return
    SAMPLER.start()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'대전 비교 모니터: http://127.0.0.1:{args.port}/ (Ctrl+C로 끝냄)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
