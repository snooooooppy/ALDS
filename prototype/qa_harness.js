/* Node QA 共享基建：前端源码读取。仅标准库，不进入生产运行时。 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const OUT = path.join(ROOT, 'output');

function readApp() {
  return fs.readFileSync(path.join(ROOT, 'static', 'app.js'), 'utf8');
}

function readStyles() {
  return fs.readFileSync(path.join(ROOT, 'static', 'styles.css'), 'utf8');
}

/** 前端全文（app.js + styles.css），供函数抽取与 CSS 断言共用。 */
function readPage() {
  return readApp() + '\n' + readStyles();
}

module.exports = { ROOT, OUT, readApp, readStyles, readPage };
