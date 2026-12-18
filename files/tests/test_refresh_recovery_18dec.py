import io, json, os, sys, unittest, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import refresh_selection_odds as r

def sel(**kw):
    v = dict(eventId='sr:match:1', verdict='SELECTION', market='Over/Under',
             outcome='Over 2.5', odds=2.0, confidence=60, raw_prob=60,
             implied_prob=50, value_edge=10, raw_edge=10, odds_age_hours=10,
             kickoff_wat='2026-12-18 18:00:00+01:00',
             odds_check={'book_odds': 2.0},
             bookAs={'market_id': '18', 'market_name': 'Over/Under',
                     'selection_desc': 'Over 2.5', 'specifier': 'total=2.5'})
    v.update(kw)
    return v

PAY = {'bizCode': 10000, 'data': {'markets': [
    {'id': '18', 'name': 'Over/Under', 'specifier': 'total=2.5',
     'outcomes': [{'desc': 'Over 2.5', 'odds': 1.9},
                  {'desc': 'Under 2.5', 'odds': 1.9}]}]}}
NOW = lambda: '2026-12-18T12:30:00Z'

class Resp:
    def __init__(self, body):
        self.body = body
    def read(self):
        return self.body
    def __enter__(self):
        return self
    def __exit__(self, *a):
        pass

class T(unittest.TestCase):
    def test_listing_http_error_retries_and_logs_cause(self):
        calls = [0]
        def urlopen(req, timeout=0):
            calls[0] += 1
            if calls[0] == 1:
                raise urllib.error.HTTPError(req.full_url, 504, 'Gateway Timeout', {}, io.BytesIO(b''))
            return Resp(json.dumps({'bizCode': 10000, 'data': {
                'totalNum': 1, 'tournaments': [{'events': [
                    {'eventId': 'sr:match:1',
                     'markets': PAY['data']['markets']}]}]}}).encode())
        logs, sleeps = [], []
        by, req = r.fetch_listing_batch(['18'], urlopen_fn=urlopen,
                                        sleep_fn=sleeps.append, pace=0,
                                        log_fn=logs.append)
        self.assertIn('sr:match:1', by)
        self.assertEqual(req, 2)
        self.assertTrue(sleeps)
        self.assertTrue(any('504' in line for line in logs), logs)
        self.assertTrue(any('events=1' in line for line in logs), logs)

    def test_biz19411_cools_queue_and_pace_decays_slowly(self):
        vs = [sel(eventId='sr:match:%d' % i, needs_odds_refresh=True)
              for i in range(3)]
        replies = iter([{'bizCode': 19411}, PAY, PAY])
        sleeps = []
        st = r.refresh(vs, lambda eid: next(replies), pace=0.2,
                       sleep_fn=sleeps.append, now_fn=NOW)
        self.assertEqual(st['rate_limited'], 1)
        # Cooldown sleep after the rate limit is at least 1s, and one
        # success only halves the pace, never resets it to 0.2 base.
        self.assertGreaterEqual(sleeps[0], 1.0)
        self.assertGreater(sleeps[1], 0.2)
        self.assertLess(sleeps[1], sleeps[0])

    def test_pending_only_preserves_fresh_stamps(self):
        fresh = sel(eventId='sr:match:1', odds_snapshot_id='snap-old',
                    odds_retrieved_at='2026-12-18T12:10:00Z',
                    odds_check={'book_odds': 2.0,
                                'checked_at': '2026-12-18T12:10:00Z'})
        pending = sel(eventId='sr:match:2', needs_odds_refresh=True)
        calls = []
        def fetch(eid):
            calls.append(eid)
            return None  # pending leg fails again
        st = r.refresh([fresh, pending], fetch, pace=0, now_fn=NOW,
                       pending_only=True)
        self.assertEqual(calls, ['sr:match:2'])
        self.assertEqual(fresh['odds_snapshot_id'], 'snap-old')
        self.assertNotIn('needs_odds_refresh', fresh)
        self.assertTrue(pending['needs_odds_refresh'])
        self.assertEqual(st['skipped_fresh'], 1)

    def test_failure_does_not_strip_fresh_stamp(self):
        v = sel(needs_odds_refresh=True, odds_snapshot_id='snap-old',
                odds_retrieved_at='2026-12-18T12:10:00Z',
                odds_check={'book_odds': 2.0,
                            'checked_at': '2026-12-18T12:10:00Z'})
        r.refresh([v], lambda eid: None, pace=0, now_fn=NOW,
                  pending_only=True)
        self.assertEqual(v['odds_snapshot_id'], 'snap-old')

    def test_progress_lines_before_summary(self):
        vs = [sel(eventId='sr:match:%d' % i, needs_odds_refresh=True)
              for i in range(12)]
        lines = []
        r.refresh(vs, lambda eid: PAY, pace=0, now_fn=NOW,
                  progress_fn=lines.append)
        self.assertTrue(any('progress 10/12' in line for line in lines), lines)
        self.assertTrue(any('ok=10' in line for line in lines), lines)

    def test_cli_has_pending_only_flag(self):
        args = r.build_parser().parse_args(
            ['--run-dir', '/tmp/x', '--pending-only'])
        self.assertTrue(args.pending_only)

if __name__ == '__main__':
    unittest.main()
