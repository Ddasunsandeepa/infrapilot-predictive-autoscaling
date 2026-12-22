"""Actual loopback HTTP traffic across two service processes, no mocked server."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import URLError
from urllib.request import Request, urlopen


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(url, data=data, headers={'Content-Type': 'application/json'}), timeout=3) as response:
        return json.load(response)


class HttpIntegrationTests(unittest.TestCase):
    def test_offered_work_reaches_demo_over_real_http(self):
        demo_port, load_port = port(), port()
        processes = []
        with tempfile.TemporaryDirectory() as output:
            env = {**os.environ, 'LOAD_TARGET': f'http://127.0.0.1:{demo_port}', 'RESULTS_DIR': output,
                   'INFRAPILOT_LOCAL_DEMO': 'true'}
            try:
                for module, number in [('demo', demo_port), ('loadgen', load_port)]:
                    processes.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', f'infrapilot.{module}:app',
                        '--host', '127.0.0.1', '--port', str(number), '--log-level', 'warning'], env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0))
                for number in [demo_port, load_port]:
                    deadline = time.monotonic()+20
                    while True:
                        try:
                            request(f'http://127.0.0.1:{number}/ready')
                            break
                        except URLError:
                            if time.monotonic()>deadline: raise
                            time.sleep(.1)
                base = f'http://127.0.0.1:{load_port}'
                self.assertTrue(request(base+'/api/v1/start', {
                    'duration': 10, 'scenario': 'constant', 'peak_rps': 2, 'delay_ms': 1})['accepted'])
                deadline = time.monotonic()+25
                while request(base+'/api/v1/status')['running']:
                    if time.monotonic()>deadline: self.fail('HTTP scenario timed out')
                    time.sleep(.2)
                result = request(base+'/api/v1/results')
                self.assertEqual(len(result['requests']), 20)
                self.assertTrue(all(item['outcome']=='success' for item in result['requests']))
                self.assertEqual(result['scheduler']['scheduled'], 20)
                self.assertEqual(result['scheduler']['emitted'], 20)
                self.assertGreaterEqual(result['offered_ended_at']-result['started_at'], 9.9)
                self.assertFalse(result['scheduler']['record_limit_reached'])
            finally:
                for process in processes:
                    process.terminate()
                for process in processes:
                    try: process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
