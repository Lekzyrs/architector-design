from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.shared.memory import create_connected_server_and_client_session
    from interview_mcp import build_server
except ModuleNotFoundError as exc:
    if exc.name != 'mcp':
        raise
    ClientSession = None


@unittest.skipUnless(ClientSession, 'Install requirements-mcp.txt to test the optional server')
class InterviewMCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('project_store.ROOT', self.root))

    async def test_standalone_stdio(self):
        script = Path(__file__).resolve().parents[1] / 'interview_mcp.py'
        params = StdioServerParameters(command=sys.executable, args=[str(script)],
                                       env={'ARCHITECT_DESIGN_DATA_DIR': str(self.root)})
        async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            self.assertEqual(names, {'list_interview_questions', 'get_interview_guide', 'list_interviews',
                                     'get_interview', 'start_interview', 'interview_turn', 'next_interview_stage',
                                     'finish_interview', 'generate_interview_diagram', 'highlight_interview_criterion'})
            result = await client.call_tool('list_interviews', {})
            self.assertEqual(result.structuredContent, {'sessions': []})
            self.assertTrue((self.root / 'workspace/interviews/sessions.sqlite3').exists())

    async def tool(self, name, **arguments):
        result = await self.client.call_tool(name, arguments)
        self.assertFalse(result.isError, result.content)
        return result.structuredContent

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
            async with create_connected_server_and_client_session(build_server()) as self.client:
                await self.check_interview()

    async def check_interview(self):
        guide = await self.tool('get_interview_guide', language='ru')
        self.assertEqual(guide['stages'][0]['title'], 'Постановка задачи')
        bank = await self.tool('list_interview_questions')
        self.assertIn('built-in-news', [q['id'] for q in bank['questions']])
        started = await self.tool('start_interview', question='built-in-news')
        session = started['session']
        self.assertEqual(started['progress']['question'], guide['stages'][0]['question'])
        self.assertNotIn('reference', session)
        self.assertNotIn('case_requirements', session)
        sid = session['id']

        async def change(tool, **kwargs):
            nonlocal session
            result = await self.tool(tool, session_id=sid, revision=session['revision'], **kwargs)
            session = result['session']
            return result['progress']

        await change('interview_turn', action='clarify', text='Scale?')
        resumed = await self.tool('get_interview', session_id=sid)
        self.assertEqual(resumed['progress'], started['progress'])
        stale = await self.client.call_tool('interview_turn', dict(session_id=sid, revision=1,
                                                                   action='answer', text='Old'))
        self.assertTrue(stale.isError)
        self.assertIn('409', stale.content[0].text)
        for index in range(len(guide['stages'])):
            if index:
                await change('next_interview_stage')
            self.assertEqual(session['stage'], index)
            for turn in range(session['followups'] + 1):
                progress = await change('interview_turn', action='answer', text='Rank by relevance.')
                if turn < session['followups']:
                    self.assertEqual(progress['question'], 'Follow-up')
            self.assertIsNone(progress['question'])
            self.assertEqual(progress['next'], 'finish_interview' if index == 4 else 'next_interview_stage')
        await change('finish_interview')
        self.assertEqual(session['report']['summary'], 'Review')
        await change('interview_turn', action='discuss', text='How can I improve?')
        self.assertEqual(session['discussion'][0]['reply'], 'Follow-up')
        self.assertEqual((await self.tool('list_interviews'))['sessions'][0]['id'], sid)
        saved = await self.tool('get_interview', session_id=sid)
        self.assertEqual(saved['session'], session)
        self.assertEqual(saved['progress']['next'], 'discuss')
        diagram = await self.tool('generate_interview_diagram', session_id=sid)
        self.assertIn('flowchart', diagram['mermaid'])
        stage = guide['stages'][0]
        marked = await self.tool('highlight_interview_criterion', session_id=sid, revision=session['revision'],
                                 stage=stage['id'], criterion=next(iter(stage['criteria'])),
                                 highlighted=True, note='Practice')
        self.assertIn(stage['id'], marked['session']['highlights'])
