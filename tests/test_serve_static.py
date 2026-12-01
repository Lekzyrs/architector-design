import http.client
import json
import unittest
from unittest.mock import patch

import serve
from design_server import DesignServer


class StaticFilesTest(unittest.TestCase):
    def request(self, server, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', server.server.server_port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response, data

    def test_app_files_are_revalidated_and_api_is_not_cached(self):
        with patch.object(serve.Handler, 'log_message', lambda *args: None), DesignServer() as server:
            for path in ('/design-docs.css', '/board-sdk/sdk.js'):
                first, body = self.request(server, 'GET', path)
                self.assertEqual(first.status, 200)
                self.assertTrue(body)
                self.assertEqual(first.getheader('Cache-Control'), 'no-cache')
                tag = first.getheader('ETag')
                self.assertTrue(tag)
                again, body = self.request(server, 'GET', path, {'If-None-Match': tag})
                self.assertEqual((again.status, body), (304, b''))
                changed, body = self.request(server, 'GET', path, {'If-None-Match': '"old"'})
                self.assertEqual(changed.status, 200)
                self.assertTrue(body)
            api = {'Content-Type': 'application/json', 'X-Architect-Request': '1'}
            session, _ = self.request(server, 'POST', '/api/community/session', api, b'{}')
            self.assertEqual(session.getheader('Cache-Control'), 'no-store')

    def test_request_size_is_limited(self):
        with patch.object(serve.Handler, 'log_message', lambda *args: None), DesignServer() as server:
            conn = http.client.HTTPConnection('127.0.0.1', server.server.server_port, timeout=10)
            conn.putrequest('POST', '/api/task-boards/save')
            for name, value in (('Content-Type', 'application/json'), ('X-Architect-Request', '1'),
                                ('Content-Length', str(serve.MAX_BODY + 1))):
                conn.putheader(name, value)
            conn.endheaders()
            response = conn.getresponse()
            self.assertEqual(response.status, 413)
            self.assertEqual(json.loads(response.read())['error'], 'Запрос слишком большой.')
            conn.close()


if __name__ == '__main__':
    unittest.main()
