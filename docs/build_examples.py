import ast
import html
import json
import os
import re
import sys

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
  </style>
</head>
<body>
  <p><a href="{root}examples.html">All examples</a> · <a href="{root}index.html">Docs</a> · <a href="{root}{path}">Source</a></p>
  <h1>{title}</h1>
  <div id="stage"><canvas id="canvas" width="{width}" height="{height}"></canvas></div>
  <pre id="status">Loading Python...</pre>
  <script type="application/json" id="config">{config}</script>
  <script type="text/x-python" id="main">
{main}</script>
  <script type="module">
    import {{ loadPyodide }} from 'https://cdn.jsdelivr.net/pyodide/v314.0.3/full/pyodide.mjs';
    const status = document.getElementById('status');
    const config = JSON.parse(document.getElementById('config').textContent);
    try {{
      const pyodide = await loadPyodide();
      status.textContent = `Loading ${{config.packages.length}} packages and ${{config.files.length}} files...`;
      await pyodide.loadPackage('micropip');
      await pyodide.pyimport('micropip').install(config.packages);
      for (const file of config.files) {{
        const data = new Uint8Array(await (await fetch(new URL(file, config.site))).arrayBuffer());
        pyodide.FS.mkdirTree(file.split('/').slice(0, -1).join('/'));
        pyodide.FS.writeFile(file, data);
      }}
      const canvas = document.getElementById('canvas');
      eval(pyodide.pyimport('pgweb')._extern_js)(pyodide, canvas);
      const gl = canvas.getContext('webgl2', {{ alpha: true, depth: true, stencil: true, antialias: false }});
      pyodide._module.mergeLibSymbols(eval(pyodide.pyimport('moderngl')._extern_gl)(pyodide._module, gl));
      status.textContent = '';
      pyodide.runPython(document.getElementById('main').textContent, {{ filename: config.path }});
      const onFrame = pyodide.globals.get('on_frame');
      const onExit = pyodide.globals.get('on_exit');
      const loop = () => {{
        try {{
          if (!pyodide.globals.get('running')) {{
            onExit();
            return;
          }}
          onFrame();
          requestAnimationFrame(loop);
        }} catch (error) {{
          status.textContent = error.message;
        }}
      }};
      requestAnimationFrame(loop);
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


def function(name, lines, nodes):
    names = assigned_names(nodes)
    head = [f'def {name}():\n'] + ([f'    global {", ".join(names)}\n'] if names else [])
    body = [line if line.strip() else '\n' for line in lines] if nodes else ['    pass\n']
    return head + body


def transform(source):
    source = re.sub(r'^\s*pygame\.display\.gl_set_attribute\(.*\)\n', '', source, flags=re.M)
    source = re.sub(r'(pygame\.display\.set_mode\(\(\d+, \d+\)), flags=.*\)$', r'\1)', source, flags=re.M)
    assert 'gl_set_attribute' not in source and 'pygame.OPENGL' not in source
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    assert not {'on_frame', 'on_exit'} & {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    loop = next(node for node in tree.body if isinstance(node, ast.While) and ast.unparse(node.test) == 'running')
    tail = [node for node in tree.body if node.lineno > loop.end_lineno]
    tail_lines = ['    ' + line if line.strip() else '\n' for line in ''.join(lines[loop.end_lineno:]).strip('\n').splitlines(keepends=True)]
    res = lines[:loop.lineno - 1] + ['\n\n']
    res += function('on_frame', lines[loop.lineno:loop.end_lineno], loop.body)
    res += ['\n\n'] + function('on_exit', tail_lines, tail)
    res = ''.join(res).rstrip('\n') + '\n'
    assert '</script' not in res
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
        root = '../' * path.count('/')
        config = {'path': path, 'site': SITE_URL, 'packages': packages, 'files': files}
        page = PAGE.format(
            title=html.escape(path),
            root=root,
            path=path,
            width=size[1] if size else 1280,
            height=size[2] if size else 720,
            config=json.dumps(config),
            main=transform(source),
        )
        open(os.path.join(site, path[:-3] + '.html'), 'w').write(page)


if __name__ == '__main__':
    build(sys.argv[1])
