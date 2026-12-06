"""Bounded online narration using Microsoft Edge's Kenyan English voices."""
import asyncio

ONLINE_VOICES = {'en-KE-ChilembaNeural', 'en-KE-AsiliaNeural'}


def synthesize_speech(text, voice):
    import edge_tts

    async def generate():
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, voice).stream():
            if chunk['type'] == 'audio':
                audio.extend(chunk['data'])
        if not audio:
            raise RuntimeError('No audio returned')
        return bytes(audio)

    async def bounded():
        return await asyncio.wait_for(generate(), timeout=30)

    return asyncio.run(bounded())
