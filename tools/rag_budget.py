"""One fixed campaign, one exclusive writer. Charges survive lost replies and process death."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

from ballagent.runtime import Stop

LIMIT = (100, 300_000, 20_000)  # sends, worst-case input, worst-case output
TURNS = {'dev': 4, 'acceptance': 8}


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def private_dir(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            'unsafe private campaign directory')


@contextmanager
def private_file(path, limit, *, allow_empty=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1
                and not info.st_mode & 0o077 and int(not allow_empty) <= info.st_size <= limit, 'unsafe private campaign file')
        yield f


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def directory_lock(root):
    private_dir(root)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@contextmanager
def allocation(root):
    with directory_lock(root):yield Budget(root)


class DurableMeter:
    """One pre-wire reservation; caller owns directory lock and phase transitions."""
    def checksum(self):
        return hashlib.sha256(json.dumps(self.state, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def save(self):
        with NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as f:
            json.dump(self.state | {'checksum': self.checksum()}, f, separators=(',', ':')); f.flush(); os.fsync(f.fileno())
        os.replace(f.name, self.path); sync_dir(self.path.parent)

    def reserve(self, input_bound, output_bound):
        s = self.state
        require(s['status'] == 'active' and s['pending'] is None and s['completed'] < s['turns'], 'no open turn')
        require(all(type(n) is int and n > 0 for n in (input_bound, output_bound)), 'invalid reservation')
        charge = [n + d for n, d in zip(s['charged'], (1, input_bound, output_bound), strict=True)]
        require(all(n <= cap for n, cap in zip(charge, self.limits, strict=True)), 'campaign budget exhausted')
        s.update(charged=charge, pending=[input_bound, output_bound]); self.save()

    def settle(self, used_input, used_output):
        s = self.state; bounds = s['pending']
        require(s['status'] == 'active' and bounds and type(used_input) is int and 0 < used_input <= bounds[0]
                and type(used_output) is int and 0 <= used_output <= bounds[1], 'invalid campaign usage')
        sends, inp, out = s['charged']
        s.update(charged=[sends, inp - bounds[0] + used_input, out - bounds[1] + used_output], pending=None)
        self.save()


class Budget(DurableMeter):
    @property
    def limits(self):return LIMIT

    def __init__(self, root: Path):
        self.root = root
        self.path = root / 'state' / 'ledger.json'
        try:
            self.path.parent.mkdir(mode=0o700)
        except FileExistsError:
            private_dir(self.path.parent)
            with private_file(self.path, 32_768) as f:
                self.state = json.load(f)  # missing, malformed or interrupted initial file is NOT fresh
            saved = self.state.pop('checksum')
            require(saved == self.checksum(), 'invalid campaign ledger checksum')
        else:
            sync_dir(root)
            require(not any(os.path.lexists(root/f'{phase}-{kind}.jsonl') for phase in TURNS for kind in ('events','outcomes')),
                    'existing receipts without ledger')
            self.state = {'version': 'rag-01-v1', 'status': 'new', 'phase': None, 'questions': [],
                          'charged': [0, 0, 0], 'pending': None, 'turns': 0, 'completed': 0}
            self.save()
        s = self.state
        require(s['version'] == 'rag-01-v1' and len(s['charged']) == 3 and all(
            type(n) is int and 0 <= n <= cap for n, cap in zip(s['charged'], LIMIT)), 'invalid campaign ledger')

    def begin(self, phase, ids, clearance, conditions=None):
        s = self.state
        require(s['status'] == 'new' or (s['status'], s['phase'], phase) == ('complete', 'dev', 'acceptance'),
                'campaign consumed, interrupted or held')
        require(s['pending'] is None, 'unknown last send')
        if s['status'] == 'complete':
            require(s['completed'] == s['turns'] and s['receipts'] == self.receipts(), 'unknown prior phase delivery')
        else:
            require(not s['questions'] and s['charged'] == [0,0,0] and s['phase'] is None and s['turns'] == s['completed'] == 0,
                    'invalid initial ledger')
        if conditions is None:
            conditions = [True] * len(ids)
        require(len(conditions) == len(ids) and all(type(v) is bool for v in conditions) and
                (phase == 'dev' or all(conditions)), 'invalid phase conditions')
        require(phase in TURNS and 0 < len(ids) <= TURNS[phase] and (phase == 'dev' or len(ids) == TURNS[phase])
                and not set(ids).intersection(s['questions'])
                and len(set(zip(ids, conditions))) == len(ids), 'invalid or reused phase questions')
        # Persist the one-shot claim *before* a worker, credential read or model operation.
        s.update(status='active', phase=phase, questions=s['questions'] + ids, clearance=clearance,
                 turns=len(ids), completed=0, pending=None)
        self.save()

    def delivered(self):
        s = self.state
        require(s['status'] == 'active' and s['pending'] is None and s['completed'] < s['turns'], 'unknown delivery')
        s['completed'] += 1
        self.save()

    def receipts(self):
        result = {}
        for kind in ('events','outcomes'):
            with private_file(self.root/f"{self.state['phase']}-{kind}.jsonl", 64_000_000) as f:
                result[kind] = hashlib.file_digest(f, 'sha256').hexdigest()
        return result

    def close_phase(self):
        s = self.state
        require(s['status'] == 'active' and s['pending'] is None and s['completed'] == s['turns'], 'incomplete phase')
        s.update(status='complete', receipts=self.receipts()); self.save()

    def hold(self):
        self.state['status'] = 'held'; self.save()
