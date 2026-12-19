/* gambit's bar on the Home page: types a command, then shows its steps.
   The HTML already holds the finished first command, so this only animates.
   It does nothing when the visitor prefers reduced motion, and it stops
   while the tab is hidden. No libraries, nothing stored, no network. */
(function () {
  'use strict';

  var root = document.querySelector('[data-bar-demo]');
  if (!root || !window.matchMedia) { return; }

  var motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  if (motion.matches) { return; }

  var cmdEl = root.querySelector('.bar-cmd');
  var stepsEl = root.querySelector('.steps');
  var dotEl = root.querySelector('.dot');
  var caretEl = root.querySelector('.caret');
  var answerEl = root.querySelector('.msg');
  var toggleEl = document.querySelector('[data-demo-toggle]');
  if (!cmdEl || !stepsEl || !answerEl) { return; }

  var DEMOS = [
    { cmd: 'open Notepad',
      steps: ['launch_app {"name": "Notepad"}'],
      answer: 'Opened Notepad.' },
    { cmd: 'play lo-fi beats on YouTube',
      steps: ['play_youtube {"query": "lo-fi beats"}'],
      answer: 'Playing lo-fi beats on YouTube.' },
    { cmd: 'keep scrolling down until I say stop',
      steps: ['keep_scrolling {"direction": "down", "speed": "normal"}'],
      answer: 'Scrolling down. Say \u201Cstop\u201D to stop.' }
  ];

  var TYPE_MS = 55;     // per character
  var STEP_MS = 650;    // between steps
  var HOLD_MS = 3600;   // finished command stays this long
  var START_MS = 3200;  // the first command stays this long before the loop starts

  var index = 0;        // demo being shown
  var timer = null;     // the one pending timeout, or null when stopped
  var paused = false;   // the visitor pressed pause (not stored anywhere)
  var stopped = false;  // set when reduced motion turns on

  function later(fn, ms) { timer = window.setTimeout(fn, ms); }

  // The caret blinks only while the demo is typing (CSS: .caret.typing).
  function blink(on) { if (caretEl) { caretEl.classList.toggle('typing', on); } }

  function halt() {
    blink(false);
    if (timer !== null) { window.clearTimeout(timer); timer = null; }
  }

  function items() {
    return Array.prototype.slice.call(stepsEl.children).concat([answerEl]);
  }

  function build(demo) {
    stepsEl.textContent = '';
    demo.steps.forEach(function (text) {
      var li = document.createElement('li');
      li.className = 'step is-hidden';
      li.textContent = text;
      stepsEl.appendChild(li);
    });
    answerEl.textContent = demo.answer;
    answerEl.classList.add('is-hidden');
  }

  function showFinished() {
    blink(false);
    cmdEl.textContent = DEMOS[index].cmd;
    items().forEach(function (el) { el.classList.remove('is-hidden'); });
    dotEl.classList.remove('busy');
  }

  function revealSteps(n) {
    var list = items();
    if (n >= list.length) {
      dotEl.classList.remove('busy');
      blink(false);
      later(next, HOLD_MS);
      return;
    }
    list[n].classList.remove('is-hidden');
    later(function () { revealSteps(n + 1); }, STEP_MS);
  }

  function typeCommand(demo, n) {
    cmdEl.textContent = demo.cmd.slice(0, n);
    if (n >= demo.cmd.length) {
      later(function () { revealSteps(0); }, 500);
      return;
    }
    later(function () { typeCommand(demo, n + 1); }, TYPE_MS);
  }

  function play() {
    var demo = DEMOS[index];
    build(demo);
    cmdEl.textContent = '';
    dotEl.classList.add('busy');
    blink(true);
    later(function () { typeCommand(demo, 0); }, 350);
  }

  function next() {
    index = (index + 1) % DEMOS.length;
    play();
  }

  function start() {
    if (stopped || paused || timer !== null || document.visibilityState !== 'visible') { return; }
    // Begin by holding the command that is already on the page, then loop.
    build(DEMOS[index]);
    showFinished();
    later(next, START_MS);
  }

  function stopForGood() {
    stopped = true;
    halt();
    if (toggleEl) { toggleEl.hidden = true; }
    showFinished();
  }

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') {
      halt();
      if (!stopped) { showFinished(); }
    } else {
      start();
    }
  });

  function setToggle() {
    toggleEl.textContent = paused ? 'Play demo' : 'Pause demo';
  }

  if (toggleEl) {
    toggleEl.hidden = false;
    setToggle();
    toggleEl.addEventListener('click', function () {
      paused = !paused;
      setToggle();
      if (paused) { halt(); showFinished(); } else { start(); }
    });
  }

  var onMotion = function (e) { if (e.matches) { stopForGood(); } };
  if (motion.addEventListener) { motion.addEventListener('change', onMotion); }
  else if (motion.addListener) { motion.addListener(onMotion); }

  start();
}());
