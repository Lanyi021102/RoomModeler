"""Run the official, locally authenticated Codex CLI for one room task."""

import json
import os
import signal
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def subscription_env():
    env = os.environ.copy()
    for name in ('OPENAI_API_KEY', 'CODEX_API_KEY', 'CODEX_ACCESS_TOKEN', 'OPENAI_BASE_URL',
                 'CODEX_THREAD_ID', 'ROOM_DEEPSEEK_KEY'):
        env.pop(name, None)
    return env


def stop_child(child):
    if child.poll() is not None:
        return
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(timeout=3)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()


def run_cli(args, cwd, env, timeout, prompt=None):
    with subprocess.Popen(args, cwd=cwd, env=env, text=True, encoding='utf-8', errors='replace',
                          stdin=subprocess.PIPE if prompt is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as child:
        def cancelled(signum, _frame):
            stop_child(child)
            raise SystemExit(signum)

        previous = signal.signal(signal.SIGTERM, cancelled)
        try:
            stdout, stderr = child.communicate(input=prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            stop_child(child)
            raise ValueError('Codex 响应超时，请检查网络后重试。') from None
        finally:
            signal.signal(signal.SIGTERM, previous)
    return child.returncode, stdout, stderr


def codex_error(stderr, events):
    details = ' '.join([stderr, *(str(e.get('error', ''))+' '+str(e.get('message', ''))
                                 for e in events if e.get('type') in ('error', 'turn.failed'))]).lower()
    if any(fragment in details for fragment in ('usage limit', 'rate limit', 'credit_balance', 'quota', '429')):
        return 'Codex 额度或请求频率达到限制，请在 ChatGPT 查看使用量。'
    if any(fragment in details for fragment in ('unauthorized', 'refresh token', 'not logged', '401')):
        return 'Codex 登录可能已过期，请在设置里重新登录 ChatGPT。'
    if any(fragment in details for fragment in ('stream disconnected', 'connection', 'socket', 'network', 'error sending request')):
        return '无法连接 Codex，请检查网络后重试。'
    return 'Codex 未完成这次任务，请确认 Codex CLI 版本并重试。'


def request_codex(executable, job, photos, instructions, prompt, schema, effort):
    if not executable:
        raise ValueError('找不到 Codex CLI，请在设置中检查 Codex 登录状态。')
    env = subscription_env()
    status, login, login_error = run_cli([executable, 'login', 'status'], job, env, 20)
    if status != 0 or 'logged in using chatgpt' not in (login+'\n'+login_error).lower():
        raise ValueError('请在设置中通过 ChatGPT 登录 Codex。')

    with TemporaryDirectory(prefix='.codex-', dir=job) as tmp:
        directory = Path(tmp)
        schema_file = directory/'schema.json'
        result_file = directory/'response.json'
        schema_file.write_text(json.dumps(schema, ensure_ascii=False), encoding='utf-8')
        args = [executable, 'exec', '--ignore-user-config', '--ephemeral', '--sandbox', 'read-only',
                '--skip-git-repo-check', '-C', str(job), '--json', '--output-schema', str(schema_file),
                '--output-last-message', str(result_file), '-c', f'model_reasoning_effort="{effort}"']
        for photo in photos:
            args.extend(['--image', str(photo)])
        args.extend(['--', '-'])
        code, stdout, stderr = run_cli(args, job, env, 360, instructions+'\n\n'+prompt)
        events = [json.loads(line) for line in stdout.splitlines() if line.startswith('{')]
        completed = next((event for event in reversed(events) if event.get('type') == 'turn.completed'), None)
        if code or completed is None or not result_file.is_file():
            raise ValueError(codex_error(stderr, events))
        try:
            result = json.loads(result_file.read_text(encoding='utf-8'))
        except json.JSONDecodeError:
            raise ValueError('Codex 没有返回完整的构件 JSON，请重试。') from None
        if not isinstance(result, dict):
            raise ValueError('Codex 没有返回有效的构件清单，请重试。')
        return result, completed.get('usage')
