/* Synthetic Reference Audio, project page. Progressive enhancements: without this script the
   page reads the same, the method figure has no waveforms and the examples do not play. */
(function () {
  'use strict';

  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var slice = function (list) { return Array.prototype.slice.call(list); };
  var quiet = function (promise) { if (promise && promise.catch) { promise.catch(function () {}); } };

  /* ---- Method figure: a waveform in every clip, the same one on every visit ---- */
  slice(document.querySelectorAll('.wave')).forEach(function (wave) {
    var seed = +wave.getAttribute('data-seed') || 1;
    var count = +wave.getAttribute('data-n') || 64;
    var random = function () { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
    var bars = document.createDocumentFragment();
    for (var j = 0; j < count; j++) {
      var i = j * 64 / count;
      var envelope = Math.sin(Math.PI * Math.min(1, i / 40)) * (i < 40 ? 1 : Math.max(0.1, 1 - (i - 40) / 24));
      var bar = document.createElement('i');
      bar.style.height = Math.max(6, (envelope * 0.85 + 0.15) * (0.35 + 0.65 * random()) * 100) + '%';
      bars.appendChild(bar);
    }
    wave.appendChild(bars);
  });

  /* ---- Examples: one picture, and a switch for what is audible ----
     The video is the clock. The two soundtracks are audio elements that run along with it;
     the switch only mutes and unmutes them, so the change is immediate and in place.
     Played through, a clip runs once per stage, in the order of the method: the silent
     picture, the generated reference, the library recordings. Then it stops. */
  var examples = slice(document.querySelectorAll('[data-example]'));
  var names = { none: 'Silent picture', gen: 'Generated reference', lib: 'Library recordings' };
  var order = ['none', 'gen', 'lib'];

  var clock = function (seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    return Math.floor(seconds / 60) + ':' + ('0' + (seconds % 60)).slice(-2);
  };

  examples.forEach(function (example) {
    var video = example.querySelector('.ex-video');
    var audios = slice(example.querySelectorAll('audio[data-track]'));
    var seek = example.querySelector('.ex-seek');
    var time = example.querySelector('.ex-time');
    var badge = example.querySelector('.ex-now');
    var radios = slice(example.querySelectorAll('.ex-switch [role="radio"]'));
    var audible = example.getAttribute('data-on') || order[0];
    var frame = 0;
    if (!video) { return; }

    /* how far the running pass has come, for the bar on the stage that is playing */
    var progress = function () {
      example.style.setProperty('--p', video.duration ? (video.currentTime / video.duration).toFixed(4) : '0');
      frame = video.paused ? 0 : window.requestAnimationFrame(progress);
    };

    var align = function (force) {
      audios.forEach(function (audio) {
        if (force || Math.abs(audio.currentTime - video.currentTime) > 0.09) {
          try { audio.currentTime = video.currentTime; } catch (e) { /* not seekable yet */ }
        }
      });
    };

    var show = function () {
      example.setAttribute('data-on', audible);
      audios.forEach(function (audio) { audio.muted = audio.getAttribute('data-track') !== audible; });
      radios.forEach(function (radio) {
        var on = radio.getAttribute('data-set') === audible;
        radio.setAttribute('aria-checked', on ? 'true' : 'false');
        radio.tabIndex = on ? 0 : -1;
      });
      if (badge) { badge.textContent = names[audible] || ''; }
    };

    var play = function () {
      examples.forEach(function (other) { if (other !== example) { var v = other.querySelector('.ex-video'); if (v) { v.pause(); } } });
      slice(document.querySelectorAll('.video-frame video')).forEach(function (v) { v.pause(); });
      align(true);
      quiet(video.play());
      audios.forEach(function (audio) { quiet(audio.play()); });
    };
    var pause = function () { video.pause(); };
    var toggle = function () { if (video.paused) { play(); } else { pause(); } };

    var rewind = function () {
      video.currentTime = 0;
      audios.forEach(function (audio) { try { audio.currentTime = 0; } catch (e) { /* not seekable yet */ } });
    };

    video.muted = true;
    video.loop = false;
    video.addEventListener('play', function () {
      example.classList.add('is-playing');
      if (!frame) { frame = window.requestAnimationFrame(progress); }
    });
    video.addEventListener('pause', function () {
      audios.forEach(function (audio) { audio.pause(); });
      /* at the end of a pass the next stage follows at once: the player stays in its playing state */
      if (!video.ended) { example.classList.remove('is-playing'); }
    });
    video.addEventListener('ended', function () {
      var next = order[order.indexOf(audible) + 1];
      audible = next || order[0];
      show();
      rewind();
      if (next) {
        quiet(video.play());
        audios.forEach(function (audio) { quiet(audio.play()); });
      } else {
        example.classList.remove('is-playing');
        example.style.setProperty('--p', '0');
      }
    });
    video.addEventListener('timeupdate', function () {
      var now = video.currentTime;
      if (!video.paused) { align(false); }
      if (seek && document.activeElement !== seek) { seek.value = video.duration ? Math.round(now / video.duration * 1000) : 0; }
      if (time) { time.textContent = clock(now) + ' / ' + clock(Math.round(video.duration)); }
    });
    video.addEventListener('loadedmetadata', function () { if (time) { time.textContent = '0:00 / ' + clock(Math.round(video.duration)); } });
    video.addEventListener('click', toggle);

    slice(example.querySelectorAll('.ex-big, .ex-pp')).forEach(function (button) { button.addEventListener('click', toggle); });

    if (seek) {
      seek.addEventListener('input', function () {
        if (!video.duration) { return; }
        video.currentTime = Math.min(seek.value / 1000 * video.duration, video.duration - 0.05);
        align(true);
        progress();
      });
    }

    radios.forEach(function (radio, index) {
      radio.addEventListener('click', function () { audible = radio.getAttribute('data-set'); show(); });
      radio.addEventListener('keydown', function (event) {
        var step = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 0;
        if (!step) { return; }
        event.preventDefault();
        var next = radios[(index + step + radios.length) % radios.length];
        next.focus();
        next.click();
      });
    });

    show();
  });

  /* ---- Several examples: one at a time, with arrows to step through them ---- */
  var deck = document.querySelector('.examples');
  var head = document.querySelector('.ex-head');
  if (deck && head && examples.length > 1) {
    var shown = 0;
    var arrow = function (name, label, path) {
      return '<button class="' + name + '" type="button" aria-label="' + label + '"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + path + '"/></svg></button>';
    };
    var steps = document.createElement('div');
    steps.className = 'ex-nav';
    steps.innerHTML = arrow('ex-prev', 'Previous example', 'M14.5 5.5L8 12l6.5 6.5') +
      '<span class="ex-count" aria-live="polite"></span>' + arrow('ex-next', 'Next example', 'M9.5 5.5L16 12l-6.5 6.5');
    head.appendChild(steps);
    var count = steps.querySelector('.ex-count');

    var turnTo = function (index) {
      shown = (index + examples.length) % examples.length;
      examples.forEach(function (example, k) {
        if (k !== shown) { var v = example.querySelector('.ex-video'); if (v) { v.pause(); } }
        example.hidden = k !== shown;
      });
      count.textContent = (shown + 1) + ' / ' + examples.length;
    };
    steps.querySelector('.ex-prev').addEventListener('click', function () { turnTo(shown - 1); });
    steps.querySelector('.ex-next').addEventListener('click', function () { turnTo(shown + 1); });

    /* a link to one example (#ex-…) opens that one */
    var fromAddress = function () {
      var wanted = examples.map(function (example) { return '#' + example.id; }).indexOf(window.location.hash);
      if (wanted > -1) { turnTo(wanted); }
    };
    window.addEventListener('hashchange', fromAddress);
    turnTo(0);
    fromAddress();
  }

  /* A demo video that starts stops whatever else is playing. */
  slice(document.querySelectorAll('.video-frame video')).forEach(function (video, index, all) {
    video.addEventListener('play', function () {
      all.forEach(function (other) { if (other !== video) { other.pause(); } });
      examples.forEach(function (example) { var v = example.querySelector('.ex-video'); if (v) { v.pause(); } });
    });
  });

  /* ---- Section navigation: highlight the section in view ----
     Two stages share a row on wide screens, so both are highlighted together. */
  var nav = document.querySelector('.sitenav-inner');
  if (nav) {
    var links = slice(nav.querySelectorAll('a[href^="#"]'));
    var targets = links.map(function (a) { return document.getElementById(a.getAttribute('href').slice(1)); });
    var currentKey = '';
    var ticking = false;

    var update = function () {
      ticking = false;
      var line = nav.getBoundingClientRect().bottom + 40;
      var tops = targets.map(function (t) { return t ? t.getBoundingClientRect().top : Infinity; });
      var latest = -1;
      for (var i = 0; i < tops.length; i++) { if (tops[i] <= line && (latest < 0 || tops[i] >= tops[latest])) { latest = i; } }
      var active = [];
      if (latest > -1) {
        for (var j = 0; j < tops.length; j++) { if (Math.abs(tops[j] - tops[latest]) < 4) { active.push(j); } }
      }
      var key = active.join(',');
      if (key === currentKey) { return; }
      currentKey = key;
      links.forEach(function (link, index) {
        var on = active.indexOf(index) > -1;
        link.classList.toggle('is-current', on);
        if (on && index === active[0]) { link.setAttribute('aria-current', 'true'); } else { link.removeAttribute('aria-current'); }
      });
      if (active.length && nav.scrollWidth > nav.clientWidth) {
        var first = links[active[0]];
        var left = first.getBoundingClientRect().left - nav.getBoundingClientRect().left + nav.scrollLeft - (nav.clientWidth - first.offsetWidth) / 2;
        nav.scrollTo({ left: Math.max(0, left), behavior: reduceMotion ? 'auto' : 'smooth' });
      }
    };

    var onScroll = function () {
      if (!ticking) { ticking = true; window.requestAnimationFrame(update); }
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll, { passive: true });
    update();
  }

  /* ---- Copy BibTeX ---- */
  slice(document.querySelectorAll('[data-copy]')).forEach(function (button) {
    var label = button.querySelector('span');
    var source = document.querySelector(button.getAttribute('data-copy'));
    if (!source) { return; }

    var done = function (ok) {
      if (label) { label.textContent = ok ? 'Copied' : 'Press Ctrl+C'; }
      button.classList.toggle('is-done', ok);
      window.setTimeout(function () {
        if (label) { label.textContent = 'Copy'; }
        button.classList.remove('is-done');
      }, 2000);
    };

    button.addEventListener('click', function () {
      var text = source.textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { selectText(source); done(false); });
      } else {
        selectText(source);
        var ok = false;
        try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
        done(ok);
      }
    });
  });

  /* ---------- QR card in the corner: closes on Escape and on a click elsewhere ---------- */
  var corner = document.querySelector('.qr-corner');
  if (corner) {
    document.addEventListener('click', function (event) {
      if (corner.open && !corner.contains(event.target)) { corner.open = false; }
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && corner.open) { corner.open = false; corner.querySelector('summary').focus(); }
    });
  }

  function selectText(node) {
    var range = document.createRange();
    range.selectNodeContents(node);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }
})();
