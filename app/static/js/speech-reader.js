/* Browser speech and Microsoft online Kenyan English narration. */
(() => {
    'use strict';
    const synth = window.speechSynthesis;
    let current = null;
    let generation = 0;
    let active = null; // Retain the utterance until its callbacks finish.
    let timer = null;
    let audio = null;
    let audioUrl = null;
    let controller = null;
    const onlineVoices = [['en-KE-ChilembaNeural', 'Chilemba · Kenyan English · Online'], ['en-KE-AsiliaNeural', 'Asilia · Kenyan English · Online']];
    function releaseAudio() {
        if (audio) { audio.pause(); audio.removeAttribute('src'); audio.load(); audio = null; }
        if (audioUrl) { URL.revokeObjectURL(audioUrl); audioUrl = null; }
    }
    const readers = [...document.querySelectorAll('[data-speech-reader]')];
    function chunks(text, limit = 180) {
        const result = [];
        let rest = text.trim();
        while (rest) {
            let cut = Math.min(limit, rest.length);
            if (cut < rest.length) {
                const piece = rest.slice(0, cut);
                const sentence = Math.max(piece.lastIndexOf('. '), piece.lastIndexOf('? '), piece.lastIndexOf('! '), piece.lastIndexOf('\n'));
                const space = piece.lastIndexOf(' ');
                if (sentence > 60) cut = sentence + 1;
                else if (space > 0) cut = space;
            }
            result.push(rest.slice(0, cut).trim());
            rest = rest.slice(cut).trim();
        }
        return result;
    }
    function update(reader, message, state = 'idle') {
        reader.state = state;
        reader.status.textContent = message;
        reader.pause.disabled = state === 'idle';
        reader.stop.disabled = state === 'idle';
        reader.pause.textContent = state === 'paused' ? 'Resume' : 'Pause';
    }
    function stop(message = 'Reading stopped.') {
        generation++;
        clearTimeout(timer);
        active = null;
        if (controller) { controller.abort(); controller = null; }
        releaseAudio();
        if (current) update(current, message);
        current = null;
        if (synth) synth.cancel();
    }
    function textFor(reader) {
        return [...document.querySelectorAll(reader.element.dataset.target)].map(element => {
            const copy = element.cloneNode(true);
            copy.querySelectorAll('script, style, button, form, [data-speech-reader], [hidden], [aria-hidden="true"], summary').forEach(node => node.remove());
            // textContent also includes answers inside collapsed details.
            copy.querySelectorAll('h1,h2,h3,h4,p,div,section,li,dt,dd,pre,br').forEach(node => node.append(document.createTextNode('\n')));
            return copy.textContent;
        }).join('\n').replace(/[ \t]+/g, ' ').replace(/\n\s*\n/g, '\n').trim();
    }
    async function playOnline(reader, token) {
        const requestController = new AbortController();
        controller = requestController;
        update(reader, `Loading online voice, section ${reader.index + 1} of ${reader.parts.length}…`, 'playing');
        try {
            const response = await fetch(reader.element.dataset.speechUrl, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({text: reader.parts[reader.index], voice: reader.selectedVoice}),
                signal: requestController.signal
            });
            if (!response.ok) throw Error((await response.json()).error || 'Online voice unavailable.');
            const blob = await response.blob();
            if (token !== generation || current !== reader) return;
            controller = null;
            releaseAudio();
            audioUrl = URL.createObjectURL(blob);
            const player = new Audio(audioUrl);
            audio = player;
            player.playbackRate = Number(reader.rate.value);
            player.onended = () => {
                if (token !== generation || audio !== player) return;
                releaseAudio();
                reader.index++;
                if (reader.state !== 'paused') play(reader, token);
            };
            player.onerror = () => { if (token === generation) stop('Unable to play online audio. Try again.'); };
            if (reader.state !== 'paused') {
                update(reader, `Reading section ${reader.index + 1} of ${reader.parts.length}…`, 'playing');
                await player.play();
            }
        } catch (error) {
            if (token === generation && error.name !== 'AbortError') stop(error.message || 'Online voice unavailable.');
        }
    }
    function play(reader, token) {
        if (token !== generation || reader !== current || reader.state === 'paused') return;
        if (reader.index >= reader.parts.length) { stop('Reading complete.'); return; }
        if (onlineVoices.some(([id]) => id === reader.selectedVoice)) { playOnline(reader, token); return; }
        const utterance = new SpeechSynthesisUtterance(reader.parts[reader.index]);
        active = utterance;
        const voice = synth.getVoices().find(item => item.voiceURI === reader.selectedVoice);
        if (voice) { utterance.voice = voice; utterance.lang = voice.lang; }
        utterance.rate = Number(reader.rate.value);
        utterance.onend = () => {
            if (token !== generation || active !== utterance) return;
            active = null;
            reader.index++;
            if (reader.state !== 'paused') timer = setTimeout(() => play(reader, token), 60);
        };
        utterance.onerror = event => {
            if (token === generation && active === utterance) stop(`Speech unavailable (${event.error}). Try another voice or browser.`);
        };
        update(reader, `Reading section ${reader.index + 1} of ${reader.parts.length}…`, 'playing');
        try { synth.speak(utterance); } catch (_) { stop('Unable to start speech. Try again.'); }
    }
    const shared = document.querySelector('[data-speech-controller]');
    const controls = readers.map(element => {
        const panel = shared || element;
        const reader = { element, pause: panel.querySelector('[data-pause]'), stop: panel.querySelector('[data-stop]'), status: panel.querySelector('[data-speech-status]'), voice: panel.querySelector('[data-voice]'), rate: panel.querySelector('[data-rate]'), state: 'idle' };
        const read = element.querySelector('[data-read]');
        if (!window.Audio || !window.fetch) {
            panel.querySelectorAll('button, select').forEach(control => { control.disabled = true; });
            update(reader, 'Read aloud is unavailable in this browser. Try a browser with speech synthesis support.');
            return reader;
        }
        read.addEventListener('click', () => {
            stop();
            reader.selectedVoice = reader.voice.value;
            if (!onlineVoices.some(([id]) => id === reader.selectedVoice) && (!synth || !window.SpeechSynthesisUtterance)) {
                update(reader, 'Browser speech is unavailable. Choose Chilemba or Asilia online.'); return;
            }
            reader.parts = chunks(textFor(reader), onlineVoices.some(([id]) => id === reader.selectedVoice) ? 1200 : 180);
            reader.index = 0;
            if (!reader.parts.length) { update(reader, 'No readable content available yet.'); return; }
            current = reader;
            play(reader, generation);
        });
        reader.stop.addEventListener('click', () => { if (reader === current) stop(); });
        reader.pause.addEventListener('click', () => {
            if (reader !== current) return;
            if (reader.state === 'paused') {
                update(reader, 'Reading aloud…', 'playing');
                if (audio) audio.play().catch(() => stop('Press Read to retry audio playback.'));
                else if (controller) return;
                else if (active) synth.resume(); else play(reader, generation);
            } else {
                clearTimeout(timer);
                if (audio) audio.pause();
                else if (active && synth) synth.pause();
                update(reader, 'Reading paused.', 'paused');
            }
        });
        return reader;
    });
    function loadVoices() {
        const voices = synth ? synth.getVoices() : [];
        controls.forEach(reader => {
            const previous = reader.voice.value;
            reader.voice.replaceChildren(...onlineVoices.map(([id, label]) => new Option(label, id)), new Option('System default', ''), ...voices.map(voice => new Option(`${voice.name} (${voice.lang})`, voice.voiceURI)));
            if (onlineVoices.some(([id]) => id === previous) || voices.some(voice => voice.voiceURI === previous)) reader.voice.value = previous;
            else reader.voice.value = onlineVoices[0][0];
        });
    }
    loadVoices();
    if (synth && window.SpeechSynthesisUtterance) {
        synth.addEventListener('voiceschanged', loadVoices);
    }
    window.addEventListener('speech-content-changed', () => stop());
    window.addEventListener('pagehide', () => stop());
})();
