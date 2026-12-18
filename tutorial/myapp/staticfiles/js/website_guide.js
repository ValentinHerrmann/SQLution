// Colors the code boxes of the website guide with Ace's static highlighter.
// Without JavaScript the plain <pre> stays readable.
const highlight = ace.require('ace/ext/static_highlight');
for (const code of document.querySelectorAll('pre code[data-lang]')) {
  highlight(code, {
    mode: 'ace/mode/' + code.dataset.lang,
    theme: 'ace/theme/twilight',
    showGutter: false,
    trim: false,
  });
}
