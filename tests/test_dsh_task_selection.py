import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from astrbot_host.dsh.task_selection import resolve_continue,consume_clarification
from astrbot_host.dsh.bridge import BridgeError
import test_dsh_service as fixtures
from test_dsh_service import FakeEvent,bound_session,OWNER_UMO

class SelectionRules(unittest.TestCase):
 def setUp(self):
  self.sessions=[{'externalSessionId':'a','title':'杂七杂八','role_key':'r','role_revision':1},{'externalSessionId':'b','title':'赛马娘脚本','role_key':'r','role_revision':1}]
  self.service=NS(store=NS(bindings=lambda owner:[(owner,s) for s in self.sessions]))
  self.context=NS(key='r',role_binding=NS(revision=1))
 def start(self):
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'修好了，帮我喊一声继续','b')
 def test_clarification_selects_unique_name_and_is_consumed(self):
  self.start();session,text,key=resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')
  self.assertEqual(session['externalSessionId'],'b');self.assertEqual(text,'继续')
  consume_clarification(self.service,key)
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')
 def test_bare_name_without_pending_cannot_authorize(self):
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')
 def test_model_cannot_override_original_name(self):
  self.start()
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','a')
 def test_expired_or_changed_bindings_refused(self):
  with patch('astrbot_host.dsh.task_selection.time.monotonic',return_value=0):self.start()
  with patch('astrbot_host.dsh.task_selection.time.monotonic',return_value=301):
   with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')
  self.start();self.sessions[1]['role_revision']=2
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')
 def test_same_message_explicit_name_continue(self):
  session,_,_=resolve_continue(self.service,'owner',self.context,'赛马娘脚本，继续','b')
  self.assertEqual(session['externalSessionId'],'b')
 def test_other_owner_and_duplicate_title_refused(self):
  self.start()
  with self.assertRaises(BridgeError):resolve_continue(self.service,'other',self.context,'赛马娘脚本','b')
  self.sessions[0]['title']='赛马娘脚本备份';self.start()
  with self.assertRaises(BridgeError):resolve_continue(self.service,'owner',self.context,'赛马娘脚本','b')

class ClarificationIntegration(unittest.IsolatedAsyncioTestCase):
 setUp = fixtures.DshServiceTests.setUp
 asyncTearDown = fixtures.DshServiceTests.asyncTearDown
 async def test_real_two_turn_selection_mutates_exactly_once(self):
  self.session['title']='杂七杂八';self.service.store.bind(OWNER_UMO,self.session)
  second={**bound_session('second'),'title':'赛马娘脚本'};self.service.store.bind(OWNER_UMO,second)
  first=await self.service.tool(FakeEvent('修好了，帮我喊一声继续',message_id='request'),'continue')
  self.assertFalse(first['ok']);self.assertEqual(self.client.effects,[])
  chosen=await self.service.tool(FakeEvent('赛马娘脚本',message_id='answer'),'continue',task_id='second')
  self.assertTrue(chosen['ok'],chosen);self.assertEqual(len(self.client.effects),1)
  self.assertEqual(self.client.effects[0][1]['externalSessionId'],'second')
  again=await self.service.tool(FakeEvent('赛马娘脚本',message_id='later'),'continue',task_id='second')
  self.assertFalse(again['ok']);self.assertEqual(len(self.client.effects),1)
