import tempfile,unittest
from pathlib import Path
from astrbot_host.dsh.store import BridgeStore

class SuppressedReportTests(unittest.TestCase):
 def test_suppressed_report_is_persisted_and_not_retried_after_reopen(self):
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'bridge.sqlite3'
   store=BridgeStore(path)
   store.enqueue('event','owner','task',{'kind':'turn_ended'})
   self.assertEqual(len(store.pending_reports()),1)
   store.report_state('event','suppressed')
   self.assertEqual(store.pending_reports(),[])
   store.close()
   store=BridgeStore(path)
   store.enqueue('event','owner','task',{'kind':'turn_ended'})
   self.assertEqual(store.pending_reports(),[])
   self.assertEqual(store.db.execute('select state from reports').fetchone()[0],'suppressed')
   with self.assertRaises(ValueError):store.report_state('event','invalid')
   store.close()
