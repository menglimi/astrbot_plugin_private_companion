import asyncio,json,unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock,patch
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import DEFAULTS
from companion_v2.decision.client import LayaClientError

def result(completion='unknown',notification='completed'):
 return {'answers':{'completion':{'type':'choice','choice':completion},'notification':{'type':'choice','choice':notification}}}
class NativeDshDecision(unittest.IsolatedAsyncioTestCase):
 async def test_remote_reuses_transport_and_validates_both_questions(self):
  client=object.__new__(LayaDecisionClient);client.mode='remote';client.model='existing-model'
  client._post=AsyncMock(return_value=json.dumps(result('partial','skip')));client._parse_body=json.loads
  actual=await client.classify_dsh_task({'summary':'正在处理','remaining':['待验证']})
  self.assertEqual(actual,{'completion':'partial','notify':False,'notification':'skip'})
  state,questions=client._post.call_args.args
  self.assertEqual(set(questions),{'completion','notification'});self.assertIn('正在处理',state)
  self.assertNotIn('state',client.last_trace['request'])
 async def test_malformed_choice_is_refused(self):
  client=object.__new__(LayaDecisionClient);client.mode='remote';client.model='existing'
  client._post=AsyncMock(return_value=json.dumps(result('approved','send')));client._parse_body=json.loads
  with self.assertRaises(LayaClientError):await client.classify_dsh_task({'summary':'test'})
 async def test_local_reuses_inference_worker(self):
  client=object.__new__(LayaDecisionClient);client.mode='local';client.model='existing';client.local_model_path='';client.timeout_seconds=10
  with patch('astrbot_host.laya_client._require_cuda'),patch('astrbot_host.laya_client.local_runtime_status',return_value={'local_runtime_state':'ready'}),patch('astrbot_host.laya_client._run_local_predict',AsyncMock(return_value=(result('supported'),{}))) as infer:
   actual=await client.classify_dsh_task({'summary':'验证已通过'})
  self.assertEqual(actual,{'completion':'supported','notify':True,'notification':'completed'});self.assertEqual(infer.await_count,1)
 async def test_service_respects_disabled_global_decision(self):
  service=object.__new__(LayaDecisionService);service.store=NS(raw=lambda:{'enabled':False});service._client=Mock(side_effect=AssertionError('must not call'))
  self.assertEqual((await service.classify_dsh_task({}))['status'],'skipped');service._client.assert_not_called()
 async def test_service_uses_existing_global_client_configuration(self):
  settings={**DEFAULTS,'enabled':True,'mode':'remote','endpoint':'http://localhost/test','remote_model':'existing-decision-model'}
  service=object.__new__(LayaDecisionService);service.store=NS(raw=lambda:settings);service._record=Mock()
  client=NS(classify_dsh_task=AsyncMock(return_value={'completion':'unknown','notify':True}))
  calls=[]
  def factory(**kwargs):calls.append(kwargs);return client
  service.client_factory=factory
  actual=await service.classify_dsh_task({'summary':'完成待确认'})
  self.assertEqual(actual['status'],'ok');self.assertEqual(calls[0]['model'],'existing-decision-model');self.assertEqual(calls[0]['mode'],'remote')
if __name__=='__main__':unittest.main()
