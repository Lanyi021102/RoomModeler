import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import codex_client


class CodexClientTests(TestCase):
    def test_subscription_login_and_structured_image_request(self):
        with TemporaryDirectory() as directory:
            job = Path(directory)
            photos = [job/'target.jpg', job/'reference.png']
            schema = {'type': 'object'}

            def run(args, cwd, env, timeout, prompt=None):
                self.assertEqual(cwd, job)
                self.assertNotIn('OPENAI_API_KEY', env)
                self.assertNotIn('ROOM_DEEPSEEK_KEY', env)
                if args[1:3] == ['login', 'status']:
                    return 0, '', 'Logged in using ChatGPT'
                self.assertEqual(args[1], 'exec')
                self.assertIn('--ephemeral', args)
                self.assertEqual(args[args.index('--sandbox')+1], 'read-only')
                self.assertEqual([value for option, value in zip(args, args[1:]) if option == '--image'],
                                 list(map(str, photos)))
                self.assertEqual(json.loads(Path(args[args.index('--output-schema')+1]).read_text()), schema)
                self.assertEqual(prompt, 'instructions\n\ntarget prompt')
                result = Path(args[args.index('--output-last-message')+1])
                result.write_text('{"items":[]}', encoding='utf-8')
                return 0, '{"type":"turn.completed","usage":{"input_tokens":42}}\n', ''

            with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key', 'ROOM_DEEPSEEK_KEY': 'test-key'}), \
                 patch.object(codex_client, 'run_cli', side_effect=run):
                result, usage = codex_client.request_codex('/example/codex', job, photos, 'instructions',
                                                           'target prompt', schema, 'medium')
            self.assertEqual(result, {'items': []})
            self.assertEqual(usage, {'input_tokens': 42})
            self.assertEqual(list(job.iterdir()), [])

    def test_api_key_login_does_not_start_analysis(self):
        with patch.object(codex_client, 'run_cli', return_value=(0, 'Logged in using an API key', '')) as run:
            with self.assertRaisesRegex(ValueError, 'ChatGPT 登录'):
                codex_client.request_codex('/example/codex', Path('/'), [], '', '', {}, 'low')
            run.assert_called_once()
