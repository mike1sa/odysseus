// Odysseus terminal — native floating tool window, hacker/rice skin.
// Injected by odysseus-patches/apply.sh as an external, same-origin script so
// the app CSP (script-src 'self' 'nonce-…') allows it with no inline code.
//
// The terminal is presented as one of the app's native floating windows:
//   .modal > .modal-content > .modal-header + .modal-body
// and it reuses the app's shared window helpers (windowDrag.js /
// windowResize.js / modalManager.js) for drag, edge-resize and minimize.
//
// Public API (used by the chat UI-action handler in chatStream.js):
//   window.odyTerminal.open({ host, command, title })
//   window.odyTerminal.close()
(function () {
  'use strict';
  if (window.odyTerminal) return; // idempotent

  var MODAL_ID = 'ody-term-modal';
  var BASE_SRC = '/terminal/';
  var THEME_KEY = 'ody.terminal.theme';
  var currentCmd = '';
  var modalManager = null;
  var modal = null;
  var frame = null;
  var titleEl = null;
  var subEl = null;
  var themeName = 'green';
  var fontSize = 11.5;
  var lastHost = '';
  var lastTitle = '';
  var FONT_KEY = 'ody.terminal.fontSize';

  var RAIL_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" ' +
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
    '<rect x="2" y="4" width="20" height="16" rx="2"/>' +
    '<polyline points="6 9 9 12 6 15"/><line x1="12" y1="15" x2="17" y2="15"/></svg>';

  // xterm colour sets per skin. The ttyd CLI theme (compose) is the green
  // default for the first paint; this JS keeps the iframe in sync on toggle.
  var THEMES = {
    green: {
      label: 'Green phosphor',
      accent: '#00ff9c',
      accentDim: 'rgba(0,255,156,.35)',
      glow: 'rgba(0,255,156,.16)',
      header: 'linear-gradient(180deg,#0b1410,#060a08)',
      ansi: {
        background: '#05080a', foreground: '#b7ffcf', cursor: '#00ff9c',
        cursorAccent: '#05080a', selectionBackground: 'rgba(0,255,156,.25)',
        black: '#0a0e14', red: '#ff5f6d', green: '#00ff9c', yellow: '#ffd166',
        blue: '#5aa9ff', magenta: '#c792ea', cyan: '#4de3d1', white: '#d7ffe6',
        brightBlack: '#3b4a45', brightRed: '#ff7b86', brightGreen: '#5affb0',
        brightYellow: '#ffe08a', brightBlue: '#84c1ff', brightMagenta: '#e0aaff',
        brightCyan: '#7df3e4', brightWhite: '#f0fff5'
      }
    },
    amber: {
      label: 'Amber CRT',
      accent: '#ffb000',
      accentDim: 'rgba(255,176,0,.35)',
      glow: 'rgba(255,176,0,.15)',
      header: 'linear-gradient(180deg,#141006,#0a0803)',
      ansi: {
        background: '#0b0903', foreground: '#ffd79a', cursor: '#ffb000',
        cursorAccent: '#0b0903', selectionBackground: 'rgba(255,176,0,.25)',
        black: '#0b0903', red: '#ff6b4a', green: '#ffd166', yellow: '#ffcf70',
        blue: '#ffa94d', magenta: '#ff9f68', cyan: '#ffdca8', white: '#ffe9c9',
        brightBlack: '#4a3a1a', brightRed: '#ff8a6b', brightGreen: '#ffe08a',
        brightYellow: '#ffea9f', brightBlue: '#ffc06b', brightMagenta: '#ffb98a',
        brightCyan: '#fff0d6', brightWhite: '#fff8ec'
      }
    },
    ice: {
      label: 'Ice blue',
      accent: '#7fd8ff',
      accentDim: 'rgba(127,216,255,.35)',
      glow: 'rgba(127,216,255,.16)',
      header: 'linear-gradient(180deg,#08121a,#04090d)',
      ansi: {
        background: '#070d14', foreground: '#d6f4ff', cursor: '#7fd8ff',
        cursorAccent: '#070d14', selectionBackground: 'rgba(127,216,255,.25)',
        black: '#070d14', red: '#ff6f91', green: '#7df3c8', yellow: '#ffe08a',
        blue: '#7fd8ff', magenta: '#c3a6ff', cyan: '#9be8ff', white: '#e6f7ff',
        brightBlack: '#2b3f4c', brightRed: '#ff8fab', brightGreen: '#a8ffdd',
        brightYellow: '#fff0ad', brightBlue: '#a8e6ff', brightMagenta: '#dcc7ff',
        brightCyan: '#c4f3ff', brightWhite: '#f5fdff'
      }
    }
  };

  var css = document.createElement('style');
  css.textContent =
    ':root{--ody-term-accent:#00ff9c;--ody-term-accent-dim:rgba(0,255,156,.35);' +
      '--ody-term-glow:rgba(0,255,156,.16)}' +
    '#ody-term-modal .ody-term-content{width:min(92vw,1700px);height:86vh;' +
      'max-width:92vw;max-height:88vh;min-width:360px;min-height:240px;' +
      'padding:0;overflow:hidden;' +
      'background:#05080a;border:1px solid var(--ody-term-accent-dim);' +
      'border-radius:10px;box-shadow:0 0 0 1px rgba(0,0,0,.8) inset,' +
      '0 0 28px var(--ody-term-glow),0 18px 48px rgba(0,0,0,.65)}' +
    '#ody-term-modal .ody-term-content::before{content:"";position:absolute;inset:0;' +
      'pointer-events:none;z-index:6;background:radial-gradient(120% 100% at 50% 0%,' +
      'transparent 55%,rgba(0,0,0,.38) 100%);mix-blend-mode:multiply}' +
    '#ody-term-modal .modal-header{padding:7px 10px 6px;margin-bottom:0;' +
      'background:' + THEMES.green.header + ';border-bottom:1px solid var(--ody-term-accent-dim)}' +
    '#ody-term-modal.ody-theme-amber .modal-header{background:' + THEMES.amber.header + '}' +
    '#ody-term-modal.ody-theme-ice .modal-header{background:' + THEMES.ice.header + '}' +
    '#ody-term-modal .modal-header h4{display:flex;align-items:center;gap:7px;' +
      "font:600 13px 'Fira Code','JetBrains Mono',ui-monospace,monospace;" +
      'color:var(--ody-term-accent);letter-spacing:.02em;' +
      'text-shadow:0 0 7px var(--ody-term-glow)}' +
    '#ody-term-modal .modal-header h4 .ody-term-icon{display:inline-flex;' +
      'filter:drop-shadow(0 0 4px var(--ody-term-accent-dim))}' +
    '#ody-term-modal .ody-term-host{font:500 11px ui-monospace,monospace;' +
      'opacity:.7;color:var(--ody-term-accent);text-shadow:none}' +
    '#ody-term-modal .modal-body{flex:1;min-height:0;display:flex;padding:0;position:relative}' +
    '#ody-term-frame{flex:1;border:0;background:#05080a;width:100%;height:100%;display:block}' +
    '#ody-term-theme{flex-shrink:0;width:26px;height:22px;padding:0;line-height:1;' +
      'border-radius:6px;cursor:pointer;color:var(--ody-term-accent);' +
      'background:transparent;border:1px solid var(--ody-term-accent-dim);' +
      'font:600 12px ui-monospace,monospace;margin-left:auto;' +
      'text-shadow:0 0 6px var(--ody-term-glow)}' +
    '#ody-term-theme:hover{background:var(--ody-term-glow)}' +
    '#ody-term-fab{position:fixed;right:14px;bottom:74px;z-index:9000;display:none;' +
      'height:34px;padding:0 10px;border-radius:9px;gap:6px;align-items:center;' +
      'background:#05080a;color:#00ff9c;border:1px solid rgba(0,255,156,.5);' +
      'font:600 12px ui-monospace,monospace;cursor:pointer;' +
      'box-shadow:0 0 14px rgba(0,255,156,.2)}' +
    '#ody-term-max,#ody-term-font-dec,#ody-term-font-inc{flex-shrink:0;height:22px;' +
      'padding:0 6px;line-height:1;border-radius:6px;cursor:pointer;' +
      'color:var(--ody-term-accent);background:transparent;' +
      'border:1px solid var(--ody-term-accent-dim);font:600 11px ui-monospace,monospace}' +
    '#ody-term-max:hover,#ody-term-font-dec:hover,#ody-term-font-inc:hover{background:var(--ody-term-glow)}' +
    '#ody-term-font-dec,#ody-term-font-inc{width:24px;padding:0}' +
    '#ody-term-font-dec{margin-left:auto}' +
    // Maximize: nearly the whole viewport, still a floating window with chrome.
    '#ody-term-modal.ody-term-maximized{left:0 !important;width:100vw !important;' +
      'padding:8px !important;box-sizing:border-box}' +
    '#ody-term-modal.ody-term-maximized .ody-term-content{width:calc(100vw - 16px) !important;' +
      'height:calc(100vh - 16px) !important;max-width:none !important;max-height:none !important}' +
    '@media (max-width:900px){#ody-term-fab{display:inline-flex}' +
      '#ody-term-modal{padding:6px !important;box-sizing:border-box}' +
      '#ody-term-modal .ody-term-content{width:calc(100vw - 12px) !important;' +
      'height:calc(100vh - 12px) !important;max-width:none !important;' +
      'max-height:none !important;min-width:0;border-radius:8px}' +
      '#ody-term-font-dec,#ody-term-font-inc{display:none}}';
  document.head.appendChild(css);

  // Phones/tablets: pin the window to the visible viewport in pixels so CSS
  // `vh` quirks (app viewport meta) cannot shrink it. Cleared again on desktop.
  function applyViewportGeometry() {
    if (!modal) return;
    var c = modal.querySelector('.modal-content');
    if (!c) return;
    if (window.innerWidth <= 900) {
      c.style.setProperty('width', (window.innerWidth - 12) + 'px', 'important');
      c.style.setProperty('height', (window.innerHeight - 12) + 'px', 'important');
      c.dataset.odyMobileSize = '1';
    } else if (c.dataset.odyMobileSize) {
      c.style.removeProperty('width');
      c.style.removeProperty('height');
      delete c.dataset.odyMobileSize;
    }
  }

  function fitTerm(term) {
    try {
      if (term && typeof term.fit === 'function') term.fit();
    } catch (_) {}
  }

  function fitSoon() {
    var w = null;
    try { w = frame && frame.contentWindow; } catch (_) { return; }
    var term = w && w.term;
    if (!term) return;
    fitTerm(term);
    setTimeout(function () { fitTerm(term); }, 60);
    setTimeout(function () { fitTerm(term); }, 220);
  }

  function applyChromeTheme(name) {
    themeName = THEMES[name] ? name : 'green';
    var t = THEMES[themeName];
    if (modal) {
      modal.classList.toggle('ody-theme-amber', themeName === 'amber');
      modal.classList.toggle('ody-theme-ice', themeName === 'ice');
    }
    if (modal) {
      modal.style.setProperty('--ody-term-accent', t.accent);
      modal.style.setProperty('--ody-term-accent-dim', t.accentDim);
      modal.style.setProperty('--ody-term-glow', t.glow);
      var btn = modal.querySelector('#ody-term-theme');
      if (btn) btn.title = 'Terminal skin: ' + t.label;
    }
    try { localStorage.setItem(THEME_KEY, themeName); } catch (_) {}
    applyFrameTheme(t);
  }

  // Inject CSS + live xterm options into the same-origin ttyd iframe.
  function applyFrameTheme(t) {
    if (!frame) return;
    var doc = null;
    try { doc = frame.contentDocument; } catch (_) { return; }
    if (!doc || !doc.head) return;
    if (!doc.getElementById('ody-rice-style')) {
      var st = doc.createElement('style');
      st.id = 'ody-rice-style';
      st.textContent =
        "@font-face{font-family:'Fira Code Ody';font-style:normal;font-weight:400;" +
          "src:url('/static/fonts/FiraCode-Regular.woff2') format('woff2')}" +
        "@font-face{font-family:'Fira Code Ody';font-style:normal;font-weight:600;" +
          "src:url('/static/fonts/FiraCode-SemiBold.woff2') format('woff2')}" +
        "html,body{background:#05080a !important}" +
        "body::after{content:'';position:fixed;inset:0;pointer-events:none;z-index:9999;" +
          "background:repeating-linear-gradient(to bottom,rgba(0,0,0,.16) 0px," +
          "rgba(0,0,0,.16) 1px,transparent 1px,transparent 3px);" +
          "opacity:.55;mix-blend-mode:multiply}" +
        "body::before{content:'';position:fixed;inset:0;pointer-events:none;z-index:9998;" +
          "background:radial-gradient(110% 90% at 50% 45%,transparent 62%,rgba(0,0,0,.35) 100%)}";
      doc.head.appendChild(st);
    }
    var w = null;
    try { w = frame.contentWindow; } catch (_) { return; }
    var term = w && w.term;
    if (term && term.options) {
      term.options.theme = t.ansi;
      term.options.fontFamily = "'Fira Code Ody','Fira Code','JetBrains Mono',ui-monospace,monospace";
      term.options.fontSize = fontSize;
      term.options.lineHeight = 1.1;
      term.options.letterSpacing = 0;
      term.options.cursorBlink = true;
      term.options.allowTransparency = true;
      fitTerm(term);
      if (typeof term.refresh === 'function') {
        try { term.refresh(0, Math.max(0, (term.rows || 24) - 1)); } catch (_) {}
      }
    }
  }

  function ensureRailButton() {
    if (document.getElementById('rail-terminal')) return;
    var rail = document.getElementById('icon-rail');
    if (!rail) return;
    var btn = document.createElement('button');
    btn.className = 'icon-rail-btn';
    btn.id = 'rail-terminal';
    btn.title = 'Terminal (Ctrl+Shift+`)';
    btn.setAttribute('aria-label', 'Terminal');
    btn.innerHTML = RAIL_SVG;
    var themeBtn = document.getElementById('rail-theme');
    if (themeBtn && themeBtn.parentNode === rail) {
      rail.insertBefore(btn, themeBtn); // alphabetical: tasks, terminal, theme
    } else {
      rail.appendChild(btn);
    }
    btn.addEventListener('click', function () { openTerminal(); });
  }

  function ensureFab() {
    if (document.getElementById('ody-term-fab')) return;
    var fab = document.createElement('button');
    fab.id = 'ody-term-fab';
    fab.type = 'button';
    fab.title = 'Terminal (Ctrl+Shift+`)';
    fab.innerHTML = '&gt;_ <span>terminal</span>';
    fab.addEventListener('click', function () { openTerminal(); });
    document.body.appendChild(fab);
  }

  function terminalSrc(cmd) {
    if (!cmd) return BASE_SRC;
    return BASE_SRC + '?arg=' + encodeURIComponent(cmd);
  }

  function ensureModal() {
    if (modal && document.body.contains(modal)) return modal;

    modal = document.createElement('div');
    modal.className = 'modal hidden';
    modal.id = MODAL_ID;
    modal.innerHTML = '' +
      '<div class="modal-content ody-term-content" role="dialog" aria-label="Terminal">' +
      '  <div class="modal-header">' +
      '    <h4><span class="ody-term-icon">' + RAIL_SVG + '</span>' +
      '      <span id="ody-term-title">~/ody</span>' +
      '      <span class="ody-term-host" id="ody-term-host">— tailnet</span></h4>' +
      '    <button type="button" id="ody-term-font-dec" title="Smaller text">A−</button>' +
      '    <button type="button" id="ody-term-font-inc" title="Larger text">A+</button>' +
      '    <button type="button" id="ody-term-max" title="Maximize">⤢</button>' +
      '    <button type="button" id="ody-term-theme" title="Terminal skin">◉</button>' +
      '    <button type="button" class="close-btn" id="ody-term-close" title="Close">\u2716</button>' +
      '  </div>' +
      '  <div class="modal-body">' +
      '    <iframe id="ody-term-frame" src="about:blank" title="Terminal"></iframe>' +
      '  </div>' +
      '</div>';
    document.body.appendChild(modal);

    frame = modal.querySelector('#ody-term-frame');
    titleEl = modal.querySelector('#ody-term-title');
    subEl = modal.querySelector('#ody-term-host');

    var sizeFromTerminal = function (delta) {
      fontSize = Math.min(20, Math.max(8, Math.round((fontSize + delta) * 2) / 2));
      try { localStorage.setItem(FONT_KEY, String(fontSize)); } catch (_) {}
      applyFrameTheme(THEMES[themeName]);
    };
    modal.querySelector('#ody-term-font-dec').addEventListener('click', function () { sizeFromTerminal(-0.5); });
    modal.querySelector('#ody-term-font-inc').addEventListener('click', function () { sizeFromTerminal(0.5); });

    var maxBtn = modal.querySelector('#ody-term-max');
    maxBtn.addEventListener('click', function () {
      var on = !modal.classList.contains('ody-term-maximized');
      modal.classList.toggle('ody-term-maximized', on);
      maxBtn.textContent = on ? '⤡' : '⤢';
      maxBtn.title = on ? 'Restore' : 'Maximize';
      fitSoon();
    });

    // The xterm inside the iframe must refit whenever the native window is
    // resized (edge drag) — the iframe's own window resize event never fires.
    try {
      var ro = new ResizeObserver(function () { fitSoon(); });
      ro.observe(modal.querySelector('.modal-body'));
    } catch (_) {}

    modal.querySelector('#ody-term-theme').addEventListener('click', function () {
      var order = ['green', 'amber', 'ice'];
      applyChromeTheme(order[(order.indexOf(themeName) + 1) % order.length]);
    });

    modal.querySelector('#ody-term-close').addEventListener('click', function () {
      if (modalManager) modalManager.close(MODAL_ID);
      else hide();
    });

    // Click on the dimmed backdrop closes, like every other tool window.
    modal.addEventListener('click', function (e) {
      if (e.target === modal) {
        if (modalManager) modalManager.close(MODAL_ID);
        else hide();
      }
    });

    // The ttyd iframe boots xterm asynchronously; re-apply the skin whenever
    // it (re)loads so a reconnect keeps the rice theme.
    frame.addEventListener('load', function () {
      setTimeout(function () { applyFrameTheme(THEMES[themeName]); }, 350);
      setTimeout(function () { applyFrameTheme(THEMES[themeName]); }, 1500);
    });

    // Reuse the app's native window drag + edge resize, and register the
    // window with the shared minimize dock.
    import('/static/js/windowDrag.js').then(function (mod) {
      var make = mod.makeWindowDraggable || (mod.default && mod.default.makeWindowDraggable);
      if (make) {
        make(modal, {
          content: modal.querySelector('.modal-content'),
          header: modal.querySelector('.modal-header'),
          skipSelector: '.close-btn, .modal-close, .modal-minimize-btn, #ody-term-theme, #ody-term-max, #ody-term-font-dec, #ody-term-font-inc',
          enableFullscreen: false,
          minWidth: 360,
          minHeight: 240,
          resizeStorageKey: 'winsize-ody-term-modal-v2',
        });
      }
    }).catch(function () {});
    import('/static/js/modalManager.js').then(function (mod) {
      modalManager = mod.default || mod;
      if (modalManager.register) {
        modalManager.register(MODAL_ID, {
          railBtnId: 'rail-terminal',
          label: 'Terminal',
          icon: '<rect x="2" y="4" width="20" height="16" rx="2"/><polyline points="6 9 9 12 6 15"/><line x1="12" y1="15" x2="17" y2="15"/>',
          restoreFn: function () { openTerminal({ command: currentCmd, host: lastHost, title: lastTitle }); },
          closeFn: function () { hide(); },
        });
      }
      if (modalManager.injectMinimizeButton) {
        modalManager.injectMinimizeButton(modal, MODAL_ID);
      }
    }).catch(function () {});

    try {
      var saved = localStorage.getItem(THEME_KEY);
      if (saved && THEMES[saved]) themeName = saved;
      var savedSize = parseFloat(localStorage.getItem(FONT_KEY) || '');
      if (isFinite(savedSize) && savedSize >= 8 && savedSize <= 20) fontSize = savedSize;
    } catch (_) {}
    applyChromeTheme(themeName);

    return modal;
  }

  function hide() {
    if (!modal) return;
    modal.classList.add('hidden');
    var railBtn = document.getElementById('rail-terminal');
    if (railBtn) railBtn.classList.remove('active-section');
  }

  // opts: { host, command, title } — command is a full shell command line.
  function openTerminal(opts) {
    opts = opts || {};
    ensureModal();
    lastHost = String(opts.host || '');
    lastTitle = String(opts.title || '');
    var cmd = String(opts.command || opts.cmd || '').replace(/[\r\n]+/g, ' ').trim();
    if (opts.host && !cmd) cmd = 'ssh ' + String(opts.host).trim();

    if (titleEl) titleEl.textContent = opts.title || (opts.host ? '~/ssh' : '~/ody');
    if (subEl) {
      subEl.textContent = opts.host
        ? '— ' + (opts.host === 'omarchy-3' ? 'tailnet@omarchy' : 'ssh ' + opts.host)
        : '— tailnet';
    }

    // Reconnect only when the requested startup command changes. Otherwise the
    // existing ttyd websocket (and the tmux attach inside it) stays alive.
    if (cmd !== currentCmd) {
      currentCmd = cmd;
      frame.setAttribute('src', terminalSrc(cmd));
    } else if (!frame.getAttribute('src') || frame.getAttribute('src') === 'about:blank') {
      frame.setAttribute('src', terminalSrc(cmd));
    } else {
      applyFrameTheme(THEMES[themeName]);
    }

    modal.classList.remove('hidden', 'modal-minimized');
    if (modalManager && modalManager.isRegistered && modalManager.isRegistered(MODAL_ID)
        && modalManager.isMinimized && modalManager.isMinimized(MODAL_ID)) {
      modalManager.restore(MODAL_ID);
    }
    applyViewportGeometry();
    var railBtn = document.getElementById('rail-terminal');
    if (railBtn) railBtn.classList.add('active-section');
    fitSoon();
    setTimeout(fitSoon, 500);
    try { frame.focus(); } catch (_) {}
  }

  window.odyTerminal = {
    open: openTerminal,
    close: hide,
    setTheme: applyChromeTheme,
    toggle: function () {
      if (modal && !modal.classList.contains('hidden')) hide();
      else openTerminal();
    }
  };

  function init() {
    ensureRailButton();
    ensureFab();
    var _rsTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(_rsTimer);
      _rsTimer = setTimeout(function () { applyViewportGeometry(); fitSoon(); }, 120);
    });
    document.addEventListener('keydown', function (e) {
      if (e.ctrlKey && e.shiftKey && (e.key === '`' || e.key === '~')) {
        e.preventDefault();
        if (modal && !modal.classList.contains('hidden')) hide();
        else openTerminal();
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // The sidebar/rail can be re-rendered; re-add our native rail button if it
  // is ever dropped.
  var observer = new MutationObserver(function () {
    if (document.getElementById('icon-rail') && !document.getElementById('rail-terminal')) {
      ensureRailButton();
    }
  });
  try { observer.observe(document.body, { childList: true, subtree: true }); } catch (_) {}
})();
