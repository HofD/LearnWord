import unittest
from unittest.mock import patch

import cleanup_images as lw


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.refs = ['learnword/' + name + ':live' for name in
                     ('gateway', 'webapp', 'identityservice', 'learnword-identity',
                      'learnword-webapi', 'migrations')]
        self.removed = []
        self.migration_code = 0
        self.http = '200'
        for mock in (patch.object(lw, 'docker', self.docker),
                     patch.object(lw, 'docker_http', lambda *_: self.http),
                     patch.object(lw.Path, 'read_text', return_value='{"image_tag":"live"}'),
                     patch.object(lw.time, 'sleep')):
            mock.start()
            self.addCleanup(mock.stop)

    def docker(self, *args):
        if args[:2] == ('image', 'ls'):
            return ' '.join(self.refs + ['learnword/webapp:old', 'learnword/gateway:used',
                                        'other/webapp:old', 'learnword/other:old'])
        if args[:2] == ('compose', 'ps') or args[0] == 'ps':
            return '1 2 3 4 5 6'
        if args[:2] == ('compose', 'port'):
            return '127.0.0.1:5000'
        if args[:2] == ('compose', 'config'):
            return ' '.join(self.refs)
        if args[:2] == ('image', 'inspect'):
            return 'id'
        if args[0] == 'inspect':
            if 'State' not in args[2]:
                return 'learnword/gateway:used'
            return '\n'.join(r + ' id running 0 none' for r in self.refs[:-1]) + (
                f'\n{self.refs[-1]} id exited {self.migration_code} none')
        if args[:2] == ('image', 'rm'):
            self.removed.extend(args[2:])
            return ''
        self.fail(args)

    def test_scope_and_preview(self):
        lw.cleanup('live', False)
        self.assertFalse(self.removed)
        lw.cleanup('live', True)
        self.assertEqual(self.removed, ['--no-prune', 'learnword/webapp:old'])

    def test_failed_migrations(self):
        self.migration_code = 1
        with self.assertRaises(RuntimeError):
            lw.cleanup('live', True)
        self.assertFalse(self.removed)

    def test_unavailable_http(self):
        self.http = '502'
        with self.assertRaises(RuntimeError):
            lw.cleanup('live', True)
        self.assertFalse(self.removed)

    def test_wrong_release(self):
        with self.assertRaises(RuntimeError):
            lw.cleanup('wrong', True)
        self.assertFalse(self.removed)
