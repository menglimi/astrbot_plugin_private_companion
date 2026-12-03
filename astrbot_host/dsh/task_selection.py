"""Owner-grounded task-title selection and short-lived continue clarifications."""
import re
import time
from .bridge import BridgeError
from .control import authorize_control

TTL_SECONDS = 300


def title_key(text):
    return re.sub(r"[\s，,。.!！:：、？?]+", "", str(text or '')).casefold()


def explicit_continue(text):
    text = str(text or '').strip()
    # Acknowledge a completed repair only as a prefix to an explicit request.
    text = re.sub(r"^(?:修好了|已经修好了)[，,\s]+", '', text)
    text = re.sub(r"^帮我(?:喊|说|发)(?:一声|一句)?", '', text).strip()
    authorize_control(text, 'continue')
    return '继续'


def binding_signature(sessions):
    return sorted((s['externalSessionId'], str(s.get('role_key')), str(s.get('role_revision')),
                   str(s.get('platform_id')), str(s.get('account_id')), str(s.get('peer_id')))
                  for s in sessions)


def matching_title(text, sessions):
    query = title_key(text)
    if len(query) < 2:
        return []
    return [s for s in sessions if query == s['externalSessionId'].casefold()
            or query in title_key(s.get('title'))]


def resolve_continue(service, owner, context, original_text, task_id):
    sessions = [s for _, s in service.store.bindings(owner)]
    cache = getattr(service, '_continue_clarifications', None)
    if cache is None:
        cache = service._continue_clarifications = {}
    for key, item in list(cache.items()):
        if time.monotonic() - item['at'] > TTL_SECONDS:
            cache.pop(key, None)
    key = (owner, context.key, context.role_binding.revision)
    text = str(original_text or '').strip()
    # Exact ID-prefixed commands retain the existing command validator.
    if re.match(r'^DSH\s+session-|^DSH\s+\S+\s*[:：]', text, re.I):
        cache.pop(key, None)
        return None
    pending = cache.get(key)
    if pending and pending['bindings'] == binding_signature(sessions):
        matches = matching_title(text, sessions)
        if len(matches) == 1:
            chosen = matches[0]
            if task_id and task_id != chosen['externalSessionId']:
                raise BridgeError('本轮任务名与工具目标不一致，请重新选择。')
            return chosen, '继续', key
    # A same-message title plus explicit continue is also sufficient authority.
    for s in sessions:
        title = str(s.get('title') or '').strip()
        if title and text.casefold().startswith(title.casefold()):
            rest = text[len(title):].lstrip(' :：，,')
            try:
                explicit_continue(rest)
            except ValueError:
                continue
            if len(matching_title(title, sessions)) != 1:
                break
            if task_id and task_id != s['externalSessionId']:
                raise BridgeError('本轮任务名与工具目标不一致。')
            return s, '继续', key
    try:
        command = explicit_continue(text)
    except ValueError:
        # Bare names never authorize a mutation without a pending user request.
        if len(sessions) > 1:
            raise BridgeError('请明确说“任务名 继续”；如果刚才在选择任务，请先重新说“继续”。')
        return None
    if len(sessions) == 1:
        if task_id and task_id != sessions[0]['externalSessionId']:
            raise BridgeError('本轮指定的任务不在当前绑定中。')
        return sessions[0], command, key
    if len(sessions) > 1:
        cache[key] = {'at': time.monotonic(), 'bindings': binding_signature(sessions)}
        choices = '；'.join(str(s.get('title') or s['externalSessionId']) for s in sessions)
        raise BridgeError('需要选择任务：' + choices + '。请主人回复唯一的任务名称即可继续；不要让主人抄写任务ID。')
    return None


def consume_clarification(service, key):
    getattr(service, '_continue_clarifications', {}).pop(key, None)
