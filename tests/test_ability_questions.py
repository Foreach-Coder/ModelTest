import ast
from collections import Counter
from dataclasses import FrozenInstanceError
import json
import unittest
from unittest.mock import patch

from modules.abilities.factories.candy import CandyFactory
from modules.abilities.factories.countdown import CountdownFactory, CountdownQuestion
from modules.abilities.factories.registry import FactoryRegistry, default_registry


def tagged(value):
    return f'<final-answer>{value}</final-answer>'


def independently_check(expression):
    """Independent rational-arithmetic oracle, also checks every intermediate."""
    from fractions import Fraction
    numbers = []
    def visit(node):
        if isinstance(node, ast.Constant):
            assert type(node.value) is int and node.value > 0
            numbers.append(node.value)
            return Fraction(node.value)
        assert isinstance(node, ast.BinOp)
        left, right = visit(node.left), visit(node.right)
        if isinstance(node.op, ast.Add): result = left + right
        elif isinstance(node.op, ast.Sub): result = left - right
        elif isinstance(node.op, ast.Mult): result = left * right
        elif isinstance(node.op, ast.Div): result = left / right
        else: raise AssertionError('Unexpected operator')
        assert result > 0 and result.denominator == 1
        return result
    return visit(ast.parse(expression, mode='eval').body), Counter(numbers)


class AbilityQuestionsTests(unittest.TestCase):
    def test_candy_migration_matches_strict_legacy_grading(self):
        question = CandyFactory().create({})
        cases = [
            (tagged('21'), 'correct', 21, '答案正确'),
            (tagged('20'), 'incorrect', 20, '答案错误'),
            (tagged('+00021'), 'correct', 21, '答案正确'),
            (tagged('-0'), 'incorrect', 0, '答案错误'),
            (tagged('21.0'), 'ungraded', None, '最终答案必须是整数'),
            (tagged('9' * 5000), 'incorrect', None, '答案错误，整数过长未返回完整值'),
            ('无答案', 'ungraded', None, '缺少最终答案标签'),
            (tagged('21') + '尾注', 'ungraded', None, '最终答案标签后只能有空白'),
            ('<FINAL-ANSWER>21</FINAL-ANSWER>', 'ungraded', None, '最终答案标签格式无效'),
            ('<final-answer x="1">21</final-answer>', 'ungraded', None, '最终答案标签不能带属性'),
            ('<final-answer>21', 'ungraded', None, '最终答案标签未闭合'),
            (tagged(tagged('21')), 'ungraded', None, '最终答案标签不能嵌套'),
            (tagged('21') * 2, 'ungraded', None, '最终答案标签重复'),
            ('<final-answer/>' + tagged('21'), 'ungraded', None, '最终答案标签格式无效'),
            ('</final-answer><final-answer>21', 'ungraded', None, '最终答案标签未闭合'),
            ('推理中有21，但最后为20。' + tagged('20'), 'incorrect', 20, '答案错误'),
            ('  解题过程\n<final-answer> \n+21\t</final-answer> \n', 'correct', 21, '答案正确'),
        ]
        for answer, status, value, reason in cases:
            with self.subTest(answer=answer[:100]):
                actual = question.grade(answer)
                self.assertEqual((actual.status, actual.final_answer, actual.grading_reason),
                                 (status, value, reason))
        self.assertEqual(question.prompt, CANDY_PROMPT_FIXTURE)

    def test_countdown_correct_and_number_multiset(self):
        question = CountdownFactory().create({'source': 'fixed'})
        self.assertEqual(question.grade(tagged('(100+3)*(6*75/50)+25')).status, 'correct')
        self.assertEqual(question.grade(tagged('25+(75*6/50)*(3+100)')).status, 'correct')
        # Also equals 952, but repeats 6 and omits 75 and 100.
        self.assertEqual(question.grade(tagged('50*(25-6)+6/3')).status, 'incorrect')
        self.assertEqual(question.grade(tagged('952')).status, 'incorrect')

    def test_countdown_grades_reported_math_symbols_and_preserves_answer(self):
        question = CountdownFactory().create({'source': 'generated', 'seed': 3142290477})
        self.assertEqual(Counter(question.numbers), Counter([6, 2, 5, 2, 2, 9]))
        self.assertEqual(question.target, 113)
        # All five reported answers use the six numbers exactly once and equal 113.
        for expression in ['((((6×9)×2)+5)+2)−2', '6×9×2+5×(2÷2)',
                           '9×(6+2+2+2)+5', '6×9×2+5×(2÷2)',
                           '6×9×(2+2−2)+5']:
            with self.subTest(expression=expression):
                result = question.grade(tagged(expression))
                self.assertEqual(result.status, 'correct')
                self.assertEqual(result.final_answer, expression)

    def test_countdown_math_symbols_keep_arithmetic_and_syntax_constraints(self):
        question = CountdownFactory().create({'source': 'generated', 'seed': 3142290477})
        for expression in ['6×9×2+5', '9×(6+2+2+2)−5',
                           '9×(6+2+2÷5)+2', '6×9×2+5×(2÷2) # comment',
                           '6×9×2+5×(2÷2)=113', '6×9×2+5×(2÷2);print(113)',
                           '6×9×2+5×(2÷2)+abs(0)']:
            with self.subTest(expression=expression):
                self.assertEqual(question.grade(tagged(expression)).status, 'incorrect')

    def test_countdown_accepts_only_expression_tokens(self):
        question = CountdownFactory().create({})
        expression = '(100+3)*(6*75/50)+25'
        for invalid in [expression + ' # explanation',
                        '(100+3)*(6*75/50)+25\n# explanation',
                        '(100+3)*(6*75/50)+25; explanation',
                        '(100+3)*(6*75/50)+0x19']:
            with self.subTest(expression=invalid):
                self.assertEqual(question.grade(tagged(invalid)).status, 'incorrect')
        for valid in ['  (100 + 3) * (6 * 75 / 50) + 25  ',
                      '((100 + 3) *\n (6 * 75 / 50) + 25)',
                      '(100+3)\t* (6*75/50)+25']:
            with self.subTest(expression=valid):
                self.assertEqual(question.grade(tagged(valid)).status, 'correct')

    def test_countdown_rejects_unsafe_or_invalid_operations(self):
        question = CountdownFactory().create({})
        expressions = ['abs(952)', '__import__("os").getcwd()', 'x.y', '2**10',
                       '-1+953', '952.0', 'True', '1/0', '(1-2)+953',
                       '3/2*2', '1//1', '"952"', '[952][0]', '1+' * 1000 + '1']
        with patch('builtins.eval', side_effect=AssertionError('eval called')), patch('os.getcwd', side_effect=AssertionError('executed')):
            for expression in expressions:
                self.assertEqual(question.grade(tagged(expression)).status, 'incorrect', expression)
        for answer in ['952', '<FINAL-ANSWER>952</FINAL-ANSWER>', tagged('952') * 2, tagged('952') + 'x']:
            self.assertEqual(question.grade(answer).status, 'ungraded')

    def test_generated_reproducible_unique_and_independently_solvable(self):
        factory = CountdownFactory()
        for seed in range(30):
            question = factory.create({'source': 'generated', 'seed': seed})
            again = factory.create({'source': 'generated', 'seed': seed})
            self.assertEqual(question.prompt, again.prompt)
            self.assertNotEqual(question.question_id, again.question_id)
            value, numbers = independently_check(question._witness)
            self.assertEqual(value, question.target)
            self.assertEqual(numbers, Counter(question.numbers))
            self.assertEqual(len(question.numbers), 6)
            self.assertTrue(100 <= question.target <= 999)
            self.assertEqual(question.grade(tagged(question._witness)).status, 'correct')
        automatic = factory.create({'source': 'generated'})
        self.assertIs(type(automatic.public()['parameters']['seed']), int)

    def test_public_whitelist_and_immutable_question(self):
        for question in [CandyFactory().create({}), CountdownFactory().create({}), CountdownFactory().create({'source':'generated','seed': 42})]:
            public = question.public()
            self.assertEqual(set(public), {'question_id','factory_id','version','title','prompt','parameters'})
            self.assertNotIn('_witness', json.dumps(public))
            self.assertNotIn('answer', public)
            if hasattr(question, '_witness'):
                self.assertNotIn(question._witness, json.dumps(public))
            public['parameters']['bad'] = True
            self.assertNotIn('bad', question.public()['parameters'])
            with self.assertRaises(FrozenInstanceError):
                question.prompt = 'changed'

    def test_registry_and_validation(self):
        registry = default_registry()
        self.assertEqual([item['id'] for item in registry.list()], ['candy', 'countdown'])
        self.assertEqual(registry.get('candy').parameters, [])
        for invalid in ['unknown', None, [], {}]:
            with self.assertRaises(ValueError): registry.get(invalid)
        for params in [None, [], {'unknown':1}, {'source':'bad'}, {'seed':True}, {'seed':-1}, {'seed':2**32}, {'seed':'1'}]:
            with self.assertRaises(ValueError): CountdownFactory().create(params)
        with self.assertRaises(ValueError): CandyFactory().create({'seed':1})

    def test_repeated_numbers_and_positive_integer_intermediates(self):
        question = CountdownQuestion('test', (1, 1, 2, 3, 4, 6), 7, '')
        self.assertEqual(question.grade(tagged('6+4-3+2-1-1')).status, 'correct')
        for expression in ['6+(1-3)+4-2+1', '6+4-3+2-(1*1)',
                           '6+(3/2*4)-1-1']:
            self.assertEqual(question.grade(tagged(expression)).status, 'incorrect')
        division = CountdownQuestion('test', (3, 2, 2), 3, '')
        self.assertEqual(division.grade(tagged('3/2*2')).status, 'incorrect')
        self.assertEqual(division.grade(tagged('3*2/2')).status, 'correct')

    def test_generation_exhaustion_is_bounded_and_explicit(self):
        class UnluckyRandom:
            def randint(self, low, high): return 1
            def randrange(self, limit): return 0
            def choice(self, choices): return choices[0]
        with patch('modules.abilities.factories.countdown.random.Random', return_value=UnluckyRandom()):
            with self.assertRaisesRegex(ValueError, '无法生成题目'):
                CountdownFactory().create({'source': 'generated', 'seed': 0})

    def test_registry_rejects_duplicate_ids_and_metadata_is_detached(self):
        with self.assertRaises(ValueError):
            FactoryRegistry([CandyFactory(), CandyFactory()])
        registry = default_registry()
        metadata = registry.list()
        metadata[1]['parameters'][0]['options'][0]['value'] = 'broken'
        self.assertEqual(registry.list()[1]['parameters'][0]['options'][0]['value'], 'fixed')


CANDY_PROMPT_FIXTURE = """不使用任何外部工具回答以下问题：

在一个黑色的袋子里放有三种口味的糖果，每种糖果有两种不同的形状（圆形和五角星形，不同的形状靠手感可以分辨）。现已知不同口味的糖和不同形状的数量统计如下表。参赛者需要在活动前决定摸出的糖果数目，那么，最少取出多少个糖果才能保证手中同时拥有不同形状的苹果味和桃子味的糖？（同时手中有圆形苹果味匹配五角星桃子味糖果，或者有圆形桃子味匹配五角星苹果味糖果都满足要求）

        苹果味  桃子味  西瓜味
圆形       7      9      8
五角星形   7      6      4

请给出解题过程，并在回答最后使用 <final-answer>整数</final-answer> 输出最终答案。该标签只能出现一次，标签内不要包含单位、解释或其他内容。
"""


if __name__ == '__main__':
    unittest.main()
