// Tests for the browser's CSV exports (Logs and Sessions): format.js csvCell, CSV_FORMULA_LEAD and
// safeName. SECURITY.md, "Exports cannot inject spreadsheet formulas". The server's side is
// api._csv_cell (test_api_units.py, test_http_server.py); tests/test_csv_parity.py checks that
// CSV_FORMULA_LEAD is the set the server neutralises. Run: node --test tests/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { CSV_FORMULA_LEAD, csvCell, safeName } from '../../src/jwicket/static/js/format.js';

// The server's list, as api._csv_cell writes it: text[:1] in ("=", "+", "-", "@", "\t", "\r").
const SERVER_LEAD = ['=', '+', '-', '@', '\t', '\r'];

/** The cell's text after CSV unquoting (RFC 4180): what a spreadsheet reads. */
function unquote(cell) {
  return cell.startsWith('"') ? cell.slice(1, -1).replace(/""/g, '"') : cell;
}

test('CSV_FORMULA_LEAD holds at least the server\'s characters and cannot be changed at run time', () => {
  for (const c of SERVER_LEAD) assert.ok(CSV_FORMULA_LEAD.includes(c), `U+${c.charCodeAt(0).toString(16)}`);
  assert.deepEqual([...CSV_FORMULA_LEAD].sort(), [...SERVER_LEAD].sort(), 'the same set as the server (never narrow either)');
  assert.ok(Object.isFrozen(CSV_FORMULA_LEAD));
  assert.throws(() => CSV_FORMULA_LEAD.pop(), TypeError);
});

test('csvCell: each formula character as a prefix gets a "\'" in front', () => {
  const table = [
    ['=1+2', "'=1+2"],
    ['+1', "'+1"],
    ['-1', "'-1"],
    ['@SUM(A1)', "'@SUM(A1)"],
    ['\tx', "'\tx"],
    ['\rx', `"'\rx"`], // neutralised, then quoted for the carriage return
    ['=HYPERLINK("u","t")', `"'=HYPERLINK(""u"",""t"")"`],
  ];
  for (const [value, cell] of table) {
    assert.equal(csvCell(value), cell, JSON.stringify(value));
    assert.equal(unquote(csvCell(value)), `'${value}`, JSON.stringify(value));
  }
});

test('csvCell: exactly the CSV_FORMULA_LEAD characters are neutralised, over every UTF-16 code unit', () => {
  for (let cp = 0; cp <= 0xffff; cp += 1) {
    const c = String.fromCharCode(cp);
    const read = unquote(csvCell(`${c}x`));
    const want = CSV_FORMULA_LEAD.includes(c) ? `'${c}x` : `${c}x`;
    if (read !== want) assert.fail(`U+${cp.toString(16).padStart(4, '0')}: ${JSON.stringify(read)}`);
  }
});

test('csvCell: a formula character after the first is left alone', () => {
  assert.equal(csvCell('a=b'), 'a=b');
  assert.equal(csvCell(' =1'), ' =1');
  assert.equal(csvCell("'=1"), "'=1", 'already text');
});

test('csvCell: null, undefined, numbers, booleans and arrays', () => {
  assert.equal(csvCell(null), '');
  assert.equal(csvCell(undefined), '');
  assert.equal(csvCell(''), '');
  assert.equal(csvCell(0), '0');
  assert.equal(csvCell(443), '443');
  assert.equal(csvCell(-1), "'-1", 'a negative number is text in the export');
  assert.equal(csvCell(false), 'false');
  // Arrays are joined with spaces, as api._csv_cell does, and the result is checked as one cell.
  assert.equal(csvCell(['a', 'b']), 'a b');
  assert.equal(csvCell(['=x', 'y']), "'=x y");
  assert.equal(csvCell([]), '');
  assert.equal(csvCell(['a,b', 'c']), '"a,b c"');
});

test('csvCell: embedded quotes, commas and line breaks are quoted', () => {
  assert.equal(csvCell('plain'), 'plain');
  assert.equal(csvCell('a,b'), '"a,b"');
  assert.equal(csvCell('say "hi"'), '"say ""hi"""');
  assert.equal(csvCell('a\nb'), '"a\nb"');
  assert.equal(csvCell('a\r\nb'), '"a\r\nb"');
  assert.equal(csvCell('a\rb'), '"a\rb"');
  assert.equal(csvCell('"'), '""""');
  assert.equal(csvCell('-"x",y'), `"'-""x"",y"`);
});

test('safeName: Logs\' rule (the defaults) and Sessions\' rule', () => {
  // Logs: lower case, runs of other characters become "-", "-" trimmed from both ends, 48 characters.
  assert.equal(safeName('SRX-Lab-01'), 'srx-lab-01');
  assert.equal(safeName('fw 1/messages'), 'fw-1-messages');
  assert.equal(safeName('--a--'), 'a');
  assert.equal(safeName('../../etc/passwd'), '..-..-etc-passwd');
  assert.equal(safeName(`a\u202eb\u0000c\nd`), 'a-b-c-d');
  assert.equal(safeName('x'.repeat(80)).length, 48);
  assert.equal(safeName(''), 'x');
  assert.equal(safeName(null), 'x');
  assert.equal(safeName('///'), 'x');
  assert.equal(safeName('\u00e9t\u00e9'), 't', 'non-ASCII letters are replaced, then the dashes trimmed');
  // Sessions: case and dashes kept, 60 characters, "device" when there is no name.
  const S = { lower: false, trim: false, max: 60, fallback: 'device' };
  assert.equal(safeName('SRX-Lab-01', S), 'SRX-Lab-01');
  assert.equal(safeName('--a--', S), '--a--');
  assert.equal(safeName('///', S), '-');
  assert.equal(safeName(null, S), 'device');
  assert.equal(safeName('', S), 'device');
  assert.equal(safeName('y'.repeat(80), S).length, 60);
  // Never a path separator, a control character or a space in what either rule returns.
  for (const opts of [undefined, S]) {
    for (const s of ['a/b\\c', 'a b', `a\tb`, 'a:b', `a${String.fromCharCode(0x7f)}b`]) {
      assert.match(safeName(s, opts), /^[A-Za-z0-9._-]+$/, JSON.stringify(s));
    }
  }
});
