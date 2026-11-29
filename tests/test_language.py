import json
import unittest
import uuid
from urllib.request import Request, urlopen
from unittest.mock import patch

from design_server import DesignServer
from design_documents import SECTIONS
from metric_trees import FIELDS as METRIC_FIELDS
from solution_spaces import FIELDS as CASE_FIELDS


class LanguageTests(unittest.TestCase):
    def setUp(self):
        server = DesignServer()
        self.origin = server.__enter__().origin
        self.addCleanup(server.__exit__, None, None, None)

    def api(self, route, body=None, language='en'):
        headers = {'Content-Type': 'application/json', 'X-Architect-Request': '1'}
        if language:
            headers['X-Architect-Language'] = language
        request = Request(self.origin + '/api/' + route, json.dumps(body or {}).encode(), headers)
        with urlopen(request) as response:
            return json.load(response)

    def test_method_preferences_are_independent_per_language(self):
        route = 'problem-spaces/'
        defaults = self.api(route + 'method')
        russian = self.api(route + 'method', language=None)
        self.assertNotRegex(defaults['text'], '[А-я]')
        self.assertRegex(russian['text'], '[А-я]')
        for lang, initial, edited in [('ru', russian, 'Мои вопросы'), ('en', defaults, 'My questions')]:
            actual = self.api(route + 'save-method', {'text': edited, 'previous': initial['text']}, lang)
            self.assertEqual(actual['text'], edited)
        self.api(route + 'save-method', {'previous': 'My questions', 'text': None})
        self.assertEqual(self.api(route + 'method'), defaults)
        self.assertEqual(self.api(route + 'method', language='ru')['text'], 'Мои вопросы')

    def test_every_ai_action_receives_english_instructions_with_original_material(self):
        tree = str(uuid.uuid4())
        title = 'Исходная задача'
        body = {'id': tree, 'title': title, 'problem': title, 'problem_tree': [], 'revision': 0}
        self.api('problem-spaces/save', body)
        case = {**dict.fromkeys(CASE_FIELDS, 'Evaluate impact'), 'evidence': []}
        metric = {**dict.fromkeys(METRIC_FIELDS, ''), 'name': 'Revenue', 'children': []}
        doc = {'title': title, 'sections': {**dict.fromkeys(SECTIONS, ''), 'target': title}}
        record = {'id': 1, 'title': 'Study', 'url': 'https://example.org', 'summary': title, 'provider': 'arXiv'}
        hit = {'id': 1, 'business': 'Relevant', 'technical': 'Comparable', 'reuse': 'Validate locally',
               'outcome': 'Mixed', 'quote': title}
        with patch('solution_spaces.search', return_value=([record], [])):
            for model, route, payload, reply in (
                ('codex_chat', 'problem-spaces/suggest-questions', {**body, 'request': title}, [{'question': 'Why?', 'children': []}]),
                ('metric_trees', 'metric-trees/suggest', {'title': title, 'goal': title, 'request': title, 'metrics': [], 'path': []}, [metric]),
                ('solution_spaces', 'solution-spaces/generate', {'id': tree, 'request': title}, [case]),
                ('solution_spaces', 'solution-spaces/research', {'id': tree, 'case': case, 'source_revision': 1}, [hit]),
                ('design_assistant', 'design-documents/compose', doc, {'target': {'text': 'Goal', 'answers': [], 'cases': []}}),
                ('design_assistant', 'design-documents/review', doc, [{'section': 'target', 'quote': title, 'reason': 'Ambiguous', 'question': 'Which goal?'}]),
            ):
                with self.subTest(route=route), patch(model + '.standalone_answer', return_value=json.dumps(reply)) as llm:
                    self.api(route, payload)
                    _, prompt, instructions = llm.call_args.args
                    self.assertIn(title, prompt)
                    self.assertIn('Write all generated prose in English', instructions)
                    self.assertIn('JSON', instructions)
                    self.assertNotRegex(instructions, '[А-я]')
