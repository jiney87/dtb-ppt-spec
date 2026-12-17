import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / 'scripts'))
from preflight import check


class WorkflowTrials(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((SKILL / 'references/workflow/example.json').read_text())
        self.page = self.doc['pages'][0]
        self.edit = self.page['text']['edits'][0]
        self.first = self.page['layout']['options'][0]
        self.photo = dict(role='evidence', source='图1', purpose='现场核实', preserve='货架', actions=['original'])

    def fails(self, token):
        self.assertTrue(any(token in issue for issue in check(self.doc)), token)

    def test_example(self):
        self.assertEqual(check(self.doc), [])

    def test_text_only(self):
        del self.page['layout'], self.page['images']
        self.assertEqual(check(self.doc,'text'), [])
        self.fails('缺少步骤')

    def test_numbers(self):
        self.edit['after'] += '增长20%'
        self.fails('数字')

    def test_unit_change(self):
        self.edit['after'] = self.edit['after'].replace('12家', '12人')
        self.fails('单位')

    def test_unlisted_qualifier(self):
        self.edit['keep'] = []
        self.edit['after'] = self.edit['after'].replace('仅','')
        self.fails('限定')

    def test_plan_without_explicit_locks(self):
        self.edit.update(before="计划下月回访", after="下月回访", keep=[])
        self.fails("限定")

    def test_locked(self):
        self.edit['mode'] = 'locked'
        self.fails('锁定')

    def test_name(self):
        self.edit['after'] = self.edit['after'].replace('东区','西区')
        self.fails('保留词')

    def test_evidence(self):
        self.page['images']['items'] = [self.photo]
        self.assertEqual(check(self.doc,'images'), [])
        self.photo['actions'] += ['retouch']
        self.fails('处理动作')

    def test_generated(self):
        self.page['images']['items'] = [self.photo]
        self.photo.update(role='illustration',actions=['generate'],labelled='false')
        self.fails('标注')
        self.photo['labelled'] = True
        self.assertEqual(check(self.doc), [])

    def test_image_skip(self):
        del self.page['images']['skip_reason']
        self.fails('对象数组')

    def test_stale(self):
        self.page['images']['revision'] = 2
        self.fails('版本')

    def test_duplicate(self):
        self.doc['pages'].append(copy.deepcopy(self.page))
        self.fails('重复')

    def test_unknown_nested(self):
        self.first['forms'] = ['funnel']
        self.fails('nested')

    def test_wrong_order(self):
        self.first['forms'] = ['flow']
        self.fails('ordered')

    def test_mixed(self):
        self.first['forms'] = ['table','waterfall']
        self.page['conditions']['additive'] = True
        self.fails('exclusive')

    def test_false_string(self):
        self.page['conditions']['ordered'] = 'false'
        self.fails('布尔')

    def test_one_option(self):
        self.page['layout']['options'].pop()
        self.fails('单版')
        self.page['layout']['single_reason'] = '指定'
        self.assertEqual(check(self.doc), [])

    def test_stage_typo(self):
        with self.assertRaises(ValueError):
            check(self.doc, 'typo')

    def test_layout_only(self):
        del self.page['images'], self.page['text']
        self.assertEqual(check(self.doc, 'layout'), [])
        self.first['forms'] = ['matrix']
        self.assertTrue(check(self.doc, 'layout'))

    def test_bad_input(self):
        self.page['layout']['options'] = [None]
        self.fails('对象数组')
        with self.assertRaises(ValueError):
            check({'pages':[]})

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'plan.json'
            for contents,code in [(json.dumps(self.doc),0),('{"pages":[{}]}',1),('broken',2)]:
                path.write_text(contents)
                p = subprocess.run([sys.executable,'-B',str(SKILL/'scripts/preflight.py'),str(path)],capture_output=True)
                self.assertEqual(p.returncode,code)
                if code < 2:
                    self.assertIs(json.loads(p.stdout)['final_approval'], False)
                self.assertEqual(path.read_text(),contents)

    def test_v25(self):
        from page_library import recommend
        catalog = {"patterns": [{
            "id":"demo", "status":"reference", "logic":["parallel"], "evidence":["synthetic"],
            "capacity":{"min":3, "max":3}, "requires":{"same_level_objects":True},
            "capabilities":{"native_rebuild":True}, "name":"demo", "version":"1",
            "asset":"sample.svg", "read_order":[], "use_when":[], "avoid_when":[]
        }]}
        self.assertEqual(recommend(self.page, catalog)["status"], "choose_after_review")
        for field in ("revision", "images", "text", "layout"):
            del self.page[field]
        self.assertEqual(recommend(self.page, catalog)["status"], "choose_after_review")
        del self.page["conditions"]["same_level_objects"]
        self.assertEqual(recommend(self.page, catalog)["status"], "rebuild")


if __name__ == '__main__':
    unittest.main()
