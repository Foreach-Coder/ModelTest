"""Countdown construction and bounded, non-executing arithmetic validation."""

import ast
from collections import Counter
from dataclasses import dataclass, field
import random
import re
from uuid import uuid4

from ..contracts import GradeResult

MAX_EXPRESSION_LENGTH = 512
MAX_NODES = 64
MAX_DEPTH = 16
MAX_GENERATION_ATTEMPTS = 256
MATH_OPERATORS = str.maketrans({'×': '*', '÷': '/', '−': '-'})


def _extract_expression(answer):
    opening, closing = '<final-answer>', '</final-answer>'
    tags = re.findall(r'</?\s*final-answer\b[^<>]*(?:>|(?=<|$))', answer, re.IGNORECASE)
    if tags != [opening, closing]:
        return None, '最终答案标签格式无效'
    start, end = answer.find(opening), answer.find(closing)
    if start < 0 or end < start or answer[end + len(closing):].strip():
        return None, '最终答案标签格式无效'
    return answer[start + len(opening):end].strip(), None


def _evaluate(expression, numbers):
    if not expression or len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError('算式为空或过长')
    # Accept conventional mathematical notation without rewriting the saved answer.
    # Map only unambiguous operators; all existing syntax and arithmetic checks apply.
    expression = expression.translate(MATH_OPERATORS)
    # Python's parser discards comments and accepts extra literal spellings.
    # Validate the puzzle's input alphabet before building the restricted AST.
    if not re.fullmatch(r'[0-9\s()+*/-]+', expression):
        raise ValueError('算式只能包含数字、加减乘除、括号和空白')
    tree = ast.parse(expression, mode='eval')
    used = []
    remaining = MAX_NODES

    def visit(node, depth=0):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > MAX_DEPTH:
            raise ValueError('算式过于复杂')
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value > 0:
            # Reject oversized/unavailable literals before doing arithmetic.
            if node.value not in numbers:
                raise ValueError('只能使用给定数字')
            used.append(node.value)
            return node.value
        if not isinstance(node, ast.BinOp) or type(node.op) not in (ast.Add, ast.Sub, ast.Mult, ast.Div):
            raise ValueError('只能使用正整数、加减乘除和括号')
        left, right = visit(node.left, depth + 1), visit(node.right, depth + 1)
        if isinstance(node.op, ast.Add): result = left + right
        elif isinstance(node.op, ast.Sub): result = left - right
        elif isinstance(node.op, ast.Mult): result = left * right
        else:
            if right == 0 or left % right:
                raise ValueError('除法必须整除且除数不能为零')
            result = left // right
        if result <= 0:
            raise ValueError('所有中间结果必须为正整数')
        return result

    result = visit(tree.body)
    if Counter(used) != Counter(numbers):
        raise ValueError('每个给定数字必须按出现次数恰好使用一次')
    return result


@dataclass(frozen=True)
class CountdownQuestion:
    question_id: str
    numbers: tuple[int, ...]
    target: int
    _witness: str = field(repr=False)
    source: str = 'fixed'
    seed: int | None = None
    factory_id: str = 'countdown'
    version: str = '1'
    title: str = 'Countdown 数字运算'

    @property
    def prompt(self):
        return (f'不使用任何外部工具回答以下问题：\n\n给定数字：{", ".join(map(str, self.numbers))}。'
                f'目标：{self.target}。\n每个数字按其出现次数恰好使用一次，只能使用二元加、减、乘、除和括号。'
                '所有中间结果必须为正整数，除法必须整除。请构造等于目标的算式。\n'
                '请给出解题过程，并在回答最后使用 <final-answer>算式</final-answer> 输出最终答案。'
                '该标签只能出现一次，标签内不要包含等号、解释或其他内容。')

    def public(self):
        parameters = {'source': self.source}
        if self.source == 'generated': parameters['seed'] = self.seed
        return {'question_id': self.question_id, 'factory_id': self.factory_id,
                'version': self.version, 'title': self.title, 'prompt': self.prompt,
                'parameters': parameters}

    def grade(self, answer: str) -> GradeResult:
        expression, error = _extract_expression(answer)
        if error:
            return GradeResult('ungraded', None, error)
        try:
            value = _evaluate(expression, self.numbers)
        except (ValueError, SyntaxError, RecursionError) as error:
            return GradeResult('incorrect', expression, str(error))
        correct = value == self.target
        return GradeResult('correct' if correct else 'incorrect', expression,
                           '答案正确' if correct else '算式结果不等于目标')


def _generate(seed):
    rng = random.Random(seed)
    for _ in range(MAX_GENERATION_ATTEMPTS):
        numbers = tuple(rng.randint(1, 10) for _ in range(6))
        pool = [(number, str(number)) for number in numbers]
        while len(pool) > 1:
            left, lexpr = pool.pop(rng.randrange(len(pool)))
            right, rexpr = pool.pop(rng.randrange(len(pool)))
            choices = [(left + right, '+'), (left * right, '*')]
            if left > right: choices.append((left - right, '-'))
            if left % right == 0: choices.append((left // right, '/'))
            value, operator = rng.choice(choices)
            pool.append((value, f'({lexpr}{operator}{rexpr})'))
        target, witness = pool[0]
        if 100 <= target <= 999:
            return numbers, target, witness
    raise ValueError('无法生成题目，请更换种子重试')


class CountdownFactory:
    id = 'countdown'
    name = 'Countdown'
    version = '1'

    @property
    def parameters(self):
        return [
            {'name': 'source', 'label': '出题方式', 'type': 'select', 'default': 'fixed',
             'options': [{'value': 'fixed', 'label': '经典题'}, {'value': 'generated', 'label': '生成题'}]},
            {'name': 'seed', 'label': '种子', 'type': 'integer', 'default': None,
             'min': 0, 'max': 4294967295, 'required': False, 'visible_when': {'source': 'generated'}},
        ]

    def public(self):
        return {'id': self.id, 'name': self.name, 'version': self.version,
                'parameters': self.parameters}

    def create(self, params: dict) -> CountdownQuestion:
        if not isinstance(params, dict) or set(params) - {'source', 'seed'}:
            raise ValueError('出题参数无效')
        source = params.get('source', 'fixed')
        if source not in ('fixed', 'generated'):
            raise ValueError('出题方式无效')
        seed = params.get('seed')
        if seed is not None and (type(seed) is not int or not 0 <= seed <= 4294967295):
            raise ValueError('种子必须为 0–4294967295 的整数')
        if source == 'fixed':
            return CountdownQuestion(uuid4().hex, (25, 50, 75, 100, 3, 6), 952, '(100+3)*(6*75/50)+25')
        if seed is None:
            seed = random.SystemRandom().randrange(2**32)
        numbers, target, witness = _generate(seed)
        return CountdownQuestion(uuid4().hex, numbers, target, witness, source, seed)
