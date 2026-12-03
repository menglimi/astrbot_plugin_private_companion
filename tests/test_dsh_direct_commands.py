import asyncio,importlib,sys,types,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from astrbot_host.dsh.commands import parse_command,render_result,handle_command,is_direct_command
class Commands(unittest.IsolatedAsyncioTestCase):
 def test_literal_only(self):
  for text in ('DSH 列表','列出DSH任务','列出 DSH 任务','/dsh 列表'):
   self.assertEqual(parse_command(text),('list',''))
  self.assertEqual(parse_command('DSH 绑定 abc-1'),('bind','abc-1'))
  self.assertEqual(parse_command('DSH解绑 abc-1'),('unbind','abc-1'))
  self.assertEqual(parse_command('DSH 绑定'),('bind',''))
  for text in ('继续','帮我选选项a','任务完成','出错了','帮我列出DSH任务吧','DSH 绑定 abc extra','DSH继续'):
   self.assertIsNone(parse_command(text),text)
 def test_render(self):
  text=render_result({'ok':True,'tasks':[{'task_id':'abc','title':'Test','bound':True}]})
  self.assertIn('[已绑定]',text);self.assertIn('任务ID：abc',text)
  self.assertIn('没有可见任务',render_result({'ok':True,'tasks':[]}))
  self.assertIn('故障',render_result({'ok':False,'error':'故障'}))
 async def test_direct_authorized_and_stopped(self):
  state={}; context=NS(key='role'); prepared={'context':context}
  event=NS(message_str='DSH 列表',stop_event=Mock(),get_extra=lambda _:state,send=AsyncMock(),plain_result=lambda x:x)
  service=NS(allowed=Mock(return_value=True),tool=AsyncMock(return_value={'ok':True,'tasks':[]}))
  async def admission(*args):
   self.assertTrue(is_direct_command(event))
   return NS(failure=None,unwrap=lambda:prepared)
  stage=NS(target_for_event=Mock(return_value='target'),prepare_core_reply=AsyncMock(side_effect=admission),session=NS(runtime='runtime'))
  plugin=NS(_dsh_tasks=service,staging=stage,_core_reply_owner_token=lambda:'owner',_core_reply_delivery_callbacks=lambda *a,**kw:{'prepare_send':'must remove','on_sent':'must remove'})
  core=types.ModuleType('astrbot_host.core_reply');core.CORE_REPLY_CONTEXT_EXTRA='state';core.finish_core_reply_presence=Mock()
  def prepare(*args,**kwargs):
   self.assertIsNone(kwargs['prepare_send']);self.assertIsNone(kwargs['on_sent'])
  core.prepare_core_reply_event=prepare
  native=types.ModuleType('companion_v2.conversation.native_turns');native.end_inflight_turn=Mock()
  with patch.dict(sys.modules,{'astrbot_host.core_reply':core,'companion_v2.conversation.native_turns':native}):
   self.assertTrue(await handle_command(plugin,event))
  self.assertFalse(is_direct_command(event))
  event.stop_event.assert_called_once();event.send.assert_awaited_once();service.tool.assert_awaited_once_with(event,'list',task_id='')
  self.assertTrue(state['delivery_guard_active']);native.end_inflight_turn.assert_called_once()
 async def test_unauthorized_or_natural_falls_through(self):
  for text,allowed in [('DSH 列表',False),('继续',True)]:
   event=NS(message_str=text,stop_event=Mock())
   plugin=NS(_dsh_tasks=NS(allowed=lambda _:allowed))
   self.assertFalse(await handle_command(plugin,event));event.stop_event.assert_not_called()
if __name__=='__main__':unittest.main()
