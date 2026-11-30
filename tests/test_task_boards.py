import tempfile
import unittest
import uuid
from design_documents import request as documents
from local_workspace import Community, LOCAL_USER
from block_contracts import ContractError
from task_boards import request as boards


class BoardTest(unittest.TestCase):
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
