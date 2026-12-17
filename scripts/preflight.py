"""Read-only checks on the declared workflow. Never certifies a slide."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

STAGES = ('text', 'images', 'layout')
GUARDS = {
    'bars': ('comparable', 'zero_baseline'), 'line': ('time_order',),
    'funnel': ('nested',), 'flow': ('ordered',),
    'matrix': ('two_axes', 'thresholds'), 'waterfall': ('additive', 'exclusive'),
    'composition': ('exclusive', 'complete'),
    'table': (), 'parallel': (), 'annotated': (), 'statement': (),
}
SAFE = {'original', 'callout', 'detail', 'redact'}
ACTIONS = {'evidence': SAFE, 'product': SAFE | {'cutout'},
           'diagram': SAFE | {'native'}, 'illustration': SAFE | {'generate', 'retouch', 'cutout'}}
NUMBER = re.compile(r'[+−-]?\d+(?:,\d{3})*(?:\.\d+)?(?:个百分点|万元|亿元|家|人|元|月|年|%|％)?')


QUALIFIERS = ('计划', '可能', '建议', '仅', '预计', '未', '不含', '拟', '暂不', '同比', '环比', '不超过', '至少', '至多')


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def fields(row, names):
    return [key + ' 缺失' for key in names.split() if not filled(row.get(key))]


def sequence(row, key):
    value = row.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, dict) for v in value):
        raise ValueError(key + ' 需要非空对象数组')
    return value


def text_checks(data):
    for i, row in enumerate(sequence(data, 'edits'), 1):
        tag = f'文案{i} '
        missing = fields(row, 'source before after')
        if missing:
            yield tag + '、'.join(missing)
            continue
        original, edited = row['before'], row['after']
        mode = row.get('mode')
        if mode not in ('locked', 'condense'):
            yield tag + '权限未知'
        if mode == 'locked' and original != edited:
            yield tag + '逐字锁定内容改变'
        locks = row.get('keep')
        if not isinstance(locks, list) or not all(filled(x) for x in locks):
            yield tag + '需显式列出保留词数组'
        elif any(x not in original or original.count(x) != edited.count(x) for x in locks):
            yield tag + '保留词缺失或次数改变'
        if any(original.count(x) != edited.count(x) for x in QUALIFIERS):
            yield tag + '范围、时态或统计限定词有变化'
        if Counter(NUMBER.findall(original)) != Counter(NUMBER.findall(edited)):
            yield tag + '数字或单位变化，须对照原稿复核'


def image_checks(data):
    if data.get('items') == [] and filled(data.get('skip_reason')):
        return
    for i, row in enumerate(sequence(data, 'items'), 1):
        tag = f'素材{i} '
        for error in fields(row, 'source purpose preserve'):
            yield tag + error
        role, actions = row.get('role'), row.get('actions')
        if not filled(role) or role not in ACTIONS:
            yield tag + '图像用途未知'
        elif not isinstance(actions, list) or not actions or any(
                not filled(a) or a not in ACTIONS[role] for a in actions):
            yield tag + '处理动作超出素材用途'
        elif 'generate' in actions and row.get('labelled') is not True:
            yield tag + '生成示意需明确标注'


def layout_checks(data, conditions):
    for error in fields(data, 'choice reason fallback'):
        yield error
    options = sequence(data, 'options')
    if len(options) == 1 and not filled(data.get('single_reason')):
        yield '单版需注明约束或唯一读法'
    ids = set()
    for option in options:
        for error in fields(option, 'id order zones'):
            yield error
        key = option.get('id')
        if filled(key):
            if key in ids:
                yield '重复方案编号'
            ids.add(key)
    selected = [o for o in options if o.get('id') == data.get('choice')]
    if len(selected) != 1:
        yield '选中方案不存在或不唯一'
        return
    charts = selected[0].get('forms')
    if not isinstance(conditions, dict) or any(type(v) is not bool for v in conditions.values()):
        yield '关系条件必须是布尔值'
        return
    if not isinstance(charts, list) or not charts:
        yield '未指定表达形式'
        return
    for form in charts:
        if not filled(form) or form not in GUARDS:
            yield '未知表达形式，转人工复核'
            continue
        for need in GUARDS[form]:
            if conditions.get(need) is not True:
                yield form + ' 缺少成立条件 ' + need


def check(doc, stage='all'):
    if stage not in (*STAGES, 'all'):
        raise ValueError('未知检查范围')
    if not isinstance(doc, dict):
        raise ValueError('根须为对象')
    issues = []
    seen = set()
    for i, page in enumerate(sequence(doc, 'pages'), 1):
        pid = page.get('page_id')
        if not filled(pid) or pid in seen:
            issues.append(f'第{i}页编号缺失或重复')
            continue
        seen.add(pid)
        rev = page.get('revision')
        if type(rev) is not int or rev < 1:
            issues.append(pid + ' 非法版本')
            continue
        for name, fn in zip(STAGES, (text_checks, image_checks, layout_checks)):
            if stage not in ('all', name):
                continue
            part = page.get(name)
            prefix = f'{pid}/{name} '
            if not isinstance(part, dict):
                issues.append(prefix + '缺少步骤结果')
                continue
            if type(part.get('revision')) is not int or part['revision'] != rev:
                issues.append(prefix + '版本不一致')
            try:
                checks = fn(part, page.get('conditions')) if name == 'layout' else fn(part)
                issues.extend(prefix + msg for msg in checks)
            except ValueError as error:
                issues.append(prefix + str(error))
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--stage', choices=('all',) + STAGES, default='all')
    args = parser.parse_args()
    try:
        errors = check(json.loads(args.file.read_text(encoding='utf-8')), args.stage)
    except (OSError, ValueError, RecursionError) as exc:
        print('输入无效:', exc, file=sys.stderr)
        return 2
    result = {'scope': args.stage, 'status': 'needs_review' if errors else 'preflight_only',
              'issues': errors, 'final_approval': False}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
