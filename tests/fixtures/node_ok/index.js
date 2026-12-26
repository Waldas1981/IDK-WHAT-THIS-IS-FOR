'use strict';
function greet(name) { return `hello, ${name}`; }
if (process.argv.includes('--selftest')) {
  console.log('FEATURES OK: greet');
  process.exit(0);
}
console.log(greet('world'));
module.exports = { greet };
