import subprocess
import unittest
from qualify_connection import outcome


class Tests(unittest.TestCase):
    def test_observed_state_does_not_overclaim_unknown_failures(self):
        for code, output, error, expected in (
            (0, '0\n', '', 'standing-admin-observed'),
            (0, 'JobbiSoft temporary support connection established\n', '', 'temporary-diagnostics-observed'),
            (0, 'other\n', '', 'unexpected-command-output'),
            (255, '', 'Permission denied (publickey).', 'public-key-denied'),
            (255, '', 'Host key verification failed.', 'host-key-check-failed'),
            (255, '', 'Connection refused', 'connection-refused'),
            (255, '', 'WebSocket unavailable', 'connection-unverified'),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(outcome(subprocess.CompletedProcess([], code, output, error)), expected)
