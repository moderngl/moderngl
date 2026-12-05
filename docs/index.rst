ModernGL
--------

ModernGL is a modern OpenGL binding for Python.
It keeps the OpenGL model, removes the boilerplate, and checks what can be checked up front.

.. code::

    pip install --pre moderngl

- Python 3.15 down to 3.11, including the free-threaded builds
- Written with WebGL2 compatibility in mind, see :ref:`requirements <requirements>`
- No dependencies, no OpenGL headers or libraries needed to build
- The window comes from your own library of choice (pygame-ce, pyglet, glfw, ...)
- :ref:`Headless <headless>` rendering with ``moderngl.loader(headless=True)``, no extra package, no display server
- Compute shaders, storage buffers, storage images and indirect drawing on OpenGL 4.3
- Newer OpenGL features (mesh shaders, GPU draw counts, queries) through small extension modules
- Porting from ModernGL 5? See :ref:`porting`.

`GitHub <https://github.com/moderngl/moderngl>`__ · `Discord <https://discord.gg/UEMtW8D>`__

Examples
========

.. raw:: html
    :file: cards.html

Every example is a plain pygame script and runs in your browser, see all of them in :doc:`examples`.

Live demo
=========

The same moderngl, built for WebAssembly, running in your browser with Pyodide and WebGL2.

.. raw:: html

    <div class="demo">
        <canvas id="demo" width="512" height="512"></canvas>
        <button id="demo-play">&#9654; Run the demo</button>
    </div>
    <script type="module">
        const play = document.getElementById('demo-play');
        await new Promise((resolve) => play.addEventListener('click', resolve, { once: true }));
        play.disabled = true;
        play.textContent = 'Loading...';
        try {
            const { loadPyodide } = await import('https://cdn.jsdelivr.net/pyodide/v314.0.3/full/pyodide.mjs');
            const pyodide = await loadPyodide();
            const wheels = (await (await fetch(new URL('wheels.txt', document.baseURI), { cache: 'no-cache' })).text()).trim().split('\n');
            const wheel = wheels.find((name) => name.startsWith('moderngl'));
            await pyodide.loadPackage(new URL(wheel, document.baseURI).href);
            pyodide.runPython(await (await fetch(new URL('demo.py', document.baseURI), { cache: 'no-cache' })).text());
            play.remove();
        } catch (error) {
            play.textContent = `The demo failed to load: ${error.message}`;
        }
    </script>

.. raw:: html

    <details class="demo-source"><summary>Source of the demo</summary>

.. literalinclude:: demo/demo.py

.. raw:: html

    </details>

Overview
========

Every object maps to one OpenGL object or one well defined piece of OpenGL state.

=============== ======================================= ===================================================
Object          OpenGL                                  Purpose
=============== ======================================= ===================================================
**Context**     the current context                     creates everything, owns the global state
**Buffer**      buffer object                           vertex, index, uniform and copy data
**Texture**     texture, renderbuffer when multisampled images, render targets, depth buffers
**Sampler**     sampler object                          a texture with filtering and wrapping
**Resources**   texture units and uniform buffer slots  a set of samplers and uniform buffers to bind
**VertexArray** vertex array object                     vertex attributes and the index buffer
**Program**     program object                          linked shaders and their uniform values
**Framebuffer** framebuffer object                      render target with clear values and a viewport
**Pipeline**    all of the above                        everything one draw call needs, in one object
=============== ======================================= ===================================================

.. _direct-rendering:

There are two ways to render. Both can be mixed freely.

**Direct rendering** binds objects one by one, then draws.
It maps to plain OpenGL, the bound objects are tracked by the context.

.. code::

    framebuffer.use()
    program.use()
    resources.use()
    program['color'] = (1.0, 0.0, 0.0, 1.0)
    vertex_array.render()

**Pipelines** own their full state and render with a single call.
Nothing from the global state leaks into a pipeline.

.. code::

    pipeline['color'] = (1.0, 0.0, 0.0, 1.0)
    pipeline.run()

Use direct rendering when the drawing is dynamic, for example a scene graph with materials.
Use pipelines for fixed passes, for example post processing, where every run must look the same.

Guide
=====

Context
~~~~~~~

The context wraps the OpenGL context that is current on the calling thread.
Create the window first, then the context.
Ask the window library for an OpenGL 3.3 core profile, forward compatible.
Without it macOS creates a legacy OpenGL 2.1 context and other drivers may create a compatibility profile.

.. code::

    pygame.display.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG, 1)
    pygame.display.set_mode((1280, 720), flags=pygame.OPENGL | pygame.DOUBLEBUF)

    ctx = moderngl.get_context()  # returns the existing one or creates it

OpenGL functions are loaded per thread, when the first context of the thread is created.
``moderngl.init(loader)`` loads them for the calling thread from a custom loader instead,
any object with a ``load_opengl_function(name) -> int`` method, for example a glcontext backend.
A loader can also return its own functions to hook or fake any OpenGL call.

Without a window, ``moderngl.loader(headless=True)`` makes a hidden OpenGL 3.3 core or newer context current on the calling thread and returns its loader, see :ref:`headless`.

.. code::

    loader = moderngl.loader(headless=True)  # EGL on Linux, WGL on Windows, CGL on macOS
    moderngl.init(loader)
    ctx = moderngl.get_context()
    ...
    ctx.release('context')
    loader.release()

``ctx.info`` holds the backend (``'gl'`` or ``'webgl'``), vendor, renderer, version, the limits in use, ``max_anisotropy`` and the optional features: ``compute`` (compute shaders, storage images and memory barriers), ``storage_buffers``, ``draw_indirect`` and ``compression``, the compressed texture families ``bc``, ``rgtc``, ``bptc``, ``etc2`` and ``astc``.
Include it when reporting bugs.

.. _headless:

Headless
~~~~~~~~

moderngl renders without a window, a display server, Xvfb or any extra Python package.
``moderngl.loader(headless=True)`` uses EGL on Linux, WGL on Windows and CGL on macOS.
On Linux it uses Mesa's surfaceless EGL platform, so it works in containers, CI, SSH sessions and sandboxes.

Linux needs the EGL library and the Mesa drivers:

.. code::

    apt install libegl1 libegl-mesa0 libgl1-mesa-dri  # Debian, Ubuntu
    pacman -S mesa                                     # Arch

Without a GPU the renderer is llvmpipe, Mesa's CPU rasterizer, with OpenGL 4.5 core, so compute shaders work too.
With a GPU the context gets the newest core version of the driver.
``ctx.info['renderer']`` and ``ctx.info['version']`` tell which one is in use.

A complete script, it renders a triangle into a texture and saves it as a png with Pillow:

.. code::

    import moderngl
    from PIL import Image

    loader = moderngl.loader(headless=True)
    moderngl.init(loader)
    ctx = moderngl.get_context()
    print(ctx.info['renderer'], ctx.info['version'])

    ctx.shaders['triangle.vert'] = '''
        #version 330 core

        vec2 positions[3] = vec2[](
            vec2(0.0, 0.8),
            vec2(-0.6, -0.8),
            vec2(0.6, -0.8)
        );

        void main() {
            gl_Position = vec4(positions[gl_VertexID], 0.0, 1.0);
        }
    '''

    ctx.shaders['triangle.frag'] = '''
        #version 330 core

        layout (location = 0) out vec4 out_color;

        void main() {
            out_color = vec4(1.0, 0.5, 0.0, 1.0);
        }
    '''

    image = ctx.texture((512, 512), 'rgba8unorm')
    framebuffer = ctx.framebuffer([image])
    framebuffer.clear_color = (0.05, 0.05, 0.05, 1.0)

    pipeline = ctx.pipeline(
        'triangle.vert',
        'triangle.frag',
        vertex_array=ctx.empty_vertex_array,
        vertices=3,
        framebuffer=framebuffer,
    )

    ctx.reset_state()
    framebuffer.clear()
    pipeline.run()

    Image.frombytes('RGBA', image.size, image.read()).transpose(Image.FLIP_TOP_BOTTOM).save('output.png')
    ctx.release('context')
    loader.release()

Rows are read bottom to top, ``transpose(Image.FLIP_TOP_BOTTOM)`` makes the image upright.

Frames
~~~~~~

.. code::

    ctx.start_frame()   # reset the state to defaults, bind and clear the screen
    ...
    ctx.present(image)  # copy the image to the screen and end the frame

``ctx.start_frame(reset=True, clear=True)`` calls ``ctx.reset_state()`` and clears the screen color to zero.
Use ``ctx.reset_state()`` alone when rendering is not frame oriented, for example headless.

``ctx.end_frame(clean=True, flush=True)`` binds framebuffer 0, unbinds the framebuffer, program and vertex array caches, disables the state, turns depth and stencil writes back on and flushes.
Swapping with an offscreen framebuffer bound shows a black window on macOS.
``ctx.present(image)`` is ``ctx.copy_texture(image, ctx.screen)`` followed by ``ctx.end_frame()``.

Shaders
~~~~~~~

Shader sources live in ``ctx.shaders``, a plain dict.
Programs and pipelines refer to them by name.
A source can include other sources with ``#include "name"``, error line numbers still point into the including source.

.. code::

    ctx.shaders['common'] = '''
        layout (std140) uniform Common {
            mat4 camera;
        };
    '''

    ctx.shaders['mesh.vert'] = '''
        #version 330 core
        #include "common"
        layout (location = 0) in vec3 in_vertex;
        void main() {
            gl_Position = camera * vec4(in_vertex, 1.0);
        }
    '''

Compiled shaders are cached by their full source after includes.
Programs sharing a shader compile it once and only link again.
Changing a source in ``ctx.shaders`` affects programs created afterwards.

Vertex attribute locations and fragment outputs are explicit in the shader with ``layout (location = N)``.

Programs and uniforms
~~~~~~~~~~~~~~~~~~~~~

Samplers, uniform blocks and uniforms are declared when the program is created.

.. code::

    program = ctx.program(
        'mesh.vert',
        'mesh.frag',
        samplers={'Texture': 0},
        uniform_buffers={'Common': 0},
        uniforms={'position': 'vec3', 'scale': 'float', 'weights': 'float[4]'},
    )

- Every sampler and uniform block used by the shader needs a unit or binding, otherwise the program fails to create.
- Uniforms are declared with their type. Uniforms not listed cannot be set.
- A declared uniform the driver optimized out is accepted, setting it does nothing.
- A declared type that does not match the shader is an error.
- Arrays are declared with their size, the driver may use fewer elements.
- Structs are not supported as uniforms, use a uniform buffer.

Uniform values are set while the program is bound and are uploaded immediately.
The values stay in the program until changed.

.. code::

    program.use()
    program['position'] = (1.0, 2.0, 3.0)
    program['weights'] = [0.1, 0.2, 0.3, 0.4]
    program['scale'] = struct.pack('f', 2.0)

Values are numbers, nested sequences of numbers or bytes of the exact size.

For debugging, bind the program and call ``ctx.debug()``, it reads the uniform values, sampler units and uniform block bindings back from OpenGL. It is slow, do not call it every frame.
Declared names that are optimized out are listed in ``inactive``.

Vertex data
~~~~~~~~~~~

``buffer.bind()`` describes the vertex layout of a buffer and returns attributes for a vertex array.

.. code::

    vertex_buffer = ctx.buffer(vertices)
    index_buffer = ctx.buffer(indices, index=True)
    instance_buffer = ctx.buffer(offsets)

    vertex_array = ctx.vertex_array(
        [
            *vertex_buffer.bind('3f 3f 2f', 0, 1, 2),
            *instance_buffer.bind('2f /i', 3),
        ],
        index_buffer,
    )

- ``'3f 3f 2f'`` lists the attribute formats, the numbers after it are the shader locations.
- ``'8x'`` skips bytes, ``'/i'`` at the end makes the attributes per instance.
- The vertex count is calculated from the buffer sizes or the index buffer, it can be overridden.
- Index buffers use 4 byte indices by default. The largest index restarts the primitive.

Shaders that generate their vertices with ``gl_VertexID`` use ``ctx.empty_vertex_array`` and pass the count explicitly.

Textures
~~~~~~~~

.. code::

    texture = ctx.texture((256, 256), 'rgba8unorm', pixels)
    depth = ctx.texture(size, 'depth24plus')
    msaa = ctx.texture(size, 'rgba8unorm', multisampled=True)
    array = ctx.texture((64, 64), 'rgba8unorm', array=8)
    cubemap = ctx.texture((512, 512), 'rgba16float', cubemap=True)
    mipmapped = ctx.texture((256, 256), 'rgba8unorm', levels=0)

- ``multisampled=True`` makes a 4 sample texture. Multisampled textures can be rendered to, cleared and resolved with ``ctx.copy_texture()`` or ``ctx.present()``, not sampled, written or read.
- ``levels=0`` allocates the full mipmap chain, ``texture.mipmaps()`` generates it.
- Rows of pixel data are aligned to 4 bytes.

.. _compressed-textures:

Compressed textures
~~~~~~~~~~~~~~~~~~~

Compressed formats cut texture memory 4 to 8 times when lossy quality is fine.
No single family works everywhere, pick one per platform from ``ctx.info``:

.. code::

    if ctx.info['compression']['bc']:
        fmt = 'bc3-rgba-unorm'
    elif ctx.info['compression']['etc2']:
        fmt = 'etc2-rgba8unorm'
    else:
        fmt = 'rgba8unorm'

    data = pixels if fmt == 'rgba8unorm' else moderngl.compress(pixels, size, fmt)
    texture = ctx.texture(size, fmt, data)

====================================== =========== =========================== =========================
Formats                                Bytes/block ``ctx.info['compression']`` Where
====================================== =========== =========================== =========================
``bc1-rgba-unorm`` ``bc3-rgba-unorm``  8 16        ``bc``                      desktop, desktop browsers
``bc4-r-unorm`` ``bc5-rg-unorm``       8 16        ``rgtc``                    desktop, desktop browsers
``bc7-rgba-unorm``                     16          ``bptc``                    desktop, desktop browsers
``etc2-rgb8unorm`` ``etc2-rgba8unorm`` 8 16        ``etc2``                    mobile, desktop GL
``eac-r11unorm`` ``eac-rg11unorm``     8 16        ``etc2``                    mobile, desktop GL
``astc-4x4-unorm`` ``astc-6x6-unorm``  16 16       ``astc``                    mobile, some desktops
====================================== =========== =========================== =========================

- Blocks are 4x4 pixels, 6x6 for ``astc-6x6-unorm``. The texture size must be a multiple of the block size.
- ``texture.write()`` writes whole levels, ``layer=`` works. The data is the raw blocks, no row alignment.
- ``texture.mipmaps()`` does not work, write every level. ``moderngl.downscale()`` and ``moderngl.compress()`` build the chain on the CPU.
- Compressed textures can only be sampled. They cannot be rendered to, read, copied or used as storage images.
- Desktop drivers may emulate ETC2, it works but saves no memory.

.. code::

    texture = ctx.texture(size, fmt, levels=0)
    for level in range(texture.levels):
        texture.write(moderngl.compress(pixels, size, fmt), level=level)
        pixels, size = moderngl.downscale(pixels, size), (max(size[0] // 2, 1), max(size[1] // 2, 1))

Samplers
~~~~~~~~

A sampler is a texture together with its sampling parameters.

.. code::

    sampler = ctx.sampler(texture, min_filter='nearest', mag_filter='nearest', wrap_x='clamp_to_edge')

Samplers are bound to texture units by resources.

Resources
~~~~~~~~~

Resources bind samplers to texture units, uniform buffers and storage buffers to binding points.

.. code::

    common = ctx.resources(uniform_buffers={0: camera_buffer})
    textures = ctx.resources(samplers={0: albedo, 1: normal})

Resources are combined explicitly.
The combined set is a copy, later changes to the parts do not affect it.

.. code::

    crate = ctx.resources(common, textures)
    wet_crate = ctx.resources(crate, samplers={1: wet_normal})

- Two sets binding the same slot is an error.
- Keyword arguments override the slots from the combined sets.

``buffer.view(offset, size)`` binds part of a buffer.
The offset must be a multiple of ``ctx.info['uniform_buffer_offset_alignment']`` for uniform buffer slots.

Any buffer except index buffers can be bound anywhere: vertex attributes, uniform and storage buffer slots, copies.
A compute shader can write vertices that are drawn afterwards.

Framebuffers
~~~~~~~~~~~~

.. code::

    framebuffer = ctx.framebuffer([color, normal, depth])
    framebuffer.clear_color = ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0, 0.0))
    framebuffer.clear_depth = 1.0
    framebuffer.clear()

- The depth or depth-stencil attachment comes last.
- Layers and mipmap levels are attached with ``texture.attachment(layer=..., level=...)``.
- ``clear_color`` takes one value per color attachment, or a single value when there is one.
- ``framebuffer.clear([0])`` clears the selected attachments only.
- ``framebuffer.viewport`` applies to direct rendering. Pipelines have their own viewport.

``ctx.screen`` is the default framebuffer.
Its size cannot be queried reliably, set it when the window is resized.

.. code::

    if event.type == pygame.VIDEORESIZE:
        ctx.screen.size = event.size

State
~~~~~

The global state is set on the context and is used by direct rendering.

.. code::

    ctx.depth_test = True
    ctx.depth_write = True
    ctx.depth_func = 'less'
    ctx.cull_face = 'back'
    ctx.blend('src_alpha', 'one_minus_src_alpha')
    ctx.stencil('equal', 1)

``ctx.blend()`` and ``ctx.stencil()`` without arguments disable them.
Stencil reference and masks are shared by the front and back faces.

Pipelines
~~~~~~~~~

A pipeline is created from shader names and owns a private program.
Uniform values set on the pipeline are stored and uploaded on every run.

.. code::

    blur_x = ctx.pipeline(
        'fullscreen.vert',
        'blur.frag',
        samplers={'Source': 0},
        uniforms={'vertical': 'bool'},
        vertex_array=ctx.empty_vertex_array,
        vertices=3,
        framebuffer=ctx.framebuffer([b]),
        resources=ctx.resources(samplers={0: ctx.sampler(a)}),
    )

    blur_x['vertical'] = False
    blur_x.run()

- Every sampler and uniform block of the shader must have a matching resource.
- The state not given is the default: no depth test, no culling, no blending, no stencil.
- The viewport defaults to the whole framebuffer.
- ``vertices``, ``instances``, ``first`` and ``viewport`` can be changed after creation.
- After a run the bound objects and state of the context match the pipeline.

``pipeline.use()`` binds everything without drawing, for drawing ranges of the vertex array with ``vertex_array.draw()``.
Other resources with the same layout can be swapped in with ``resources.use()`` between draws.

.. code::

    scene.use()
    for first, vertices, material in parts:
        material.use()
        vertex_array.draw(vertices, first)

``vertex_array.draw_indirect(buffer, count)`` draws ranges read from a buffer, a compute shader can write them.
Each command is 16 bytes ``(vertices, instances, first, base_instance)`` as uint, indexed vertex arrays take 20 bytes ``(indices, instances, first_index, base_vertex, base_instance)``.
It needs OpenGL 4.3 and is not available in WebGL2.

Compute
~~~~~~~

Compute shaders and storage buffers need OpenGL 4.3, they are not available in WebGL2.
``ctx.compute()`` creates a compute shader, it is created like a pipeline, without a vertex array and framebuffer.

.. code::

    particles = ctx.buffer(data)

    update = ctx.compute(
        'particles.comp',
        storage_buffers={'Particles': 0},
        uniforms={'time': 'float'},
        resources=ctx.resources(storage_buffers={0: particles}),
        group_count=(count // 64, 1, 1),
    )

    update['time'] = now
    update.run()
    ctx.memory_barrier()
    draw.run()

- ``group_count`` is the number of work groups, the work group size is in the shader.
- Every storage block of the shader needs a binding in ``storage_buffers`` and a matching resource.
- Writes from shaders to storage buffers are not visible to later commands until ``ctx.memory_barrier()``.
  Call it between writing and using the data, for example after a compute run and before drawing its output.

Storage images
~~~~~~~~~~~~~~

Storage images are textures read and written with ``imageLoad``, ``imageStore`` and the image atomics. They need OpenGL 4.3.

.. code::

    blur = ctx.compute(
        'blur.comp',
        storage_images={'Source': 0, 'Output': 1},
        resources=ctx.resources(storage_images={0: source, 1: output}),
        group_count=(width // 16, height // 16, 1),
    )

- They are bound read and write with the format of the texture, the shader declares the same format, for example ``layout (rgba8) uniform image2D Output``.
- A texture binds level 0 with all its layers, ``texture.storage_image(layer=None, level=0)`` picks a level or a layer, cubemap faces are layers.
- Multisampled and depth textures cannot be storage images.
- Every image uniform needs a unit in ``storage_images`` and a matching resource, writes need ``ctx.memory_barrier()`` like storage buffers.

Copies
~~~~~~

.. code::

    ctx.copy_texture(msaa, resolved)
    ctx.copy_buffer(src, dst)
    ctx.copy_buffer_to_texture(pixel_buffer, texture)
    ctx.copy_texture_to_buffer(texture, pixel_buffer)

- Copies are 1:1, to scale, flip or swizzle draw the texture with a :ref:`fullscreen pass <fullscreen-passes>`.
- Copying a multisampled texture resolves it. The offsets must match.
- Copies into a texture are bounds checked, copies into a framebuffer are clipped.
- Index buffers can only be copied to index buffers.

.. _fullscreen-passes:

Fullscreen passes
~~~~~~~~~~~~~~~~~

A pipeline that draws one triangle over the whole target and samples a texture.
It resizes, flips and swizzles in the fragment shader, where copies stay 1:1.

.. code::

    ctx.shaders['fullscreen.vert'] = '''
        #version 330 core
        vec2 vertices[3] = vec2[](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
        out vec2 v_uv;
        void main() {
            gl_Position = vec4(vertices[gl_VertexID], 0.0, 1.0);
            v_uv = vertices[gl_VertexID] * 0.5 + 0.5;
        }
    '''

    ctx.shaders['draw.frag'] = '''
        #version 330 core
        uniform sampler2D Texture;
        in vec2 v_uv;
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = texture(Texture, v_uv);
        }
    '''

    draw = ctx.pipeline(
        'fullscreen.vert',
        'draw.frag',
        samplers={'Texture': 0},
        vertex_array=ctx.empty_vertex_array,
        vertices=3,
        framebuffer=ctx.screen,
        resources=ctx.resources(samplers={0: ctx.sampler(image)}),
    )

    ctx.start_frame()
    ...
    draw.run()       # takes the place of ctx.present(image)
    ctx.end_frame()

- **Resize:** the target size decides the output size, the sampler filters. With ``ctx.screen`` as the target it scales to the window.
  Shrinking more than 2x skips texels with a single sample, average a few samples, see ``examples/downscale.py``.
- **Letterbox:** scale ``v_uv`` and write black outside of ``0..1``, see ``examples/letterboxing.py``.
- **Flip and swizzle:** ``texture(Texture, vec2(v_uv.x, 1.0 - v_uv.y)).bgra`` gives top-down BGRA rows, as most image libraries and video encoders expect, see ``examples/flip_bgra.py``.

Reads
~~~~~

``buffer.read()`` and ``texture.read()`` return the bytes right away, like ``glReadPixels``, also in the browser.
A read waits for the GPU to finish the commands before it.

.. code::

    encoder.stdin.write(image.read())

Rows are bottom-up, video encoders flip them with ``-vf vflip``.

To read without waiting, copy into a buffer and read it one frame later, by then the copy is usually done and the read rarely waits.
``examples/picking.py`` reads the object under the mouse this way.

.. code::

    data = pick_buffer.read()
    ...
    ctx.copy_texture_to_buffer(ids, pick_buffer, (1, 1), src_offset=(x, y))

Cleanup
~~~~~~~

OpenGL objects are not freed by the Python garbage collector.

.. code::

    ctx.release(texture)
    ctx.release('all')
    ctx.release('context')  # everything and the context

Every created object has to be released, also when the context is lost.
``ctx.gc()`` lists the objects not released yet, external objects and pipelines included.
``obj.released`` tells if an object was released, releasing twice does nothing.
Releasing an external object only forgets it, the OpenGL object is left to its owner.
Before that, ``ctx.gc()`` and ``glo`` can be used to delete external objects manually.
``ctx.screen`` and ``ctx.empty_vertex_array`` belong to the context and are not tracked.
Resources own no OpenGL object, they are not tracked and the Python garbage collector frees them.

Interoperability
~~~~~~~~~~~~~~~~

Objects created by other libraries can be wrapped.

.. code::

    buffer = ctx.external_buffer(glo)
    texture = ctx.external_texture(glo, size, 'rgba8unorm')
    framebuffer = ctx.external_framebuffer(glo, size)

Every object exposes its OpenGL name as ``glo``.
Rarely used features, for example color masks, are not wrapped.
Call OpenGL directly for those and restore what was changed.

Threads
~~~~~~~

moderngl supports free-threaded Python and, from Python 3.13, subinterpreters with their own GIL.
Each interpreter has its own context, and the OpenGL functions are loaded per thread, like the OpenGL context itself.
Two interpreters on two threads can render independently, as if they were two processes, even with different loaders.
A thread has at most one context, a second interpreter on the same thread gets a ``RuntimeError`` from ``get_context()``.

A context must only be used from the thread that created it.
OpenGL calls from a thread without a context stop the process with a fatal error and the Python traceback of that thread.
Other threads can prepare data, for example decode images or generate meshes, and pass the bytes over a queue.
moderngl objects can be dropped on any thread, OpenGL objects are only deleted by ``ctx.release(obj)``.

Modules
~~~~~~~

.. _requirements:

The core needs OpenGL 3.3 core.
Mesa, the Windows and Linux drivers of the last decade, macOS and WebGL2 have it.
On top of that, compute shaders, storage buffers, storage images and indirect drawing need OpenGL 4.3 or the matching ARB extensions.
They are detected from the extension list, ``ctx.info`` tells which are available.
Newer features are supported through extensions: mesh shaders, indirect draw counts from the GPU, queries, debug output and streaming.
Extensions work directly on moderngl buffers and textures, a compute shader can write a vertex buffer that moderngl draws.

An extension takes moderngl objects by their ``glo`` and sizes, and makes its own OpenGL calls.

.. code::

    address = ctx.loader.load_opengl_function('glDrawMeshTasksNV')
    source = ctx.source('particles.mesh')

``ctx.loader`` is the loader moderngl was loaded with, a custom loader passed to ``moderngl.init()`` applies to modules too.
``ctx.source()`` returns a shader from ``ctx.shaders`` with its includes expanded.

moderngl assumes the following between its calls, a module must restore what it changes from this list:

- the bound program, draw framebuffer and vertex array match ``ctx.bound_program``, ``ctx.bound_framebuffer`` and ``ctx.bound_vertex_array``
- the viewport is the one last applied by moderngl
- the read framebuffer is 0
- the pixel pack and pixel unpack buffer targets are unbound
- depth, cull face, blend and stencil are as last set through moderngl

Primitive restart is always enabled, moderngl sets the restart index before its own indexed draws.
Set it to the largest index before drawing indexed geometry outside moderngl.

Everything else is free, for example queries. The indirect buffer is bound and unbound by ``draw_indirect``.
Storage buffer and storage image bindings are set again by every ``resources.use()`` and pipeline run.
Direct state access functions avoid binding anything at all.

Coming from ModernGL 5
======================

The full list with every replacement is in :ref:`porting`.

- Shaders are stored in ``ctx.shaders`` and referenced by name.
- Uniforms, samplers and uniform blocks are declared when the program is created.
- Uniforms are set while the program is bound, there are no uniform objects.
- Vertex arrays do not reference a program. Locations come from the shader layout.
- ``enable`` and ``enable_only`` are replaced by state properties and functions.
- ``ctx.clear`` is replaced by framebuffer clear values and ``framebuffer.clear()``.
- Textures, depth textures and multisampled render targets are all created by ``ctx.texture()``.
- Compute shaders, storage buffers, storage images and indirect drawing are in the core with OpenGL 4.3.
  Mesh shaders, queries and debug output work through extensions, on the same buffers and textures. Transform feedback is not supported.

Coming from ZenGL
=================

- Images are textures, the framebuffer is an explicit object.
- ``image.blit()`` is replaced by ``ctx.copy_texture()`` and ``ctx.present()``.
- Pipelines take shader names, uniform types and a single resources object.
- The depth test is not enabled implicitly by a depth attachment.
- The viewport is set on the pipeline, it defaults to the framebuffer size.
- Direct rendering is available next to pipelines.

Reference
=========

Module
~~~~~~

.. py:function:: init(loader=None)

    Load the OpenGL functions for the calling thread.
    Without a loader ``moderngl.loader()`` is used: EGL or GLX on Linux, WGL on Windows, CGL on macOS.
    The loader is kept, the context exposes it as ``ctx.loader``.
    Any missing function fails the call and nothing is loaded.

.. py:function:: create_context() -> Context

    Deprecated, use ``get_context()``. Creates the context, fails if one already exists. Emits a ``DeprecationWarning``.

.. py:function:: get_context() -> Context

    Return the existing context or create it.

.. py:function:: loader(headless=False) -> Loader

    The platform loader: EGL or GLX on Linux, WGL on Windows, CGL on macOS. Pass it to ``moderngl.init()``.
    Without ``headless`` it takes the OpenGL context current on the calling thread, made by a window library, and keeps it.
    With ``headless=True`` it creates a hidden OpenGL 3.3 core context, makes it current and owns it.
    Headless is not available in the browser.

    Every loader remembers its context, so contexts can be switched without the window library:

    .. code::

        window = moderngl.loader()                  # the context pygame made
        offscreen = moderngl.loader(headless=True)  # now current
        window.make_current()
        offscreen.make_current()

.. py:class:: Loader

.. py:method:: Loader.load_opengl_function(name) -> int

    The address of an OpenGL function, 0 when missing.

.. py:method:: Loader.make_current()

    Make the loader's context current on the calling thread, replacing whatever is current.

.. py:method:: Loader.clear_current()

    Make no context current on the calling thread, whichever context that is.

.. py:method:: Loader.is_current() -> bool

    Whether the loader's context is current on the calling thread.

.. py:method:: Loader.release()

    For a headless loader: destroy the hidden context.
    Release the moderngl context first with ``ctx.release('context')``.
    Does nothing for other loaders, the window library owns their context, and when called again.

.. py:function:: camera(eye, target=(0, 0, 0), up=(0, 0, 1), fov=60.0, aspect=1.0, near=0.1, far=1000.0, size=1.0, clip=False) -> bytes

    A column major ``mat4`` view projection as 64 bytes, ready for a uniform buffer.
    ``fov=0.0`` makes an orthographic projection, ``size`` is its half height.
    ``clip=True`` maps depth to 0..1 instead of -1..1.

.. py:function:: compress(data, size, format) -> bytes

    Compress rgba8 pixels into the blocks of a compressed format, ready for ``ctx.texture()`` or ``texture.write()``.
    Supports ``bc1-rgba-unorm``, ``bc3-rgba-unorm``, ``bc4-r-unorm``, ``bc5-rg-unorm``, ``etc2-rgb8unorm``, ``etc2-rgba8unorm``, ``eac-r11unorm`` and ``eac-rg11unorm``.
    Single channel formats take red, two channel formats take red and green. Any size works, partial blocks repeat the edge pixels.
    A simple encoder, good enough for generated content and prototypes. Compress shipped assets offline with a dedicated tool.

.. py:function:: downscale(data, size) -> bytes

    Halve rgba8 pixels with a 2x2 box filter, the next mipmap level. The new size is ``(max(w // 2, 1), max(h // 2, 1))``.

Context
~~~~~~~

.. py:class:: Context

.. py:method:: Context.buffer(data=None, *, size=None, index=False, usage=None) -> Buffer

    Create a buffer from ``data`` or with ``size`` bytes, exclusive.
    ``index=True`` makes an index buffer, it can only be used as an index buffer. Other buffers can be used for anything else.

.. py:method:: Context.texture(size, format='rgba8unorm', data=None, *, multisampled=False, array=0, levels=1, cubemap=False) -> Texture

    Create a texture.
    ``array=N`` makes an array texture of N layers, ``cubemap=True`` takes 6 faces of data.
    ``levels=0`` allocates the full mipmap chain.
    ``multisampled=True`` makes a 4 sample render target, an OpenGL renderbuffer.

.. py:method:: Context.sampler(texture, *, min_filter=None, mag_filter=None, wrap_x='repeat', wrap_y='repeat', wrap_z='repeat', min_lod=-1000.0, max_lod=1000.0, lod_bias=0.0, compare_func=None, anisotropy=1.0) -> Sampler

    Create a sampler for a texture.
    ``min_filter`` defaults to ``linear_mipmap_linear`` for mipmapped textures and ``linear`` otherwise, ``mag_filter`` to ``linear``.
    Integer textures and depth textures without ``compare_func`` default to ``nearest`` and ``nearest_mipmap_nearest``, linear filtering makes them incomplete.
    ``compare_func`` enables depth comparison for shadow samplers.
    ``lod_bias`` is ignored in the browser, WebGL2 has no sampler LOD bias.
    ``anisotropy`` is clamped between 1.0 and ``ctx.info['max_anisotropy']``, which is 1.0 without anisotropic filtering support.

.. py:method:: Context.resources(*bases, samplers=None, uniform_buffers=None, storage_buffers=None, storage_images=None) -> Resources

    Create a set of bindings.
    ``samplers`` maps units to samplers, ``uniform_buffers`` and ``storage_buffers`` map bindings to buffers or ``buffer.view()`` tuples.
    ``storage_images`` maps units to textures or ``texture.storage_image()`` tuples.
    The bases are combined first, a slot bound twice is an error, keyword arguments override.

.. py:method:: Context.vertex_array(attributes, index_buffer=None, *, vertices=None, mode='triangles') -> VertexArray

    Create a vertex array from ``buffer.bind()`` attributes.
    ``vertices`` defaults to the count derived from the buffers or the index buffer.
    Indices are 4 byte unsigned ints. ``0xFFFFFFFF`` restarts the primitive.

.. py:method:: Context.program(vertex_shader, fragment_shader, *, samplers=None, uniform_buffers=None, storage_buffers=None, storage_images=None, uniforms=None) -> Program

    Link a program from two shader names in ``ctx.shaders``.
    ``samplers``, ``uniform_buffers``, ``storage_buffers`` and ``storage_images`` map names to units and bindings, ``uniforms`` maps names to types.

.. py:method:: Context.framebuffer(attachments) -> Framebuffer

    Create a framebuffer from textures or ``texture.attachment()`` tuples.
    Color attachments first, depth or depth-stencil last. All attachments must have the same size and all or none multisampled.

.. py:method:: Context.pipeline(vertex_shader, fragment_shader, *, samplers=None, uniform_buffers=None, storage_buffers=None, storage_images=None, uniforms=None, vertex_array, framebuffer, resources=None, vertices=None, instances=1, first=0, mode=None, viewport=None, scissor=None, polygon_offset=None, depth_test=False, depth_write=True, depth_func='less', cull_face=None, blend=None, stencil=None) -> Pipeline

    Create a pipeline with a private program and its full state.
    ``blend`` and ``stencil`` take the keyword arguments of ``ctx.blend()`` and ``ctx.stencil()`` as a dict.
    ``mode`` and ``vertices`` default to the vertex array.
    ``viewport`` and ``scissor`` ignore the framebuffer values, ``polygon_offset`` is ``(factor, units)``.

.. py:method:: Context.compute(compute_shader, *, samplers=None, uniform_buffers=None, storage_buffers=None, storage_images=None, uniforms=None, resources=None, group_count=(1, 1, 1)) -> ComputeShader

    Create a compute shader with a private program. Needs OpenGL 4.3.

.. py:method:: Context.memory_barrier()

    Make shader writes to storage buffers and storage images visible to all later commands. Needs OpenGL 4.3.

.. py:method:: Context.external_buffer(buffer, size=None, *, index=False) -> Buffer

    Wrap an existing buffer name. The size is queried when not given. Releasing it does not delete the buffer.

.. py:method:: Context.external_texture(texture, size, format='rgba8unorm', *, multisampled=False, array=0, levels=1, cubemap=False) -> Texture

    Wrap an existing texture name, a renderbuffer name when multisampled. Nothing is checked. Releasing it does not delete the texture.

.. py:method:: Context.external_framebuffer(framebuffer, size, formats=None, *, multisampled=False) -> Framebuffer

    Wrap an existing framebuffer name.
    ``formats`` lists the attachment formats, defaults to ``('rgba8unorm', 'depth24plus-stencil8')``.
    Always returns a new framebuffer, also for framebuffer 0.

.. py:method:: Context.copy_buffer(src, dst, size=None, *, src_offset=0, dst_offset=0)

    Copy bytes between buffers. Index buffers only copy to index buffers.

.. py:method:: Context.copy_texture(src, dst, size=None, *, src_offset=None, dst_offset=None)

    Copy a region of a texture to a texture or framebuffer.
    The copy is 1:1, without scaling, flipping or swizzling, for those see :ref:`fullscreen passes <fullscreen-passes>`.
    Multisampled sources are resolved, offsets must match.
    The format may differ, the kind may not: float, int and uint, color and depth.

.. py:method:: Context.copy_buffer_to_texture(src, dst, size=None, *, src_offset=0, dst_offset=None, dst_layer=0, dst_level=0)

    Upload pixels from a buffer to a texture region. Rows are aligned to 4 bytes.

.. py:method:: Context.copy_texture_to_buffer(src, dst, size=None, *, src_offset=None, dst_offset=0)

    Read pixels from a texture into a buffer on the GPU, without waiting.

.. py:method:: Context.blend(src=None, dst=None, *, equation=None, src_alpha=None, dst_alpha=None, equation_alpha=None)

    Enable blending, or disable it without arguments.
    ``equation`` defaults to ``add``, the alpha arguments default to the color ones.

.. py:method:: Context.stencil(func=None, ref=0, *, read_mask=0xFF, write_mask=0xFF, fail=None, depth_fail=None, depth_pass=None, back_func=None, back_fail=None, back_depth_fail=None, back_depth_pass=None)

    Enable the stencil test, or disable it without arguments.
    Operations default to ``keep``, the back face arguments default to the front ones.

.. py:method:: Context.start_frame(reset=True, clear=True)

    Start a frame. ``reset`` calls ``ctx.reset_state()``: depth test, culling, blending, stencil, scissor and polygon offset are off,
    ``ctx.screen`` is bound with its viewport, no program, vertex array, sampler, texture or buffer stays bound.
    ``clear`` clears the screen color to zero, a starting value rather than a background color.

.. py:method:: Context.end_frame(clean=True, flush=True)

    End a frame. ``clean`` binds framebuffer 0 and forgets the bound framebuffer, program and vertex array,
    disables depth test, culling, blending, stencil, scissor, polygon offset, primitive restart, program point size and seamless cubemaps,
    and turns depth and stencil writes back on, so a window library or an overlay finds plain OpenGL state.
    ``flush`` calls ``glFlush``. Swapping the window buffers is left to the window library.

.. py:method:: Context.present(texture)

    ``ctx.copy_texture(texture, ctx.screen)`` then ``ctx.end_frame()``.
    Copied 1:1 to the bottom left corner, without scaling. A larger texture is cut, a smaller one leaves the rest of the screen untouched.
    Multisampled textures are resolved on the way.
    To scale, letterbox or flip, draw the texture with a :ref:`fullscreen pass <fullscreen-passes>` into ``ctx.screen`` and then call ``ctx.end_frame()``.

.. py:method:: Context.reset_state()

    Restore the default state, unbind everything and bind ``ctx.screen``.
    Call after other code changed the OpenGL state.

.. py:method:: Context.release(obj)

    Delete the OpenGL object. ``'all'`` releases every tracked object and the shader cache.
    ``'shader_cache'`` deletes only the cached shaders, programs keep working.
    Releasing an object twice does nothing. Using a released object is an error, its ``glo`` is 0.
    A pipeline and its variants share one program, it is deleted when the last of them is released.
    Releasing the program directly deletes it for all of them.
    ``'context'`` releases everything and the context itself and unloads OpenGL, calls after it raise.
    The next ``moderngl.get_context()`` loads OpenGL from the current context and creates a new one, for example after recreating the window.
    The argument is required, ``None`` is an error.

.. py:method:: Context.source(name) -> str

    A shader from ``ctx.shaders`` with its includes expanded, as OpenGL receives it.

.. py:method:: Context.gc() -> list

    The objects created and not released yet.

.. py:method:: Context.debug() -> dict

    Read the current state back from OpenGL. Slow, for debugging only.
    ``program``, ``vertex_array`` and ``framebuffer`` are the bound objects, ``None`` when nothing or an unknown object is bound.
    ``viewport``, ``scissor``, ``depth_test``, ``depth_write``, ``depth_func``, ``cull_face``, ``polygon_offset``, ``blend`` and ``stencil`` are the render state.
    ``uniforms``, ``samplers``, ``uniform_buffers``, ``storage_buffers`` and ``storage_images`` are the active ones of the bound program with their values, units and bindings.
    ``inactive`` lists the declared names that are optimized out.
    ``units`` has the samplers and uniform buffer views bound to each unit and binding, a texture when it is bound without a known sampler.

.. py:attribute:: Context.shaders
    :type: dict[str, str]

    Shader sources by name, a plain dict. Programs and pipelines refer to these names, ``#include "name"`` pulls in another entry.

.. py:attribute:: Context.info
    :type: dict

    Vendor, renderer, version, GLSL version and the limits in use. Include it when reporting bugs.

.. py:attribute:: Context.screen
    :type: Framebuffer

    The default framebuffer of the window. Set its ``size`` when the window is resized, it cannot be queried.

.. py:attribute:: Context.empty_vertex_array
    :type: VertexArray

    A vertex array without attributes, for shaders building vertices from ``gl_VertexID``. Pass the vertex count explicitly.

.. py:attribute:: Context.loader
    :type: Loader

    The loader OpenGL was loaded with, the one passed to ``moderngl.init()`` or ``moderngl.loader()`` by default.
    Load extension functions with ``ctx.loader.load_opengl_function(name)``.

.. py:attribute:: Context.bound_program
    :type: Program | None

    The program bound by the last ``use()``, render or run, read only.

.. py:attribute:: Context.bound_framebuffer
    :type: Framebuffer

    The framebuffer currently bound, ``ctx.screen`` after a reset, read only.

.. py:attribute:: Context.bound_vertex_array
    :type: VertexArray | None

    The vertex array currently bound, read only.

.. py:attribute:: Context.depth_test
    :type: bool

    Depth testing for direct rendering, off by default.

.. py:attribute:: Context.depth_write
    :type: bool

    Writing to the depth buffer for direct rendering, on by default.

.. py:attribute:: Context.depth_func
    :type: str

    The depth compare func for direct rendering, ``'less'`` by default. See the compare funcs table.

.. py:attribute:: Context.cull_face
    :type: str | None

    ``'front'``, ``'back'``, ``'front_and_back'`` or ``None`` for no culling, the default. Front faces are counter clockwise.

.. py:attribute:: Context.polygon_offset
    :type: tuple[float, float] | None

    ``(factor, units)`` for direct rendering, ``None`` disables it, the default. It only offsets triangles, not lines or points.

Buffer
~~~~~~

.. py:class:: Buffer

.. py:method:: Buffer.write(data, offset=0)

    Write bytes at ``offset``, must fit in the buffer.

.. py:method:: Buffer.read(size=None, offset=0) -> bytes

    Read bytes, to the end by default.

.. py:method:: Buffer.bind(layout, *locations, offset=0) -> tuple

    Attributes for ``ctx.vertex_array()``, one per location.
    ``layout`` lists vertex formats, ``Nx`` skips N bytes, a trailing ``/i`` makes them per instance.

.. py:method:: Buffer.view(offset=0, size=None) -> tuple

    A ``(buffer, offset, size)`` range for resources.
    In uniform buffer slots the offset must be a multiple of ``ctx.info['uniform_buffer_offset_alignment']``.

.. py:method:: Buffer.use(binding, offset=0, size=None)

    Bind a range as a uniform buffer for direct rendering.

.. py:attribute:: Buffer.index
    :type: bool

    Whether it is an index buffer, fixed at creation. Index buffers can only be used as index buffers.

.. py:attribute:: Buffer.size
    :type: int

    The size in bytes, fixed at creation.

.. py:attribute:: Buffer.glo
    :type: int

    The OpenGL buffer name, for extensions and interop.

Texture
~~~~~~~

.. py:class:: Texture

.. py:method:: Texture.write(data, size=None, offset=None, layer=None, level=0)

    Write pixels to a region. ``layer=None`` writes every layer, cubemap faces are layers.
    Rows are aligned to 4 bytes. Renderbuffers and depth textures cannot be written.

.. py:method:: Texture.read(size=None, offset=None, layer=0, level=0) -> bytes

    Read pixels of a region, the whole level by default.
    Multisampled textures must be resolved with ``ctx.copy_texture()`` first.

.. py:method:: Texture.attachment(*, layer=None, level=0) -> tuple

    A single layer or level for ``ctx.framebuffer()``, cubemap faces are layers.

.. py:method:: Texture.storage_image(*, layer=None, level=0) -> tuple

    A level or layer for ``storage_images``, ``(texture, layer, level)``. No layer binds all layers, cubemap faces are layers.

.. py:method:: Texture.mipmaps()

    Generate the mipmap levels from level 0.

.. py:attribute:: Texture.size
    :type: tuple[int, int]

    ``(width, height)`` of level 0, also for arrays and cubemaps.

.. py:attribute:: Texture.format
    :type: str

    The image format name, see the image formats table.

.. py:attribute:: Texture.multisampled
    :type: bool

    Whether it has 4 samples per pixel.

.. py:attribute:: Texture.array
    :type: int

    The number of layers, ``0`` for a plain texture. Layer data is written one after the other, ``layer=`` selects one.

.. py:attribute:: Texture.cubemap
    :type: bool

    Six faces in the order ``+x -x +y -y +z -z``, ``layer=`` selects a face.

.. py:attribute:: Texture.levels
    :type: int

    The number of mipmap levels allocated.

.. py:attribute:: Texture.glo
    :type: int

    The OpenGL texture name, a renderbuffer name when multisampled.

Sampler
~~~~~~~

.. py:class:: Sampler

.. py:method:: Sampler.use(unit)

    Bind the texture and the sampler to a unit for direct rendering.

.. py:attribute:: Sampler.texture
    :type: Texture

    The texture this sampler reads.

.. py:attribute:: Sampler.glo
    :type: int

    The OpenGL sampler name.

Resources
~~~~~~~~~

.. py:class:: Resources

.. py:method:: Resources.use()

    Bind every sampler, uniform buffer and storage buffer of the set.

.. py:attribute:: Resources.samplers
    :type: dict[int, Sampler]

    Texture unit to sampler, a copy.

.. py:attribute:: Resources.uniform_buffers
    :type: dict[int, tuple]

    Binding to ``(buffer, offset, size)``, a copy.

.. py:attribute:: Resources.storage_buffers
    :type: dict[int, tuple]

    Binding to ``(buffer, offset, size)``, a copy.

.. py:attribute:: Resources.storage_images
    :type: dict[int, tuple]

    Unit to ``(texture, layer, level)``, a copy.

VertexArray
~~~~~~~~~~~

.. py:class:: VertexArray

.. py:method:: VertexArray.use()

    Bind the vertex array for ``draw()``.

.. py:method:: VertexArray.render(*, mode=None, vertices=None, instances=1, first=0)

    Bind and draw with the bound program and framebuffer.
    ``mode`` and ``vertices`` default to the vertex array.

.. py:method:: VertexArray.draw(vertices, first=0, *, instances=1, mode=None)

    Draw an explicit range, the vertex array must be bound.

.. py:method:: VertexArray.draw_indirect(buffer, count=1, offset=0, *, mode=None)

    Draw ``count`` ranges from the commands in ``buffer`` at ``offset``, the vertex array must be bound. Needs OpenGL 4.3.

.. py:attribute:: VertexArray.attributes
    :type: tuple

    The attributes from ``buffer.bind()`` as ``(buffer, location, format, offset, stride, divisor)`` tuples.

.. py:attribute:: VertexArray.index_buffer
    :type: Buffer | None

    The index buffer, ``None`` for non indexed drawing.

.. py:attribute:: VertexArray.vertices
    :type: int

    The default vertex count, writable.

.. py:attribute:: VertexArray.mode
    :type: str

    The default primitive mode, writable. See the modes table.

.. py:attribute:: VertexArray.glo
    :type: int

    The OpenGL vertex array name.

Program
~~~~~~~

.. py:class:: Program

    ``program[name] = value`` sets a declared uniform, the program must be bound.

.. py:method:: Program.use()

    Bind the program.

.. py:attribute:: Program.glo
    :type: int

    The OpenGL program name.

Framebuffer
~~~~~~~~~~~

.. py:class:: Framebuffer

.. py:method:: Framebuffer.use()

    Bind the framebuffer and apply its viewport.

.. py:method:: Framebuffer.clear(attachments=None)

    Clear with the clear values. ``attachments`` selects attachments by index, ``-1`` is the last one.
    Ignores ``ctx.depth_write`` and the stencil write mask.

.. py:attribute:: Framebuffer.attachments
    :type: tuple

    The attachments as ``(texture, layer, level)`` tuples, depth last.

.. py:attribute:: Framebuffer.size
    :type: tuple[int, int]

    The size shared by all attachments. Writable for ``ctx.screen`` and external framebuffers only, resets the viewport.

.. py:attribute:: Framebuffer.multisampled
    :type: bool

    Whether the attachments are multisampled, shared by all attachments.

.. py:attribute:: Framebuffer.viewport
    :type: tuple[int, int, int, int]

    ``(x, y, width, height)`` for direct rendering, the whole framebuffer by default.

.. py:attribute:: Framebuffer.scissor
    :type: tuple[int, int, int, int] | None

    ``(x, y, width, height)`` for direct rendering, applied by ``use()``. ``None`` disables it, the default. Clears and copies ignore it.

.. py:attribute:: Framebuffer.clear_color
    :type: tuple

    One value per color attachment as a tuple, or a single value when there is one attachment. A value has as many components as the format: a number for ``r`` formats, a tuple otherwise. Float and normalized formats take floats, int and uint formats take ints. Defaults to zeros. ``None`` without color attachments, setting it then raises.

.. py:attribute:: Framebuffer.clear_depth
    :type: float

    The depth clear value, ``1.0`` by default.

.. py:attribute:: Framebuffer.clear_stencil
    :type: int

    The stencil clear value, ``0`` by default.

.. py:attribute:: Framebuffer.glo
    :type: int

    The OpenGL framebuffer name, ``0`` for ``ctx.screen``.

Pipeline
~~~~~~~~

.. py:class:: Pipeline

    ``pipeline[name] = value`` stores a uniform value, uploaded on every run.

.. py:method:: Pipeline.run()

    Bind everything, apply the state, draw. The framebuffer viewport is restored afterwards.

.. py:method:: Pipeline.use()

    Bind everything and apply the state without drawing, for ``vertex_array.draw()``.

.. py:method:: Pipeline.variant(*, vertex_array, framebuffer, resources, vertices=None, instances=None, first=None, mode=None, viewport=None, scissor=None) -> Pipeline

    A new pipeline with the same program and state, drawing a different vertex array into a different framebuffer with different resources.
    Nothing is linked, only the resources are checked against the program.
    The framebuffer must have the same formats and multisampling, the vertex array the same locations, formats, strides and divisors.
    ``vertices`` defaults to the vertex array, or to the pipeline's when the vertex array has none.
    ``mode``, ``instances``, ``first``, ``viewport``, ``scissor`` and the state are copied.
    ``resources=None`` means no resources. Uniform values start at zero.

.. py:attribute:: Pipeline.program
    :type: Program

    The program of the pipeline, shared with its variants, deleted when the last of them is released.

.. py:attribute:: Pipeline.vertex_array
    :type: VertexArray

    The vertex array drawn.

.. py:attribute:: Pipeline.framebuffer
    :type: Framebuffer

    The framebuffer rendered to.

.. py:attribute:: Pipeline.resources
    :type: Resources

    The samplers, uniform buffers and storage buffers bound on every run.

.. py:attribute:: Pipeline.vertices
    :type: int

    The vertex count, writable.

.. py:attribute:: Pipeline.instances
    :type: int

    The instance count, writable.

.. py:attribute:: Pipeline.first
    :type: int

    The first vertex or index, writable.

.. py:attribute:: Pipeline.viewport
    :type: tuple[int, int, int, int] | None

    The viewport, writable. ``None`` uses the whole framebuffer.

.. py:attribute:: Pipeline.scissor
    :type: tuple[int, int, int, int] | None

    The scissor, writable. ``None`` disables it, the framebuffer scissor is ignored.

ComputeShader
~~~~~~~~~~~~~

.. py:class:: ComputeShader

    ``compute_shader[name] = value`` stores a uniform value, uploaded on every run.

.. py:method:: ComputeShader.run()

    Bind the program and resources, dispatch ``group_count`` work groups.

.. py:method:: ComputeShader.use()

    Bind the program and resources without dispatching.

.. py:method:: ComputeShader.variant(*, resources) -> ComputeShader

    A new compute shader with the same program and different resources, ``group_count`` is copied.
    ``resources=None`` means no resources. Uniform values start at zero.

.. py:attribute:: ComputeShader.program
    :type: Program

    The program, shared with its variants, deleted when the last of them is released.

.. py:attribute:: ComputeShader.resources
    :type: Resources

    The samplers, uniform buffers, storage buffers and storage images bound on every run.

.. py:attribute:: ComputeShader.group_count
    :type: tuple[int, int, int]

    The work group count, writable.

Tables
======

Image formats
~~~~~~~~~~~~~

==================== ========== ===== =============
Format               Components Bytes Sampled as
==================== ========== ===== =============
r8unorm              1          1     float
rg8unorm             2          2     float
rgba8unorm           4          4     float
r8snorm              1          1     float
rg8snorm             2          2     float
rgba8snorm           4          4     float
r8uint               1          1     uint
rg8uint              2          2     uint
rgba8uint            4          4     uint
r16uint              1          2     uint
rg16uint             2          4     uint
rgba16uint           4          8     uint
r32uint              1          4     uint
rg32uint             2          8     uint
rgba32uint           4          16    uint
r8sint               1          1     int
rg8sint              2          2     int
rgba8sint            4          4     int
r16sint              1          2     int
rg16sint             2          4     int
rgba16sint           4          8     int
r32sint              1          4     int
rg32sint             2          8     int
rgba32sint           4          16    int
r16float             1          2     float
rg16float            2          4     float
rgba16float          4          8     float
r32float             1          4     float
rg32float            2          8     float
rgba32float          4          16    float
rgb10a2unorm         4          4     float
depth16unorm         1          2     depth
depth24plus          1          4     depth
depth24plus-stencil8 2          4     depth-stencil
depth32float         1          4     depth
==================== ========== ===== =============

Compressed formats are sampled as float, see :ref:`compressed-textures`.

Vertex formats
~~~~~~~~~~~~~~

===== ========== =====
Bind  Format     Bytes
===== ========== =====
2u1   uint8x2    2
4u1   uint8x4    4
2i1   sint8x2    2
4i1   sint8x4    4
2nu1  unorm8x2   2
4nu1  unorm8x4   4
2ni1  snorm8x2   2
4ni1  snorm8x4   4
2u2   uint16x2   4
4u2   uint16x4   8
2i2   sint16x2   4
4i2   sint16x4   8
2nu2  unorm16x2  4
4nu2  unorm16x4  8
2ni2  snorm16x2  4
4ni2  snorm16x4  8
2h    float16x2  4
4h    float16x4  8
1f    float32    4
2f    float32x2  8
3f    float32x3  12
4f    float32x4  16
1u    uint32     4
2u    uint32x2   8
3u    uint32x3   12
4u    uint32x4   16
1i    sint32     4
2i    sint32x2   8
3i    sint32x3   12
4i    sint32x4   16
===== ========== =====

Uniform types
~~~~~~~~~~~~~

``float`` ``vec2`` ``vec3`` ``vec4``
``int`` ``ivec2`` ``ivec3`` ``ivec4``
``uint`` ``uvec2`` ``uvec3`` ``uvec4``
``bool`` ``bvec2`` ``bvec3`` ``bvec4``
``mat2`` ``mat2x3`` ``mat2x4`` ``mat3x2`` ``mat3`` ``mat3x4`` ``mat4x2`` ``mat4x3`` ``mat4``

Arrays add the size, for example ``float[4]``.

Names
~~~~~

========================= ============================================================================
Kind                      Values
========================= ============================================================================
buffer usages             stream_draw stream_read stream_copy static_draw static_read static_copy
                          dynamic_draw dynamic_read dynamic_copy
modes                     points lines line_loop line_strip triangles triangle_strip triangle_fan
compare funcs             never less equal lequal greater notequal gequal always
stencil ops               keep zero replace incr incr_wrap decr decr_wrap invert
cull faces                front back front_and_back
blend factors             zero one src_color one_minus_src_color dst_color one_minus_dst_color
                          src_alpha one_minus_src_alpha dst_alpha one_minus_dst_alpha
                          constant_color one_minus_constant_color constant_alpha
                          one_minus_constant_alpha src_alpha_saturate
blend equations           add subtract reverse_subtract min max
filters                   nearest linear nearest_mipmap_nearest linear_mipmap_nearest
                          nearest_mipmap_linear linear_mipmap_linear
wraps                     repeat clamp_to_edge mirrored_repeat
========================= ============================================================================

Limits and WebGL notes
======================

- Up to 16 texture units and 8 uniform buffer bindings are used, lower if the driver supports fewer.
- Multisampling is always 4 samples.
- Up to 8 color attachments.
- Index buffers cannot be used as other buffers, other buffers cannot be used as index buffers.
- Multisampled copies need matching offsets and sizes.
- Stencil reference and masks are shared by front and back faces.
- Shaders use ``#version 330 core``.

WebGL
~~~~~

Built for WebAssembly, for example with ``pyodide build``, the OpenGL calls go to WebGL2 through a small JavaScript glue.
The glue source is ``moderngl._extern_gl``, it is linked once before creating the context, as in the live demo.

- ``#version 330 core`` is rewritten to ``#version 300 es`` with highp default precisions.
- The primitive restart index is always the largest index, as in desktop moderngl.
- The glue enables ``EXT_color_buffer_float`` and ``EXT_float_blend`` when available, float formats are renderable then.
- snorm formats are not renderable.
- Reading pixels is limited, ``rgba8unorm``, ``rgba32uint``, ``rgba32sint`` and ``rgba32float`` work.
- ``moderngl.init()`` does nothing. External objects take names created by the glue.

.. _porting:

Porting notes
=============

Every change since ModernGL 5 in one plain text, to keep next to the code while porting or to hand to any tool that helps with it.
Copy it with the button in the corner, it adds the address of this page, and paste it together with the code to port.

.. container:: porting

    .. literalinclude:: porting.txt
        :language: text

.. raw:: html

    <script>
        for (const block of document.querySelectorAll('.porting')) {
            const copy = document.createElement('button');
            copy.className = 'porting-copy';
            copy.textContent = 'Copy';
            copy.addEventListener('click', async () => {
                await navigator.clipboard.writeText(`${block.querySelector('pre').innerText}\nDocumentation: ${location.href.split('#')[0]}\n`);
                copy.textContent = 'Copied';
            });
            const more = document.createElement('button');
            more.className = 'porting-more';
            more.textContent = 'See more';
            more.addEventListener('click', () => {
                block.classList.add('open');
                more.remove();
            });
            block.append(copy, more);
        }
    </script>
