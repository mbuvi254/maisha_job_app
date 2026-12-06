const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function setup() {
    const controls = {};
    for (const name of ['read', 'pause', 'stop', 'speech-status', 'voice', 'rate']) {
        controls[name] = {value: name === 'rate' ? '1' : '', disabled: false, textContent: '',
            addEventListener(event, callback) { this[event] = callback; }, replaceChildren(...options) { this.options = options; }};
    }
    const element = {dataset: {target: '.content', speechUrl: '/api/voice/speech'}, querySelector(selector) {return selector === '[data-read]' ? controls.read : null;}};
    const panel = {querySelector(selector) {return controls[selector.slice(6, -1)];}};
    const pending = [], players = [], revoked = [];
    class Audio {
        constructor(url) {this.url = url; this.played = 0; this.paused = 0; players.push(this);}
        play() {this.played++; return Promise.resolve();}
        pause() {this.paused++;}
        removeAttribute() {}
        load() {}
    }
    const fetch = (url, options) => new Promise(resolve => pending.push({url, options, resolve}));
    const context = {
        window: {Audio, fetch, addEventListener() {}}, Audio, fetch, AbortController,
        URL: {createObjectURL() {return 'blob:audio';}, revokeObjectURL(url) {revoked.push(url);}},
        document: {querySelector() {return panel;}, querySelectorAll(selector) {return selector === '[data-speech-reader]' ? [element] : [{cloneNode() {return {textContent: 'Interview answer and feedback.', querySelectorAll() {return [];}};}}];}},
        Option: function(label, value) {this.value = value;}, setTimeout, clearTimeout
    };
    vm.runInNewContext(fs.readFileSync('app/static/js/speech-reader.js', 'utf8'), context);
    return {controls, pending, players, revoked};
}
const settle = () => new Promise(resolve => setImmediate(resolve));
(async () => {
    const {controls, pending, players, revoked} = setup();
    assert(controls.voice.options.some(option => option.value === 'en-KE-AsiliaNeural'));
    controls.voice.value = 'en-KE-AsiliaNeural';
    controls.read.click();
    assert.equal(JSON.parse(pending[0].options.body).voice, 'en-KE-AsiliaNeural');
    controls.pause.click();
    pending[0].resolve({ok: true, blob: async () => ({})});
    await settle();
    assert.equal(players[0].played, 0, 'Pause during loading must prevent playback');
    controls.pause.click();
    assert.equal(players[0].played, 1);
    players[0].onended();
    assert.equal(controls['speech-status'].textContent, 'Reading complete.');
    assert.equal(revoked.length, 1);
    controls.read.click();
    controls.stop.click();
    assert(pending[1].options.signal.aborted);
    pending[1].resolve({ok: true, blob: async () => ({})});
    await settle();
    assert.equal(players.length, 1, 'Stopped requests must not start playback');
    controls.read.click();
    pending[2].resolve({ok: false, json: async () => ({error: 'Online voice unavailable.'})});
    await settle();
    assert.equal(controls['speech-status'].textContent, 'Online voice unavailable.');
    assert(controls.stop.disabled);
    console.log('Online reader checks passed.');
})().catch(error => {console.error(error); process.exitCode = 1;});
