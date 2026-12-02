import http.client
import threading
import unittest
from unittest.mock import patch

import serve
from design_server import DesignServer

PAGE = ['/design-docs.html', '/design-docs.css', '/design-docs.js', '/locale.js', '/locale-en.js',
        '/design-flow.js', '/settings.js', '/ai-connection.js', '/vendor/toastui-editor-3.2.2.js']


class ConnectionsTest(unittest.TestCase):
    def test_parallel_page_loads_are_not_reset(self):
        # A browser asks for a page's files over several connections at once.
        errors = []
        def get(server, path):
            try:
                conn = http.client.HTTPConnection('127.0.0.1', server.server.server_port, timeout=10)
                conn.request('GET', path)
                response = conn.getresponse()
                response.read()
                conn.close()
                if response.status != 200:
                    errors.append(response.status)
            except OSError as exc:
                errors.append(type(exc).__name__)
        with patch.object(serve.Handler, 'log_message', lambda *args: None), DesignServer() as server:
            for _ in range(5):
                threads = [threading.Thread(target=get, args=(server, PAGE[i % len(PAGE)])) for i in range(24)]
                for thread in threads: thread.start()
                for thread in threads: thread.join()
        self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
