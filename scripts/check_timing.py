#!/usr/bin/env python3
"""檢查明列的時間範圍、依存與獨占資源；不推測演法、不讀媒體、不保證實際表演。"""
import argparse
import json
import math
from pathlib import Path
import sys


EPSILON = 1e-9
EVIDENCE_KINDS = ('observed', 'rehearsal', 'estimate')


def finite(value):
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def check_timing(timing, target_seconds, beats=None):
    """回傳排程檢查報告。beats 非 None 時，另要求逐節拍覆蓋及窗口綁定。"""
    report = {
        'status': 'uncertain', 'target_seconds': target_seconds,
        'critical_path_seconds': {'lower': None, 'upper': None},
        'scheduled_end_seconds': None, 'errors': [], 'unresolved': [],
        'notes': ['僅核對明列資料；不認證來源、實際演出或未列資源。critical path 使用 after 及已排定的同資源先後，不搜尋最佳排程。'],
    }
    errors, unresolved = report['errors'], report['unresolved']
    overrun = False
    evidence_kinds = []

    def require(condition, message):
        if not condition:
            raise ValueError(message)

    def texts(value, where):
        require(isinstance(value, list) and all(nonblank(x) for x in value), f'{where} 必須是非空字串陣列')
        require(len(value) == len(set(value)), f'{where} 不可重複')
        return value

    try:
        require(finite(target_seconds) and target_seconds > 0, '目標片長必須是有限正數')
        if timing is None:
            unresolved.append('缺少 timing；尚未核對動作時間、依存與獨占資源')
            return report
        require(isinstance(timing, dict), 'timing 必須是物件')
        require(timing.get('basis') is None or isinstance(timing['basis'], str), 'timing.basis 必須是字串')
        if not nonblank(timing.get('basis')):
            unresolved.append('timing.basis 缺少時間依據與範圍說明')
        raw_actions = timing.get('actions')
        if raw_actions is None:
            raw_actions = []
        require(isinstance(raw_actions, list), 'timing.actions 必須是陣列')
        if not raw_actions:
            unresolved.append('timing.actions 未列出必要動作與保留時間')

        beat_windows = {}
        if beats is not None:
            require(isinstance(beats, list), 'timing 的 beats 必須是陣列')
            for beat in beats:
                require(isinstance(beat, dict), 'timing 的 beat 必須是物件')
                bid, start, end = beat.get('id'), beat.get('start'), beat.get('end')
                require(nonblank(bid) and bid not in beat_windows, 'timing 的 beat ID 缺失或重複')
                require(finite(start) and finite(end) and 0 <= start < end, f'{bid}：beat 時間窗無效')
                beat_windows[bid] = (start, end)

        actions, covered_beats = {}, set()
        for raw in raw_actions:
            require(isinstance(raw, dict), 'timing action 必須是物件')
            aid = raw.get('id')
            require(nonblank(aid) and aid not in actions, 'timing action ID 缺失或重複')
            after = texts(raw.get('after'), aid+'.after')
            resources = texts(raw.get('exclusive_resources'), aid+'.exclusive_resources')
            bounds = raw.get('duration_range_seconds')
            if bounds is None:
                bounds = [None, None]
            require(isinstance(bounds, list) and len(bounds) == 2, f'{aid}：duration_range_seconds 須為 [min,max]')
            require(all(v is None or (finite(v) and v >= 0) for v in bounds), f'{aid}：時間範圍須為非負有限數字或 null')
            low, high = bounds
            require(low is None or high is None or low <= high, f'{aid}：時間下界大於上界')
            if low is None or high is None:
                unresolved.append(f'{aid}：動作時間範圍未知，不能視為零秒完成')

            start, end = raw.get('start'), raw.get('end')
            require(all(v is None or finite(v) for v in (start, end)), f'{aid}：start/end 須為有限數字或 null')
            require(start is None or start >= 0, f'{aid}：開始時間不得為負')
            require(end is None or end >= 0, f'{aid}：結束時間不得為負')
            if end is not None and end > target_seconds + EPSILON:
                overrun = True
                errors.append(f'{aid}：排定結束 {end:g}s 超過鏡頭 {target_seconds:g}s')
            if start is not None and start > target_seconds + EPSILON:
                overrun = True
                errors.append(f'{aid}：排定開始 {start:g}s 已超過鏡頭 {target_seconds:g}s')
            elif start is not None and low is not None and start + low > target_seconds + EPSILON:
                overrun = True
                errors.append(f'{aid}：從 {start:g}s 開始加上最低需求 {low:g}s，無法在鏡頭 {target_seconds:g}s 內完成')
            window = start is not None and end is not None
            if not window:
                unresolved.append(f'{aid}：尚未排定完整 start/end 時間窗')
            else:
                require(end > start, f'{aid}：時間窗必須有正長度')
                span = end - start
                if low is not None and low > span + EPSILON:
                    overrun = True
                    errors.append(f'{aid}：時間窗 {span:g}s 短於已列最低需求 {low:g}s')
                if high is not None and high > span + EPSILON:
                    unresolved.append(f'{aid}：時間上界 {high:g}s 超出分配窗口 {span:g}s，尚不能保守容納')

            if beats is not None:
                bid = raw.get('beat_id')
                if not nonblank(bid):
                    unresolved.append(f'{aid}：缺少所屬 beat_id')
                else:
                    require(bid in beat_windows, f'{aid}：beat_id {bid!r} 不存在')
                    covered_beats.add(bid)
                    begin, finish = beat_windows[bid]
                    require((start is None or begin - EPSILON <= start <= finish + EPSILON)
                            and (end is None or begin - EPSILON <= end <= finish + EPSILON),
                            f'{aid}：排程超出所屬節拍 {bid} 的 {begin:g}–{finish:g}s，須同步更新時間計畫')
            evidence = raw.get('evidence')
            if evidence is None:
                evidence = {}
            require(isinstance(evidence, dict), f'{aid}.evidence 必須是物件')
            kind = evidence.get('kind')
            require(kind is None or kind in EVIDENCE_KINDS, f'{aid}：證據 kind 須為 observed、rehearsal 或 estimate')
            if kind is None:
                unresolved.append(f'{aid}：尚未區分觀測、試演或估計依據')
            evidence_kinds.append(kind)
            for field in ('source', 'note'):
                value = evidence.get(field)
                require(value is None or isinstance(value, str), f'{aid}.evidence.{field} 必須是字串')
                if not nonblank(value):
                    unresolved.append(f'{aid}：時間證據缺少 {field}')
            actions[aid] = {'after': set(after), 'parents': set(after), 'resources': set(resources),
                            'low': low, 'high': high, 'start': start, 'end': end, 'window': window}

        if beats is not None:
            for bid in beat_windows.keys() - covered_beats:
                unresolved.append(f'{bid}：timing 尚未覆蓋此節拍；等待／落定也須明列')
        scheduled = [action['end'] for action in actions.values() if action['end'] is not None]
        report['scheduled_end_seconds'] = max(scheduled) if scheduled else None
        for aid, action in actions.items():
            for parent in sorted(action['after']):
                require(parent in actions, f'{aid}：依存動作 {parent!r} 不存在')
                prior = actions[parent]
                if action['start'] is not None and prior['end'] is not None:
                    if action['start'] < prior['end'] - EPSILON:
                        errors.append(f'{aid}：前置動作 {parent} 尚未結束，不可同時解鎖')

        # 同一資源依明列時間窗排序；相接端點可交接，不推測未列手部／場地占用。
        resources = {}
        for aid, action in actions.items():
            if action['window']:
                for resource in action['resources']:
                    resources.setdefault(resource, []).append(aid)
        for resource, ids in resources.items():
            ids.sort(key=lambda aid: (actions[aid]['start'], actions[aid]['end'], aid))
            for i, aid in enumerate(ids):
                action = actions[aid]
                for earlier in ids[:i]:
                    prior = actions[earlier]
                    if action['start'] < prior['end'] - EPSILON:
                        errors.append(f'{earlier}/{aid}：獨占資源 {resource} 的排定時間重疊')
                if i and actions[ids[i-1]]['end'] <= action['start'] + EPSILON:
                    action['parents'].add(ids[i-1])

        children = {aid: [] for aid in actions}
        degree = {aid: len(action['parents']) for aid, action in actions.items()}
        for aid, action in actions.items():
            for parent in action['parents']:
                children[parent].append(aid)
        order = [aid for aid in actions if degree[aid] == 0]
        for aid in order:
            for child in children[aid]:
                degree[child] -= 1
                if degree[child] == 0:
                    order.append(child)
        require(len(order) == len(actions), 'timing 依存／資源順序有循環，無法排定先後')
        lower, upper = {}, {}
        for aid in order:
            action = actions[aid]
            parents = action['parents']
            lower[aid] = (action['low'] if action['low'] is not None else 0) + max((lower[p] for p in parents), default=0)
            upper[aid] = (None if action['high'] is None or any(upper[p] is None for p in parents)
                          else action['high'] + max((upper[p] for p in parents), default=0))
            require(finite(lower[aid]) and (upper[aid] is None or finite(upper[aid])), 'timing 時間累加超出有限數值範圍')
        known_lower = max(lower.values(), default=0)
        upper_bound = None if any(v is None for v in upper.values()) else max(upper.values(), default=0)
        report['critical_path_seconds'] = {
            'lower': None if any(a['low'] is None for a in actions.values()) else known_lower,
            'upper': upper_bound,
        }
        if known_lower > target_seconds + EPSILON:
            overrun = True
            errors.append(f'必要串行動作的已知下界 {known_lower:g}s 超過鏡頭 {target_seconds:g}s')
        if upper_bound is not None and upper_bound > target_seconds + EPSILON:
            unresolved.append(f'串行動作時間上界 {upper_bound:g}s 超過鏡頭 {target_seconds:g}s')
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        errors.append(f'timing 格式／排程錯誤：{exc}')

    if overrun:
        report['status'] = 'overrun'
    elif not errors and not unresolved:
        report['status'] = 'fits_estimate' if 'estimate' in evidence_kinds else 'supported_on_record'
    if report['status'] == 'fits_estimate':
        report['notes'].append('時間上界可容納，但含估計值；這是估計排程，尚非實際演出證明。')
    elif report['status'] == 'supported_on_record':
        report['notes'].append('所記觀測／試演範圍可容納；本工具未播放或認證來源，不保證下一次表演或模型輸出。')
    return report


def validate_timing(timing, target_seconds, stage='plan', beats=None):
    """與 validate_shot 相同的 errors/notes 介面；submit 不放行未確認時間。"""
    report = check_timing(timing, target_seconds, beats)
    errors, notes = list(report['errors']), list(report['notes'])
    (errors if stage == 'submit' else notes).extend(report['unresolved'])
    notes.append('時間檢查狀態：'+report['status'])
    return errors, notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='完整合約或 timing 物件 JSON')
    parser.add_argument('--duration', type=float, help='只提供 timing 物件時的目標秒數')
    parser.add_argument('--stage', choices=('plan', 'submit'), default='plan')
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding='utf-8'))
        if isinstance(data, dict) and 'duration_seconds' in data:
            if args.duration is not None:
                parser.error('完整合約使用自身 duration_seconds，不接受 --duration 覆寫')
            if not isinstance(data.get('beats'), list):
                raise ValueError('完整合約的 beats 必須是陣列；不可略過節拍綁定')
            report = check_timing(data.get('timing'), data['duration_seconds'], data['beats'])
        else:
            if args.duration is None:
                parser.error('timing 物件需提供 --duration')
            report = check_timing(data, args.duration)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return int(bool(report['errors'] or (args.stage == 'submit' and report['unresolved'])))
    except (OSError, ValueError, TypeError) as exc:
        print(f'無法讀取 timing 資料：{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
