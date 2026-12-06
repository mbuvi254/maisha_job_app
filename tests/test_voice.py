import unittest
from unittest.mock import patch

from app import app


class OnlineVoiceTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_both_kenyan_voices_return_uncached_mp3(self):
        for voice in ('en-KE-ChilembaNeural', 'en-KE-AsiliaNeural'):
            with self.subTest(voice=voice), patch('app.services.voice_service.synthesize_speech', return_value=b'mp3-audio') as synthesize:
                result = self.client.post('/api/voice/speech', json={'text': ' Nairobi jobs. ', 'voice': voice})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.mimetype, 'audio/mpeg')
                self.assertEqual(result.data, b'mp3-audio')
                self.assertEqual(result.headers['Cache-Control'], 'no-store')
                synthesize.assert_called_once_with('Nairobi jobs.', voice)

    def test_invalid_requests_do_not_contact_provider(self):
        for payload in ([], {}, {'text': 'x', 'voice': 'unknown'}, {'text': 'x', 'voice': []},
                        {'text': '', 'voice': 'en-KE-AsiliaNeural'},
                        {'text': 'x' * 2001, 'voice': 'en-KE-AsiliaNeural'}):
            with self.subTest(payload=payload), patch('app.services.voice_service.synthesize_speech') as synthesize:
                result = self.client.post('/api/voice/speech', json=payload)
                self.assertEqual(result.status_code, 400)
                synthesize.assert_not_called()
        self.assertEqual(self.client.post('/api/voice/speech', data='x' * 16001).status_code, 413)

    def test_provider_failure_has_actionable_error(self):
        with patch('app.services.voice_service.synthesize_speech', side_effect=RuntimeError('offline')):
            result = self.client.post('/api/voice/speech', json={'text': 'Jobs', 'voice': 'en-KE-ChilembaNeural'})
        self.assertEqual(result.status_code, 503)
        self.assertIn('browser voice', result.json['error'])
