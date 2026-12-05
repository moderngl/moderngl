import ast
import html
import json
import os
import re
import sys

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

SITE_URL = 'https://moderngl.readthedocs.io/en/latest/'
MODERNGL = 'moderngl==6.0.1b5'
PGWEB = 'pgweb==0.9.2'
PYGLM = SITE_URL + 'pyglm-2.8.3-cp314-cp314-pyemscripten_2026_0_wasm32.whl'

PAGE = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="icon" href="{root}_static/favicon.png">
  <style>
    body {{ margin: 0 auto; padding: 16px 16px 200px; max-width: 1280px; background: #131416; color: #cfd0d0; font-family: sans-serif; }}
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
      await pyodide.pyimport('micropip').install({packages});
      for (const [url, file] of {files}) {{
        const data = new Uint8Array(await (await fetch('{site}' + url)).arrayBuffer());
        pyodide.FS.mkdirTree(file.split('/').slice(0, -1).join('/') || '.');
        pyodide.FS.writeFile(file, data);
      }}

      const canvas = document.getElementById('canvas');
      const gl = canvas.getContext('webgl2', {{ stencil: true, antialias: false }});
      eval(pyodide.pyimport('pgweb')._extern_js)(pyodide, canvas);
      pyodide._module.mergeLibSymbols(eval(pyodide.pyimport('moderngl')._extern_gl)(pyodide._module, gl));

      pyodide.runPython(document.getElementById('main').textContent, {{ filename: '{path}' }});
      status.textContent = '';
    }} catch (error) {{
      status.textContent = error.message;
    }}
  </script>
</body>
</html>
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


def transform(source):
    source = re.sub(r'^\s*pygame\.display\.gl_set_attribute\(.*\)\n', '', source, flags=re.M)
    source = re.sub(r'(pygame\.display\.set_mode\(\(\d+, \d+\)), flags=.*\)$', r'\1)', source, flags=re.M)
    source = re.sub(r'^os\.environ\[.SDL_WINDOWS_DPI_AWARENESS.\] = .*\n', '', source, flags=re.M)
    source = re.sub(r'^pygame\.display\.init\(\)\n', '', source, flags=re.M)
    source = re.sub(r'^sys\.path\.insert\(0, .examples.\)\n', '', source, flags=re.M)
    for module in ('os', 'sys'):
        if not re.search(rf'\b{module}\.', source):
            source = re.sub(rf'^import {module}\n', '', source, flags=re.M)
    source = re.sub(r'^running = True\n', '', source, flags=re.M)
    source = re.sub(r'^( +)if event\.type == pygame\.QUIT:\n\1    running = False\n', '', source, flags=re.M)
    source = re.sub(r'^( +)for event in pygame\.event\.get\(\):\n(?!\1    )\n?', '', source, flags=re.M)
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    assert not {'render', 'js', 'pgweb', 'pyodide_js', 'create_proxy'} & {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    loop = next(node for node in tree.body if isinstance(node, ast.While) and ast.unparse(node.test) == 'running')
    assert [ast.unparse(node) for node in tree.body if node.lineno > loop.end_lineno] == ['pygame.quit()']
    names = assigned_names(loop.body)
    head = lines[:loop.lineno - 1]
    start = end = head.index('import moderngl\n')
    while start > 0 and head[start - 1].startswith(('import ', 'from ')):
        start -= 1
    while end < len(head) and head[end].startswith(('import ', 'from ')):
        end += 1
    group = head[start:end] + ['import js\n', 'from pyodide.ffi import create_proxy\n']
    group.sort(key=lambda line: (line.startswith('from '), line.split()[1].lower()))
    head = ''.join(head[:start] + group + head[end:])
    head = re.sub(r'\n{3,}(?!def |class |@)', '\n\n', head).strip('\n')
    res = head + '\n\n\n'
    res += '@create_proxy\ndef render(time):\n' + (f'    global {", ".join(names)}\n' if names else '')
    res += ''.join(lines[loop.lineno:loop.end_lineno]).rstrip('\n') + '\n'
    res += '    js.requestAnimationFrame(render)\n\n\njs.requestAnimationFrame(render)\n'
    assert 'gl_set_attribute' not in res and 'pygame.OPENGL' not in res and 'running' not in res
    assert 'SDL_WINDOWS_DPI_AWARENESS' not in res and 'sys.path' not in res and 'pygame.display.init' not in res
    assert '</script' not in res
    compile(res, '<main>', 'exec')
    return res


def dependencies(source):
    files = [(file, file) for file in re.findall(r"'(examples/[^']+)'", source)]
    packages = [MODERNGL, PGWEB]
    if re.search(r'^from glb import', source, re.M):
        files.append(('examples/glb.py', 'glb.py'))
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
        main = transform(source)
        page = PAGE.format(
            title=html.escape(path),
            root='../' * path.count('/'),
            path=path,
            site=SITE_URL,
            packages=json.dumps(packages),
            files=json.dumps(files),
            width=size[1] if size else 1280,
            height=size[2] if size else 720,
            source=highlight(main, PythonLexer(), HtmlFormatter(noclasses=True, style='github-dark')),
            main=main,
        )
        open(os.path.join(site, path[:-3] + '.html'), 'w').write(page)


if __name__ == '__main__':
    build(sys.argv[1])
