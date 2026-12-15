"""Version-specific COLO verification and release rejection cases."""

import copy
import json
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
verify = runpy.run_path(str(SCRIPTS / 'verify-qemu.py'))
publish = runpy.run_path(str(SCRIPTS / 'publish-release.py'))


def report(version):
    caps = {'x-colo': True, 'return-path': version == '11.1.4', 'return_path_omitted': False}
    result = {
        'features': {**caps, **dict.fromkeys(
            ['spice-server', 'spice-audio', 'spiceport', 'spicevmc', 'qxl', 'colo-proxy', 'vnc-tls'],
            True)},
        'version': f'QEMU emulator version {version}',
        'flavor': 'spice', 'rocky_version': '9.8', 'build_commit': 'tested',
        'rpm_nevra': f'qemu-ablestack-{version}-1.el9_8.x86_64',
        'entrypoints': {'canonical': '/usr/libexec/qemu-kvm', 'process_name': 'qemu-kvm'},
    }
    for key, accel in [('runtime', 'kvm'), ('tcg_runtime', 'tcg')]:
        result[key] = {
            'colo': {'accel': accel, 'migration': 'colo', 'roles': ['primary', 'secondary'],
                     'peers': {role: {**caps, 'version': version, 'kvm': accel == 'kvm'}
                               for role in ['primary', 'secondary']},
                     'spice_qxl': True, 'base_disks': ['rbd', 'rbd'],
                     'disk_replication': 'quorum+nbd', 'secondary_loaded': 5,
                     'primary_acknowledged': 5},
            'quorum': {'children': 3, 'vote_threshold': 2, 'majority_read': True},
            'rbd_driver': True, 'rbd_io': {'images': 2, 'write_flush_reopen_read_bytes': 4096},
        }
    return result


class Capabilities(unittest.TestCase):
    def test_version_policy(self):
        for version, expected in [('10.1.5', False), ('11.1.4', True)]:
            query = verify['colo_request'](version)
            result = verify['check_caps'](version, query)
            self.assertIs(result['return-path'], expected)
            self.assertIs(result['x-colo'], True)
            self.assertFalse(result['return_path_omitted'])
            with self.assertRaises(RuntimeError):
                verify['check_caps'](version, verify['colo_request'](
                    '11.1.4' if version == '10.1.5' else '10.1.5'))
        with self.assertRaises(RuntimeError):
            verify['colo_request']('10.1.4')

    def test_only_legacy_inactive_can_be_omitted(self):
        on = [{'capability': 'x-colo', 'state': True}]
        result = verify['check_caps']('10.1.5', on)
        self.assertFalse(result['return-path'])
        self.assertTrue(result['return_path_omitted'])
        with self.assertRaises(RuntimeError):
            verify['check_caps']('11.1.4', on)
        for bad in (None, [], {}, {'error': {}}, on + on, [{'capability': 'x-colo', 'state': 1}],
                    on + [{'capability': 'return-path'}], [{'capability': 'x-colo', 'state': False}]):
            with self.assertRaises(RuntimeError):
                verify['check_caps']('10.1.5', bad)

    def test_version_swap_in_one_peer_or_feature(self):
        for version in ('10.1.5', '11.1.4'):
            data = report(version)
            for mode in ('runtime', 'tcg_runtime'):
                for side in ('primary', 'secondary'):
                    peer = data[mode]['colo']['peers'][side]
                    peer['return-path'] = version == '10.1.5'
                    with self.assertRaises(RuntimeError):
                        publish['verify_runtime'](data, version, True, True)
                    peer['return-path'] = version == '11.1.4'
            for flag in data['features']:
                if flag == 'return_path_omitted':
                    continue
                altered = copy.deepcopy(data)
                altered['features'][flag] = not data['features'][flag]
                with self.assertRaises(RuntimeError):
                    publish['verify_runtime'](altered, version, True, True)
            data['runtime']['colo']['peers']['secondary']['return_path_omitted'] = True
            if version == '10.1.5':
                publish['verify_runtime'](data, version, True, True)
            else:
                with self.assertRaises(RuntimeError):
                    publish['verify_runtime'](data, version, True, True)

    def test_release_provenance_and_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(dist=Path(tmp), flavor='spice', rpm_release=1,
                                   version='10.1.5', commit='tested')
            data = report(args.version)
            rpm = args.dist / (data['rpm_nevra'] + '.rpm')
            rpm.write_bytes(b'fixture')
            data.update(rpm_sha256=publish['digest'](rpm)[7:], regression=report('11.1.4'),
                        upgraded_from='qemu-ablestack-10.1.0-2.el9_8.x86_64')

            def validate(obj):
                (args.dist / 'verification-spice-r1-rocky-9.8.json').write_text(json.dumps(obj))
                publish['verify_reports'](args, 'qemu-ablestack', ['9.8'])

            validate(data)
            for key in ('build_commit', 'rpm_sha256', 'rpm_nevra', 'rocky_version', 'upgraded_from'):
                with self.assertRaises(RuntimeError):
                    validate({**data, key: 'wrong'})
            for key in ('secondary_loaded', 'primary_acknowledged'):
                bad = copy.deepcopy(data)
                bad['tcg_runtime']['colo'][key] = 4
                with self.assertRaises(RuntimeError):
                    validate(bad)
            data['regression']['features']['return-path'] = False
            with self.assertRaises(RuntimeError):
                validate(data)

    def test_mold_evidence(self):
        rpm = Path(__file__)
        data = dict(rpm_sha256=publish['digest'](rpm)[7:], mold_ui=True, guest_ok=True,
                    same_pid=True, automatic_ports=True, clean_release=True,
                    state='colo_running / mirroring / primary', initial=[6, 6, 1],
                    reprotect=[7, 7, 0])
        publish['mold_summary'](data, rpm)
        for key in data:
            with self.assertRaises(RuntimeError):
                publish['mold_summary']({**data, key: [5, 4, 0] if key in
                                         ('initial', 'reprotect') else False}, rpm)
