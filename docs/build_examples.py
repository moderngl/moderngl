import ast
import html
import os
import re
import sys

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

SITE_URL = 'https://moderngl.readthedocs.io/en/latest/'
MODERNGL = 'moderngl==6.0.1b3'
PGWEB = 'pgweb==0.9.2'
PYGLM = SITE_URL + 'pyglm-2.8.3-cp314-cp314-pyemscripten_2026_0_wasm32.whl'

PAGE = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{title}</title>
  <link rel="icon" href="{root}_static/favicon.png">
  <style>
    body {{ margin: 0 auto; padding: 16px; max-width: 1280px; background: #131416; color: #cfd0d0; font-family: sans-serif; }}
    a {{ color: #3ea2ff; }}
    #stage {{ position: relative; aspect-ratio: 16 / 9; background: #000; }}
    canvas {{ position: absolute; inset: 0; margin: auto; max-width: 100%; max-height: 100%; }}
    #status {{ white-space: pre-wrap; font-family: monospace; }}
    summary {{ cursor: pointer; color: #3ea2ff; margin: 8px 0; }}
    .highlight pre {{ padding: 12px; overflow-x: auto; }}
  </style>
</head>
<body>
  <p><a href="{root}examples.html">All examples</a> · <a href="{root}index.html">Docs</a></p>
  <h1>{title}</h1>
  <div id="stage"><canvas id="canvas" width="{width}" height="{height}"></canvas></div>
  <pre id="status">Loading Python...</pre>
  <details><summary>Source</summary>{source}</details>
  <script type="text/x-python" id="main">
{main}</script>
  <script type="module">
    import {{ loadPyodide }} from 'https://cdn.jsdelivr.net/pyodide/v314.0.3/full/pyodide.mjs';
    const status = document.getElementById('status');
    try {{
      const pyodide = await loadPyodide();
      status.textContent = 'Loading packages...';
      await pyodide.loadPackage('micropip');
      await pyodide.runPythonAsync(document.getElementById('main').textContent, {{ filename: '{path}' }});
      status.textContent = '';
    }} catch (error) {{
      status.textContent = error.message;
    }}
  </script>
</body>
</html>
'''


SETUP = '''import micropip
await micropip.install({packages})
{fetch}
import js
import pyodide_js
import moderngl
import pgweb

canvas = js.document.getElementById('canvas')
gl = canvas.getContext('webgl2', js.JSON.parse('{{"stencil": true, "antialias": false}}'))
js.eval(pgweb._extern_js)(pyodide_js, canvas)
pyodide_js._module.mergeLibSymbols(js.eval(moderngl._extern_gl)(pyodide_js._module, gl))

'''

FETCH = '''
import os
from pyodide.http import pyfetch

for path in {files}:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    response = await pyfetch('{site}' + path)
    open(path, 'wb').write(await response.bytes())
'''


def assigned_names(nodes):
    names = set()

    def visit(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            return
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((alias.asname or alias.name).split('.')[0] for alias in node.names)
        for child in ast.iter_child_nodes(node):
            visit(child)

    for node in nodes:
        visit(node)
    return sorted(names)


def transform(source, files, packages):
    source = re.sub(r'^\s*pygame\.display\.gl_set_attribute\(.*\)\n', '', source, flags=re.M)
    source = re.sub(r'(pygame\.display\.set_mode\(\(\d+, \d+\)), flags=.*\)$', r'\1)', source, flags=re.M)
    source = re.sub(r'^running = True\n', '', source, flags=re.M)
    source = re.sub(r'^( +)if event\.type == pygame\.QUIT:\n\1    running = False\n', '', source, flags=re.M)
    source = re.sub(r'^( +)for event in pygame\.event\.get\(\):\n(?!\1    )\n?', '', source, flags=re.M)
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    assert not {'render', 'requestAnimationFrame', 'create_proxy'} & {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    loop = next(node for node in tree.body if isinstance(node, ast.While) and ast.unparse(node.test) == 'running')
    assert [ast.unparse(node) for node in tree.body if node.lineno > loop.end_lineno] == ['pygame.quit()']
    names = assigned_names(loop.body)
    imports = max(node.end_lineno for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)) and node.lineno < loop.lineno)
    res = SETUP.format(packages=packages, fetch=FETCH.format(files=files, site=SITE_URL) if files else '')
    res += ''.join(lines[:imports])
    res += 'from js import requestAnimationFrame\nfrom pyodide.ffi import create_proxy\n'
    res += ''.join(lines[imports:loop.lineno - 1]).rstrip('\n') + '\n\n\n'
    res += '@create_proxy\ndef render(time):\n' + (f'    global {", ".join(names)}\n' if names else '')
    res += ''.join(lines[loop.lineno:loop.end_lineno]).rstrip('\n') + '\n'
    res += '    requestAnimationFrame(render)\n\n\nrequestAnimationFrame(render)\n'
    assert 'gl_set_attribute' not in res and 'pygame.OPENGL' not in res and 'running' not in res
    assert '</script' not in res
    compile(res, '<main>', 'exec', flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    return res


def dependencies(source):
    files = []
    packages = [MODERNGL, PGWEB]
    files += re.findall(r"'(examples/[^']+)'", source)
    if re.search(r'^from glb import', source, re.M):
        files.append('examples/glb.py')
        packages += ['numpy', 'pillow']
    if re.search(r'^import glm$', source, re.M):
        packages.append(PYGLM)
    if re.search(r'^import numpy\b', source, re.M):
        packages.append('numpy')
    if re.search(r'^(from|import) PIL\b', source, re.M):
        packages.append('pillow')
    return list(dict.fromkeys(files)), list(dict.fromkeys(packages))


def build(site):
    index = open(os.path.join(os.path.dirname(__file__), 'examples.rst')).read()
    for path in sorted(set(re.findall(r'href="(examples/[^"]+)\.html"', index))):
        path += '.py'
        source = open(os.path.join(site, path)).read()
        files, packages = dependencies(source)
        size = re.search(r'set_mode\(\((\d+), (\d+)\)', source)
        main = transform(source, files, packages)
        page = PAGE.format(
            title=html.escape(path),
            root='../' * path.count('/'),
            path=path,
            width=size[1] if size else 1280,
            height=size[2] if size else 720,
            source=highlight(main, PythonLexer(), HtmlFormatter(noclasses=True, style='github-dark')),
            main=main,
        )
        open(os.path.join(site, path[:-3] + '.html'), 'w').write(page)


if __name__ == '__main__':
    build(sys.argv[1])
