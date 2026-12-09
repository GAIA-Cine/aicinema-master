#!/usr/bin/env python3
"""本地合約、請求及檔案雜湊驗證；不解讀媒體、不連網、不生成、不驗證人類授權。Python 3.9+。"""
import argparse
import hashlib
import importlib.util
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

_timing_spec = importlib.util.spec_from_file_location('aicinema_timing', Path(__file__).with_name('check_timing.py'))
_timing_module = importlib.util.module_from_spec(_timing_spec)
_timing_spec.loader.exec_module(_timing_module)

GATES = ('source', 'reference_identity', 'camera_and_blocking',
         'action_feasibility', 'prompt_consistency', 'live_schema', 'cross_shot_continuity')
MODELS = {
    'seedance_2_0': {'seconds': (4, 15), 'modes': ('std', 'fast'), 'images': 9, 'videos': 3, 'audio': 3},
    'seedance_2_5': {'seconds': (4, 30), 'modes': ('t2v', 'omni_reference'), 'images': 30, 'videos': 10, 'audio': 10},
    # Higgsfield happy_wan／happy_wan_prime，2026-12-09 `higgsfield model get`；Prime 只差價格與速度。
    'happy_wan': {'seconds': (2, 45), 'modes': ('generate',), 'images': 50, 'videos': 10, 'audio': 10},
}
MODELS['happy_wan_prime'] = MODELS['happy_wan']
HAPPY_WAN = ('happy_wan', 'happy_wan_prime')
# 合約欄位白名單；count 是合約中繼資料，CLI 送出時去掉。
HAPPY_WAN_KEYS = {'model', 'mode', 'duration', 'resolution', 'aspect_ratio', 'generate_audio', 'count'}
RATIOS = ('auto', '16:9', '9:16', '4:3', '3:4', '1:1', '21:9')
ROLES = {'image': 'Image', 'start_image': 'Image', 'end_image': 'Image', 'video': 'Video', 'audio': 'Audio'}
PLAN_KEYS = ('contract_version', 'shot_id', 'example_only', 'source', 'duration_seconds',
             'blockout_duration_locked', 'blockout_duration_seconds', 'camera', 'settings', 'references',
             'required_entities', 'initial_state', 'invariants', 'state_rules', 'guards', 'beats',
             'required_final_state', 'bridge', 'hard_locks', 'risks', 'prompt', 'destination', 'behavior', 'spatial',
             'preflight', 'review', 'timing')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def fingerprint(d):
    """鎖定請求與創作合約及報價，不產生核准或支付。陣列順序保留。"""
    a = d.get('approval', {})
    bound = {k: d.get(k) for k in PLAN_KEYS}
    bound['quote'] = {k: a.get(k) for k in ('quote_ref', 'quoted_credits', 'billing')}
    return hashlib.sha256(canonical(bound).encode('utf-8')).hexdigest()


def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def nonblank(v):
    return isinstance(v, str) and bool(v.strip())


def same(a, b):
    return canonical(a) == canonical(b)


def close(a, b):
    return finite(a) and finite(b) and math.isclose(a, b, rel_tol=0, abs_tol=1e-6)


def sha256_file(path):
    """只讀本地普通檔案的 bytes，不解碼或判讀媒體。"""
    if not path.is_file():
        raise ValueError(f'不是可讀的普通檔案：{path}')
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def request_envelope(d):
    """編譯要逐欄相符的原始工具請求；不模擬供應商的正規化。"""
    return {'account': d['destination']['account_id'],
            'request': {**d['settings'], 'prompt': d['prompt'],
                        'medias': [{'role': r['role'], 'value': r['asset_id']} for r in d['references']]}}


def validate_preflight(d, stage, request=None, baseline=None, baseline_sha256=None, snapshots=()):
    """核對全鏡硬項目、修復基準及當前本地來源；不證明觀察內容或像素正確。"""
    errors, warnings, checked_files = [], [], {}
    strict = stage == 'submit'
    def require(test, message):
        if not test: raise ValueError(message)
    def pending(message):
        (errors if strict else warnings).append(message)
    def texts(value, where, nonempty=False):
        require(isinstance(value, list) and all(nonblank(x) for x in value), f'{where} 必須是非空字串陣列')
        require(len(value) == len(set(value)), f'{where} 不得重複')
        if nonempty: require(bool(value), f'{where} 不可為空')
        return value
    def digest(value):
        return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None
    def local_file(path, expected, where):
        if not nonblank(path) or not digest(expected):
            pending(f'{where}：缺少本地路徑／有效 SHA-256'); return None
        p = Path(path)
        require(p.is_absolute(), f'{where}：須使用絕對本地路徑，不抓取 URL')
        try:
            if path not in checked_files: checked_files[path] = sha256_file(p)
        except (OSError, ValueError) as exc:
            pending(f'{where}：檔案不可讀：{exc}'); return None
        require(checked_files[path] == expected, f'{where}：檔案 SHA-256 不符，證據已過期或版本錯誤')
        return expected
    try:
        require(isinstance(d, dict), 'preflight 的合約必須是物件')
        if request is None:
            if strict: errors.append('submit 缺少精確 outbound --request envelope')
        else:
            require(isinstance(request, dict) and set(request) == {'account', 'request'}, 'outbound envelope 只能含 account 與 request')
            account = d.get('destination', {}).get('account_id')
            require(nonblank(account), 'destination.account_id 缺少精確帳號識別')
            require(not ({'prompt', 'medias'} & set(d.get('settings', {}))), 'settings 不可覆蓋 prompt／medias')
            expected = request_envelope(d)
            require(same(request, expected), 'outbound 請求與合約不一致：account、prompt、素材順序／ID／role 或 settings 已變更')
        preflight = d.get('preflight')
        if preflight is None:
            pending('缺少 preflight：尚未逐項覆蓋全鏡 hard_locks 與當前輸入證據')
            return errors, warnings
        require(isinstance(preflight, dict), 'preflight 必須是物件')
        mode = preflight.get('mode')
        require(mode in ('new', 'repair'), 'preflight.mode 必須為 new 或 repair')
        locks = texts(d.get('hard_locks'), 'hard_locks', True)
        unresolved = set()
        if mode == 'repair':
            if baseline is None:
                pending('repair preflight 缺少 --baseline；不能省略上一輪未解決硬項目')
            else:
                require(digest(baseline_sha256) and preflight.get('baseline_sha256') == baseline_sha256,
                        'preflight.baseline_sha256 與實際 baseline 檔案不符')
                require(isinstance(baseline, dict), 'baseline 必須是物件')
                prior_locks = texts(baseline.get('hard_locks'), 'baseline.hard_locks', True)
                unresolved = set(texts(baseline.get('unresolved'), 'baseline.unresolved'))
                require(unresolved <= set(prior_locks), 'baseline.unresolved 引用了未宣告 hard_lock')
                require(set(prior_locks) <= set(locks), 'baseline hard_locks 被移除或改寫；不可遺漏既有硬項目')
                contacts = baseline.get('required_support_contacts', [])
                require(isinstance(contacts, list), 'baseline.required_support_contacts 必須是陣列')
                seen = set()
                for item in contacts:
                    require(isinstance(item, dict), 'baseline 支撐要求必須是物件')
                    entity = item.get('entity')
                    require(nonblank(entity) and entity not in seen and entity in d.get('required_entities', []), 'baseline 支撐實體重複或未宣告')
                    seen.add(entity)
                    keys = texts(item.get('contact_keys'), 'baseline.contact_keys', True)
                    require(all(k.count('.') == 1 and k.startswith(entity+'.') and k.split('.')[1] for k in keys), 'baseline 接觸點須屬於同一實體')
                    supports = [s for s in d.get('spatial', {}).get('supports', []) if s.get('entity') == entity]
                    require(bool(snapshots), 'baseline 支撐要求缺少有效狀態快照')
                    for where, state in snapshots:
                        covered = set()
                        for support in supports:
                            if all(key in state and same(state[key], value) for key, value in support.get('when', {}).items()):
                                covered.update(support.get('contact_keys', []))
                        require(set(keys) <= covered, f'{where}：baseline 必要支撐接觸點未完整覆蓋 {entity}：{sorted(set(keys)-covered)}')
                    for review in d.get('spatial', {}).get('vehicle_reviews', []):
                        require(review.get('entity') != entity or review.get('support') != 'not_applicable', f'{entity}：baseline 必要支撐不可標為 not_applicable')
        else:
            require(baseline is None and preflight.get('baseline_sha256') is None, 'new preflight 不可忽略已提供的 baseline；修復工作須用 repair')
        references = d.get('references', [])
        require(isinstance(references, list), 'preflight references 必須是陣列')
        if not references:
            pending('目前 preflight 不支援無參考素材的提交；僅檢查依參考素材準備的空間／blocking 工作，t2v 計畫仍可使用 plan')
        aliases = {r['alias']: r for r in references}
        source_hashes = {}
        for alias, reference in aliases.items():
            source_hashes[alias] = local_file(reference.get('local_path'), reference.get('sha256'), alias+' 當前輸入')
        coverage = preflight.get('coverage')
        require(isinstance(coverage, list), 'preflight.coverage 必須是陣列')
        seen = set()
        for item in coverage:
            require(isinstance(item, dict), 'preflight.coverage 項目必須是物件')
            lock = item.get('hard_lock')
            require(nonblank(lock) and lock in locks and lock not in seen, 'preflight hard_lock 未宣告或重複')
            seen.add(lock)
            status = item.get('status')
            require(status in ('supported', 'partial', 'unverified', 'contradicted'), f'{lock}：preflight status 無效')
            if status != 'supported': pending(f'{lock}：當前硬項目為 {status}，不是 supported')
            if lock in unresolved and not nonblank(item.get('remediation')):
                pending(f'{lock}：缺少上一輪未解決問題的具體 remediation')
            evidence = item.get('evidence')
            require(isinstance(evidence, list), f'{lock}：evidence 必須是陣列')
            if not evidence: pending(f'{lock}：缺少當前輸入的可定位證據')
            for record in evidence:
                require(isinstance(record, dict), f'{lock}：證據必須是物件')
                alias = record.get('alias')
                require(nonblank(alias) and alias in aliases, f'{lock}：證據引用未送入的 alias')
                reference = aliases[alias]
                require(record.get('asset_id') == reference['asset_id'], f'{lock}：證據 asset_id 並非當前輸入，不能沿用舊素材審查')
                for field in ('locator', 'observation'):
                    if not nonblank(record.get(field)): pending(f'{lock}：證據缺少 {field}')
                artifact_hash = local_file(record.get('artifact_path'), record.get('artifact_sha256'), lock+' 證據 artifact')
                source_hash = source_hashes[alias]
                parent_hash = record.get('parent_media_sha256')
                if artifact_hash is not None and source_hash is not None:
                    if artifact_hash != source_hash or parent_hash is not None:
                        require(parent_hash == source_hash, f'{lock}：衍生幀／圖的 parent_media_sha256 未綁定當前輸入')
        for lock in locks:
            if lock not in seen: pending(f'{lock}：preflight 缺少 hard_lock 覆蓋')
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        errors.append(f'preflight 格式／來源錯誤：{exc}')
    return errors, warnings


def validate_object_identities(records, required, kinds, anchors, aliases, beats, snapshots, final, strict):
    """檢查可選的實體／事件綁定與證據欄位完整度；不讀媒體或證明動作。"""
    errors, warnings = [], []
    def require(test, message):
        if not test: raise ValueError(message)
    def incomplete(critical, message):
        (errors if strict and critical else warnings).append(message)
    def text_field(record, key, where, critical):
        value = record.get(key)
        if value is None or value == '':
            incomplete(critical, f'{where}：缺少 {key}'); return None
        require(nonblank(value), f'{where}.{key} 必須為非空字串')
        return value
    def mapping(record, key, entity, critical):
        value = record.get(key)
        if value is None:
            incomplete(critical, f'{entity} 身分：缺少 {key}'); return {}
        require(isinstance(value, dict), f'{entity}.{key} 必須是物件')
        if not value: incomplete(critical, f'{entity} 身分：{key} 不可為空')
        for name, state_value in value.items():
            require(isinstance(name, str) and name.count('.') == 1 and name.startswith(entity+'.') and name.split('.')[1], f'{entity}.{key}：狀態必須屬於同一實體')
            require(isinstance(state_value, (str, int, float, bool, type(None))) and (not isinstance(state_value, float) or finite(state_value)), f'{entity}.{key}：狀態僅支援有限 JSON 純量')
            require(name in snapshots[0][1], f'{entity}.{key}：未宣告狀態 {name}')
        return value
    def evidence(value, where, critical, wanted, temporal=False):
        if value is None:
            incomplete(critical, f'{where}：缺少 evidence'); value = []
        require(isinstance(value, list), f'{where}.evidence 必須是陣列')
        covered = set()
        for item in value:
            require(isinstance(item, dict), f'{where}.evidence 項目必須是物件')
            medium = item.get('kind')
            require(medium in ('still', 'frame', 'video', 'proxy_video', 'observed_rehearsal', 'plan'), f'{where}：證據 kind 無效')
            complete = True
            for key in ('source', 'locator', 'observation'):
                if text_field(item, key, where+' 證據', critical) is None: complete = False
            covers = item.get('covers')
            require(isinstance(covers, list) and all(nonblank(x) for x in covers), f'{where}：covers 必須是字串陣列')
            require(len(covers) == len(set(covers)) and set(covers) <= {'identity', 'initial_state', 'end_state', 'motion', 'contact'}, f'{where}：covers 重複或未知')
            source = item.get('source')
            if nonblank(source) and source.startswith('@'):
                require(source in aliases, f'{where}：證據引用未宣告素材 {source}')
                role = aliases[source]['role']
                if medium in ('video', 'proxy_video', 'observed_rehearsal'): require(role == 'video', f'{where}：時間證據引用非影片素材')
                if medium == 'still': require(role in ('image', 'start_image', 'end_image'), f'{where}：靜態證據引用非圖像素材')
                if medium == 'frame': require(role in ('image', 'start_image', 'end_image', 'video'), f'{where}：抽幀證據引用非視覺素材')
            claims = set(covers)
            if medium in ('still', 'frame'):
                if 'motion' in claims: warnings.append(f'{where}：靜態圖／抽幀不能補足 motion 的時間證據欄位')
                claims.discard('motion')
                if temporal: claims.discard('contact')
            if medium == 'plan': claims.clear()
            if complete: covered.update(claims)
        for label in sorted(wanted - covered):
            incomplete(critical, f'{where}：宣告證據尚未覆蓋 {label}；欄位完整亦不代表內容已驗證')

    require(isinstance(records, list), 'spatial.object_identities 必須是陣列')
    initial = snapshots[0][1]
    pairs = {beat['id']: (snapshots[i][1], snapshots[i+1][1]) for i, beat in enumerate(beats)}
    seen_entities, seen_locations, seen_event_ids = set(), set(), set()
    for record in records:
        require(isinstance(record, dict), 'object_identity 必須是物件')
        entity = record.get('entity')
        require(nonblank(entity) and entity in required and entity not in seen_entities, '物件身分：實體未宣告／重複')
        seen_entities.add(entity)
        require(record.get('kind') in ('portal', 'object'), f'{entity}：身分類型必須為 portal 或 object')
        require(isinstance(record.get('critical'), bool), f'{entity}：critical 必須為布林值')
        critical = record['critical']
        where = entity+' 身分'
        values = {key: text_field(record, key, where, critical) for key in ('owner', 'frame', 'local_side', 'row_or_portal')}
        owner = values['owner']
        if owner is not None:
            require(owner in required or owner == 'world', f'{where}：owner 未宣告')
            require(record['kind'] != 'portal' or owner != entity, f'{where}：portal 的 owner 須為所屬實體，不能指向自己')
        if values['frame'] is not None:
            require(values['frame'] in ('entity_local', 'world'), f'{where}：frame 無效')
            require(values['frame'] != 'entity_local' or owner != 'world', f'{where}：局部座標須有實體 owner')
        if record['kind'] == 'portal' and values['frame'] is not None:
            require(values['frame'] == 'entity_local', f'{where}：portal 必須使用 owner 的局部座標')
        if values['local_side'] is not None:
            require(values['local_side'] in ('left', 'right', 'front', 'rear', 'top', 'bottom', 'center', 'inside', 'outside'), f'{where}：local_side 必須是實體局部方位，不能填畫面近遠側')
        location = (owner, values['local_side'], values['row_or_portal'])
        if all(part is not None for part in location):
            require(location not in seen_locations, f'{where}：同一 owner／local_side／row_or_portal 被不同實體重複使用')
            seen_locations.add(location)

        def bound_anchor(anchor_id, kind, label):
            require(nonblank(anchor_id) and anchor_id in anchors, f'{where}：未宣告 {label} 空間錨點 {anchor_id!r}')
            a = anchors[anchor_id]
            require(a['kind'] == kind, f'{where}：{label} 錨點類型不符')
            require(a.get('binds_entity') == entity, f'{where}：{label} 錨點綁定了不同實體')
            if owner is not None: require(a['owner'] == owner, f'{where}：{label} 錨點 owner 不符')
            require(a['frame'] == 'entity_local', f'{where}：{label} 錨點須使用 owner 局部座標')
            for key in ('local_side', 'row_or_portal'):
                av = text_field(a, key, where+' '+label, critical)
                if av is not None and values[key] is not None:
                    require(av == values[key], f'{where}：{label} 錨點 {key} 不符')

        descriptors = {key: values[key] for key in ('owner', 'local_side', 'row_or_portal') if values[key] is not None}
        if record['kind'] == 'portal':
            mechanism = text_field(record, 'mechanism', where, critical)
            if mechanism is not None: require(mechanism in ('hinged', 'sliding', 'fixed', 'other'), f'{where}：mechanism 無效')
            if 'hinge_anchor' not in record:
                incomplete(critical, f'{where}：缺少 hinge_anchor（非鉸鏈型須明確填 null）')
            elif mechanism == 'hinged' or mechanism is None:
                hinge = text_field(record, 'hinge_anchor', where, critical)
                if hinge is not None: bound_anchor(hinge, 'hinge', 'hinge_anchor'); descriptors['hinge_anchor'] = hinge
            else:
                require(record['hinge_anchor'] is None, f'{where}：非鉸鏈型 hinge_anchor 必須為 null')
                descriptors['hinge_anchor'] = None
            if mechanism == 'other': text_field(record, 'mechanism_basis', where, critical)
        elif record.get('hinge_anchor') is not None:
            bound_anchor(record['hinge_anchor'], 'hinge', 'hinge_anchor'); descriptors['hinge_anchor'] = record['hinge_anchor']
        for key, expected in descriptors.items():
            state_key = entity+'.'+key
            if state_key not in initial:
                incomplete(critical, f'{where}：缺少可鎖定的身分狀態 {state_key}'); continue
            for name, st in snapshots:
                if not same(st.get(state_key), expected): errors.append(f'{name}：{state_key} 與物件身分不一致；不可換門／換物件')
        start = mapping(record, 'required_initial_state', entity, critical)
        end = mapping(record, 'required_end_state', entity, critical)
        if start.keys() != end.keys(): incomplete(critical, f'{where}：required_initial_state／required_end_state 須覆蓋相同狀態鍵')
        for key, value in start.items():
            if not same(initial[key], value): errors.append(f'{where}：必要初始狀態 {key} 不符')
        for key, value in end.items():
            if not same(snapshots[-1][1][key], value): errors.append(f'{where}：必要結束狀態 {key} 不符')
            if key not in final: incomplete(critical, f'{where}：{key} 未納入 required_final_state')
            elif not same(final[key], value): errors.append(f'{where}：required_final_state 與必要結束狀態不一致')
        evidence(record.get('evidence'), where, critical, {'identity', 'initial_state', 'end_state'})
        events = record.get('expected_events')
        if events is None: incomplete(critical, f'{where}：缺少 expected_events'); events = []
        require(isinstance(events, list), f'{where}.expected_events 必須是陣列')
        matched = set()
        for event in events:
            require(isinstance(event, dict), f'{where}：expected_events 項目必須是物件')
            event_id = event.get('id')
            require(nonblank(event_id) and event_id not in seen_event_ids, f'{where}：事件 ID 缺失／重複')
            seen_event_ids.add(event_id)
            event_where = where+' 事件 '+event_id
            target = text_field(event, 'entity', event_where, critical)
            if target is not None: require(target == entity, f'{event_where}：事件綁定了不同實體')
            bid = text_field(event, 'beat_id', event_where, critical)
            if bid is not None: require(bid in pairs, f'{event_where}：未宣告 beat_id')
            key = text_field(event, 'state_key', event_where, critical)
            if key is not None:
                require(key in initial and key.startswith(entity+'.'), f'{event_where}：事件 state_key 不屬於同一實體')
                if key not in start or key not in end: incomplete(critical, f'{event_where}：state_key 未納入必要初始／結束狀態')
            transition_complete = all(field in event for field in ('from', 'to'))
            if not transition_complete: incomplete(critical, f'{event_where}：缺少 from／to')
            else:
                for field in ('from', 'to'):
                    value = event[field]
                    require(isinstance(value, (str, int, float, bool, type(None))) and (not isinstance(value, float) or finite(value)), f'{event_where}：from／to 僅支援有限 JSON 純量')
                require(not same(event['from'], event['to']), f'{event_where}：事件必須是實際宣告的狀態轉換')
            if bid is not None and key is not None and transition_complete:
                before, after = pairs[bid]
                if not same(before[key], event['from']) or not same(after[key], event['to']): errors.append(f'{event_where}：預期事件與該節拍的同一實體狀態轉換不符')
                identity = (bid, key)
                require(identity not in matched, f'{event_where}：重複事件綁定')
                matched.add(identity)
            operator = event.get('operator')
            if operator is None:
                incomplete(critical, f'{event_where}：缺少 operator')
            else:
                require(isinstance(operator, dict), f'{event_where}.operator 必須是物件')
                actor = text_field(operator, 'entity', event_where+' operator', critical)
                if actor is not None: require(actor in required and actor != entity, f'{event_where}：operator 實體未宣告或指向操作物本身')
                contact = text_field(operator, 'contact_key', event_where+' operator', critical)
                anchor_id = text_field(operator, 'contact_anchor', event_where+' operator', critical)
                if actor is not None:
                    field = 'hand' if kinds[actor] == 'actor' else 'effector'
                    effector = text_field(operator, field, event_where+' operator', critical)
                    if field == 'hand' and effector is not None: require(effector in ('left', 'right'), f'{event_where}：hand 必須為 left 或 right')
                    if field == 'effector' and effector is not None: require('.' not in effector, f'{event_where}：effector 不得含句點')
                    if contact is not None:
                        require(contact in initial and contact.startswith(actor+'.'), f'{event_where}：operator 接觸狀態鍵無效')
                        if effector is not None:
                            expected_key = actor+'.'+effector+('_hand' if field == 'hand' else '')
                            require(contact == expected_key, f'{event_where}：operator 手／接觸狀態鍵不一致')
                if anchor_id is not None: bound_anchor(anchor_id, 'contact', 'contact_anchor')
                if bid is not None and contact in initial and anchor_id is not None:
                    if not same(pairs[bid][0][contact], anchor_id): errors.append(f'{event_where}：事件開始前未接觸同一物件；不可用本節拍稍後的接觸解鎖')
            evidence(event.get('evidence'), event_where, critical, {'motion', 'contact'}, temporal=True)
        # 由已宣告的全部物件狀態找轉換；不能縮小 required_* 清單來略過另一扇門的事件。
        for key in (key for key in initial if key.startswith(entity+'.')):
            for bid, (before, after) in pairs.items():
                if not same(before[key], after[key]):
                    if key not in start or key not in end: incomplete(critical, f'{where}：變動狀態 {key} 未納入必要初始／結束狀態')
                    if (bid, key) not in matched:
                        errors.append(f'{where}：{bid}/{key} 有未綁定的狀態事件；不可省略或換成另一實體')
    return errors, warnings


def validate(d, stage='plan', request=None, baseline=None, baseline_sha256=None):
    errors, warnings = [], []
    snapshots = []
    strict = stage == 'submit'
    def err(s): errors.append(s)
    def note(s): warnings.append(s)
    def pending(s): (err if strict else note)(s)
    def require(test, s):
        if not test: raise ValueError(s)
    def obj(v, name):
        require(isinstance(v, dict), f'{name} 必須是物件'); return v
    def arr(v, name):
        require(isinstance(v, list), f'{name} 必須是陣列'); return v
    def strings(v, name, nonempty=False):
        arr(v, name)
        require(all(nonblank(x) for x in v), f'{name} 必須為非空字串陣列')
        if nonempty: require(bool(v), f'{name} 不可為空')
        require(len(set(v)) == len(v), f'{name} 存在重複值')
        return v
    def state_map(v, name, nonempty=False):
        obj(v, name)
        if nonempty: require(bool(v), f'{name} 不可為空')
        for k, val in v.items():
            require(isinstance(k, str) and k.count('.') == 1 and all(k.split('.')), f'{name}: 狀態鍵格式錯誤 {k!r}')
            require(isinstance(val, (str, int, float, bool, type(None))) and (not isinstance(val, float) or finite(val)), f'{name}: {k} 僅支援有限 JSON 純量')
        return v
    try:
        require(stage in ('plan', 'submit'), '未知驗證階段')
        obj(d, 'contract')
        require(type(d.get('contract_version')) is int and d['contract_version'] in (2, 3, 4), 'contract_version 必須為 2、3（歷史）或 4')
        modern = d['contract_version'] >= 3
        spatial_current = d['contract_version'] == 4
        if not spatial_current and isinstance(d.get('spatial'), dict) and 'object_identities' in d['spatial']:
            err('spatial.object_identities 需使用合約 v4；不可降版略過身分檢查')
        if not modern: pending('舊 v2 合約缺少生活行為關卡；只可結構回顧，正式提交必須遷移 v4')
        elif not spatial_current: pending('舊 v3 合約缺少空間拓撲關卡；只可結構回顧，正式提交必須遷移 v4')
        require(nonblank(d.get('shot_id')), '缺少 shot_id')
        if not isinstance(d.get('example_only'), bool): err('example_only 必須為布林值')
        if d.get('example_only'): pending('範例／教學合約不可送出')
        if strict and 'REPLACE_ME' in canonical({k:d.get(k) for k in PLAN_KEYS}): err('合約仍含模板佔位值')
        source = obj(d.get('source'), 'source')
        for k in ('screenplay_revision', 'scene', 'shot_boundary'):
            if not nonblank(source.get(k)): err(f'source.{k} 缺少')
        duration = d.get('duration_seconds')
        require(finite(duration) and duration > 0, 'duration_seconds 必須為有限正數')
        if not isinstance(d.get('blockout_duration_locked'), bool): err('blockout_duration_locked 必須為布林值')
        if d.get('blockout_duration_locked') and not close(d.get('blockout_duration_seconds'), duration): err('鎖定 blockout 片長與鏡頭不符')
        s = obj(d.get('settings'), 'settings')
        model = s.get('model')
        happy = model in HAPPY_WAN
        for k in ('model', 'mode', 'duration', 'resolution', 'aspect_ratio', 'bitrate_mode', 'generate_audio', 'count'):
            if k not in s and not (happy and k == 'bitrate_mode'): err(f'settings.{k} 缺少')
        if not close(s.get('duration'), duration): err('生成參數與鏡頭片長不符')
        if type(s.get('count')) is not int or s.get('count') != 1: err('每份鏡頭合約只允許 count=1；A/B 使用獨立合約')
        if s.get('aspect_ratio') not in RATIOS: err('不支援的畫幅（依模型快照）')
        if happy:
            extra = sorted(set(s) - HAPPY_WAN_KEYS)
            if extra: err(f'Happy Wan 不接受 {"、".join(extra)}，請移除')
            if type(s.get('duration')) is not int: err('Happy Wan duration 須為整數（schema 型別 integer）')
        elif s.get('bitrate_mode') not in ('standard', 'high'): err('不支援的 bitrate_mode')
        if not isinstance(s.get('generate_audio'), bool): err('generate_audio 必須為布林值')
        if s.get('resolution') not in ('480p', '720p', '1080p') + (() if happy else ('4k',)): err('不支援的解析度')
        spec = MODELS.get(model) if isinstance(model, str) else None
        if not spec: pending('未知模型：此 validator 不支援其提交審查，必須使用即時規格及人工適配')
        else:
            low, high = spec['seconds']
            if not float(duration).is_integer() or not low <= duration <= high: err(f'{model} 一般生成需為 {low}–{high} 整數秒')
            if s.get('mode') not in spec['modes']: err('模式不屬於此工具支援的完整一般生成；編輯、延伸、草稿／定稿需獨立適配')
            if model == 'seedance_2_0' and s.get('mode') == 'fast' and s.get('resolution') not in ('480p', '720p'): err('2.0 fast 不支援所選解析度')
        if s.get('draft', False) is not False or s.get('draft_job_id') or s.get('extension_mode'): err('本工具僅驗證完整一般生成，不支援草稿／定稿／延伸設定')
        if model == 'seedance_2_5' and s.get('draft') is not False: err('2.5 完整生成須明確 draft:false')
        if model == 'seedance_2_0' and 'draft' in s: err('2.0 不應帶 2.5 draft 參數')
        refs = arr(d.get('references'), 'references')
        aliases, ids, domains = {}, [], {k: [] for k in ('camera', 'blocking', 'duration')}
        kind_counts, role_counts = Counter(), Counter()
        durations = {'video': [], 'audio': []}
        for n, ref in enumerate(refs, 1):
            r = obj(ref, f'references[{n}]')
            role, alias, asset = r.get('role'), r.get('alias'), r.get('asset_id')
            require(role in ROLES, f'ref {n}: 未知媒體角色 {role!r}')
            kind = ROLES[role]; kind_counts[kind] += 1; role_counts[role] += 1
            require(nonblank(alias) and alias not in aliases, f'ref {n}: 缺少或重複 alias')
            if alias != f'@{kind}{kind_counts[kind]}': err(f'{alias}: alias 與角色／附件順序不一致，預期 @{kind}{kind_counts[kind]}')
            aliases[alias] = r
            require(nonblank(asset), f'{alias}: 缺少 asset_id')
            ids.append(asset)
            if not isinstance(r.get('confirmed'), bool): err(f'{alias}: confirmed 必須為布林值')
            if not r.get('confirmed') or not nonblank(r.get('confirmation_evidence')) or asset.upper().startswith(('REPLACE_ME', 'EXAMPLE_', 'APPROVED-')): pending(f'{alias}: 不是已確認的實際素材／缺少確認證據')
            controls = strings(r.get('controls'), f'{alias}.controls', True)
            excludes = strings(r.get('excludes'), f'{alias}.excludes')
            if set(controls) & set(excludes): err(f'{alias}: 同一領域既主控又排除')
            for k in domains:
                if k in controls: domains[k].append(alias)
            if role in ('video', 'audio'):
                t = r.get('duration_seconds')
                if not finite(t) or t <= 0: pending(f'{alias}: 缺少已量測的正片長')
                else:
                    durations[role].append(t)
                    if model == 'seedance_2_0' and not 2 <= t <= 15: err(f'{alias}: 2.0 參考影／聲需 2–15 秒')
                    if happy and not 2 <= t <= 45: err(f'{alias}: Happy Wan 參考影／聲每段需 2–45 秒（阿里雲原生規格）')
        if len(set(ids)) != len(ids): note('同一素材重複使用：確認是否有意且不衝突')
        if role_counts['start_image'] > 1 or role_counts['end_image'] > 1: err('首格／尾格各最多一張')
        if spec:
            if kind_counts['Image'] > spec['images'] or kind_counts['Video'] > spec['videos'] or kind_counts['Audio'] > spec['audio']: err('超過模型參考素材數量上限')
        if model == 'seedance_2_0' and kind_counts['Audio'] and not (kind_counts['Image'] or kind_counts['Video']): err('2.0 聲音參考須同時有圖或影片')
        if model == 'seedance_2_5':
            if s.get('mode') == 't2v' and refs: err('t2v 不得帶參考素材')
            if s.get('mode') == 'omni_reference' and not refs: err('omni_reference 缺參考素材')
            for k, values in durations.items():
                if sum(values) > 30 + 1e-6: err(f'2.5 {k} 參考合計超過 30 秒')
        if happy:
            if (role_counts['start_image'] or role_counts['end_image']) and (role_counts['image'] or kind_counts['Video'] or kind_counts['Audio']):
                err('Happy Wan 首尾格不可與參考素材並用；改用 Frames 或 References 其一')
            for k, values in durations.items():
                if sum(values) > 45 + 1e-6: err(f'Happy Wan {k} 參考合計超過 45 秒')
        camera = obj(d.get('camera'), 'camera')
        for domain, key in (('camera', 'authority'), ('blocking', 'blocking_authority'), ('duration', 'timing_authority')):
            authority = camera.get(key)
            if not nonblank(authority): err(f'缺少 {domain} 主控權限'); continue
            if authority == 'director':
                if domains[domain]: err(f'{domain}: 導演主控與參考素材主控衝突')
            elif authority not in aliases or domains[domain] != [authority]: err(f'{domain}: 主控缺失或存在衝突，需唯一已列素材')
            elif domain == 'camera' and aliases[authority]['role'] == 'audio': err('camera: 音訊不能作為攝影機幾何主控')
            elif domain in ('blocking', 'duration') and aliases[authority]['role'] != 'video': err(f'{domain}: 影片主控須為 video 或明確 director')
        if not isinstance(camera.get('locked'), bool): err('camera.locked 必須為布林值')
        if type(camera.get('cuts')) is not int or camera.get('cuts', -1) < 0: err('camera.cuts 必須為非負整數')
        if camera.get('locked') and camera.get('cuts') != 0: err('固定單鏡頭不可含切鏡')
        if not nonblank(camera.get('framing')): err('缺少攝影構圖')
        if d.get('blockout_duration_locked'):
            a = camera.get('timing_authority')
            if a not in aliases or aliases[a]['role'] != 'video': err('鎖定 blockout 片長須有影片時間主控')
            elif not close(aliases[a].get('duration_seconds'), duration): err('已量測影片主控片長與鎖定時間不同')
        initial = obj(d.get('initial_state'), 'initial_state')
        required = strings(d.get('required_entities'), 'required_entities', True)
        for e in required:
            if e not in initial or not initial[e]: err(f'必要實體缺失：{e}')
        state = {}
        for e, fields in initial.items():
            require(nonblank(e) and '.' not in e, f'實體鍵格式錯誤 {e!r}')
            obj(fields, f'initial_state.{e}')
            require(bool(fields), f'{e}: 初始狀態不可為空')
            for f, v in fields.items(): state[f'{e}.{f}'] = v
        state_map(state, 'initial_state', True)
        inv = state_map(d.get('invariants'), 'invariants')
        final = state_map(d.get('required_final_state'), 'required_final_state', True)
        rules = arr(d.get('state_rules'), 'state_rules')
        guards = arr(d.get('guards'), 'guards')
        def check(wanted, where):
            for k, expected in wanted.items():
                if k not in state: err(f'{where}：缺狀態 {k}')
                elif not same(state[k], expected): err(f'{where}：{k} 為 {state[k]!r}，應為 {expected!r}')
        def declared(mapping, where):
            for k in mapping:
                if k not in state: err(f'{where}：未宣告狀態 {k}')
        def matches(mapping): return all(k in state and same(state[k], val) for k, val in mapping.items())
        declared(inv, 'invariants'); declared(final, 'required_final_state')
        rule_ids = set()
        for r in rules:
            obj(r, 'state_rule'); rid = r.get('id')
            require(nonblank(rid) and rid not in rule_ids, 'state_rule ID 缺失／重複'); rule_ids.add(rid)
            declared(state_map(r.get('when'), f'{rid}.when', True), rid)
            declared(state_map(r.get('must'), f'{rid}.must', True), rid)
        seen_guards = set(); occurrences = Counter()
        for g in guards:
            obj(g, 'guard'); gid = g.get('id')
            require(nonblank(gid) and gid not in seen_guards, 'guard ID 缺失／重複'); seen_guards.add(gid)
            key = g.get('key'); require(nonblank(key) and key in state, f'{gid}: guard key 未宣告')
            require('to' in g, f'{gid}: 缺少目標狀態 to')
            state_map({key: g['to']}, gid)
            if 'from' in g: state_map({key: g['from']}, gid)
            declared(state_map(g.get('requires'), f'{gid}.requires', True), gid)
            if 'occurrences' in g: require(type(g['occurrences']) is int and g['occurrences'] >= 1, f'{gid}: occurrences 必須為正整數')
        snapshots = []
        def snapshot(where):
            snapshots.append((where, dict(state)))
            check(inv, where + ' 不變條件')
            for r in rules:
                if matches(r['when']): check(r['must'], where + ' 狀態規則 ' + r['id'])
        bridge = obj(d.get('bridge'), 'bridge')
        incoming = state_map(bridge.get('incoming'), 'bridge.incoming')
        outgoing = state_map(bridge.get('outgoing'), 'bridge.outgoing')
        declared(incoming, 'bridge.incoming'); declared(outgoing, 'bridge.outgoing')
        snapshot('首格'); check(incoming, '前鏡接續')
        beats = arr(d.get('beats'), 'beats'); require(bool(beats), '未宣告任何節拍')
        prev = 0.0; beat_ids = set()
        transitions = {k: [] for k in state}
        for b in beats:
            obj(b, 'beat'); bid = b.get('id')
            require(nonblank(bid) and bid not in beat_ids, '節拍 ID 缺失／重複'); beat_ids.add(bid)
            if not nonblank(b.get('description')): err(f'{bid}: 缺少動作描述')
            start, end = b.get('start'), b.get('end')
            require(finite(start) and finite(end) and end > start, f'{bid}: 無效時間窗')
            if not close(start, prev): err(f'{bid}: 時間缺口／重疊：{start}s，上一節拍結束 {prev}s')
            if start < 0 or end > duration + 1e-6: err(f'{bid}: 時間超過鏡頭')
            req = state_map(b.get('requires'), f'{bid}.requires')
            sets = state_map(b.get('sets'), f'{bid}.sets')
            check(req, bid + ' 前置條件'); declared(sets, bid)
            # 所有 guard 檢查節拍開始時的狀態；不能在同一節拍中以後來才完成的條件解鎖。
            for g in guards:
                key = g['key']
                if key in sets and key in state and not same(state[key], sets[key]) and same(g['to'], sets[key]):
                    occurrences[g['id']] += 1
                    if 'from' in g and not same(g['from'], state[key]): err(f'{bid}: {g["id"]} 起始狀態錯誤')
                    check(g['requires'], bid + ' 轉換守門 ' + g['id'])
            for k,v in sets.items():
                if k in state and not same(state[k], v): transitions[k].append((bid, state[k], v))
            state.update(sets); snapshot(bid); prev = end
        if not close(prev, duration): err('節拍結尾與鏡頭片長不符')
        for g in guards:
            if 'occurrences' in g and occurrences[g['id']] != g['occurrences']: err(f'{g["id"]}: 目標轉換次數不符')
        check(final, '結束狀態'); check(outgoing, '下一鏡接續')
        if not inv and not rules and not guards: pending('沒有不變條件或狀態／轉換規則；須確認合約未省略連戲')
        if modern:
            behavior = obj(d.get('behavior'), 'behavior')
            kinds = obj(behavior.get('entity_kinds'), 'behavior.entity_kinds')
            if set(kinds) != set(required): err('生活行為：實體分類須完整對應 required_entities')
            if any(v not in ('actor', 'prop', 'vehicle', 'environment') for v in kinds.values()): err('生活行為：不支援的實體類型')
            actors = {k for k,v in kinds.items() if v == 'actor'}
            purposes = ('practical','relational','emotional','cultural','narrative','observation','rest','environmental')
            def fields(record, names, where):
                for field in names:
                    if not nonblank(record.get(field)): err(f'{where}：缺少 {field}')
            cast_seen = set()
            for c in arr(behavior.get('cast'), 'behavior.cast'):
                obj(c, 'cast item'); entity = c.get('entity')
                require(nonblank(entity), 'cast 缺少 entity')
                if entity not in actors or entity in cast_seen: err(f'{entity}：角色重複或不是 actor')
                cast_seen.add(entity)
                if c.get('role') not in ('foreground','background'): err(f'{entity}：角色前／背景分類無效')
                fields(c, ('objective','attention','baseline','rationale'), f'{entity} 生活行為')
            if cast_seen != actors: err('生活行為：有角色未覆蓋，包含背景人物')
            acts = arr(behavior.get('actions'), 'behavior.actions')
            beat_coverage, actor_coverage = set(), set()
            for a in acts:
                obj(a, 'action'); e, b = a.get('entity'), a.get('beat_id')
                require(nonblank(e) and nonblank(b), 'action 缺少 entity 或 beat_id')
                if e not in kinds or b not in beat_ids: err(f'{e}/{b}：行為對應不存在的實體或節拍')
                beat_coverage.add(b); actor_coverage.add(e)
                if a.get('purpose') not in purposes: err(f'{e}/{b}：不明行為目的')
                fields(a, ('action','trigger','rationale','alternative'), f'{e}/{b} 行為審查')
            if not beat_ids <= beat_coverage: err('生活行為：有未審查的節拍')
            if not actors <= actor_coverage: err('生活行為：有未記錄活動或靜候理由的角色')
            tracked = {k for k in transitions if kinds.get(k.split('.')[0]) == 'prop' and k.split('.')[1] in ('state','holder','location','worn')}
            extra = strings(behavior.get('reversal_keys'), 'behavior.reversal_keys')
            for k in extra:
                if k not in transitions: err(f'反轉審查：未宣告狀態 {k}')
                else: tracked.add(k)
            cycles = set()
            for k in tracked:
                events = transitions[k]
                # 逐次 A→B→A；同狀態的空更新不算一次轉換。
                for first, second in zip(events, events[1:]):
                    if same(first[1], second[2]) and same(first[2], second[1]):
                        cycles.add((k, first[0], second[0]))
            reviewed = set()
            for r in arr(behavior.get('reversal_reviews'), 'behavior.reversal_reviews'):
                obj(r, 'reversal_review')
                fields(r, ('key','first_beat','return_beat','trigger','rationale','alternative','evidence'), '反轉審查')
                ident = tuple(r.get(k) for k in ('key','first_beat','return_beat'))
                require(all(nonblank(x) for x in ident), '反轉審查鍵無效')
                if ident in reviewed: err(f'重複反轉審查 {ident}')
                reviewed.add(ident)
                if ident not in cycles: err(f'反轉審查與實際宣告的狀態轉換不符 {ident}')
                if r.get('decision') != 'justified' or r.get('purpose') not in purposes: err(f'{ident}：無合理目的的反轉，須移除或修正')
            for ident in sorted(cycles - reviewed): err(f'未審查 A→B→A 反轉 {ident}；須比較更自然方案、記錄用途與觸發')
            props_seen = set()
            for r in arr(behavior.get('introduced_props'), 'behavior.introduced_props'):
                obj(r, 'introduced_prop'); e = r.get('entity'); require(nonblank(e), '新增道具缺 entity')
                if kinds.get(e) != 'prop' or e in props_seen: err(f'{e}：新增道具重複或未宣告為 prop')
                props_seen.add(e)
                fields(r, ('basis','initial_access'), f'{e} 年代與可及性')
                if r.get('status') not in ('verified','approved_design','unverified'): err(f'{e}：新增道具來源狀態無效')
                elif r.get('status') == 'unverified': pending(f'{e}：新增道具年代／造型未證實，不視為史實')
        if spatial_current:
            sp = obj(d.get('spatial'), 'spatial')
            anchors = {}
            for a in arr(sp.get('anchors'), 'spatial.anchors'):
                obj(a, 'spatial anchor'); aid=a.get('id')
                require(nonblank(aid) and aid not in anchors, '空間錨點 ID 缺失／重複')
                require(a.get('kind') in ('seat','control','surface','zone','threshold','rest','hinge','contact'), f'{aid}：未知空間錨點類型')
                owner=a.get('owner'); frame=a.get('frame'); source=a.get('source')
                require(owner == 'world' or owner in required, f'{aid}：錨點所屬實體不存在')
                require(frame in ('world','entity_local'), f'{aid}：未指定世界／局部座標')
                require(frame != 'entity_local' or owner != 'world', f'{aid}：局部座標須有實體')
                require(a.get('kind') not in ('seat','control') or frame == 'entity_local', f'{aid}：座位及操作件須用實體局部座標')
                if a.get('kind') in ('hinge', 'contact'):
                    require(frame == 'entity_local', f'{aid}：鉸鏈及接觸錨點須用實體局部座標')
                    require(nonblank(a.get('binds_entity')) and a['binds_entity'] in required, f'{aid}：鉸鏈／接觸錨點缺少 binds_entity')
                require(source == 'director' or source in aliases, f'{aid}：錨點缺少可追溯的參考來源')
                if not nonblank(a.get('evidence')): pending(f'{aid}：未記錄來源圖像／幀／導演決定的空間證據')
                anchors[aid]=a
            def anchor(aid, kind, owner=None):
                require(nonblank(aid) and aid in anchors, f'未宣告空間錨點 {aid!r}')
                a=anchors[aid]
                require(a['kind'] == kind and (owner is None or a['owner'] == owner), f'{aid}：錨點類型／所屬實體不符')
                return a
            def conditions(r, where):
                cond=state_map(r.get('when'), where+'.when')
                declared(cond,where)
                return cond
            def active(cond, st): return all(k in st and same(st[k],v) for k,v in cond.items())
            for aid,a in anchors.items():
                if a['kind']=='control': anchor(a.get('control_for'),'seat',a['owner'])
            seen_occ=set(); seen_support=set(); occ_vehicles=set(); support_entities=set()
            occupied_by_frame={name:{} for name,st in snapshots}
            for r in arr(sp.get('occupancies'), 'spatial.occupancies'):
                obj(r,'occupancy'); actor=r.get('actor'); vehicle=r.get('vehicle')
                require(kinds.get(actor)=='actor' and kinds.get(vehicle)=='vehicle', '座位綁定：人物／車輛類型不符')
                key=r.get('seat_key'); seat=r.get('seat'); ctrl=r.get('control')
                require(nonblank(key) and key.startswith(actor+'.') and key in state, f'{actor}：座位狀態鍵無效')
                anchor(seat,'seat',vehicle)
                if ctrl is not None:
                    ca=anchor(ctrl,'control',vehicle)
                    require(ca.get('control_for')==seat, f'{actor}：操作者座位與操作件不一致')
                else:
                    # 非操作者可以沒有操作件；駕駛角色的指定操作件不可省略。
                    if any(a.get('kind')=='control' and a.get('control_for')==seat and a.get('owner')==vehicle for a in anchors.values()): err(f'{actor}：操作者座位缺少操作件綁定')
                cond=conditions(r,'occupancy'); ident=(actor,seat,canonical(cond))
                require(ident not in seen_occ, f'{actor}：重複座位綁定');seen_occ.add(ident);occ_vehicles.add(vehicle)
                if not nonblank(r.get('evidence')): pending(f'{actor}：座位關係缺少證據')
                vacant=arr(r.get('vacant'),'occupancy.vacant')
                checked=set()
                for v in vacant:
                    obj(v,'vacant'); vs=v.get('seat'); vk=v.get('occupant_key');anchor(vs,'seat',vehicle)
                    require(vs!=seat and vs not in checked, '空位不能與占用座位相同或重複')
                    checked.add(vs)
                    require(nonblank(vk) and vk.startswith(vehicle+'.') and vk in state, f'{vs}：空位狀態鍵無效')
                count=0
                for name,st in snapshots:
                    if not active(cond,st): continue
                    count+=1
                    if not same(st[key],seat): err(f'{name}：{actor} 坐錯座位；需 {seat}')
                    frame=occupied_by_frame[name];pair=(vehicle,seat)
                    if pair in frame and frame[pair]!=actor: err(f'{name}：座位重複占用／空位衝突 {seat}')
                    frame[pair]=actor
                    for v in vacant:
                        if st[v['occupant_key']] is not None: err(f'{name}：{v["seat"]} 應保持空位')
                        pair=(vehicle,v['seat'])
                        if pair in frame and frame[pair]!='__vacant__': err(f'{name}：座位重複占用／空位衝突 {v["seat"]}')
                        frame[pair]='__vacant__'
                if count==0: err(f'{actor}：座位綁定適用條件從未成立')
            for r in arr(sp.get('supports'),'spatial.supports'):
                obj(r,'support'); e=r.get('entity'); require(e in required,'支撐面實體不存在')
                keys=strings(r.get('contact_keys'),'support.contact_keys',True)
                require(all(k in state and k.startswith(e+'.') for k in keys),f'{e}：支撐接觸點狀態鍵無效')
                surfaces=strings(r.get('allowed_surfaces'),'support.allowed_surfaces',True)
                for aid in surfaces: anchor(aid,'surface')
                cond=conditions(r,'support'); ident=(e,tuple(keys),canonical(cond));require(ident not in seen_support,f'{e}：重複支撐綁定');seen_support.add(ident);support_entities.add(e)
                if not nonblank(r.get('evidence')): pending(f'{e}：支撐面／接觸點缺少證據')
                count=0
                for name,st in snapshots:
                    if not active(cond,st): continue
                    count+=1
                    for k in keys:
                        if st[k] not in surfaces: err(f'{name}：{k} 落在 {st[k]!r}，不在允許的支撐面 {surfaces}')
                if count==0: err(f'{e}：支撐綁定適用條件從未成立')
            vehicles={k for k,v in kinds.items() if v=='vehicle'}; reviewed_vehicles=set()
            for r in arr(sp.get('vehicle_reviews'),'spatial.vehicle_reviews'):
                obj(r,'vehicle_review');e=r.get('entity');require(e in vehicles and e not in reviewed_vehicles,'車輛空間審查缺失／重複');reviewed_vehicles.add(e)
                for label,bound in [('occupancy',occ_vehicles),('support',support_entities)]:
                    status=r.get(label)
                    require(status in ('bound','not_applicable'),f'{e}：{label} 必須明確綁定或說明不適用')
                    if (status=='bound') != (e in bound): err(f'{e}：{label} 審查與實際綁定不一致')
                if not nonblank(r.get('evidence')): pending(f'{e}：車輛空間審查缺少證據')
            if reviewed_vehicles!=vehicles: err('空間拓撲：有車輛未審查座位／支撐面')
            if 'object_identities' in sp:
                identity_errors, identity_warnings = validate_object_identities(sp['object_identities'], required, kinds, anchors, aliases, beats, snapshots, final, strict)
                errors.extend(identity_errors); warnings.extend(identity_warnings)
        strings(d.get('hard_locks'), 'hard_locks', True)
        risks = arr(d.get('risks'), 'risks')
        for r in risks:
            obj(r, 'risk'); require(nonblank(r.get('description')), '風險缺少描述')
            sev, status = r.get('severity'), r.get('status')
            require(sev in ('critical', 'noncritical') and status in ('open', 'resolved', 'accepted_risk'), '風險狀態無效')
            if sev == 'critical' and status != 'resolved': pending('重大阻塞未解決：' + r['description'])
            elif status == 'open': pending('風險尚未審閱／核准：' + r['description'])
            elif not nonblank(r.get('evidence')): pending('風險處置缺證據：' + r['description'])
        prompt = d.get('prompt')
        if not nonblank(prompt): pending('缺少實際完整 prompt')
        else:
            found = {'@' + k + n for k, n in re.findall(r'@(Image|Video|Audio)\s*(\d+)', prompt)}
            for a in found - aliases.keys(): err(f'prompt 引用了未列素材 {a}')
            for a, r in aliases.items():
                if r['role'] not in ('start_image', 'end_image') and a not in found: pending(f'prompt 未明確分配 {a}')
        dest = obj(d.get('destination'), 'destination')
        if not nonblank(dest.get('account')): pending('缺少目標帳號標籤')
        review = obj(d.get('review'), 'review')
        for gate in GATES + (('behavior_realism',) if modern else ()) + (('spatial_integrity',) if spatial_current else ()):
            g = obj(review.get(gate, {}), f'review.{gate}')
            if g.get('status') != 'pass' or not nonblank(g.get('evidence')): pending(f'審查宣告／證據欄位尚未完整：{gate}')
        approval = obj(d.get('approval'), 'approval')
        if strict:
            if approval.get('status') != 'approved': err('approval.status 未宣告為 approved，或已標為已送出／不可重送')
            if not nonblank(approval.get('approval_evidence')): err('缺少授權來源的宣告紀錄；程式不驗證人類授權')
            if not nonblank(approval.get('quote_ref')): err('缺少實際報價參照／報價紀錄')
            cost = approval.get('quoted_credits')
            if not finite(cost) or cost < 0: err('缺少有效實際報價')
            if approval.get('billing') not in ('credits', 'free', 'unlimited'): err('缺少支付來源的宣告欄位')
            if approval.get('billing') in ('free', 'unlimited') and cost != 0: err('免費／不限額工作不能另有點數報價')
            if approval.get('job_id'): err('已有工作 ID，不可再次提交')
            if approval.get('approved_fingerprint') != fingerprint(d): err('記錄的 approved_fingerprint 不符：合約、素材、prompt、設定、帳號或報價可能已變更')
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as e:
        err(f'合約格式／資料錯誤：{e}')
    if isinstance(d, dict) and (stage == 'submit' or 'timing' in d):
        timing_errors, timing_notes = _timing_module.validate_timing(d.get('timing'), d.get('duration_seconds'), stage, d.get('beats', []))
        errors.extend(timing_errors); warnings.extend(timing_notes)
    if stage == 'submit' or (isinstance(d, dict) and 'preflight' in d) or request is not None or baseline is not None:
        preflight_errors, preflight_warnings = validate_preflight(d, stage, request, baseline, baseline_sha256, snapshots)
        errors.extend(preflight_errors); warnings.extend(preflight_warnings)
    note('僅檢查宣告、精確請求及本地檔案來源雜湊；不驗證自然語言語義、觀測真實性、實際物理、即時供應商、真人授權或成片，也不攔截外部生成工具。')
    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('contract', type=Path)
    parser.add_argument('--stage', choices=('plan', 'submit'), default='plan')
    parser.add_argument('--fingerprint', action='store_true', help='只輸出版本與報價指紋，絕不表示批准')
    parser.add_argument('--request', type=Path, help='精確 outbound JSON envelope：account 及 request；submit 必填')
    parser.add_argument('--baseline', type=Path, help='修復前凍結的 hard_locks、unresolved 及必要支撐點；repair 必填')
    parser.add_argument('--receipt', type=Path, help='僅 submit 成功時寫入新的結構／來源檢查紀錄；不覆寫既有檔案')
    args = parser.parse_args()
    if args.receipt and (args.stage != 'submit' or args.fingerprint):
        parser.error('--receipt 只可用於 submit 驗證，不可與 --fingerprint 並用')
    try:
        contract_bytes = args.contract.read_bytes()
        data = json.loads(contract_bytes)
        if args.fingerprint:
            print(fingerprint(data)); return 0
        request_bytes = args.request.read_bytes() if args.request else None
        baseline_bytes = args.baseline.read_bytes() if args.baseline else None
        request = json.loads(request_bytes) if request_bytes is not None else None
        baseline = json.loads(baseline_bytes) if baseline_bytes is not None else None
        baseline_hash = hashlib.sha256(baseline_bytes).hexdigest() if baseline_bytes is not None else None
        errors, warnings = validate(data, args.stage, request, baseline, baseline_hash)
        if args.receipt and not errors:
            receipt = {
                'result': 'structural_provenance_pass',
                'scope': '僅證明此合約、精確 outbound、基準及本地來源 bytes 通過已編碼檢查；不證明影像內容、真人授權或未來成片，不攔截生成工具。',
                'contract_sha256': hashlib.sha256(contract_bytes).hexdigest(),
                'request_sha256': hashlib.sha256(request_bytes).hexdigest(),
                'baseline_sha256': baseline_hash,
                'plan_fingerprint': fingerprint(data),
                'request_canonical_sha256': hashlib.sha256(canonical(request).encode('utf-8')).hexdigest(),
            }
            with args.receipt.open('x', encoding='utf-8') as target:
                target.write(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(f'無法讀取檢查資料或建立新 receipt：{e}', file=sys.stderr); return 2
    for e in errors: print('FAIL:', e)
    for w in warnings: print('NOTE:', w)
    print(f'{args.stage.upper()}：' + ('FAIL' if errors else 'PASS（僅宣告式檢查，非生成許可或成片驗收）'))
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
