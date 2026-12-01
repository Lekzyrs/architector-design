import json
import tempfile
import unittest
import uuid
from design_documents import SECTIONS, request as documents
from local_workspace import Community, LOCAL_USER
from block_contracts import ContractError
from task_boards import request as boards


class BoardTest(unittest.TestCase):
    def test_board_text_and_saved_answers_go_into_document_field(self):
        with tempfile.TemporaryDirectory() as folder:
            hub = Community(folder)
            task = str(uuid.uuid4())
            documents(hub, LOCAL_USER, {'id': task, 'title': 'Interview'}, 'create-task')
            def board(action, **fields):
                return boards(hub, LOCAL_USER, {'task_id':task, **fields}, action)
            tree = board('question', question='Сколько пользователей?', answer='Около 500.')['tree_id']
            preview = board('text-preview', labels=['Сколько пользователей?', 'Срок запуска'])
            self.assertEqual(preview['text'], 'Сколько пользователей?\nОколо 500.\n\nСрок запуска')
            transfer = str(uuid.uuid4())
            body = {'id':transfer, 'section':'validation', 'text':preview['text']}
            board('add-text', **body)
            board('add-text', **body)
            result = documents(hub, LOCAL_USER, {'id':task}, 'get')['document']
            self.assertEqual(result['revision'], 1)
            self.assertEqual(result['task_links']['tree_id'], tree)
            self.assertEqual(result['sections']['validation'], 'Сколько пользователей?  \nОколо 500.  \n\nСрок запуска')

    def test_batch_questions_are_atomic_and_repeatable(self):
        with tempfile.TemporaryDirectory() as folder:
            hub = Community(folder)
            task = str(uuid.uuid4())
            documents(hub, LOCAL_USER, {'id': task, 'title': 'Interview'}, 'create-task')
            def add(**fields):
                return boards(hub, LOCAL_USER, {'task_id': task, **fields}, 'question')
            tree = add(question='Why?', answer='For users')['tree_id']
            with self.assertRaises(ContractError):
                add(questions=[{'question': 'Rejected with batch'}, {'question': ' '}])
            questions = [{'question': q} for q in ('Why?', 'When?', 'When?', 'How?')]
            self.assertEqual(add(questions=questions), {'tree_id': tree, 'added': 2})
            self.assertEqual(add(questions=questions)['added'], 0)
            with hub.db() as db:
                row = db.execute('SELECT tree,revision FROM problem_spaces WHERE id=?', (tree,)).fetchone()
                self.assertEqual(row['revision'], 2)
                self.assertEqual([(n['question'], n['answer']) for n in json.loads(row['tree'])],
                                 [('Why?', 'For users'), ('When?', ''), ('How?', '')])

    def test_isolation_conflicts_promotion_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            hub = Community(folder)
            a, b = [str(uuid.uuid4()) for _ in range(2)]
            for key in (a, b):
                documents(hub, LOCAL_USER, {'id':key, 'title':'Task'}, 'create-task')
            def board(task, action, **args):
                return boards(hub, LOCAL_USER, {'task_id':task, **args}, action)
            scene = {'type':'excalidraw', 'elements':[], 'files':{}}
            self.assertEqual(board(a, 'save', scene=scene, revision=0)['revision'], 1)
            self.assertEqual(board(a, 'save', scene=scene, revision=0)['revision'], 1)
            with self.assertRaises(ContractError):
                board(a, 'save', scene={**scene, 'elements':[{'type':'rectangle'}]}, revision=0)
            documents(hub, LOCAL_USER, {'id':a}, 'create')
            self.assertEqual(board(a, 'get')['scene'], scene)
            self.assertIsNone(board(b, 'get')['scene'])
            documents(hub, LOCAL_USER, {'id':a, 'revision':1}, 'delete')
            with self.assertRaises(ContractError):
                board(a, 'save', scene=scene, revision=1)
            with hub.db() as db:
                self.assertFalse(db.execute('SELECT 1 FROM task_boards').fetchone())

    def test_pictures_are_stored_once_and_follow_the_board(self):
        with tempfile.TemporaryDirectory() as folder:
            hub = Community(folder)
            task, copy = [str(uuid.uuid4()) for _ in range(2)]
            documents(hub, LOCAL_USER, {'id':task, 'title':'Task'}, 'create-task')
            def board(action, target=task, **args):
                return boards(hub, LOCAL_USER, {'task_id':target, **args}, action)
            picture = {'id':'pic', 'mimeType':'image/png', 'dataURL':'data:image/png;base64,AAAA', 'created':1}
            image = {'type':'image', 'id':'el', 'fileId':'pic', 'x':0}
            scene = {'type':'excalidraw', 'elements':[image], 'files':{'pic':picture}}
            self.assertEqual(board('save', scene=scene, revision=0)['revision'], 1)
            with hub.db() as db:
                stored = db.execute('SELECT scene FROM task_boards').fetchone()['scene']
                self.assertEqual(json.loads(stored)['files'], {})
            # A later save without the picture keeps it; the board still returns it.
            moved = {**scene, 'elements':[{**image, 'x':5}], 'files':{}}
            self.assertEqual(board('save', scene=moved, revision=1)['revision'], 2)
            self.assertEqual(board('get')['scene']['files'], {'pic':picture})
            with self.assertRaises(ContractError):
                board('save', scene={**moved, 'files':{'pic':{'id':'pic'}}}, revision=2)
            # A scene saved before pictures had their own table moves them there on the next save.
            with hub.db() as db:
                db.execute('DELETE FROM board_files')
                db.execute('UPDATE task_boards SET scene=?', (json.dumps(scene),))
            self.assertEqual(board('get')['scene']['files'], {'pic':picture})
            self.assertEqual(board('save', scene=moved, revision=2)['revision'], 3)
            self.assertEqual(board('get')['scene']['files'], {'pic':picture})
            # Saving the document separately copies the pictures, deleting it removes them.
            documents(hub, LOCAL_USER, {'id':task}, 'create')
            documents(hub, LOCAL_USER, {'id':copy, 'original_id':task, 'title':'Copy',
                                         'sections':dict.fromkeys(SECTIONS, ''), 'task_links':{}}, 'duplicate')
            self.assertEqual(board('get', target=copy)['scene']['files'], {'pic':picture})
            documents(hub, LOCAL_USER, {'id':task, 'revision':1}, 'delete')
            with hub.db() as db:
                self.assertEqual(db.execute('SELECT task_id FROM board_files').fetchall()[0]['task_id'], copy)
                self.assertEqual(len(db.execute('SELECT 1 FROM board_files').fetchall()), 1)
