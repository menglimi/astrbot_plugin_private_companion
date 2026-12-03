import asyncio,json,sys,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from astrbot_host.dsh.progress import select_progress,read_progress
from astrbot_host.dsh.summaries import detailed_requested,summarize_progress,judge_completion,model_json
class Store:
 def __init__(self):self.data={}
 def observation(self,*args):return self.data.get(args)
 def observe(self,*args):self.data[args[:3]]=args[3]
def snapshot(count=15):
 items=[{'type':'message','role':'assistant','status':'done','content':{'kind':'text','text':'x'*5000},'source':{'seq':i}} for i in range(count)]
 items += [{'type':'tool','content':{'name':'tool','arguments':'secret payload'},'source':{'seq':count+1}}]
 return {'items':items,'complete':True,'externalSessionId':'task'}
class Summaries(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.service=NS(options={},plugin=NS(config={'model':{'provider_id':'configured'}}),store=Store())
  self.session={'externalSessionId':'task','sessionId':'local','role_revision':'r1'}
 def test_explicit_detail(self):
  for text in ('再详细一些','请展开讲讲','看看最近十条回复','详细点'):
   self.assertTrue(detailed_requested(text),text)
  for text in ('看看进度','继续','不要详细说','不必查看最近十条回复'):
   self.assertFalse(detailed_requested(text),text)
 def test_projection_budgets(self):
  brief=select_progress(snapshot(),{'status':'idle'})
  self.assertEqual(len(brief['replies']),2);self.assertLessEqual(sum(len(r['text']) for r in brief['replies']),2040)
  detailed=select_progress(snapshot(),{},detailed=True)
  self.assertLessEqual(len(detailed['replies']),10)
  self.assertLessEqual(sum(len(r['text']) for r in detailed['replies']),12000)
  self.assertNotIn('statuses',detailed);self.assertNotIn('current_status',detailed)
 async def test_detailed_never_queries_state_or_notices(self):
  client=NS(snapshot=AsyncMock(return_value=snapshot()),request=AsyncMock(side_effect=AssertionError('not allowed')))
  result=await read_progress(client,self.session,detailed=True)
  client.request.assert_not_called();self.assertEqual(result['requested']['statuses'],0)
 async def test_summary_cache_and_short_result(self):
  progress=select_progress(snapshot(),{'status':'idle'})
  with patch('astrbot_host.dsh.summaries.model_json',AsyncMock(return_value={'summary':'已有进展，验证未完成','evidence':[],'remaining':['尚未验证']})) as model:
   first=await summarize_progress(self.service,'owner',self.session,progress)
   second=await summarize_progress(self.service,'owner',self.session,progress)
   self.assertEqual(first,second);self.assertEqual(model.await_count,1)
   self.assertNotIn('replies',first);self.assertNotIn('statuses',first)
 async def test_summary_failure_is_bounded_and_visible(self):
  progress=select_progress(snapshot(),{'status':'idle'});progress['pending']=[{'notice_id':'n','ui':'x'*50000}]
  with patch('astrbot_host.dsh.summaries.model_json',AsyncMock(side_effect=TimeoutError)):
   result=await summarize_progress(self.service,'owner',self.session,progress)
  self.assertTrue(result['summary_unavailable']);self.assertLess(len(json.dumps(result)),6000)
 async def test_judge_cannot_claim_success_without_evidence(self):
  with patch('astrbot_host.dsh.summaries.native_decision',AsyncMock(return_value={'status':'ok','completion':'supported','notify':True})):
   result=await judge_completion(self.service,{'evidence':[]})
  self.assertEqual(result['completion'],'unknown')
 async def test_judge_failure_suppresses_routine_notification(self):
  with patch('astrbot_host.dsh.summaries.native_decision',AsyncMock(side_effect=TimeoutError)):
   result=await judge_completion(self.service,{})
  self.assertFalse(result['notify']);self.assertEqual(result['completion'],'unknown')
 async def test_actual_model_call_has_no_history_or_tools(self):
  provider=NS(text_chat=AsyncMock(return_value=NS(completion_text='{"summary":"test"}',tools_call_name=[])))
  self.service.context=NS(get_provider_by_id=lambda identifier:provider)
  await model_json(self.service,'system',{'bounded':'data'})
  args=provider.text_chat.call_args.kwargs
  self.assertEqual(args['contexts'],[]);self.assertNotIn('func_tool',args);self.assertEqual(args['max_tokens'],1200)
 async def test_only_verified_completion_or_major_milestone_notifies(self):
  cases=[
   ('supported','completed',['all checks passed'],[],True),
   ('supported','completed',[],[],False),
   ('supported','completed',['some checks passed'],['remaining acceptance'],False),
   ('partial','major_progress',['core flow now passes'],['other work'],True),
   ('partial','major_progress',[],['other work'],False),
   ('partial','skip',['edited a small file'],['other work'],False),
   ('unknown','skip',[],[],False)]
  for completion,notification,evidence,remaining,expected in cases:
   with self.subTest(completion=completion,notification=notification,evidence=evidence,remaining=remaining):
    with patch('astrbot_host.dsh.summaries.native_decision',AsyncMock(return_value={'status':'ok','completion':completion,'notification':notification,'notify':notification!='skip'})):
     actual=await judge_completion(self.service,{'evidence':evidence,'remaining':remaining})
    self.assertEqual(actual['notify'],expected)
if __name__=='__main__':unittest.main()
