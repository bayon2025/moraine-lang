"""Optional real browser verification of the Vue + native Moraine development bridge.
Requires npm ci in this directory and Python Playwright + an installed Chromium.
It starts only private loopback servers in a fresh temporary working directory.
"""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
SDK = HERE.parents[1]
FRONT = 'http://127.0.0.1:5173'


def check_port(port):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', port))


def call(port, method, path, body=None, headers=None):
    with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=6)) as client:
        client.request(method, path, body=body, headers=headers or {})
        res = client.getresponse()
        return res.status, res.read()


def wait_port(port, process, log):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError(log.read_text(errors='replace'))
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.1):
                return
        except OSError:
            time.sleep(.1)
    raise TimeoutError(log.read_text(errors='replace'))


def command(*args, cwd=SDK):
    subprocess.run([str(x) for x in args], cwd=cwd, check=True, timeout=120,
                   env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})


def main():
    for port in (5173, 8765):
        check_port(port)  # Never terminate or hijack another running service.
    with tempfile.TemporaryDirectory(prefix='moraine-vue-e2e-') as tmp:
        work = Path(tmp).resolve()
        project = work / 'records'
        command(sys.executable, SDK / 'tools/quickstart.py', 'create', 'zh-crud-dev', project)
        source = project / 'main.zh'
        source.write_text(source.read_text().replace('serve_dev(', 'serve_rest_dev('))
        with (project / 'main.mor').open('wb') as out:
            subprocess.run([SDK / 'moraine', 'zh', 'lower', '--project', project, source],
                           cwd=SDK, check=True, stdout=out, timeout=60)
        command(SDK / 'moraine', 'project', 'lock', '--project', project)
        command(SDK / 'moraine', 'project', 'build', '--project', project, '--locked')
        processes = []
        try:
            for name, args, cwd, port in (
                ('backend', [project / '.moraine/zhcruddev'], project, 8765),
                ('frontend', ['node', HERE / 'node_modules/vite/bin/vite.js'], HERE, 5173),
            ):
                log = work / (name + '.log')
                with log.open('wb') as out:
                    proc = subprocess.Popen([str(p) for p in args], cwd=cwd, stdout=out, stderr=subprocess.STDOUT)
                    processes.append(proc)
                wait_port(port, proc, log)

            payload = b'{"id":99,"value":0,"label":"blocked"}'
            headers = {'Content-Type': 'application/json'}
            assert call(5173, 'POST', '/api/records', payload, headers)[0] == 403
            assert call(5173, 'POST', '/api/records', payload, {**headers, 'Origin': 'http://evil.invalid'})[0] == 403
            assert call(5173, 'GET', '/api/records', headers={'Host': 'evil.invalid'})[0] == 403
            assert call(5173, 'GET', '/api/records', headers={'Sec-Fetch-Site': 'cross-site'})[0] == 403
            assert call(8765, 'POST', '/records', payload, {**headers, 'Origin': FRONT})[0] == 400
            assert call(5173, 'GET', '/api/records/7/extra')[0] == 404
            assert call(5173, 'PATCH', '/api/records/7', b'{}', {**headers, 'Origin': FRONT})[0] == 405
            assert call(5173, 'POST', '/api/records', b'x'*8193, {**headers, 'Origin': FRONT})[0] == 413
            assert call(5173, 'POST', '/api/records', b'{}', {'Origin': FRONT, 'Content-Type':'text/plain'})[0] == 415
            assert call(8765, 'GET', '/records') == (200, b'[]')
            print('PASS 10 transport/security assertions', flush=True)

            if '--transport-only' in sys.argv:
                return
            from playwright.sync_api import sync_playwright, expect
            with sync_playwright() as p:
                options = {'headless': True}
                if os.getenv('MORAINE_CHROMIUM'):
                    options['executable_path'] = os.environ['MORAINE_CHROMIUM']
                browser = p.chromium.launch(**options)
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(FRONT)
                expect(page.get_by_text('暂无记录')).to_be_visible()
                page.get_by_label('编号').fill('7')
                page.get_by_label('数值').fill('42')
                page.get_by_label('名称').fill('你好😀')
                page.get_by_role('button', name='添加记录').click()
                expect(page.get_by_text('已保存')).to_be_visible()
                expect(page.get_by_role('cell', name='你好😀')).to_be_visible()
                assert json.loads(call(8765, 'GET', '/records/7')[1]) == {'id':7, 'value':42, 'label':'你好😀'}
                page.get_by_role('button', name='编辑').click()
                page.get_by_label('数值').fill('77')
                page.get_by_label('名称').fill('修改后')
                page.get_by_role('button', name='保存修改').click()
                expect(page.get_by_role('cell', name='修改后')).to_be_visible()
                assert json.loads(call(8765, 'GET', '/records/7')[1]) == {'id':7, 'value':77, 'label':'修改后'}
                page.reload()
                expect(page.get_by_role('cell', name='修改后')).to_be_visible()
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='删除').click()
                expect(page.get_by_text('已删除')).to_be_visible()
                expect(page.get_by_text('暂无记录')).to_be_visible()
                assert call(8765, 'GET', '/records/7')[0] == 404
                assert not errors, errors
                browser.close()
            print('PASS real Vue browser create, read, update, reload, delete; native SQLite checks', flush=True)
        finally:
            for proc in reversed(processes):
                if proc.poll() is None:
                    proc.terminate()
                    try: proc.wait(timeout=5)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()


if __name__ == '__main__':
    main()
