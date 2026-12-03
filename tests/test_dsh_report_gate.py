import asyncio,json,sys,tempfile,types,unittest
from types import SimpleNamespace as NS
from pathlib import Path
from unittest.mock import AsyncMock,Mock,patch
from astrbot_host.dsh.store import BridgeStore
from astrbot_host.dsh.report_gate import prepare_end_report,deferred_records,deferred_background,consume_background
from astrbot_host.dsh.reply import deliver_report

class ReportGateTests(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.directory=tempfile.TemporaryDirectory();self.store=BridgeStore(Path(self.directory.name)/'bridge.sqlite3')
  self.service=NS(store=self.store,options={},client=NS(),_closed=False)
  self.session={'externalSessionId':'task','role_key':'role'}
 def tearDown(self):self.store.close();self.directory.cleanup()
 def report(self,id):
  r={'id':id,'owner':'owner','payload':{'kind':'turn_ended'}}
  self.store.enqueue(id,'owner','task',r['payload'])
  self.store.observe('owner','task','end_summary:'+id,{'summary':'work '+id,'evidence':['verified result'],'remaining':[]})
  return r
 async def test_denial_records_summary_without_second_summary_or_chat(self):
  r=self.report('denied')
  with patch('astrbot_host.dsh.report_gate.judge_completion',AsyncMock(return_value={'notify':False})) as judge,patch('astrbot_host.dsh.report_gate.model_json',AsyncMock(side_effect=AssertionError('must not compress on denial'))):
   self.assertIsNone(await prepare_end_report(self.service,self.session,r))
  self.assertEqual(len(deferred_records(self.store,'owner','task')),1)
  self.assertEqual(self.store.pending_reports(),[]);self.assertEqual(judge.await_count,1)
 async def test_positive_includes_compressed_background_and_reuses_retry(self):
  old=self.report('old');self.store.report_state('old','suppressed');current=self.report('new')
  self.store.observe('owner','task','end_judgment:milestone-v1:new',{'notify':True})
  with patch('astrbot_host.dsh.report_gate.model_json',AsyncMock(return_value={'summary':'之前解决了依赖问题'})) as summarize:
   material,ids=await prepare_end_report(self.service,self.session,current)
   again,again_ids=await prepare_end_report(self.service,self.session,current)
  self.assertEqual(ids,['old']);self.assertEqual(ids,again_ids);self.assertEqual(summarize.await_count,1)
  self.assertEqual(material['previous_unreported_background']['summary'],'之前解决了依赖问题')
  self.assertEqual(len(deferred_records(self.store,'owner','task')),1)
 async def test_confirmation_consumes_only_the_sent_batch(self):
  self.report('old');self.store.report_state('old','suppressed')
  self.report('newer');self.store.report_state('newer','suppressed')
  consume_background(self.store,'owner','task','sent',['old'])
  self.assertEqual([r['id'] for r in deferred_records(self.store,'owner','task')],['newer'])
 async def test_compression_failure_does_not_forward_raw_or_consume(self):
  self.report('old');self.store.report_state('old','suppressed')
  with patch('astrbot_host.dsh.report_gate.model_json',AsyncMock(side_effect=TimeoutError)):
   background,ids=await deferred_background(self.service,'owner',self.session,'positive')
  self.assertIsNone(background);self.assertEqual(ids,[]);self.assertEqual(len(deferred_records(self.store,'owner','task')),1)
 async def test_backlog_is_bounded_and_owner_task_isolated(self):
  for n in range(15):
   self.report(str(n));self.store.report_state(str(n),'suppressed')
  rows=deferred_records(self.store,'owner','task')
  self.assertEqual(len(rows),10);self.assertEqual(rows[0]['id'],'5')
  self.assertEqual(deferred_records(self.store,'other','task'),[])
  self.assertEqual(deferred_records(self.store,'owner','other'),[])
 async def test_actual_deliver_denial_never_prepares_event_or_chat(self):
  r=self.report('deny-deliver')
  self.service.live_report_binding=Mock(return_value=self.session)
  self.service.plugin=NS(staging=NS(session=NS(runtime=object()),target_for_event=Mock(side_effect=AssertionError('target before gate'))))
  modules={}
  def module(name,**values):
   m=types.ModuleType(name);m.__dict__.update(values);modules[name]=m
  build=AsyncMock(side_effect=AssertionError('chat construction must not run'))
  module('astrbot.core.agent.tool',ToolSet=object)
  module('astrbot.core.astr_main_agent',MainAgentBuildConfig=object,_get_session_conv=AsyncMock(),build_main_agent=build)
  module('astrbot.core.provider.entities',ProviderRequest=object)
  module('astrbot.core.message.message_event_result',ResultContentType=object)
  module('companion_v2.conversation.native_turns',end_inflight_turn=Mock(),has_inflight_turn=Mock(return_value=False))
  module('astrbot_host.core_reply',prepare_core_reply_event=Mock(),finish_core_reply_presence=Mock())
  module('astrbot_host.core_reply_segmentation',prepare_core_reply_segmentation=Mock())
  with patch.dict(sys.modules,modules),patch('astrbot_host.dsh.report_gate.judge_completion',AsyncMock(return_value={'notify':False})),patch('astrbot_host.dsh.reply.make_event',Mock(side_effect=AssertionError('event must not exist on denial'))):
   await deliver_report(self.service,self.session,r)
  build.assert_not_called();self.service.plugin.staging.target_for_event.assert_not_called()
  self.assertEqual(len(deferred_records(self.store,'owner','task')),1)

if __name__=='__main__':unittest.main()
