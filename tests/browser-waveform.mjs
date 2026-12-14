/** Exercise the current rendering path separately from the frozen acquisition suite. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

function chartHarness() {
  const source = readFileSync(new URL('../src/instrumentzero/web/app.js', import.meta.url), 'utf8');
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) elements.set(id, {addEventListener() {}, setAttribute() {}});
    return elements.get(id);
  }
  const context = vm.createContext({
    document: {getElementById: element, querySelectorAll: () => []},
    window: {addEventListener() {}},
    InstrumentZeroAcquisition: {createCaptureGate: () => ({})}
  });
  const run = code => vm.runInContext(code, context);
  run(source.replace(/^demo\(true\);$/m, ''));
  return {element, run, inject: (name, value) => { context[name] = value; }};
}

test('acoustic preview inspects exact ranges, partial last bin and unavailable scatter', () => {
  const h = chartHarness();
  const slider = h.element('wave-position');
  slider.dataset = {};
  Object.defineProperty(slider, 'valueAsNumber', {get: () => Number(slider.value)});
  const chart = h.element('residual-chart');
  chart.clientWidth = 340;
  chart.clientHeight = 73;
  h.inject('record', {
    waveform: {representation: 'min_max_pairs', samples_per_bucket: 3, peak_sample: 4,
               amplitude: [-.1, .2, .81, -.6, -.2, -.2]},
    provenance: {samples: 7, sample_rate_hz: 1000, analysis_sample_range: [1,6],
                 fft_resolution_hz: 1, observation_sha256: 'synthetic'},
    model_comparison: [{window_estimates_hz: [], comparison_windows: []}],
  });
  h.run('renderWaveform(record)');
  assert.equal(slider.value, '1');
  assert.match(h.element('wave-reading').textContent, /Samples 3–5 · min -0.6 · max 0.81/);
  assert.match(h.element('wave-support').textContent, /scatter unavailable/);
  assert.doesNotMatch(chart.innerHTML, /NaN|Infinity|undefined/);
  slider.value = slider.max;
  slider.oninput();
  assert.match(h.element('wave-reading').textContent, /Samples 6–6/);
  chart.clientWidth = 900;
  h.run('renderWaveform(record)');
  assert.equal(slider.value, '2');
  h.run(`record.model_comparison[0].comparison_windows = [
      {frequency_hz:null, source_sample_range:[2,5], reason:"Silent source interval."}
    ]; renderWaveform(record)`);
  assert.match(h.element('wave-support').textContent, /Samples \[2, 5\) · Silent source interval/);
});
