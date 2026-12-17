import json
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import ai_connection
from design_server import DesignServer


class MockInterviewTest(unittest.TestCase):
    def setUp(self):
        self.server = self.enterContext(DesignServer())
        self.body = {'scenario': 'news', 'stage': 'training-data', 'response': 'Log each feed impression.',
                     'earlier_responses': {'problem': 'Increase seven-day return visits.'}}

    def post(self, action, body=None):
        request = Request(f'{self.server.origin}/api/mock-interview/{action}', json.dumps(body or {}).encode(),
                          {'Content-Type': 'application/json', 'X-Architect-Request': '1', 'X-Architect-Language': 'en'})
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    @patch('codex_chat.codex_client')
    def test_guide_uses_meta_order_without_a_model_connection(self, client):
        stages = self.post('guide')['stages']
        self.assertEqual([stage['title'] for stage in stages], [
            'Problem Navigation', 'Training Data', 'Feature Engineering', 'Modeling', 'Evaluation & Deployment',
        ])
        client.assert_not_called()

    @patch('ai_connection.Compatible.answer')
    @patch('codex_chat.codex_client')
    def test_evaluation_uses_configured_api(self, client, compatible_answer):
        ai_connection.save(self.server.root, {'provider': 'compatible', 'base_url': 'http://localhost:9999/v1',
                                              'model': 'other'})
        compatible_answer.return_value = '{}'
        with self.assertRaises(HTTPError) as caught:
            self.post('evaluate', self.body)
        self.assertEqual(caught.exception.code, 502)
        client.assert_not_called()
        compatible_answer.assert_called_once()

    @patch('codex_chat.codex_client')
    def test_feedback_uses_prior_responses_and_checks_model_output(self, client):
        ai_connection.save(self.server.root, {'provider': 'codex'})
        connection = client.return_value
        connection.status.return_value = {'connected': True}
        model_feedback = {'criteria': {'collection': {'score': 2, 'feedback': 'The observation is a feed impression.'},
                                       'labels': {'score': 0, 'feedback': 'Define the target event.'},
                                       'validity': {'score': 1, 'feedback': 'Explain when the log becomes available.'}},
                          'summary': 'The example unit is clear.', 'next_step': 'Define a label time window.',
                          'follow_up': 'How would impression position affect the labels?'}
        connection.answer.return_value = f'```json\n{json.dumps(model_feedback)}\n```'

        feedback = self.post('evaluate', self.body)['feedback']
        self.assertEqual((feedback['score'], feedback['max_score']), (3, 6))
        self.assertEqual(feedback['follow_up'], model_feedback['follow_up'])
        prompt = json.loads(connection.answer.call_args.args[0])
        self.assertEqual(prompt['candidate_response'], self.body['response'])
        self.assertEqual(prompt['earlier_responses'], [{'stage': 'Problem Navigation',
                                                        'response': 'Increase seven-day return visits.'}])

        connection.answer.reset_mock()
        with self.assertRaises(HTTPError) as caught:
            self.post('evaluate', {**self.body, 'earlier_responses': {'modeling': 'Future-stage material'}})
        self.assertEqual(caught.exception.code, 400)
        connection.answer.assert_not_called()

        model_feedback['criteria']['validity']['score'] = True
        connection.answer.return_value = json.dumps(model_feedback)
        with self.assertRaises(HTTPError) as caught:
            self.post('evaluate', self.body)
        self.assertEqual(caught.exception.code, 502)
