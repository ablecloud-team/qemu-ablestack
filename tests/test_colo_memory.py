"""COLO memory and promotion checks, including malformed evidence."""
import copy
import io
from pathlib import Path
import runpy
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
verify = runpy.run_path(str(SCRIPTS / 'verify-qemu.py'))
publish = runpy.run_path(str(SCRIPTS / 'publish-release.py'))


def trial(old=False):
    marks = verify['BASELINE_MARKS' if old else 'MEMORY_MARKS']
    samples = []
    for n in marks:
        vm = dict(pid=13, start_ticks=11, swap_kib=0, anon_kib=20000)
        samples.append(dict(sent=n, received=n, elapsed_s=n / 10, secondary=vm,
                            primary=dict(vm, pid=12, anon_kib=20000 + (100 * n if old else 0))))
    return dict(delay_ms=10, samples=samples,
                executables=dict.fromkeys(('primary', 'secondary'), ('a' if old else 'b') * 64))


class Memory(unittest.TestCase):
    def test_count_once_across_partial_reads(self):
        stream = io.BytesIO(b'load\nloa')
        self.assertEqual(verify['trace_count'](stream, b'load'), 1)
        start = stream.tell()
        stream.seek(0, 2)
        stream.write(b'd\n')
        stream.seek(start)
        self.assertEqual(verify['trace_count'](stream, b'load'), 1)
        self.assertEqual(verify['trace_count'](stream, b'load'), 0)

    def test_invalid_measurements(self):
        validate = verify['validate_memory']
        self.assertEqual(validate(trial(True), trial()), (100000, 0))
        for key in ('sent', 'received', 'elapsed_s'):
            t = trial()
            t['samples'][3][key] = 0
            with self.assertRaises(ValueError):
                validate(trial(True), t)
        for key in ('swap_kib', 'pid', 'start_ticks', 'anon_kib'):
            t = trial()
            t['samples'][2]['primary'][key] = 1 if key != 'anon_kib' else None
            with self.assertRaises(ValueError):
                validate(trial(True), t)
        for i in (0, -1):
            t = trial()
            t['samples'].pop(i)
            with self.assertRaises(ValueError):
                validate(trial(True), t)

    def test_requires_positive_control_and_stable_candidate(self):
        old, new = trial(True), trial()
        new['samples'][-1]['primary']['anon_kib'] += 6000
        with self.assertRaises(ValueError):
            verify['validate_memory'](old, new)
        old['samples'][-1]['primary']['anon_kib'] = 25000
        with self.assertRaises(ValueError):
            verify['validate_memory'](old, trial())

    def test_mold_publication_is_bound_to_observed_pair(self):
        reports = {os: dict(memory=trial(), rpm_sha256=os) for os in ('9.8', '9.9')}
        data = dict(candidate_run_id=33, host_os='9.9', rpm_sha256={o: o for o in reports},
                    executables=trial()['executables'], roles=['primary', 'secondary'],
                    rbd=True, guest_ok=True, mixed_revisions=True, migration=True,
                    primary_failover=True, secondary_failure=True, reverse_direction=True,
                    single_writer=True, failback=True, reprotected=True, integrity=True,
                    clean_release=True, memory_stable=True, seconds=601, sent=300, received=300,
                    transactions=90, reprotect_sent=8, reprotect_received=8,
                    replication_errors=0, missing=0, duplicates=0, corrupt=0)
        validate = publish['europa_summary']
        validate(data, reports, 33)
        for key in data:
            bad = copy.deepcopy(data)
            bad.pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(bad, reports, 33)
        for key, value in [('sent', 299), ('seconds', 599), ('reprotect_received', 7),
                           ('corrupt', 1), ('rpm_sha256', {}), ('candidate_run_id', 32)]:
            with self.assertRaises(ValueError):
                validate(dict(data, **{key: value}), reports, 33)
