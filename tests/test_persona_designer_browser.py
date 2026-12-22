"""Optional real-browser checks. Install Playwright + Chromium to run these.

Only a synthetic Dashboard bridge is used; no AstrBot account or provider is called.
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
from threading import Thread
import unittest


PAGE_ROOT = Path(__file__).resolve().parents[1] / "pages" / "陪伴小屋"
HARNESS = r"""<!doctype html><html lang="zh-CN" data-room-ready><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="tokens.css">
<style>body{margin:0;background:var(--t-canvas);color:var(--t-text);font:14px system-ui}nav{padding:12px}
iframe{display:block;width:100%;border:0;min-height:800px}.product-workspace-loading{display:none}</style>
<script>
window.mock={hold:false,fail:false,saveFail:false,calls:[],reply:'先从她与你的关系开始。\n<svg onload="window.injected=true">只是设计材料</svg>'};
const clone=value=>JSON.parse(JSON.stringify(value));
window.AstrBotPluginPage={ready:async()=>({pluginName:'astrbot_plugin_private_companion'}),
apiGet:async(endpoint,body)=>{
  mock.calls.push({method:'GET',endpoint,body});
  if(endpoint==='page/targets')throw Object.assign(new Error('staging_not_initialized'),{code:'staging_not_initialized'});
  if(endpoint==='integration/manifest')return {extensions:[],providers:[]};
  if(endpoint==='page/display-preferences')return {preferences:null};
  if(endpoint==='persona-designer/options')return {models:[{id:'design-model',name:'共创模型'},{id:'design-model-2',name:'备用共创模型'}],
    personas:[{id:'configured',name:'配置人设',default:true},{id:'other',name:'另一人设'}],default_persona_id:'configured'};
  if(endpoint==='persona-designer/persona'){
    if(mock.personaFail)throw Object.assign(new Error('persona_designer_persona_missing'),{code:'persona_designer_persona_missing'});
    return {id:body.id,text:body.id==='other'?'另一人格住在海边。':'原文强调！ 原文强调！  \n\n'};
  }
  if(endpoint==='persona-designer/drafts')return {items:(await testSaved()).map(s=>({id:s.id,title:s.title,created_at:'2026-11-01T09:00:00Z'})),next_before:null};
  if(endpoint==='persona-designer/draft')return (await testSaved()).find(s=>s.id===body.id);
  return {};
},apiPost:async(endpoint,body)=>{
  mock.calls.push({method:'POST',endpoint,body:clone(body)});
  if(endpoint==='persona-designer/turn'){
    if(mock.fail)throw Object.assign(new Error('persona_designer_unavailable'),{code:'persona_designer_unavailable'});
    const result={reply:mock.reply,options:['搭档','朋友'],confirmed:body.state.confirmed||'关系：搭档',stage:'personality',
      draft:body.action==='draft'?'# 人设\n保留用户的原话。':body.state.draft,lorebook:body.state.lorebook};
    if(mock.hold)return new Promise(resolve=>{mock.release=()=>resolve({status:'ok',data:result});mock.cancel=()=>resolve({status:'error',message:'persona_designer_cancelled',data:{code:'persona_designer_cancelled'}})});
    return {status:'ok',data:result};
  }
  if(endpoint==='persona-designer/cancel'){mock.cancel?.();return {cancelled:true};}
  if(endpoint==='persona-designer/drafts'){
    await testSave(clone(body));
    if(mock.saveFail){mock.saveFail=false;throw Object.assign(new Error('bridge_timeout'),{code:'bridge_timeout'});}
    return {status:'ok',data:{id:body.id,title:body.title}};
  }
  return {};
}};
</script><script src="persona-designer-memory.js"></script><script src="product-page.js"></script></head>
<body><nav><button id="open" onclick="mountDesigner()">新的她</button><button id="other" onclick="CompanionProduct.unmountWorkspace();document.getElementById('area').innerHTML='<p id=core>主体页面正常</p>'">其他页面</button></nav>
<div id="area"></div><template data-workspace-bundle="designer"><script src="workspace-bundles/designer.js"></script></template>
<script>window.mountDesigner=()=>{document.getElementById('area').innerHTML=CompanionProduct.workspace('designer');CompanionProduct.mountWorkspace();};CompanionProduct.connect().then(mountDesigner);</script></body></html>"""


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_): pass


@unittest.skipUnless(importlib.util.find_spec("playwright"), "optional Playwright dependency is not installed")
class PersonaDesignerBrowserTests(unittest.TestCase):
    @classmethod
    def _cleanup_resources(cls):
        browser = getattr(cls, "browser", None)
        cls.browser = None
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        playwright = getattr(cls, "playwright", None)
        cls.playwright = None
        if playwright is not None:
            try:
                playwright.stop()
            except Exception:
                pass
        server = getattr(cls, "server", None)
        cls.server = None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        server_thread = getattr(cls, "server_thread", None)
        cls.server_thread = None
        if server_thread is not None:
            try:
                server_thread.join(timeout=2)
            except Exception:
                pass

    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.server = None
        cls.server_thread = None
        cls.playwright = None
        cls.browser = None
        try:
            cls.playwright = sync_playwright().start()
            executable = getattr(cls.playwright.chromium, "executable_path", "")
            if not executable or not Path(executable).is_file():
                raise unittest.SkipTest("Playwright Chromium browser is not installed")
            cls.browser = cls.playwright.chromium.launch(headless=True, args=["--no-sandbox"])
            cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(PAGE_ROOT)))
            cls.server_thread = Thread(target=cls.server.serve_forever, daemon=True)
            cls.server_thread.start()
            cls.url = f"http://127.0.0.1:{cls.server.server_port}/test-designer"
        except Exception as error:
            cls._cleanup_resources()
            if isinstance(error, unittest.SkipTest):
                raise
            message = str(error)
            if "Executable doesn't exist" in message or "playwright install" in message:
                raise unittest.SkipTest("Playwright Chromium browser is not installed") from error
            raise

    @classmethod
    def tearDownClass(cls):
        cls._cleanup_resources()

    def setUp(self):
        self.saved = {}
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 1000})
        self.context.set_default_timeout(8000)
        self.page = self.context.new_page()
        self.browser_errors = []
        self.page.on("pageerror", lambda error: self.browser_errors.append(str(error)))
        self.page.expose_function("testSaved", lambda: list(reversed(list(self.saved.values()))))
        self.page.expose_function("testSave", lambda snapshot: self.saved.setdefault(snapshot["id"], snapshot))
        self.page.route("**/test-designer", lambda route: route.fulfill(body=HARNESS, content_type="text/html"))
        self.page.goto(self.url)
        self.frame = self.page.frame_locator(".product-workspace-frame")
        self.frame.locator("#choose-model").wait_for()

    def tearDown(self):
        self.context.close()

    def choose_model(self):
        self.frame.locator("#choose-model").click()
        self.frame.locator("#model-select").select_option("design-model")
        self.frame.locator("#confirm-model").click()

    def wait_reply(self):
        self.frame.locator(".chat-message.assistant").first.wait_for()
        self.frame.locator("#send-turn:not([disabled])").wait_for()

    def load_persona(self, identifier):
        self.frame.locator("#choose-persona").click()
        self.frame.locator(f'[data-persona-card="{identifier}"]').click()
        self.frame.locator("#load-persona").click()

    def expand_source(self, target_frame=None):
        frame = target_frame or self.frame
        frame.locator("#source-summary-bar").wait_for(state="visible")
        toggle = frame.locator("#toggle-source-editor")
        if toggle.get_attribute("aria-expanded") != "true":
            toggle.click()
        frame.locator("#source-text").wait_for(state="visible")

    def prepare_existing_design(self):
        self.choose_model()
        self.load_persona("configured")
        self.frame.locator("#persona-dialog").wait_for(state="hidden")
        self.frame.locator("#chat-input").fill("只属于 A 的讨论")
        self.frame.locator("#send-turn").click()
        self.wait_reply()
        self.frame.locator("#confirmed").fill("只属于 A 的设定")
        self.frame.locator("#draft-text").fill("只属于 A 的正文")
        self.frame.locator(".lorebook-panel summary").click()
        self.frame.locator("#lorebook").fill("只属于 A 的背景")
        self.frame.locator("#chat-input").fill("A 尚未发送的想法")

    def assert_existing_design(self):
        self.assertEqual(self.frame.locator("#source-text").input_value(), "原文强调！ 原文强调！  \n\n")
        for selector, value in (("#confirmed", "只属于 A 的设定"), ("#draft-text", "只属于 A 的正文"),
                                ("#lorebook", "只属于 A 的背景"), ("#chat-input", "A 尚未发送的想法")):
            self.assertEqual(self.frame.locator(selector).input_value(), value)
        self.assertEqual(self.frame.locator(".chat-message").count(), 2)

    def test_switch_persona_cancel_then_confirm_starts_fresh_and_saved_a_is_recoverable(self):
        self.prepare_existing_design()
        self.load_persona("other")
        dialog = self.frame.locator("#switch-persona-dialog")
        dialog.wait_for(state="visible")
        self.assertIn("保存草稿", dialog.inner_text())
        dialog.locator("[data-close]").click()
        self.assert_existing_design()
        self.assertFalse(self.page.evaluate("mock.calls.some(c=>c.endpoint==='persona-designer/persona'&&c.body.id==='other')"))
        self.frame.locator("#save-draft").click()
        self.frame.locator("#draft-title").fill("人格 A 初稿")
        self.frame.locator("#confirm-save").click()
        self.frame.locator("#notice").filter(has_text="已保存").wait_for()
        original_snapshot = json.loads(json.dumps(self.saved))

        self.load_persona("other")
        self.frame.locator("#confirm-persona-switch").click()
        self.frame.locator("#switch-persona-dialog").wait_for(state="hidden")
        self.assertEqual(self.frame.locator("#source-text").input_value(), "另一人格住在海边。")
        for selector in ("#confirmed", "#draft-text", "#lorebook", "#chat-input"):
            self.assertEqual(self.frame.locator(selector).input_value(), "")
        self.assertEqual(self.frame.locator(".chat-message").count(), 0)
        self.assertEqual(self.frame.locator('[aria-current="step"]').get_attribute("data-stage"), "positioning")
        self.assertIn("共创模型", self.frame.locator("#choose-model").inner_text())
        self.frame.locator("#chat-input").fill("开始设计 B")
        self.frame.locator("#send-turn").click()
        self.wait_reply()
        sent = self.page.evaluate("mock.calls.filter(c=>c.endpoint==='persona-designer/turn').at(-1).body.state")
        self.assertEqual(sent["source_persona_id"], "other")
        self.assertEqual(sent["messages"], [{"role": "user", "content": "开始设计 B"}])
        self.assertNotIn("属于 A", json.dumps(sent, ensure_ascii=False))
        self.assertEqual(self.saved, original_snapshot)
        self.frame.locator("#open-drafts").click()
        self.frame.locator(".saved-item button").click()
        self.frame.locator("#drafts-dialog").wait_for(state="hidden")
        self.assert_existing_design()
        self.assertIn("configured", self.frame.locator("#source-label").inner_text())
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_failed_persona_switch_keeps_all_previous_edits(self):
        self.prepare_existing_design()
        self.page.evaluate("mock.personaFail=true")
        self.load_persona("other")
        self.frame.locator("#confirm-persona-switch").click()
        self.frame.locator("#notice.error").wait_for(state="visible")
        self.assert_existing_design()
        self.assertIn("configured", self.frame.locator("#source-label").inner_text())
        self.assertFalse(self.saved)

    def test_reloading_same_persona_preserves_design(self):
        self.prepare_existing_design()
        self.load_persona("configured")
        self.frame.locator("#persona-dialog").wait_for(state="hidden")
        self.assert_existing_design()

    def test_loading_persona_over_pasted_source_requires_confirmation(self):
        self.choose_model()
        self.frame.locator("#quick-reset").click()
        self.frame.locator("#confirm-reset").click()
        self.frame.locator('[data-mode="create"]').click()
        self.frame.locator("#chat-input").fill("从零模式的独立想法")
        self.frame.locator('[data-mode="optimize"]').click()
        self.frame.locator("#source-text").fill("手动粘贴的人设")
        self.frame.locator("#draft-text").fill("手工编辑的初稿")
        self.load_persona("configured")
        self.frame.locator("#switch-persona-dialog [data-close]").click()
        self.assertEqual(self.frame.locator("#source-text").input_value(), "手动粘贴的人设")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "手工编辑的初稿")
        self.load_persona("configured")
        self.frame.locator("#confirm-persona-switch").click()
        self.frame.locator("#switch-persona-dialog").wait_for(state="hidden")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "")
        self.frame.locator('[data-mode="create"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "从零模式的独立想法")

    def test_late_reply_modes_and_inputs_survive_internal_navigation_without_autosave(self):
        self.choose_model()
        self.frame.locator("#choose-persona").click()
        self.assertEqual(self.frame.locator("#persona-select").input_value(), "configured")
        self.frame.locator("#load-persona").click()
        self.frame.locator("#persona-dialog").wait_for(state="hidden")
        self.assertEqual(self.frame.locator("#source-text").input_value(), "原文强调！ 原文强调！  \n\n")
        self.page.evaluate("mock.hold=true")
        self.frame.locator("#chat-input").fill("先保留她的嘴硬。")
        self.frame.locator("#send-turn").click()
        self.page.wait_for_function("typeof mock.release==='function'")
        self.frame.locator("#chat-input").fill("下一条还没发完")
        self.page.locator("#other").click()
        self.assertEqual(self.page.locator("#core").inner_text(), "主体页面正常")
        self.page.evaluate("mock.release()")
        self.page.locator("#open").click(); self.wait_reply()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "下一条还没发完")
        self.assertIn("<svg", self.frame.locator(".chat-message.assistant").inner_text())
        self.assertIsNone(self.page.evaluate("window.injected"))
        self.frame.locator('[data-mode="create"]').click()
        self.frame.locator("#chat-input").fill("从零模式的想法")
        self.frame.locator('[data-mode="optimize"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "下一条还没发完")
        calls = self.page.evaluate("mock.calls.filter(c=>c.method==='POST'&&c.endpoint.startsWith('persona-designer/'))")
        self.assertEqual([c["endpoint"] for c in calls], ["persona-designer/turn"])
        self.assertFalse(self.saved)
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_real_cottage_entry_mounts_both_modes_and_keeps_new_design_on_return(self):
        self.page.add_init_script(HARNESS.split("<script>", 1)[1].split("</script>", 1)[0])
        self.page.goto(self.url.replace("test-designer", "index.html#manage/governance/questionnaire"))
        self.page.wait_for_function("typeof window.navigate==='function'")
        self.page.evaluate("document.documentElement.dataset.roomReady='';document.documentElement.dataset.themeReady='';CompanionProduct.setAppearance('motion','off');navigate('manage','governance','questionnaire')")
        self.assertEqual(self.page.locator("#self-tab-questionnaire").inner_text(), "人格处理")
        self.page.locator('[data-persona-recreation="create"]').click()
        designer = self.page.frame_locator('[data-workspace="designer"] iframe')
        designer.locator("#chat-input").wait_for()
        self.assertFalse(designer.locator(".mode-switch").is_visible())
        self.assertFalse(designer.locator("#source-panel").is_visible())
        designer.locator("#chat-input").fill("从零设计的想法")
        designer.locator("#choose-model").click()
        designer.locator("#model-select").select_option("design-model")
        designer.locator("#confirm-model").click()
        self.page.locator('[data-persona-recreation="optimize"]').click()
        self.expand_source(designer)
        designer.locator("#source-text").fill("切换问卷后也要保留的原文")
        designer.locator("#chat-input").fill("优化模式的想法")
        self.assertFalse(designer.locator(".mode-switch").is_visible())
        self.assertIn("共创模型", designer.locator("#choose-model").inner_text())
        self.page.locator('[data-persona-recreation="create"]').click()
        designer.locator("#chat-input").wait_for()
        self.assertFalse(designer.locator("#source-panel").is_visible())
        self.assertEqual(designer.locator("#chat-input").input_value(), "从零设计的想法")
        designer.locator("#send-turn").click()
        designer.locator(".chat-message.assistant").wait_for()
        self.assertEqual(self.page.evaluate("mock.calls.find(c=>c.endpoint==='persona-designer/turn').body.state.mode"), "create")
        self.page.locator('[data-persona-recreation="questionnaire"]').click()
        self.assertEqual(self.page.locator('[data-persona-recreation="questionnaire"]').get_attribute("aria-selected"), "true")
        self.page.locator('[data-persona-recreation="optimize"]').click()
        designer.locator("#source-summary-bar").wait_for()
        self.assertEqual(designer.locator("#source-text").input_value(), "切换问卷后也要保留的原文")
        self.assertEqual(designer.locator("#chat-input").input_value(), "优化模式的想法")
        # Beginner pain-point quick chips are rendered in optimize mode before first turn
        self.assertIn("说话太像 AI 客服", designer.locator("#suggestions").inner_text())
        self.assertFalse(self.saved)
        self.assertFalse(self.browser_errors, self.browser_errors)
        self.page.screenshot(path="/tmp/companion-persona-designer-preview/cottage-integration.png", full_page=True)

    def test_explicit_save_restores_conversation_edits_model_and_unsent_input_after_refresh(self):
        self.choose_model(); self.frame.locator('[data-mode="create"]').click()
        self.frame.locator("#chat-input").fill("她是一个登山搭档")
        self.frame.locator("#send-turn").click(); self.wait_reply()
        self.frame.locator("#chat-input").fill("还没发送")
        self.frame.locator("#generate-draft").click()
        self.page.wait_for_function("mock.calls.filter(c=>c.endpoint==='persona-designer/turn').length===2")
        self.frame.locator("#send-turn:not([disabled])").wait_for()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "还没发送")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "# 人设\n保留用户的原话。")
        self.frame.locator("#draft-text").fill("手改的正文，保留！保留！  \n")
        self.frame.locator(".lorebook-panel summary").click()
        self.frame.locator("#lorebook").fill("长篇背景")
        self.frame.locator("#save-draft").click()
        self.frame.locator("#draft-title").fill("登山搭档初稿")
        self.frame.locator("#confirm-save").click()
        self.page.wait_for_function("mock.calls.some(c=>c.endpoint==='persona-designer/drafts'&&c.method==='POST')")
        self.frame.locator("#notice").filter(has_text="已保存").wait_for()
        self.assertEqual(len(self.saved), 1)
        self.page.reload()
        self.frame.locator("#source-summary-bar").wait_for()
        # Default available model is auto-preselected after reload (zero disabled landing screen)
        self.frame.locator("#send-turn:not([disabled])").wait_for()
        self.assertIn("共创模型", self.frame.locator("#choose-model").inner_text())
        # F5 reload preserves create-mode local draft automatically, and quick-reset clears it cleanly
        self.frame.locator('[data-mode="create"]').click()
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "手改的正文，保留！保留！  \n")
        self.frame.locator("#quick-reset").click()
        self.frame.locator("#confirm-reset").click()
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "")
        self.frame.locator("#open-drafts").click()
        self.frame.locator(".saved-item button").click()
        self.frame.locator("#drafts-dialog").wait_for(state="hidden")
        self.assertEqual(self.frame.locator('[data-mode="create"]').get_attribute("aria-pressed"), "true")
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "还没发送")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "手改的正文，保留！保留！  \n")
        self.assertEqual(self.frame.locator("#lorebook").input_value(), "长篇背景")
        self.assertIn("共创模型", self.frame.locator("#choose-model").inner_text())
        self.assertEqual(self.frame.locator(".chat-message").count(), 4)
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_restoring_other_mode_draft_updates_cottage_entry_and_preserves_both_sessions(self):
        self.page.add_init_script(HARNESS.split("<script>", 1)[1].split("</script>", 1)[0])
        self.page.goto(self.url.replace("test-designer", "index.html#manage/governance/questionnaire"))
        self.page.locator('[data-persona-recreation="create"]').click()
        designer = self.page.frame_locator('[data-workspace="designer"] iframe')
        designer.locator("#chat-input").fill("已保存的从零设计想法")
        designer.locator("#save-draft").click()
        designer.locator("#draft-title").fill("从零设计草稿")
        designer.locator("#confirm-save").click()
        designer.locator("#notice").filter(has_text="已保存").wait_for()
        self.page.locator('[data-persona-recreation="optimize"]').click()
        self.expand_source(designer)
        designer.locator("#source-text").fill("优化模式的原文")
        designer.locator("#open-drafts").click()
        designer.locator(".saved-item button").click()
        designer.locator("#notice").filter(has_text="已读取").wait_for()
        self.page.locator('[data-persona-recreation="create"][aria-selected="true"]').wait_for()
        self.assertFalse(designer.locator(".mode-switch").is_visible())
        self.assertFalse(designer.locator("#source-panel").is_visible())
        self.assertEqual(designer.locator("#chat-input").input_value(), "已保存的从零设计想法")
        self.assertEqual(self.page.locator('[data-workspace="designer"]').get_attribute("data-workspace-tab"), "create")
        self.page.locator('[data-persona-recreation="questionnaire"]').click()
        self.page.locator('[data-persona-recreation="create"]').click()
        designer.locator("#chat-input").wait_for()
        self.assertEqual(designer.locator("#chat-input").input_value(), "已保存的从零设计想法")
        self.page.locator('[data-persona-recreation="optimize"]').click()
        designer.locator("#source-summary-bar").wait_for()
        self.assertEqual(designer.locator("#source-text").input_value(), "优化模式的原文")
        self.assertEqual(len(self.saved), 1)
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_edited_lookup_failure_sends_only_current_input_and_keeps_draft(self):
        self.frame.locator("#source-label").filter(has_text="configured").wait_for()
        self.frame.locator("#draft-text").fill("保留原稿")
        chat = self.frame.locator("#chat-input")
        chat.fill("帮我查一下角色资料")
        self.page.evaluate("mock.fail=true")
        chat.press("Control+Enter")
        self.frame.locator("#retry-turn").wait_for(state="visible")
        self.assertTrue(self.frame.locator(".dialogue #notice.error").is_visible())
        self.assertEqual(chat.input_value(), "帮我查一下角色资料")
        chat.fill("先改得可爱一点")
        self.assertTrue(self.frame.locator("#retry-turn").is_hidden())
        self.page.evaluate("mock.fail=false")
        chat.press("Control+Enter")
        self.wait_reply()
        messages = self.page.evaluate("mock.calls.filter(c=>c.endpoint==='persona-designer/turn').at(-1).body.state.messages")
        self.assertEqual(messages, [{"role": "user", "content": "先改得可爱一点"}])
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "保留原稿")
        self.assertEqual(chat.input_value(), "")

    def test_cancelled_lookup_late_answer_cannot_replace_next_turn(self):
        self.frame.locator("#source-label").filter(has_text="configured").wait_for()
        self.page.evaluate("mock.hold=true")
        chat = self.frame.locator("#chat-input")
        chat.fill("查世界背景")
        chat.press("Control+Enter")
        self.page.wait_for_function("typeof mock.release === 'function'")
        # The server accepts the stop request while its original response is still in transit.
        self.page.evaluate("mock.cancel = () => {}")
        self.frame.locator("#stop-turn").press("Enter")
        self.frame.locator("#retry-turn").wait_for(state="visible")
        self.page.evaluate("mock.hold=false; mock.reply='按新要求改好了'")
        chat.fill("用现有材料改称呼")
        chat.press("Control+Enter")
        self.wait_reply()
        self.page.evaluate("mock.release()")
        self.page.wait_for_function("""() => {
            const id = mock.calls.find(c => c.endpoint === 'persona-designer/turn').body.request_id;
            return CompanionPersonaDesignerMemory.handle('GET', 'designer/client-result', {id:'turn:'+id}).status !== 'pending';
        }""")
        self.assertEqual(self.frame.locator(".chat-message.user p").all_text_contents(), ["用现有材料改称呼"])
        self.assertEqual(self.frame.locator(".chat-message.assistant p").all_text_contents(), ["按新要求改好了"])
        self.assertFalse(self.browser_errors)

    def test_model_error_stop_and_uncertain_save_retain_edits_and_core_is_usable(self):
        self.choose_model(); self.frame.locator('[data-mode="create"]').click()
        self.frame.locator("#chat-input").fill("保持这句话")
        self.frame.locator("#draft-text").fill("原稿")
        self.page.evaluate("mock.fail=true")
        self.frame.locator("#send-turn").click()
        self.frame.locator("#retry-turn").wait_for(state="visible")
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "保持这句话")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "原稿")
        self.page.evaluate("mock.fail=false;mock.hold=true")
        self.frame.locator("#choose-model").click()
        self.frame.locator("#model-select").select_option("design-model-2")
        self.frame.locator("#confirm-model").click()
        self.frame.locator("#retry-turn").click()
        self.page.wait_for_function("typeof mock.cancel==='function'")
        self.frame.locator("#stop-turn").click()
        self.frame.locator("#notice").filter(has_text="已停止").wait_for()
        self.assertEqual(self.page.evaluate("mock.calls.filter(c=>c.endpoint==='persona-designer/turn').at(-1).body.state.provider_id"), "design-model-2")
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "保持这句话")
        self.page.evaluate("mock.saveFail=true")
        self.frame.locator("#save-draft").click(); self.frame.locator("#confirm-save").click()
        self.frame.locator("#retry-save").wait_for(state="visible")
        self.frame.locator("#retry-save").click()
        self.frame.locator("#notice").filter(has_text="已保存").wait_for()
        self.assertEqual(len(self.saved), 1, "a timed-out save retries the same immutable version")
        self.page.evaluate("delete window.CompanionPersonaDesignerMemory")
        self.page.locator("#other").click(); self.page.locator("#open").click()
        self.frame.locator("#notice.error").wait_for(state="visible")
        self.page.locator("#other").click()
        self.assertEqual(self.page.locator("#core").inner_text(), "主体页面正常")

    def test_themes_density_mobile_layout_and_mode_isolated_local_storage(self):
        for width, theme in ((1280, "courtyard"), (1280, "night"), (390, "dawn"), (360, "dusk"), (320, "contrast")):
            self.page.set_viewport_size({"width": width, "height": 1100})
            self.page.evaluate("theme=>{CompanionProduct.setAppearance('motion','off');CompanionProduct.setAppearance('theme',theme);CompanionProduct.setAppearance('density','compact');CompanionProduct.setAppearance('radius','round');CompanionProduct.setAppearance('typeScale','l');}", theme)
            frame = self.page.frames[1]
            frame.wait_for_function("theme=>document.documentElement.dataset.theme===theme", arg=theme)
            self.assertLessEqual(frame.evaluate("document.body.scrollWidth"), width)
            self.assertEqual(frame.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--pad').trim()"), "14px")
            artifacts = Path("/tmp/companion-persona-designer-preview")
            artifacts.mkdir(exist_ok=True)
            self.frame.locator("main").screenshot(path=str(artifacts / f"{theme}-{width}.png"))
        # Mode-isolated localStorage auto-sync survives F5 reload, and quick-reset clears it
        self.expand_source()
        self.frame.locator("#source-text").fill("跨刷新保留的优化人设材料")
        self.frame.locator('[data-mode="create"]').click()
        self.frame.locator("#chat-input").fill("仅属于创建模式的草稿想法")
        storage = self.page.evaluate("JSON.stringify({local:{...localStorage}})")
        self.assertIn("companion.persona-designer.v1.optimize", storage)
        self.assertIn("companion.persona-designer.v1.create", storage)
        self.page.goto("about:blank"); self.page.goto(self.url)
        self.frame.locator("#source-summary-bar").wait_for()
        self.assertEqual(self.frame.locator("#source-text").input_value(), "跨刷新保留的优化人设材料")
        self.frame.locator('[data-mode="create"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "仅属于创建模式的草稿想法")
        self.frame.locator("#quick-reset").click()
        self.frame.locator("#confirm-reset").click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "")
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_persona_picker_keyboard_navigation_and_background_mode_local_sync(self):
        # 1. Card picker keyboard accessibility: hidden select excluded from tab order,
        #    ArrowDown/Home/End move roving tabindex, Enter selects without losing focus.
        self.frame.locator("#choose-persona").click()
        self.frame.locator("#persona-dialog").wait_for(state="visible")
        self.assertEqual(self.frame.locator("#persona-select").get_attribute("tabindex"), "-1")
        self.assertEqual(self.frame.locator("#persona-select").get_attribute("aria-hidden"), "true")
        self.assertIsNone(self.frame.locator("#persona-select").get_attribute("required"))
        first_card = self.frame.locator('#persona-card-grid .persona-pick-card[data-persona-card="configured"]')
        first_card.focus()
        self.assertEqual(first_card.get_attribute("tabindex"), "0")
        self.page.keyboard.press("ArrowDown")
        second_card = self.frame.locator('#persona-card-grid .persona-pick-card[data-persona-card="other"]')
        self.assertEqual(second_card.get_attribute("tabindex"), "0")
        self.assertTrue(second_card.evaluate("el => el === document.activeElement"))
        self.page.keyboard.press("Enter")
        selected_other = self.frame.locator('#persona-card-grid .persona-pick-card[data-persona-card="other"]')
        self.assertEqual(selected_other.get_attribute("aria-selected"), "true")
        self.assertTrue(selected_other.evaluate("el => el === document.activeElement"),
                        "focus must stay on the selected persona card after repaint")
        self.frame.locator('#persona-dialog [data-close]').first.click()
        self.frame.locator("#persona-dialog").wait_for(state="hidden")

        # 2. Background mode completion while user switched to another mode still syncs localStorage
        self.frame.locator('[data-mode="create"]').click()
        self.page.evaluate("mock.hold=true")
        self.frame.locator("#generate-draft").click()
        self.page.wait_for_function("typeof mock.release==='function'")
        self.frame.locator('[data-mode="optimize"]').click()
        self.page.evaluate("mock.release()")
        self.frame.locator("#notice").filter(has_text="本轮已完成").wait_for()
        # Verify companion.persona-designer.v1.create was written while optimize was active
        saved_create = self.page.evaluate("localStorage.getItem('companion.persona-designer.v1.create')")
        self.assertIsNotNone(saved_create)
        self.assertIn("保留用户的原话", saved_create)
        # F5 reload while still in optimize mode must retain the background-completed create draft & reply
        self.page.reload()
        self.frame.locator("#source-summary-bar").wait_for()
        self.frame.locator('[data-mode="create"]').click()
        self.assertIn("先从她与你的关系开始", self.frame.locator(".chat-message.assistant").inner_text())
        self.assertEqual(self.frame.locator("#confirmed").input_value(), "关系：搭档")
        self.assertEqual(self.frame.locator("#draft-text").input_value(), "# 人设\n保留用户的原话。")
        self.assertFalse(self.browser_errors, self.browser_errors)

    def test_redesigned_toolbar_collapsed_source_strip_and_stage_placeholder_ux(self):
        # 1. Auto-preloaded optimize persona collapses into single-row ready summary strip so dialogue stays first-screen.
        self.frame.locator("#source-label").filter(has_text="configured").wait_for()
        self.assertEqual(self.frame.locator("#toggle-source-editor").get_attribute("aria-expanded"), "false")
        self.assertFalse(self.frame.locator("#source-editor-body").is_visible())
        self.assertTrue(self.frame.locator("#suggestions").is_visible())
        self.assertIn("说话太像 AI 客服", self.frame.locator("#suggestions").inner_text())
        # Clicking expand reveals source editor cleanly; clicking again collapses back.
        self.frame.locator("#toggle-source-editor").click()
        self.assertEqual(self.frame.locator("#toggle-source-editor").get_attribute("aria-expanded"), "true")
        self.assertTrue(self.frame.locator("#source-text").is_visible())
        self.frame.locator("#toggle-source-editor").click()
        self.assertFalse(self.frame.locator("#source-editor-body").is_visible())
        # Clearing source auto-expands editor so user can paste immediately.
        self.frame.locator("#quick-reset").click()
        self.frame.locator("#confirm-reset").click()
        self.assertTrue(self.frame.locator("#source-text").is_visible())
        self.assertEqual(self.frame.locator("#toggle-source-editor").get_attribute("aria-expanded"), "true")

        # 2. Long model name stays strictly single-line equal height with toolbar action buttons (no 2-line wrap distortion).
        self.page.evaluate("""() => {
          const oldGet = window.AstrBotPluginPage.apiGet;
          window.AstrBotPluginPage.apiGet = async (endpoint, body) => {
            if (endpoint === 'persona-designer/options') {
              return {
                models: [{id: 'ultra-long-provider', name: 'UltraLongGateway-1/[AntiTruncate] gemini-3.8-flash-experimental-preview-20261127'}],
                personas: [{id: 'configured', name: '配置人设', default: true}],
                default_persona_id: 'configured',
              };
            }
            return oldGet(endpoint, body);
          };
        }""")
        self.frame.locator("#choose-model").click()
        self.frame.locator("#refresh-options").click()
        self.frame.locator("#model-select").select_option("ultra-long-provider")
        self.frame.locator("#confirm-model").click()
        model_box = self.frame.locator("#choose-model").bounding_box()
        drafts_box = self.frame.locator("#open-drafts").bounding_box()
        self.assertIsNotNone(model_box)
        self.assertIsNotNone(drafts_box)
        self.assertLessEqual(model_box["height"], 40, f"model pill must stay single-line, got {model_box}")
        self.assertLessEqual(abs(model_box["height"] - drafts_box["height"]), 2,
                             f"model pill height ({model_box['height']}) must match action button height ({drafts_box['height']})")
        self.assertIn("UltraLongGateway-1", self.frame.locator("#choose-model").get_attribute("title") or "")
        # Zero trailing comma regression in toolbar note text.
        toolbar_text = self.frame.locator(".designer-toolbar").inner_text()
        self.assertNotIn("留档，", toolbar_text)

        # 3. Create mode: clicking stages never pollutes chat-input with mismatched stage text; updates placeholder & guide instead.
        self.frame.locator('[data-mode="create"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "")
        self.frame.locator('[data-stage="personality"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "")
        self.assertIn("性格与反差", self.frame.locator(".empty-stage-pill").inner_text())
        personality_ph = self.frame.locator("#chat-input").get_attribute("placeholder") or ""
        self.frame.locator('[data-stage="positioning"]').click()
        self.assertEqual(self.frame.locator("#chat-input").input_value(), "")
        self.assertIn("定位与关系", self.frame.locator(".empty-stage-pill").inner_text())
        positioning_ph = self.frame.locator("#chat-input").get_attribute("placeholder") or ""
        self.assertNotEqual(personality_ph, positioning_ph)
        self.assertFalse(self.browser_errors, self.browser_errors)


if __name__ == "__main__":
    unittest.main()
