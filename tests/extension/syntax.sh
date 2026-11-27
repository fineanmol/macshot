#!/bin/sh
# Syntax-check every extension/*.js as an ES module, without loading the
# shell-only gi:// modules (Shell, Meta, St, Clutter … only exist inside
# gnome-shell).
#
# How: copy extension/*.js to a temp dir and point every non-relative import
# (gi://…, resource://…) at a generated stub module that exports the imported
# names and throws a sentinel when evaluated. gjs parses and links the whole
# import graph before evaluating anything, so syntax errors and missing
# named exports between our own modules are reported, while no real shell
# code runs: evaluation stops at the first stub with the sentinel.
#
# Usage: sh tests/extension/syntax.sh [extension-dir]
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
src=${1:-$root/extension}
tmp=$(mktemp -d "${TMPDIR:-/tmp}/macshot-syntax.XXXXXX")
trap 'rm -rf "$tmp"' EXIT INT TERM

python3 -I - "$src" "$tmp" <<'PY'
import os, re, sys

src, dst = sys.argv[1], sys.argv[2]
SENTINEL = '__MACSHOT_SYNTAX_STUB__'
stubs = {}  # specifier -> (file name, set of names, has_default)

# static imports: import <clause> from '<spec>'  |  import '<spec>'
IMPORT_RE = re.compile(
    r"""(\bimport\s+)((?:[\w$]+\s*,\s*)?(?:\{[^}]*\}|\*\s+as\s+[\w$]+|[\w$]+)\s+from\s+)?(['"])([^'"]+)\3""",
    re.S)

def stub_for(spec):
    if spec not in stubs:
        stubs[spec] = ('__stub_%d.js' % len(stubs), set(), False)
    return stubs[spec]

def note(spec, clause):
    name, names, has_default = stub_for(spec)
    clause = (clause or '').strip()
    if clause.endswith('from'):
        clause = clause[:-4].strip()
    m = re.search(r'\{([^}]*)\}', clause)
    if m:
        for part in m.group(1).split(','):
            part = part.strip()
            if not part:
                continue
            exported = part.split(' as ')[0].strip()
            if exported == 'default':
                has_default = True
            else:
                names.add(exported)
    rest = re.sub(r'\{[^}]*\}', '', clause).strip().rstrip(',').strip()
    if rest and not rest.startswith('*'):
        has_default = True
    stubs[spec] = (name, names, has_default)
    return name

def rewrite(text):
    def sub(m):
        spec = m.group(4)
        if spec.startswith('.') or spec.startswith('/'):
            return m.group(0)
        if not (spec.startswith('gi://') or spec.startswith('resource://') or ':' not in spec):
            return m.group(0)
        stub = note(spec, m.group(2))
        return '%s%s%s./%s%s' % (m.group(1), m.group(2) or '', m.group(3), stub, m.group(3))
    return IMPORT_RE.sub(sub, text)

files = sorted(f for f in os.listdir(src) if f.endswith('.js'))
for f in files:
    with open(os.path.join(src, f), encoding='utf-8') as fh:
        text = fh.read()
    with open(os.path.join(dst, f), 'w', encoding='utf-8') as fh:
        fh.write(rewrite(text))

for spec, (name, names, has_default) in stubs.items():
    lines = ['throw new Error(%r);' % (SENTINEL + ' ' + spec)]
    if has_default:
        lines.append('export default undefined;')
    for n in sorted(names):
        lines.append('export let %s;' % n)
    with open(os.path.join(dst, name), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')

with open(os.path.join(dst, 'files.txt'), 'w') as fh:
    fh.write('\n'.join(files) + '\n')
PY

cat > "$tmp/__check.mjs" <<'JS'
import GLib from 'gi://GLib';
import System from 'system';

const dir = ARGV[0];
const [, raw] = GLib.file_get_contents(`${dir}/files.txt`);
const files = new TextDecoder().decode(raw).split('\n').filter(Boolean);
let failed = 0;
for (const f of files) {
    try {
        await import(`file://${dir}/${f}`);
        print(`ok   ${f}`);
    } catch (e) {
        if (String(e?.message ?? '').startsWith('__MACSHOT_SYNTAX_STUB__')) {
            print(`ok   ${f}`);
            continue;
        }
        failed++;
        printerr(`FAIL ${f}: ${e?.name ?? 'Error'}: ${e?.message ?? e}`);
        if (e?.fileName)
            printerr(`     at ${String(e.fileName).replace(`file://${dir}/`, '')}:${e.lineNumber}:${e.columnNumber}`);
    }
}
print(`${files.length - failed}/${files.length} modules parse`);
System.exit(failed ? 1 : 0);
JS

status=0
gjs -m "$tmp/__check.mjs" "$tmp" || status=$?
exit "$status"
