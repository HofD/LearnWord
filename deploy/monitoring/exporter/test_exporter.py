import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from exporter import Containers, Edge, Metrics


class ExportTest(unittest.TestCase):
    def test_privacy_histograms(self):
        m = Metrics()
        m.edge('10 review 200 0.05 0.01 secret',0)
        m.edge('10 review 502 1.2 - secret',0)
        m.edge('10 private 200 0.02 - secret',0)
        m.edge('10 review 200 NaN - secret',0)
        m.app('webapi','    Coach phase AnalysisId=secret Generation=1 Phase=Provider DurationMs=6967 TraceId=secret')
        m.app('identityservice','  SMTP accepted Kind=confirmation')
        m.app('gateway','  Request timing Service=LearnWord.Gateway Method=GET Route=/private Status=200 DurationMs=37 TraceId=secret')
        result = m.render().decode()
        self.assertNotIn('secret',result)
        self.assertNotIn('private',result)
        self.assertIn('lw_http_duration_seconds_bucket{group="review",le="0.05"} 1\n',result)
        self.assertIn('lw_http_duration_seconds_count{group="review"} 1\n',result)
        self.assertIn('lw_http_5xx_total 1\n',result)
        self.assertIn('lw_smtp_accepted_total{kind="confirmation"} 1\n',result)
        self.assertIn('lw_service_duration_seconds_sum{service="gateway"} 0.037\n',result)
        self.assertIn('lw_coach_phase_seconds_sum{phase="Provider"} 6.967\n',result)

    def test_delivery_failures(self):
        m = Metrics()
        for message in ['Confirmation email delivery failed (Exception)', 'Password reset email delivery failed (Exception)', 'Email confirmation failed (InvalidToken)']:
            m.app('identityservice',message)
        self.assertEqual(m.values['lw_smtp_failures_total'],2)

    def test_rotation_and_partial_records(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'lw.log'
            row = f'{time.time()} api 500 0.1 - req'
            path.write_text(row)
            m = Metrics()
            edge = Edge(path)
            edge.poll(m)
            self.assertEqual(m.values['lw_http_5xx_total'],0)
            with path.open('a') as f:
                f.write('\n')
            path.rename(Path(directory)/'lw.log.1')
            path.write_text(row+'\n')
            edge.poll(m)
            edge.poll(m)
            self.assertEqual(m.values['lw_http_5xx_total'],2)
            edge.stream.close()

    @patch('exporter.subprocess.run')
    def test_incremental_logs(self, run):
        run.return_value.stdout = b'2026-12-19T00:00:00.000Z   SMTP accepted Kind=reset\n'
        m, reader = Metrics(), Containers()
        cutoff = int(time.time())
        reader.poll(m,'identityservice',cutoff)
        reader.poll(m,'identityservice',cutoff)
        self.assertEqual(run.call_count,1)
        self.assertEqual(m.values['lw_smtp_accepted_total{kind="reset"}'],1)
        run.side_effect = OSError('docker unavailable')
        with self.assertRaises(OSError):
            reader.poll(m,'identityservice',cutoff+1)
        self.assertEqual(reader.since['identityservice'],cutoff)
