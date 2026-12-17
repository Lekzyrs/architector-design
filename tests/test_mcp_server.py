from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from design_server import DesignServer
from solution_spaces import FIELDS as CASE_FIELDS

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ModuleNotFoundError as exc:
    if exc.name != 'mcp':
        raise
    ClientSession = None


@unittest.skipUnless(ClientSession, 'Install requirements-mcp.txt to test the optional server')
class LocalMCPTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self):
        workspace = self.enterContext(DesignServer())
        path = Path(__file__).resolve().parents[1] / 'mcp_server.py'
        params = StdioServerParameters(command=sys.executable,
                                       args=[str(path), '--port', str(workspace.server.server_port)])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            self.client = client
            await client.initialize()
            yield

    async def tool(self, name, **arguments):
        result = await self.client.call_tool(name, arguments)
        self.assertFalse(result.isError, result.content)
        return result.structuredContent

    async def test_round_trip_all_stages_and_board(self):
        async with self.connect():
            await self.check_all_stages_and_board()

    async def check_all_stages_and_board(self):
        task = (await self.tool('create_task', title='Subscription ranking'))['id']
        match = await self.tool('list_tasks', query='RANKING')
        self.assertEqual(match['unlinked'][0]['draft_id'], task)

        tree_id, metric_id = str(uuid4()), str(uuid4())
        await self.tool('save_problem_tree', body={'id': tree_id, 'revision': 0, 'draft_task': task,
                                                'title': 'Ranking', 'problem': 'Select subscriptions',
                                                'problem_tree': []})
        metric = dict.fromkeys(('role', 'definition', 'unit', 'direction', 'measurement', 'relation', 'check'), '')
        metric.update(name='Revenue', children=[])
        await self.tool('save_metric_tree', body={'id': metric_id, 'revision': 0, 'draft_task': task,
                                                'title': 'Metrics', 'goal': 'Increase revenue', 'metrics': [metric]})
        context = await self.tool('get_task', task_id=task)
        scope = context['scope']
        self.assertEqual(context['document'], None)

        case = dict.fromkeys(CASE_FIELDS, '') | {'title': 'Rank by popularity', 'evidence': []}
        await self.tool('save_cases', body={**scope, 'id': tree_id, 'version': 0,
                                           'source_revision': 1, 'options': [case]})
        board = await self.tool('get_board', body=scope)
        await self.tool('save_board', body={**scope, 'revision': board['revision'],
                                           'scene': {'type': 'excalidraw', 'elements': [], 'files': {}}})
        await self.tool('add_board_questions', body={**scope, 'questions': [
            {'question': 'How many subscriptions?', 'answer': 'Three'}]})
        preview = await self.tool('preview_board_text', body={**scope, 'labels': ['How many subscriptions?']})
        self.assertEqual(preview['text'], 'How many subscriptions?\nThree')

        saved = await self.tool(
            'save_document', task_id=task, revision=0, sections={'problem': 'Choose three'},
            section_sources={'problem': {'answers': [1], 'cases': [1]}, 'metric_validation': {'metrics': [1]}},
            source_versions={'problem_revision': 2, 'case_version': 1, 'metric_revision': 1},
        )
        sources = saved['document']['sources']
        self.assertEqual(sources['problem']['answers'][0]['answer'], 'Three')
        self.assertEqual(sources['problem']['cases'], [{'id': 1, 'title': case['title']}])
        self.assertEqual(sources['metric_validation']['metric_tree']['nodes'][0]['path'], ['Revenue'])
        self.assertEqual(saved['document']['task_links'], {'tree_id': tree_id, 'metric_tree_id': metric_id})
        transfer = {**scope, 'id': str(uuid4()), 'section': 'validation', 'text': preview['text']}
        await self.tool('add_board_text', body=transfer)
        await self.tool('add_board_text', body=transfer)
        latest = await self.tool('get_task', task_id=task)
        self.assertEqual(latest['solutions']['saved']['options'][0]['title'], case['title'])
        self.assertEqual(latest['metrics']['metrics'][0]['name'], 'Revenue')
        self.assertEqual(latest['document']['sections']['validation'].count('Three'), 1)
        self.assertEqual(latest['document']['sections']['problem'], 'Choose three')
        self.assertEqual(latest['document']['revision'], saved['document']['revision'] + 1)
        self.assertEqual(latest['document']['sources'], sources)
        outdated_source = await self.client.call_tool('save_document', {
            'task_id': task, 'revision': latest['document']['revision'], 'sections': {},
            'section_sources': {'metric_validation': {'metrics': [1]}},
            'source_versions': {'metric_revision': 2},
        })
        self.assertTrue(outdated_source.isError)
        self.assertIn('Metric revision is missing or changed', outdated_source.content[0].text)
        stale = await self.client.call_tool('save_document', {'task_id': task, 'revision': 1,
                                                           'sections': {'problem': 'Stale change'}})
        self.assertTrue(stale.isError)
        self.assertIn('409', stale.content[0].text)

        copy_id = str(uuid4())
        doc = latest['document']
        await self.tool('duplicate_document', body={**doc, 'original_id': task, 'id': copy_id, 'title': 'Copy'})
        copy = await self.tool('get_task', task_id=copy_id)
        self.assertNotEqual(copy['problem']['id'], tree_id)
        self.assertNotEqual(copy['metrics']['id'], metric_id)
        self.assertEqual((await self.tool('get_board', body=copy['scope']))['revision'], 1)

    async def test_method_languages_and_ai_review(self):
        async with self.connect():
            await self.check_method_languages_and_ai_review()

    async def check_method_languages_and_ai_review(self):
        english = await self.tool('get_methodology', area='document', language='en')
        russian = await self.tool('get_methodology', area='document', language='ru')
        await self.tool('save_methodology', area='document', mode='review', language='en',
                        previous=english['review']['text'], text='Check the measurement window.')
        self.assertEqual((await self.tool('get_methodology', area='document'))['review']['text'],
                         'Check the measurement window.')
        self.assertEqual(await self.tool('get_methodology', area='document', language='ru'), russian)

        reply = [{'section': 'problem', 'quote': 'Popularity', 'reason': 'No comparison', 'question': 'What is the baseline?'}]
        sections = dict.fromkeys(('problem', 'target', 'metric_validation', 'dataset', 'validation', 'model_training'), '')
        sections['problem'] = 'Popularity'
        with patch('design_assistant.standalone_answer', return_value=json.dumps(reply)) as model:
            result = await self.tool('review_document', body={'title': 'Ranking', 'sections': sections})
        self.assertEqual(result['comments'], reply)
        self.assertIn('Check the measurement window.', model.call_args.args[2])
        with patch('codex_chat.request', return_value={'connected': False, 'login': {'code': 'private'}}):
            self.assertEqual(await self.tool('get_ai_status'), {'connected': False})

        tools = {tool.name: tool for tool in (await self.client.list_tools()).tools}
        self.assertTrue(tools['get_task'].annotations.readOnlyHint)
        self.assertTrue(tools['delete_document'].annotations.destructiveHint)
        self.assertTrue(tools['research_case'].annotations.openWorldHint)
        self.assertNotIn('configure', tools)

    async def test_interview_session(self):
        from mock_interview import STAGES

        def model(_root, _instructions, payload, **kwargs):
            if payload['task'] == 'prepare':
                return dict(title='News', brief='Rank news.', case_requirements='Private constraint',
                            interviewer_notes='Private notes')
            if payload['task'] == 'diagram':
                return {'mermaid': 'flowchart LR\n A --> B'}
            if payload['task'] == 'review':
                return dict(summary='Review', priorities=['Scale', 'Latency'], stages={
                    key: dict(summary='OK', next_step='Measure', criteria={
                        c: dict(score=1, feedback='Good') for c in stage['criteria']
                    }) for key, stage in STAGES.items()
                })
            return {'message': 'Follow-up'}

        with patch('interview_sessions.call', side_effect=model), patch('interview_materials.bank', return_value=[]), \
                patch('interview_materials.materials_root', return_value=Path('/unused')):
            async with self.connect():
                await self.check_interview()

    async def check_interview(self):
        guide = await self.tool('get_interview_guide', language='ru')
        self.assertEqual(guide['stages'][0]['title'], 'Постановка задачи')
        bank = await self.tool('list_interview_questions')
        self.assertIn('built-in-news', [q['id'] for q in bank['questions']])
        session = (await self.tool('start_interview', question='built-in-news'))['session']
        self.assertNotIn('reference', session)
        self.assertNotIn('case_requirements', session)
        sid = session['id']

        async def change(tool, **kwargs):
            nonlocal session
            session = (await self.tool(tool, session_id=sid, revision=session['revision'], **kwargs))['session']

        await change('interview_turn', action='clarify', text='Scale?')
        stale = await self.client.call_tool('interview_turn', dict(session_id=sid, revision=1,
                                                                   action='answer', text='Old'))
        self.assertTrue(stale.isError)
        self.assertIn('409', stale.content[0].text)
        for index in range(len(guide['stages'])):
            if index:
                await change('next_interview_stage')
            self.assertEqual(session['stage'], index)
            for _ in range(session['followups'] + 1):
                await change('interview_turn', action='answer', text='Rank by relevance.')
        await change('finish_interview')
        self.assertEqual(session['report']['summary'], 'Review')
        await change('interview_turn', action='discuss', text='How can I improve?')
        self.assertEqual(session['discussion'][0]['reply'], 'Follow-up')
        self.assertEqual((await self.tool('list_interviews'))['sessions'][0]['id'], sid)
        self.assertEqual((await self.tool('get_interview', session_id=sid))['session'], session)
        diagram = await self.tool('generate_interview_diagram', body={'id': sid})
        self.assertIn('flowchart', diagram['mermaid'])
        stage = guide['stages'][0]
        marked = await self.tool('highlight_interview_criterion', body={
            'id': sid, 'revision': session['revision'], 'stage': stage['id'],
            'criterion': next(iter(stage['criteria'])), 'highlighted': True, 'note': 'Practice',
        })
        self.assertIn(stage['id'], marked['session']['highlights'])
