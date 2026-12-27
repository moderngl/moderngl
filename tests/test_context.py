import ctypes
import struct
import subprocess
import sys

import moderngl
import numpy as np
import pytest


FULLSCREEN_VERT = '''
    #version 330 core
    vec2 positions[3] = vec2[](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
    void main() {
        gl_Position = vec4(positions[gl_VertexID], 0.0, 1.0);
    }
'''

COLOR_FRAG = '''
    #version 330 core
    uniform vec4 color;
    layout (location = 0) out vec4 out_color;
    void main() {
        out_color = color;
    }
'''

DEPTH_VERT = '''
    #version 330 core
    uniform float depth;
    vec2 positions[3] = vec2[](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
    void main() {
        gl_Position = vec4(positions[gl_VertexID], depth, 1.0);
    }
'''

POINTS_VERT = '''
    #version 330 core
    layout (location = 0) in vec2 in_vertex;
    void main() {
        gl_Position = vec4(in_vertex, 0.0, 1.0);
    }
'''

WHITE_FRAG = '''
    #version 330 core
    layout (location = 0) out vec4 out_color;
    void main() {
        out_color = vec4(1.0);
    }
'''

LEFT = [-1, -1, 0, -1, -1, 1, -1, 1, 0, -1, 0, 1]
RIGHT = [0, -1, 1, -1, 0, 1, 0, 1, 1, -1, 1, 1]

RED = b'\xff\x00\x00\xff'
GREEN = b'\x00\xff\x00\xff'
BLUE = b'\x00\x00\xff\xff'

GL_FUNCTIONS = {
    'glIsBuffer': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsTexture': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsRenderbuffer': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsFramebuffer': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsVertexArray': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsProgram': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsSampler': (ctypes.c_ubyte, ctypes.c_uint),
    'glIsEnabled': (ctypes.c_ubyte, ctypes.c_uint),
    'glActiveTexture': (None, ctypes.c_uint),
    'glGetIntegerv': (None, ctypes.c_uint, ctypes.c_void_p),
    'glGetIntegeri_v': (None, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p),
}


class GL:
    def __init__(self, loader):
        for name, (restype, *argtypes) in GL_FUNCTIONS.items():
            setattr(self, name, ctypes.CFUNCTYPE(restype, *argtypes)(loader.load_opengl_function(name)))


def assert_pixels(actual, expected, atol=1):
    np.testing.assert_allclose(np.array(bytearray(actual)), np.array(bytearray(expected)), rtol=0, atol=atol)


SHADERS = {
    'fullscreen.vert': FULLSCREEN_VERT,
    'color.frag': COLOR_FRAG,
    'depth.vert': DEPTH_VERT,
    'points.vert': POINTS_VERT,
    'white.frag': WHITE_FRAG,
}


@pytest.fixture(scope='session')
def headless():
    headless = moderngl.loader(headless=True)
    moderngl.init(headless)
    yield headless
    moderngl.get_context().release('context')
    headless.release()


@pytest.fixture(scope='session')
def gl(headless):
    return GL(headless)


@pytest.fixture
def ctx(headless):
    ctx = moderngl.get_context()
    ctx.shaders.update(SHADERS)
    before = {id(obj) for obj in ctx.gc()}
    yield ctx
    for obj in ctx.gc():
        if id(obj) not in before:
            ctx.release(obj)
    ctx.screen.scissor = None
    ctx.reset_state()


def run_script(script):
    res = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True)
    assert res.stdout.strip() == 'ok', res.stderr


def render_color(ctx, fbo, color, depth=0.0):
    program = ctx.program('depth.vert', 'color.frag', uniforms={'color': 'vec4', 'depth': 'float'})
    fbo.use()
    program.use()
    program['color'] = color
    program['depth'] = depth
    ctx.empty_vertex_array.render(vertices=3)
    ctx.release(program)


def needs_compute(ctx):
    if not ctx.info['compute'] or not ctx.info['storage_buffers']:
        pytest.skip('compute shaders and storage buffers need OpenGL 4.3')


def test_info(ctx, headless):
    assert isinstance(headless, moderngl.Loader) and ctx.loader is headless
    assert ctx.info['backend'] == 'gl'
    assert isinstance(ctx.info['version'], str)
    assert 1 <= ctx.info['max_samplers'] <= 16
    assert moderngl.get_context() is ctx
    with pytest.warns(DeprecationWarning), pytest.raises(RuntimeError):
        moderngl.create_context()


def test_render(ctx):
    program = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4', 'unused': 'float'})
    color = ctx.texture((4, 4), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    with pytest.raises(RuntimeError, match='program.use'):
        program['color'] = (1.0, 0.0, 0.0, 1.0)
    fbo.clear()
    fbo.use()
    program.use()
    program['color'] = (1.0, 0.0, 0.0, 1.0)
    program['unused'] = 1.0
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED * 16)
    program['color'] = (0.0, 0.0, 1.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), BLUE * 16)
    with pytest.raises(KeyError):
        program['missing'] = 1.0


def test_render_vertex_array(ctx):
    ctx.shaders['vertex_array.vert'] = '''
            #version 330 core
            layout (location = 0) in vec2 in_vertex;
            layout (location = 1) in vec4 in_color;
            layout (location = 2) in vec2 in_offset;
            out vec4 v_color;
            void main() {
                gl_Position = vec4(in_vertex + in_offset, 0.0, 1.0);
                v_color = in_color;
            }
    '''
    ctx.shaders['vertex_array.frag'] = '''
            #version 330 core
            in vec4 v_color;
            layout (location = 0) out vec4 out_color;
            void main() {
                out_color = v_color;
            }
    '''
    program = ctx.program('vertex_array.vert', 'vertex_array.frag')
    vertices = ctx.buffer(struct.pack('8f16B', 0, 0, 1, 0, 0, 1, 1, 1, *[255, 0, 255, 255] * 4))
    offsets = ctx.buffer(struct.pack('4f', -1.0, -1.0, -1.0, 0.0))
    index = ctx.buffer(struct.pack('6I', 0, 1, 2, 2, 1, 3), index=True)
    attributes = [*vertices.bind('2f', 0), *vertices.bind('4nu1', 1, offset=32), *offsets.bind('2f /i', 2)]
    vao = ctx.vertex_array(attributes, index_buffer=index)
    color = ctx.texture((4, 4), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.clear()
    assert vao.vertices == 6
    fbo.use()
    program.use()
    vao.render(instances=2)
    pixels = color.read()
    assert_pixels(pixels[:8], b'\xff\x00\xff\xff' * 2)
    assert_pixels(pixels[8:16], bytes(8))
    assert_pixels(pixels[32:40], b'\xff\x00\xff\xff' * 2)
    fbo.clear()
    vao.render(vertices=3, first=3)
    assert_pixels(color.read(size=(1, 1), offset=(1, 1)), b'\xff\x00\xff\xff')


def test_draw(ctx):
    vbo = ctx.buffer(struct.pack('24f', *LEFT, *RIGHT))
    vao = ctx.vertex_array(vbo.bind('2f', 0))
    color = ctx.texture((2, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    pipeline = ctx.pipeline('points.vert', 'color.frag', uniforms={'color': 'vec4'}, vertex_array=vao, framebuffer=fbo)
    fbo.clear()
    ctx.reset_state()
    fbo.use()
    pipeline.program.use()
    with pytest.raises(RuntimeError, match='vertex_array.use'):
        vao.draw(6)
    pipeline['color'] = (1.0, 0.0, 0.0, 1.0)
    pipeline.use()
    assert (ctx.bound_program, ctx.bound_vertex_array, ctx.bound_framebuffer) == (pipeline.program, vao, fbo)
    vao.draw(6)
    pipeline['color'] = (0.0, 0.0, 1.0, 1.0)
    pipeline.use()
    vao.draw(6, 6)
    assert_pixels(color.read(), RED + BLUE)


def test_draw_indirect(ctx):
    if not ctx.info['draw_indirect']:
        pytest.skip('draw_indirect needs OpenGL 4.3')
    vbo = ctx.buffer(struct.pack('24f', *LEFT, *RIGHT))
    color = ctx.texture((2, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    vao = ctx.vertex_array(vbo.bind('2f', 0))
    pipeline = ctx.pipeline('points.vert', 'color.frag', uniforms={'color': 'vec4'}, vertex_array=vao, framebuffer=fbo)
    pipeline['color'] = (1.0, 0.0, 0.0, 1.0)
    commands = ctx.buffer(struct.pack('8I', 0, 1, 0, 0, 6, 1, 6, 0))
    fbo.clear()
    pipeline.use()
    vao.draw_indirect(commands, offset=16)
    assert_pixels(color.read(), bytes(4) + RED)
    fbo.clear()
    commands.write(struct.pack('8I', 6, 1, 0, 0, 6, 1, 6, 0))
    vao.draw_indirect(commands, 2)
    assert_pixels(color.read(), RED * 2)
    ibo = ctx.buffer(struct.pack('6I', 0, 1, 2, 3, 4, 5), index=True)
    indexed = ctx.vertex_array(vbo.bind('2f', 0), ibo)
    fbo.clear()
    indexed.use()
    indexed.draw_indirect(ctx.buffer(struct.pack('5I', 6, 1, 0, 6, 0)))
    assert_pixels(color.read(), bytes(4) + RED)


def test_primitive_restart(ctx):
    data = bytearray(65536 * 8)
    data[:64] = struct.pack('16f', -1, -1, -0.5, -1, -1, 1, -0.5, 1, 0.5, -1, 1, -1, 0.5, 1, 1, 1)
    data[-8:] = struct.pack('2f', 0.25, -1.0)
    vertices = ctx.buffer(data)
    color = ctx.texture((4, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    program = ctx.program('points.vert', 'color.frag', uniforms={'color': 'vec4'})
    index = ctx.buffer(struct.pack('9I', 0, 1, 2, 3, 0xFFFFFFFF, 4, 5, 6, 7), index=True)
    vao = ctx.vertex_array(vertices.bind('2f', 0), index, mode='triangle_strip')
    fbo.clear()
    fbo.use()
    program.use()
    program['color'] = (1.0, 1.0, 1.0, 1.0)
    vao.render()
    assert_pixels(color.read(), b'\xff' * 4 + bytes(8) + b'\xff' * 4)


def test_program_uniform_types(ctx):
    ctx.shaders['types.frag'] = '''
            #version 330 core
            uniform float scale;
            uniform int count;
            uniform uint mask;
            uniform bool flag;
            uniform mat2 rotation;
            uniform float seeds[4];
            layout (location = 0) out vec4 out_color;
            void main() {
                float value = scale + float(count) + float(mask) + rotation[0][0] + seeds[0] + seeds[1] + seeds[2] + seeds[3];
                out_color = flag ? vec4(value / 255.0) : vec4(0.0);
            }
    '''
    uniforms = {'scale': 'float', 'count': 'int', 'mask': 'uint', 'flag': 'bool', 'rotation': 'mat2', 'seeds': 'float[4]'}
    program = ctx.program('fullscreen.vert', 'types.frag', uniforms=uniforms)
    color = ctx.texture((1, 1), 'r8unorm')
    fbo = ctx.framebuffer([color])
    fbo.use()
    program.use()
    program['scale'] = 2
    program['count'] = struct.pack('i', 3)
    program['mask'] = 4
    program['flag'] = True
    program['rotation'] = ((5.0, 0.0), (0.0, 1.0))
    program['seeds'] = [10.0, 20.0, 30.0, 40.0]
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read()[:1], [114])
    with pytest.raises(TypeError):
        program['count'] = 1.5
    with pytest.raises(ValueError):
        program['seeds'] = [1.0, 2.0]


def test_debug_uniforms(ctx):
    ctx.shaders['read.frag'] = '''
            #version 330 core
            uniform int count;
            uniform bvec2 flags;
            uniform mat2x3 shear;
            uniform float seeds[4];
            layout (location = 0) out vec4 out_color;
            void main() {
                out_color = vec4(float(count) + shear[1][2] + seeds[1], flags.y ? 1.0 : 0.0, 0.0, 1.0);
            }
    '''
    uniforms = {'count': 'int', 'flags': 'bvec2', 'shear': 'mat2x3', 'seeds': 'float[4]', 'unused': 'vec2', 'more': 'float[2]'}
    program = ctx.program('fullscreen.vert', 'read.frag', uniforms=uniforms)
    program.use()
    program['count'] = -3
    program['flags'] = (False, True)
    program['shear'] = ((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))
    program['seeds'] = [0.0, 1.0, 0.0, 0.0]
    debug = ctx.debug()
    values = debug['uniforms']
    assert debug['program'] is program
    assert values['count'] == -3
    assert values['flags'] == (False, True)
    assert values['shear'] == ((1.0, 2.0, 3.0), (4.0, 5.0, 6.0))
    assert values['seeds'][:2] == [0.0, 1.0]
    assert 'unused' not in values and 'more' not in values
    assert sorted(debug['inactive']) == ['more', 'unused']
    program['shear'] = values['shear']


def test_program_layout(ctx):
    ctx.shaders['layout.vert'] = '''
        #version 330 core
        layout (std140) uniform Common {
            vec4 tint;
        };
        void main() {
            gl_Position = tint;
        }
    '''
    ctx.shaders['layout.frag'] = '''
        #version 330 core
        uniform sampler2D Texture;
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = texture(Texture, vec2(0.0));
        }
    '''
    with pytest.raises(ValueError, match='Texture'):
        ctx.program('layout.vert', 'layout.frag', uniform_buffers={'Common': 0})
    with pytest.raises(ValueError, match='Common'):
        ctx.program('layout.vert', 'layout.frag', samplers={'Texture': 0})
    program = ctx.program('layout.vert', 'layout.frag', samplers={'Texture': 15, 'Unused': 3}, uniform_buffers={'Common': 7, 'Missing': 1})
    program.use()
    debug = ctx.debug()
    assert debug['uniforms'] == {}
    assert debug['samplers'] == {'Texture': 15}
    assert debug['uniform_buffers'] == {'Common': 7}
    assert sorted(debug['inactive']) == ['Missing', 'Unused']
    ctx.shaders['sampler_array.frag'] = '''
        #version 330 core
        uniform sampler2D Textures[2];
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = texture(Textures[0], vec2(0.0)) + texture(Textures[1], vec2(0.0));
        }
    '''
    program = ctx.program('fullscreen.vert', 'sampler_array.frag', samplers={'Textures[0]': 2, 'Textures[1]': 5, 'Textures[2]': 6})
    program.use()
    assert ctx.debug()['samplers'] == {'Textures[0]': 2, 'Textures[1]': 5}
    assert ctx.debug()['inactive'] == ['Textures[2]']
    red = ctx.texture((1, 1), 'rgba8unorm', RED)
    blue = ctx.texture((1, 1), 'rgba8unorm', BLUE)
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    ctx.sampler(red).use(2)
    ctx.sampler(blue).use(5)
    fbo.use()
    program.use()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), bytes([255, 0, 255, 255]))


def test_program_errors(ctx):
    ctx.shaders['broken.glsl'] = '#version 330 core\nvoid main() { x; }'
    with pytest.raises(ValueError, match='Vertex Shader Error in "broken.glsl"'):
        ctx.program('broken.glsl', 'color.frag')
    with pytest.raises(ValueError, match='Fragment Shader Error in "broken.glsl"'):
        ctx.program('fullscreen.vert', 'broken.glsl')
    with pytest.raises(KeyError, match='missing.frag'):
        ctx.program('fullscreen.vert', 'missing.frag')
    with pytest.raises(ValueError, match='different type'):
        ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec3'})
    ctx.shaders['link.vert'] = '#version 330 core\nout vec4 v;\nvoid main() { gl_Position = vec4(0.0); v = vec4(0.0); }\n'
    ctx.shaders['link.frag'] = '#version 330 core\nin vec3 v;\nlayout (location = 0) out vec4 c;\nvoid main() { c = vec4(v, 1.0); }\n'
    with pytest.raises(ValueError, match='Linker Error'):
        ctx.program('link.vert', 'link.frag')


def test_shaders_include(ctx):
    ctx.shaders['common/color.glsl'] = '''
        uniform vec4 color;
        vec4 get_color() {
            return color;
        }
    '''
    ctx.shaders['include.frag'] = '''
        #version 330 core
        #include "common/color.glsl"
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = get_color();
        }
    '''
    program = ctx.program('fullscreen.vert', 'include.frag', uniforms={'color': 'vec4'})
    color = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.use()
    program.use()
    program['color'] = (0.0, 1.0, 0.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), GREEN * 4)
    ctx.shaders['source/common'] = 'float a;\n'
    ctx.shaders['source/main'] = '#version 330 core\n#include "source/common"\nvoid main() {}\n'
    assert ctx.source('source/main') == '#version 330 core\nfloat a;\n\n#line 3\nvoid main() {}\n'
    ctx.shaders['loop.glsl'] = '#include "loop.glsl"\n'
    ctx.shaders['loop.frag'] = '#version 330 core\n#include "loop.glsl"\nvoid main() {}\n'
    with pytest.raises(ValueError, match='include chain'):
        ctx.program('fullscreen.vert', 'loop.frag')
    ctx.shaders['missing_include.frag'] = '#version 330 core\n#include "nope.glsl"\nvoid main() {}\n'
    with pytest.raises(KeyError, match='nope.glsl'):
        ctx.program('fullscreen.vert', 'missing_include.frag')


@pytest.mark.parametrize('opening', ['/*', '#include "before_comment.glsl" /*'])
def test_shader_include_comments(ctx, opening):
    ctx.shaders['commented.frag'] = '''
        #version 330 core
        // This is not a block opener: /*
        COMMENT_OPEN A still-disabled include:
        #include "missing.glsl"
        */
        /* A single-line block comment. */ // /*
        #include "comment_color.glsl"
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = get_color();
        }
    '''
    ctx.shaders['commented.frag'] = ctx.shaders['commented.frag'].replace('COMMENT_OPEN', opening)
    ctx.shaders['before_comment.glsl'] = 'float helper() { return 1.0; }\n'
    ctx.shaders['comment_color.glsl'] = 'vec4 get_color() { return vec4(1.0, 0.0, 0.0, 1.0); }\n'
    source = ctx.source('commented.frag')
    assert '#include "missing.glsl"' in source
    assert '#include "comment_color.glsl"' not in source
    assert '#include "before_comment.glsl"' not in source
    if opening.startswith('#include'):
        assert '\n#line 4\n /* A still-disabled include:' in source
    program = ctx.program('fullscreen.vert', 'commented.frag')
    color = ctx.texture((1, 1), 'rgba8unorm')
    ctx.framebuffer([color]).use()
    program.use()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED)


def test_shader_cache(ctx):
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    first = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    ctx.release(first)
    second = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    fbo.use()
    second.use()
    second['color'] = (0.0, 1.0, 0.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), GREEN)
    ctx.release('shader_cache')
    second['color'] = (1.0, 0.0, 0.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED)
    ctx.shaders['color.frag'] = COLOR_FRAG.replace('out_color = color;', 'out_color = color.bgra;')
    third = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    third.use()
    third['color'] = (1.0, 0.0, 0.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), BLUE)


def test_read_write(ctx):
    buffer = ctx.buffer(b'abcdefgh')
    assert buffer.size == 8 and not buffer.index
    buffer.write(b'XY', offset=2)
    assert buffer.read() == b'abXYefgh'
    assert buffer.read(3, 1) == b'bXY'
    assert buffer.read(size=0) == b''
    index = ctx.buffer(b'abcd', index=True, usage='stream_draw')
    index.write(b'xy', offset=1)
    assert index.index and index.read() == b'axyd'
    data = bytes(range(64))
    texture = ctx.texture((4, 4), 'rgba8unorm', data)
    assert (texture.size, texture.format, texture.multisampled) == ((4, 4), 'rgba8unorm', False)
    assert texture.read() == data
    assert texture.read(size=(2, 1), offset=(1, 2)) == data[36:44]
    texture.write(bytes(16), size=(2, 2), offset=(1, 1))
    assert texture.read(size=(2, 2), offset=(1, 1)) == bytes(16)
    assert texture.read(size=(1, 1)) == data[:4]
    padded = b'abc\x00def\x00ghi\x00'
    assert ctx.texture((3, 3), 'r8unorm', padded).read() == padded
    array = ctx.texture((4, 4), 'rgba8unorm', bytes(64) + data, array=2)
    assert array.read(layer=1) == data
    array.write(bytes(64), layer=1)
    assert array.read(layer=1) == bytes(64)
    cubemap = ctx.texture((2, 2), 'rgba8unorm', bytes(range(96)), cubemap=True)
    assert cubemap.read(layer=5) == bytes(range(80, 96))
    cubemap.write(bytes(16), layer=5)
    assert cubemap.read(layer=5) == bytes(16)
    mipmapped = ctx.texture((2, 2), 'rgba8unorm', bytes(range(16)), levels=0)
    assert mipmapped.levels == 2
    mipmapped.mipmaps()
    assert_pixels(mipmapped.read(level=1), [6, 7, 8, 9])
    mipmapped.write(bytes(4), level=1)
    assert mipmapped.read(level=1) == bytes(4)


def test_copy(ctx):
    src = ctx.buffer(b'abcdefgh')
    dst = ctx.buffer(size=8)
    ctx.copy_buffer(src, dst)
    assert dst.read() == b'abcdefgh'
    dst.write(bytes(8))
    ctx.copy_buffer(src, dst, 3, src_offset=2, dst_offset=4)
    assert dst.read() == b'\x00\x00\x00\x00cde\x00'
    data = bytes(range(64))
    texture = ctx.texture((4, 4), 'rgba8unorm', data)
    copy = ctx.texture((4, 4), 'rgba8unorm')
    ctx.copy_texture(texture, copy)
    assert copy.read() == data
    big = ctx.texture((8, 8), 'rgba8unorm')
    ctx.copy_texture(texture, big, (2, 2), src_offset=(1, 1), dst_offset=(5, 6))
    assert big.read(size=(2, 2), offset=(5, 6)) == data[20:28] + data[36:44]
    buffer = ctx.buffer(size=80)
    ctx.copy_texture_to_buffer(texture, buffer, dst_offset=16)
    assert buffer.read(size=64, offset=16) == data
    raw = ctx.texture((4, 4), 'r32uint')
    ctx.copy_buffer_to_texture(buffer, raw, src_offset=16)
    assert raw.read() == data
    cubemap = ctx.texture((4, 4), 'rgba8unorm', cubemap=True, levels=0)
    ctx.copy_buffer_to_texture(buffer, cubemap, src_offset=16, dst_layer=3)
    assert cubemap.read(layer=3) == data
    ctx.copy_buffer_to_texture(buffer, cubemap, src_offset=16, dst_layer=2, dst_level=1)
    assert cubemap.read(layer=2, level=1) == data[:16]
    small = ctx.texture((4, 4), 'rgba8unorm')
    ctx.copy_buffer_to_texture(buffer, small, (2, 2), src_offset=16, dst_offset=(1, 1))
    assert small.read(size=(2, 2), offset=(1, 1)) == data[:16]
    out = ctx.buffer(size=24)
    ctx.copy_texture_to_buffer(small, out, (2, 2), src_offset=(1, 1), dst_offset=8)
    assert out.read(size=16, offset=8) == data[:16]
    color = ctx.texture((8, 8), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.scissor = (0, 0, 1, 1)
    fbo.use()
    ctx.copy_texture(texture, fbo, (4, 4), dst_offset=(2, 2))
    assert color.read(size=(4, 4), offset=(2, 2)) == data


def test_framebuffer(ctx):
    color = ctx.texture((4, 4), 'rgba8unorm')
    depth = ctx.texture((4, 4), 'depth24plus')
    fbo = ctx.framebuffer([color, depth])
    assert (fbo.size, fbo.multisampled, fbo.attachments) == ((4, 4), False, ((color, 0, 0), (depth, 0, 0)))
    assert (fbo.clear_color, fbo.clear_depth, fbo.clear_stencil, fbo.viewport) == ((0.0, 0.0, 0.0, 0.0), 1.0, 0, (0, 0, 4, 4))
    other = ctx.framebuffer([color])
    fbo.clear_color = (1.0, 0.0, 0.0, 1.0)
    other.clear_color = [0.0, 0.0, 1.0, 1.0]
    assert other.clear_color == (0.0, 0.0, 1.0, 1.0)
    fbo.clear()
    assert_pixels(color.read(), RED * 16)
    other.clear()
    assert_pixels(color.read(), BLUE * 16)
    floats = ctx.texture((2, 2), 'r32float')
    ints = ctx.texture((2, 2), 'r32sint')
    uints = ctx.texture((2, 2), 'r32uint')
    mixed = ctx.framebuffer([floats, ints, uints, ctx.texture((2, 2), 'depth24plus-stencil8')])
    assert mixed.clear_color == (0.0, 0, 0)
    mixed.clear_color = (-7.5, -7, 9)
    mixed.clear_depth = 0.5
    mixed.clear_stencil = 3
    assert (mixed.clear_color, mixed.clear_depth, mixed.clear_stencil) == ((-7.5, -7, 9), 0.5, 3)
    mixed.clear()
    assert floats.read() == struct.pack('4f', -7.5, -7.5, -7.5, -7.5)
    assert ints.read() == struct.pack('4i', -7, -7, -7, -7)
    assert uints.read() == struct.pack('4I', 9, 9, 9, 9)
    mixed.clear_color = (1.0, 2, 3)
    mixed.clear([1, -1])
    assert floats.read() == struct.pack('4f', -7.5, -7.5, -7.5, -7.5)
    assert ints.read() == struct.pack('4i', 2, 2, 2, 2)
    mixed.clear(attachments=(0,))
    assert floats.read() == struct.pack('4f', 1.0, 1.0, 1.0, 1.0)
    single = ctx.framebuffer([ctx.texture((2, 2), 'r32float')])
    single.clear_color = 2.5
    assert single.clear_color == 2.5
    depth_only = ctx.framebuffer([ctx.texture((2, 2), 'depth24plus')])
    assert depth_only.clear_color is None
    depth_only.clear()
    ctx.framebuffer([ctx.texture((2, 2), 'depth24plus-stencil8')]).clear()
    cubemap = ctx.texture((4, 4), 'rgba8unorm', cubemap=True)
    face = ctx.framebuffer([cubemap.attachment(layer=3)])
    assert face.attachments == ((cubemap, 3, 0),)
    face.clear_color = (0.0, 1.0, 0.0, 1.0)
    face.clear()
    assert_pixels(cubemap.read(layer=3), GREEN * 16)
    assert_pixels(cubemap.read(layer=2), bytes(64))
    mipmapped = ctx.texture((8, 8), 'rgba8unorm', levels=0)
    level = ctx.framebuffer([mipmapped.attachment(level=2), ctx.texture((2, 2), 'depth24plus')])
    assert (level.size, level.attachments[0]) == ((2, 2), (mipmapped, 0, 2))
    level.clear_color = (0.0, 0.0, 1.0, 1.0)
    level.clear()
    assert_pixels(mipmapped.read(level=2), BLUE * 4)
    array = ctx.texture((4, 4), 'rgba8unorm', array=2)
    layer = ctx.framebuffer([array.attachment(layer=1)])
    layer.clear_color = (1.0, 1.0, 1.0, 1.0)
    layer.clear()
    assert_pixels(array.read(layer=1), b'\xff' * 64)
    assert_pixels(array.read(layer=0), bytes(64))


def test_multisample(ctx):
    color = ctx.texture((16, 16), 'rgba8unorm', multisampled=True)
    depth = ctx.texture((16, 16), 'depth24plus', multisampled=True)
    fbo = ctx.framebuffer([color, depth])
    assert color.multisampled and fbo.multisampled
    fbo.clear()
    render_color(ctx, fbo, (0.0, 1.0, 0.0, 1.0))
    resolved = ctx.texture((16, 16), 'rgba8unorm')
    ctx.copy_texture(color, resolved)
    assert_pixels(resolved.read(), GREEN * 256)
    with pytest.raises(TypeError, match='multisampled'):
        color.read()


def test_external(ctx, gl):
    buffer = ctx.buffer(b'abcdefgh')
    external = ctx.external_buffer(buffer.glo)
    assert external.size == 8 and not external.index and external in ctx.gc()
    external.write(b'xy', offset=2)
    assert buffer.read() == b'abxyefgh'
    assert ctx.external_buffer(buffer.glo, 4).read() == b'abxy'
    ctx.release(external)
    ctx.end_frame()
    assert external.released and gl.glIsBuffer(buffer.glo)
    texture = ctx.texture((2, 2), 'rgba8unorm', bytes(range(16)))
    external = ctx.external_texture(texture.glo, (2, 2), 'rgba8unorm')
    assert external.size == (2, 2) and external.read() == bytes(range(16))
    fbo = ctx.framebuffer([external])
    fbo.clear_color = (1.0, 0.0, 0.0, 1.0)
    fbo.clear()
    assert_pixels(texture.read(), RED * 4)
    ctx.release(external)
    assert gl.glIsTexture(texture.glo)
    color = ctx.texture((4, 4), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    wrapped = ctx.external_framebuffer(fbo.glo, (4, 4), ['rgba8unorm'])
    assert (wrapped.attachments, wrapped.size) == ((), (4, 4))
    wrapped.clear_color = (0.0, 1.0, 1.0, 1.0)
    wrapped.clear()
    assert_pixels(color.read(), b'\x00\xff\xff\xff' * 16)
    ctx.release(wrapped)
    assert gl.glIsFramebuffer(fbo.glo)
    screen = ctx.external_framebuffer(0, (4, 4))
    assert screen.clear_color == (0.0, 0.0, 0.0, 0.0)
    screen.viewport = (1, 1, 2, 2)
    screen.size = (8, 6)
    assert (screen.size, screen.viewport) == ((8, 6), (0, 0, 8, 6))


def test_vertex_array(ctx):
    vbo = ctx.buffer(size=100)
    instances = ctx.buffer(size=16)
    ibo = ctx.buffer(size=36, index=True)
    assert vbo.bind('3f 2f', 0, 1) == ((vbo, 0, 'float32x3', 0, 20, 0), (vbo, 1, 'float32x2', 12, 20, 0))
    assert vbo.bind('4f 4x 4nu1 /i', 2, 3, offset=8) == ((vbo, 2, 'float32x4', 8, 24, 1), (vbo, 3, 'unorm8x4', 28, 24, 1))
    assert vbo.bind('3f 3f', -1, 4) == ((vbo, 4, 'float32x3', 12, 24, 0),)
    vao = ctx.vertex_array([*vbo.bind('3f 2f', 0, 1), *instances.bind('4f /i', 2)], index_buffer=ibo, mode='points')
    assert (len(vao.attributes), vao.index_buffer, vao.vertices, vao.mode) == (3, ibo, 9, 'points')
    vao.mode = 'triangles'
    vao.vertices = 6
    assert (vao.vertices, vao.mode) == (6, 'triangles')
    assert ctx.vertex_array([*vbo.bind('3f 2f', 0, 1), *instances.bind('4f /i', 2)]).vertices == 5
    assert ctx.vertex_array(vbo.bind('3f 2f', 0, 1, offset=20)).vertices == 4
    assert ctx.vertex_array([(vbo, 0, 'float32x3', 0, 0, 0)]).vertices == 8
    assert ctx.vertex_array([(vbo, 0, 'uint32x2', 0, 8, 0)]).attributes == ((vbo, 0, 'uint32x2', 0, 8, 0),)
    empty = ctx.vertex_array([], vertices=3)
    assert (empty.attributes, empty.index_buffer, empty.vertices) == ((), None, 3)
    with pytest.raises(TypeError, match=r'\*buffer\.bind'):
        ctx.vertex_array([vbo.bind('3f', 0), *vbo.bind('3f', 1)])


def test_depth_state(ctx):
    assert (ctx.depth_test, ctx.depth_write, ctx.depth_func) == (False, True, 'less')
    color = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color, ctx.texture((2, 2), 'depth24plus')])
    ctx.depth_test = True
    fbo.clear()
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0), 0.0)
    render_color(ctx, fbo, (0.0, 1.0, 0.0, 1.0), 0.5)
    assert_pixels(color.read(), RED * 4)
    ctx.depth_func = 'greater'
    assert ctx.depth_func == 'greater'
    render_color(ctx, fbo, (0.0, 1.0, 0.0, 1.0), 0.5)
    assert_pixels(color.read(), GREEN * 4)
    ctx.depth_func = 'less'
    ctx.depth_write = False
    assert ctx.depth_write is False
    render_color(ctx, fbo, (0.0, 0.0, 1.0, 1.0), -0.5)
    render_color(ctx, fbo, (1.0, 1.0, 1.0, 1.0), 0.0)
    assert_pixels(color.read(), b'\xff' * 16)
    fbo.clear_depth = 0.25
    fbo.clear()
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0), 0.0)
    assert_pixels(color.read(), bytes(16))
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0), -0.75)
    assert_pixels(color.read(), RED * 4)


def test_cull_face(ctx):
    assert ctx.cull_face is None
    color = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    ctx.cull_face = 'back'
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0))
    assert_pixels(color.read(), RED * 4)
    ctx.cull_face = 'front'
    assert ctx.cull_face == 'front'
    fbo.clear()
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0))
    assert_pixels(color.read(), bytes(16))


def test_blend(ctx):
    color = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.clear_color = (0.0, 0.0, 1.0, 1.0)
    fbo.clear()
    ctx.blend('src_alpha', 'one_minus_src_alpha')
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 0.5))
    assert_pixels(color.read()[:3], [128, 0, 127])
    fbo.clear()
    ctx.blend('one', 'one', equation='reverse_subtract', src_alpha='zero', dst_alpha='one')
    render_color(ctx, fbo, (0.0, 0.0, 0.25, 1.0))
    assert_pixels(color.read()[:4], [0, 0, 191, 255])
    ctx.blend()
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 0.5))
    assert_pixels(color.read()[:4], [255, 0, 0, 128])


def test_stencil(ctx):
    ctx.shaders['flip.vert'] = '''
        #version 330 core
        uniform float flip;
        vec2 positions[3] = vec2[](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
        void main() {
            gl_Position = vec4(positions[gl_VertexID] * vec2(flip, 1.0), 0.0, 1.0);
        }
    '''
    color = ctx.texture((2, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color, ctx.texture((2, 1), 'depth24plus-stencil8')])
    fbo.clear()
    ctx.stencil('always', 1, depth_pass='replace')
    fbo.viewport = (0, 0, 1, 1)
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0))
    fbo.viewport = (0, 0, 2, 1)
    ctx.stencil('equal', 1)
    render_color(ctx, fbo, (0.0, 1.0, 0.0, 1.0))
    assert_pixels(color.read(), GREEN + bytes(4))
    ctx.stencil('always', 0, write_mask=0)
    fbo.clear_stencil = 1
    fbo.clear()
    ctx.stencil('equal', 1)
    render_color(ctx, fbo, (0.0, 0.0, 1.0, 1.0))
    assert_pixels(color.read(), BLUE * 2)
    fbo.clear_stencil = 0
    fbo.clear()
    ctx.stencil('always', 0, back_func='never')
    program = ctx.program('flip.vert', 'color.frag', uniforms={'color': 'vec4', 'flip': 'float'})
    fbo.use()
    program.use()
    program['color'] = (1.0, 0.0, 0.0, 1.0)
    program['flip'] = 1.0
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED * 2)
    fbo.clear()
    program['flip'] = -1.0
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), bytes(8))
    ctx.stencil()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED * 2)


def test_polygon_offset(ctx):
    assert ctx.polygon_offset is None
    color = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color, ctx.texture((2, 2), 'depth24plus')])
    kwargs = dict(uniforms={'color': 'vec4', 'depth': 'float'}, vertex_array=ctx.empty_vertex_array, vertices=3, framebuffer=fbo, depth_test=True)
    red = ctx.pipeline('depth.vert', 'color.frag', **kwargs)
    green = ctx.pipeline('depth.vert', 'color.frag', polygon_offset=(0.0, -4.0), **kwargs)
    red['color'] = (1.0, 0.0, 0.0, 1.0)
    green['color'] = (0.0, 1.0, 0.0, 1.0)
    fbo.clear()
    red.run()
    green.run()
    assert_pixels(color.read(), GREEN * 4)
    assert ctx.polygon_offset == (0.0, -4.0)
    red.run()
    assert_pixels(color.read(), GREEN * 4)
    assert ctx.polygon_offset is None
    ctx.depth_test = True
    ctx.polygon_offset = (0.0, -8.0)
    render_color(ctx, fbo, (0.0, 0.0, 1.0, 1.0))
    assert_pixels(color.read(), BLUE * 4)
    ctx.polygon_offset = None
    render_color(ctx, fbo, (1.0, 0.0, 0.0, 1.0))
    assert_pixels(color.read(), BLUE * 4)


def test_viewport_scissor(ctx):
    color = ctx.texture((4, 4), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    assert (fbo.viewport, fbo.scissor) == ((0, 0, 4, 4), None)
    program = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    pipeline = ctx.pipeline('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'}, vertex_array=ctx.empty_vertex_array, vertices=3, framebuffer=fbo, viewport=(0, 0, 2, 2))
    pipeline['color'] = (1.0, 0.0, 0.0, 1.0)
    assert pipeline.viewport == (0, 0, 2, 2)

    def render(color):
        fbo.use()
        program.use()
        program['color'] = color
        ctx.empty_vertex_array.render(vertices=3)

    fbo.clear()
    pipeline.run()
    assert_pixels(color.read(size=(2, 2)), RED * 4)
    assert_pixels(color.read(size=(2, 2), offset=(2, 2)), bytes(16))
    fbo.use()
    program.use()
    program['color'] = (0.0, 1.0, 0.0, 1.0)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), GREEN * 16)
    fbo.viewport = (2, 2, 2, 2)
    pipeline.viewport = None
    fbo.clear()
    pipeline.run()
    assert_pixels(color.read(), RED * 16)
    render((0.0, 1.0, 0.0, 1.0))
    assert_pixels(color.read(size=(2, 2)), RED * 4)
    assert_pixels(color.read(size=(2, 2), offset=(2, 2)), GREEN * 4)
    fbo.viewport = (0, 0, 4, 4)
    fbo.scissor = (0, 0, 2, 2)
    pipeline.scissor = (2, 2, 2, 2)
    assert (fbo.scissor, pipeline.scissor) == ((0, 0, 2, 2), (2, 2, 2, 2))
    fbo.clear()
    pipeline.run()
    render((0.0, 1.0, 0.0, 1.0))
    assert_pixels(color.read(size=(2, 2)), GREEN * 4)
    assert_pixels(color.read(size=(2, 2), offset=(2, 2)), RED * 4)
    fbo.clear()
    assert_pixels(color.read(), bytes(64))
    pipeline.scissor = None
    pipeline.run()
    assert_pixels(color.read(), RED * 16)
    fbo.scissor = (-8, -8, 100, 100)
    render((0.0, 1.0, 0.0, 1.0))
    assert_pixels(color.read(), GREEN * 16)


def test_sampler(ctx):
    ctx.shaders['sample.frag'] = '''
        #version 330 core
        uniform sampler2D Texture;
        uniform vec2 uv;
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = texture(Texture, uv);
        }
    '''
    program = ctx.program('fullscreen.vert', 'sample.frag', samplers={'Texture': 3}, uniforms={'uv': 'vec2'})
    texture = ctx.texture((2, 1), 'rgba8unorm', RED + BLUE)
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    nearest = ctx.sampler(texture, min_filter='nearest', mag_filter='nearest')
    linear = ctx.sampler(texture)
    clamp = ctx.sampler(texture, min_filter='nearest', mag_filter='nearest', wrap_x='clamp_to_edge')
    assert linear.texture is texture
    ctx.sampler(ctx.texture((4, 4), 'depth24plus'), compare_func='lequal', anisotropy=16.0)
    fbo.use()
    program.use()

    def sample(sampler, uv):
        program['uv'] = uv
        sampler.use(3)
        ctx.empty_vertex_array.render(vertices=3)
        return color.read()

    assert_pixels(sample(nearest, (0.3, 0.5)), RED)
    assert_pixels(sample(linear, (0.3, 0.5)), [230, 0, 25, 255], atol=2)
    assert_pixels(sample(nearest, (1.3, 0.5)), RED)
    assert_pixels(sample(clamp, (1.3, 0.5)), BLUE)


def test_sampler_integer_default_filter(ctx):
    ctx.shaders['usample.frag'] = '''
        #version 330 core
        uniform usampler2D Texture;
        layout (location = 0) out uvec4 out_color;
        void main() {
            out_color = texture(Texture, vec2(0.5));
        }
    '''
    texture = ctx.texture((1, 1), 'r32uint', struct.pack('I', 7))
    color = ctx.texture((1, 1), 'r32uint')
    pipeline = ctx.pipeline(
        'fullscreen.vert',
        'usample.frag',
        samplers={'Texture': 0},
        vertex_array=ctx.empty_vertex_array,
        framebuffer=ctx.framebuffer([color]),
        resources=ctx.resources(samplers={0: ctx.sampler(texture)}),
        vertices=3,
    )
    pipeline.run()
    assert color.read() == struct.pack('I', 7)


def test_uniform_buffer(ctx):
    ctx.shaders['block.frag'] = '''
        #version 330 core
        layout (std140) uniform Common {
            vec4 color;
        };
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = color;
        }
    '''
    program = ctx.program('fullscreen.vert', 'block.frag', uniform_buffers={'Common': 2})
    data = bytearray(256 + 16)
    data[0:16] = struct.pack('4f', 1.0, 0.0, 0.0, 1.0)
    data[256:272] = struct.pack('4f', 0.0, 1.0, 0.0, 1.0)
    buffer = ctx.buffer(data)
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    buffer.use(2, size=16)
    fbo.use()
    program.use()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED)
    buffer.use(2, 256)
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), GREEN)


def test_resources(ctx):
    ctx.shaders['resources.frag'] = '''
        #version 330 core
        layout (std140) uniform Tint {
            vec4 tint;
        };
        uniform sampler2D Left;
        uniform sampler2D Right;
        layout (location = 0) out vec4 out_color;
        void main() {
            vec4 sampled = gl_FragCoord.x < 1.0 ? texture(Left, vec2(0.5)) : texture(Right, vec2(0.5));
            out_color = sampled * tint;
        }
    '''
    program = ctx.program('fullscreen.vert', 'resources.frag', samplers={'Left': 2, 'Right': 5}, uniform_buffers={'Tint': 1})
    red = ctx.sampler(ctx.texture((1, 1), 'rgba8unorm', RED))
    blue = ctx.sampler(ctx.texture((1, 1), 'rgba8unorm', BLUE))
    ubo = ctx.buffer(bytes(256) + struct.pack('4f', 1.0, 1.0, 1.0, 1.0) * 48)
    textures = ctx.resources(samplers={2: red, 5: blue})
    tint = ctx.resources(uniform_buffers={1: ubo.view(256, 32)})
    assert textures.samplers == {2: red, 5: blue}
    assert tint.uniform_buffers == {1: (ubo, 256, 32)}
    assert ctx.resources(uniform_buffers={0: ubo}).uniform_buffers == {0: (ubo, 0, 1024)}
    assert (ubo.view(), ubo.view(16, 8), ubo.view(4)) == ((ubo, 0, 1024), (ubo, 16, 8), (ubo, 4, 1020))
    combined = ctx.resources(textures, tint)
    assert (combined.samplers, combined.uniform_buffers) == ({2: red, 5: blue}, {1: (ubo, 256, 32)})
    swapped = ctx.resources(combined, samplers={2: blue, 5: red})
    assert (swapped.samplers, combined.samplers) == ({2: blue, 5: red}, {2: red, 5: blue})
    with pytest.raises(ValueError, match='more than one'):
        ctx.resources(textures, textures)
    color = ctx.texture((2, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.use()
    program.use()
    combined.use()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), RED + BLUE)
    swapped.use()
    ctx.empty_vertex_array.render(vertices=3)
    assert_pixels(color.read(), BLUE + RED)


BLUR_VERT = '''
    #version 330 core
    out vec2 v_uv;
    void main() {
        v_uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
        gl_Position = vec4(v_uv * 2.0 - 1.0, 0.0, 1.0);
    }
'''

BLUR_FRAG = '''
    #version 330 core
    uniform sampler2D Source;
    uniform bool vertical;
    in vec2 v_uv;
    layout (location = 0) out vec4 out_color;
    void main() {
        vec2 texel = 1.0 / vec2(textureSize(Source, 0));
        vec2 offset = vertical ? vec2(0.0, texel.y) : vec2(texel.x, 0.0);
        out_color = texture(Source, v_uv) * 0.5 + texture(Source, v_uv + offset) * 0.25 + texture(Source, v_uv - offset) * 0.25;
    }
'''


def test_pipeline(ctx, gl):
    ctx.shaders['blur.vert'] = BLUR_VERT
    ctx.shaders['blur.frag'] = BLUR_FRAG
    a = ctx.texture((5, 5), 'rgba8unorm')
    b = ctx.texture((5, 5), 'rgba8unorm')

    def blur(src, dst):
        return ctx.pipeline(
            'blur.vert',
            'blur.frag',
            samplers={'Source': 0},
            uniforms={'vertical': 'bool'},
            vertex_array=ctx.vertex_array([], vertices=3),
            framebuffer=ctx.framebuffer([dst]),
            resources=ctx.resources(
                samplers={
                    0: ctx.sampler(src, min_filter='nearest', mag_filter='nearest', wrap_x='clamp_to_edge', wrap_y='clamp_to_edge'),
                },
            ),
        )

    blur_x = blur(a, b)
    blur_y = blur(b, a)
    blur_x['vertical'] = False
    blur_y['vertical'] = True
    assert blur_x.vertices == 3
    pixels = bytearray(5 * 5 * 4)
    pixels[(2 * 5 + 2) * 4:(2 * 5 + 2) * 4 + 4] = b'\xff\xff\xff\xff'
    a.write(bytes(pixels))
    ctx.depth_test = True
    ctx.cull_face = 'front'
    ctx.blend('one', 'one')
    blur_x.run()
    blur_y.run()
    assert (ctx.depth_test, ctx.cull_face) == (False, None)
    assert ctx.bound_program is blur_y.program
    assert ctx.bound_framebuffer is blur_y.framebuffer
    out = a.read()
    row = [out[(2 * 5 + x) * 4] for x in range(5)]
    column = [out[(y * 5 + 2) * 4] for y in range(5)]
    assert_pixels(row, [0, 32, 64, 32, 0])
    assert_pixels(column, [0, 32, 64, 32, 0])
    assert ctx.debug()['uniforms'] == {'vertical': True}
    blur_x.use()
    assert ctx.debug()['uniforms'] == {'vertical': False}
    with pytest.raises(KeyError):
        blur_x['missing'] = 1
    with pytest.raises(ValueError, match='Source'):
        ctx.pipeline('blur.vert', 'blur.frag', samplers={'Source': 0}, vertex_array=ctx.empty_vertex_array, framebuffer=blur_x.framebuffer)
    ctx.release(blur_x)
    assert not gl.glIsProgram(blur_x.program.glo)


def test_pipeline_blend_stencil(ctx):
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    pipeline = ctx.pipeline(
        'fullscreen.vert',
        'color.frag',
        uniforms={'color': 'vec4'},
        vertex_array=ctx.vertex_array([], vertices=3),
        framebuffer=fbo,
        blend={'src': 'one', 'dst': 'one'},
        stencil={'func': 'always', 'ref': 1},
    )
    pipeline['color'] = (0.25, 0.0, 0.0, 1.0)
    fbo.clear()
    pipeline.run()
    pipeline.run()
    assert_pixels(color.read()[:1], [128])
    pipeline.instances = 0
    fbo.clear()
    pipeline.run()
    assert_pixels(color.read(), bytes(4))


def test_pipeline_variant(ctx):
    color_a = ctx.texture((2, 2), 'rgba8unorm')
    color_b = ctx.texture((2, 2), 'rgba8unorm')
    fbo_a = ctx.framebuffer([color_a])
    fbo_b = ctx.framebuffer([color_b])
    red = ctx.buffer(struct.pack('4f', 1.0, 0.0, 0.0, 1.0))
    blue = ctx.buffer(struct.pack('4f', 0.0, 0.0, 1.0, 1.0))
    ctx.shaders['variant.frag'] = '''
        #version 330 core
        layout (std140) uniform Color {
            vec4 color;
        };
        uniform float scale;
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = color * scale;
        }
    '''
    base = ctx.pipeline(
        'fullscreen.vert',
        'variant.frag',
        uniform_buffers={'Color': 0},
        uniforms={'scale': 'float'},
        vertex_array=ctx.empty_vertex_array,
        framebuffer=fbo_a,
        resources=ctx.resources(uniform_buffers={0: red}),
        vertices=3,
        blend={'src': 'one', 'dst': 'one'},
    )
    base['scale'] = 1.0
    variant = base.variant(vertex_array=ctx.empty_vertex_array, framebuffer=fbo_b, resources=ctx.resources(uniform_buffers={0: blue}))
    assert variant.program is base.program
    assert variant.vertices == 3
    fbo_a.clear()
    fbo_b.clear()
    base.run()
    variant.run()
    assert_pixels(color_a.read(), RED * 4)
    assert_pixels(color_b.read(), bytes(16))
    variant['scale'] = 1.0
    variant.run()
    variant.run()
    assert_pixels(color_b.read(), BLUE * 4)
    same = dict(vertex_array=ctx.empty_vertex_array, framebuffer=fbo_b, resources=base.resources)
    base.instances = 2
    inherited = base.variant(**same)
    assert inherited.instances == 2
    ctx.release(inherited)
    base.instances = 1
    custom = base.variant(**same, vertices=6, instances=2, first=1, mode='lines', viewport=(0, 0, 1, 1), scissor=(0, 0, 1, 1))
    assert (custom.vertices, custom.instances, custom.first, custom.viewport, custom.scissor) == (6, 2, 1, (0, 0, 1, 1), (0, 0, 1, 1))
    ctx.release(custom)
    with pytest.raises(ValueError, match='Color'):
        base.variant(vertex_array=ctx.empty_vertex_array, framebuffer=fbo_b, resources=None)
    program = base.program
    ctx.release(base)
    assert program.glo
    fbo_b.clear()
    variant.run()
    assert_pixels(color_b.read(), BLUE * 4)
    ctx.release(variant)
    assert program.glo == 0


def test_pipeline_variant_mode(ctx):
    color_a = ctx.texture((4, 4), 'rgba8unorm')
    color_b = ctx.texture((4, 4), 'rgba8unorm')
    fbo_a = ctx.framebuffer([color_a])
    fbo_b = ctx.framebuffer([color_b])
    vbo = ctx.buffer(struct.pack('6f', -0.875, -0.875, 3.0, -0.875, -0.875, 3.0))
    vao = ctx.vertex_array(vbo.bind('2f', 0))
    base = ctx.pipeline('points.vert', 'white.frag', vertex_array=vao, framebuffer=fbo_a, mode='points')
    variant = base.variant(vertex_array=vao, framebuffer=fbo_b, resources=None)
    triangles = base.variant(vertex_array=vao, framebuffer=fbo_b, resources=None, mode='triangles')
    fbo_a.clear()
    fbo_b.clear()
    base.run()
    variant.run()
    assert_pixels(color_a.read(), b'\xff' * 4 + bytes(60))
    assert_pixels(color_b.read(), b'\xff' * 4 + bytes(60))
    fbo_b.clear()
    triangles.run()
    assert_pixels(color_b.read(), b'\xff' * 64)
    ctx.release(base.program)
    assert base.program.glo == 0
    for pipeline in [base, variant, triangles]:
        ctx.release(pipeline)
    assert base not in ctx.gc() and base.program not in ctx.gc()


COMPUTE_SHADER = '''
    #version 430 core
    layout (local_size_x = 4) in;
    uniform float scale;
    layout (std430) buffer Values {
        float values[];
    };
    layout (std140) uniform Offset {
        float offset;
    };
    void main() {
        values[gl_GlobalInvocationID.x] = values[gl_GlobalInvocationID.x] * scale + offset;
    }
'''


def test_compute(ctx):
    needs_compute(ctx)
    ctx.shaders['scale.comp'] = COMPUTE_SHADER
    ctx.shaders['broken.comp'] = '#version 430 core\nvoid main() { broken }'
    with pytest.raises(ValueError, match='Compute Shader Error'):
        ctx.compute('broken.comp')
    values = ctx.buffer(struct.pack('8f', *range(8)))
    other_values = ctx.buffer(struct.pack('8f', *range(8)))
    offset = ctx.buffer(struct.pack('4f', 0.5, 0.0, 0.0, 0.0))
    compute = ctx.compute(
        'scale.comp',
        storage_buffers={'Values': 3},
        uniform_buffers={'Offset': 0},
        uniforms={'scale': 'float'},
        resources=ctx.resources(storage_buffers={3: values}, uniform_buffers={0: offset}),
        group_count=(2, 1, 1),
    )
    assert isinstance(compute, moderngl.ComputeShader)
    combined = ctx.resources(ctx.resources(storage_buffers={3: values}), uniform_buffers={0: offset})
    assert (combined.storage_buffers, combined.uniform_buffers) == ({3: (values, 0, 32)}, {0: (offset, 0, 16)})
    assert compute.group_count == (2, 1, 1)
    compute['scale'] = 2.0
    compute.run()
    ctx.memory_barrier()
    assert struct.unpack('8f', values.read()) == tuple(x * 2.0 + 0.5 for x in range(8))
    compute.group_count = (1, 1, 1)
    compute.run()
    ctx.memory_barrier()
    assert struct.unpack('8f', values.read()) == tuple((x * 2.0 + 0.5) * 2.0 + 0.5 for x in range(4)) + tuple(x * 2.0 + 0.5 for x in range(4, 8))
    other = compute.variant(resources=ctx.resources(storage_buffers={3: other_values}, uniform_buffers={0: offset}))
    assert other.group_count == (1, 1, 1)
    other['scale'] = 2.0
    other.run()
    ctx.memory_barrier()
    assert struct.unpack('8f', other_values.read()) == tuple(x * 2.0 + 0.5 for x in range(4)) + tuple(range(4, 8))
    compute.program.use()
    assert ctx.debug()['storage_buffers'] == {'Values': 3}


def test_storage_buffer_as_vertices(ctx):
    needs_compute(ctx)
    ctx.shaders['grow.comp'] = '''
        #version 430 core
        layout (local_size_x = 3) in;
        layout (std430) buffer Points {
            vec2 points[];
        };
        void main() {
            points[gl_GlobalInvocationID.x] *= 4.0;
        }
    '''
    points = ctx.buffer(struct.pack('6f', -0.25, -0.25, 0.75, -0.25, -0.25, 0.75))
    grow = ctx.compute('grow.comp', storage_buffers={'Points': 0}, resources=ctx.resources(storage_buffers={0: points}))
    color = ctx.texture((1, 1), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    fbo.clear()
    draw = ctx.pipeline('points.vert', 'color.frag', uniforms={'color': 'vec4'}, vertex_array=ctx.vertex_array(points.bind('2f', 0)), framebuffer=fbo)
    draw['color'] = (0.0, 1.0, 0.0, 1.0)
    grow.run()
    ctx.memory_barrier()
    draw.run()
    assert_pixels(color.read(), GREEN)


IMAGE_SHADER = '''
    #version 430 core
    layout (local_size_x = 2, local_size_y = 2) in;
    layout (rgba8) uniform writeonly image2D Output;
    layout (r32ui) uniform uimage2DArray Counters;
    void main() {
        ivec2 at = ivec2(gl_GlobalInvocationID.xy);
        imageStore(Output, at, vec4(vec2(at) / 255.0, 0.0, 1.0));
        imageAtomicAdd(Counters, ivec3(at, 1), uint(at.x + 1));
    }
'''


def test_storage_images(ctx):
    needs_compute(ctx)
    ctx.shaders['image.comp'] = IMAGE_SHADER
    output = ctx.texture((4, 4), 'rgba8unorm', levels=2)
    counters = ctx.texture((4, 4), 'r32uint', bytes(128), array=2)
    assert output.storage_image() == (output, None, 0)
    assert output.storage_image(level=1) == (output, None, 1)
    assert counters.storage_image(layer=1) == (counters, 1, 0)
    resources = ctx.resources(storage_images={0: output.storage_image(level=1), 1: counters})
    assert resources.storage_images == {0: (output, None, 1), 1: (counters, None, 0)}
    assert ctx.resources(ctx.resources(storage_images={0: output}), storage_images={1: counters}).storage_images == {0: (output, None, 0), 1: (counters, None, 0)}
    with pytest.raises(ValueError, match='storage image "Counters" has no resource'):
        ctx.compute('image.comp', storage_images={'Output': 0, 'Counters': 1}, resources=ctx.resources(storage_images={0: output}))
    compute = ctx.compute('image.comp', storage_images={'Output': 0, 'Counters': 1}, resources=resources, group_count=(1, 1, 1))
    compute.run()
    compute.run()
    ctx.memory_barrier()
    assert_pixels(output.read(level=1), [0, 0, 0, 255, 1, 0, 0, 255, 0, 1, 0, 255, 1, 1, 0, 255])
    assert counters.read(layer=0) == bytes(64)
    assert struct.unpack('16I', counters.read(layer=1))[:6] == (2, 4, 0, 0, 2, 4)
    compute.program.use()
    assert ctx.debug()['storage_images'] == {'Output': 0, 'Counters': 1}


def test_storage_images_fragment(ctx):
    if not ctx.info['compute']:
        pytest.skip('storage images need OpenGL 4.3')
    ctx.shaders['image.frag'] = '''
        #version 420 core
        layout (r32ui) uniform uimage2D Hits;
        layout (location = 0) out vec4 out_color;
        void main() {
            imageAtomicAdd(Hits, ivec2(gl_FragCoord.xy) / 2, 1u);
            out_color = vec4(1.0);
        }
    '''
    hits = ctx.texture((2, 2), 'r32uint', bytes(16))
    target = ctx.texture((4, 4), 'rgba8unorm')
    ctx.pipeline(
        'fullscreen.vert',
        'image.frag',
        storage_images={'Hits': 0},
        vertex_array=ctx.vertex_array([]),
        framebuffer=ctx.framebuffer([target]),
        resources=ctx.resources(storage_images={0: hits}),
        vertices=3,
    ).run()
    ctx.memory_barrier()
    assert struct.unpack('4I', hits.read()) == (4, 4, 4, 4)


PIXELS = bytes([200, 100, 50, 255]) * 64
ASTC_BLOCK = bytes([0xFC, 0xFD, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]) + struct.pack('4H', 200 * 257, 100 * 257, 50 * 257, 255 * 257)

COMPRESSED_FORMATS = [
    ('bc', 'bc1-rgba-unorm', lambda size: moderngl.compress(PIXELS[:size[0] * size[1] * 4], size, 'bc1-rgba-unorm')),
    ('etc2', 'etc2-rgba8unorm', lambda size: moderngl.compress(PIXELS[:size[0] * size[1] * 4], size, 'etc2-rgba8unorm')),
    ('astc', 'astc-4x4-unorm', lambda size: ASTC_BLOCK * (size[0] * size[1] // 16)),
]


def test_compress(ctx, subtests):
    ctx.shaders['fetch.frag'] = '''
        #version 330 core
        uniform sampler2D Source;
        layout (location = 0) out vec4 out_color;
        void main() {
            out_color = texelFetch(Source, ivec2(gl_FragCoord.xy), 0);
        }
    '''
    output = ctx.texture((8, 8), 'rgba8unorm')
    for info, format, blocks in COMPRESSED_FORMATS:
        with subtests.test(format=format):
            if not ctx.info['compression'][info]:
                pytest.skip(f'no {info} compression')
            block = blocks((4, 4))
            texture = ctx.texture((8, 8), format, blocks((8, 8)), levels=0)
            texture.write(block, level=1)
            ctx.texture((4, 4), format, block * 6, cubemap=True).write(block, layer=5)
            ctx.texture((4, 4), format, block * 3, array=3).write(block, layer=1)
            ctx.pipeline(
                'fullscreen.vert',
                'fetch.frag',
                samplers={'Source': 0},
                vertex_array=ctx.vertex_array([], vertices=3),
                framebuffer=ctx.framebuffer([output]),
                resources=ctx.resources(samplers={0: ctx.sampler(texture)}),
            ).run()
            assert_pixels(output.read(), PIXELS, atol=4)
            with pytest.raises(TypeError, match='compressed'):
                texture.read()


def test_downscale():
    assert moderngl.downscale(bytes([0, 0, 0, 0, 4, 8, 12, 16, 8, 16, 24, 32, 12, 24, 36, 48]), (2, 2)) == bytes([6, 12, 18, 24])
    assert len(moderngl.downscale(bytes(5 * 3 * 4), (5, 3))) == 2 * 1 * 4


def test_camera():
    def project(matrix, point):
        m = struct.unpack('16f', matrix)
        return [sum(m[col * 4 + row] * (list(point) + [1.0])[col] for col in range(4)) for row in range(4)]

    x, y, z, w = project(moderngl.camera((3.0, 2.0, 1.0), fov=60.0, aspect=1.5), (0.0, 0.0, 0.0))
    assert abs(x) < 1e-6 and abs(y) < 1e-6 and abs(w - 14.0 ** 0.5) < 1e-5
    x, y, z, w = project(moderngl.camera((0.0, 0.0, 5.0), up=(0.0, 1.0, 0.0), fov=0.0, size=2.0), (1.0, 2.0, 0.0))
    assert abs(x - 0.5) < 1e-6 and abs(y - 1.0) < 1e-6 and w == 1.0


class HookLoader:
    def __init__(self, loader):
        self.loader = loader
        self.flushes = 0
        self.flush = ctypes.CFUNCTYPE(None)(self.count_flush)

    def count_flush(self):
        self.flushes += 1

    def load_opengl_function(self, name):
        if name == 'glFlush':
            return ctypes.cast(self.flush, ctypes.c_void_p).value
        return self.loader.load_opengl_function(name)


def test_init(ctx, headless):
    loader = HookLoader(headless)
    moderngl.init(loader)
    assert ctx.loader is loader
    ctx.end_frame()
    ctx.end_frame()
    assert loader.flushes == 2
    moderngl.init()
    assert isinstance(ctx.loader, moderngl.Loader) and ctx.loader is not headless
    ctx.end_frame()
    assert loader.flushes == 2
    ctypes.CFUNCTYPE(None)(ctx.loader.load_opengl_function('glFlush'))()
    moderngl.init(headless)
    assert ctx.loader is headless and moderngl.get_context() is ctx
    with pytest.raises(ValueError, match='load_opengl_function'):
        moderngl.init(object())
    assert ctx.loader is headless


def test_frame(ctx):
    program = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    program.use()
    ctx.depth_test = True
    ctx.cull_face = 'back'
    ctx.start_frame()
    assert ctx.bound_program is None
    assert ctx.bound_framebuffer is ctx.screen
    assert (ctx.depth_test, ctx.cull_face) == (False, None)
    fbo = ctx.framebuffer([ctx.texture((4, 4), 'rgba8unorm')])
    fbo.use()
    program.use()
    ctx.depth_test = True
    ctx.depth_write = False
    ctx.end_frame()
    assert ctx.bound_program is None
    assert ctx.bound_framebuffer is None
    assert (ctx.depth_test, ctx.depth_write) == (False, True)
    ctx.start_frame(reset=False, clear=False)
    ctx.end_frame(clean=False, flush=False)


def test_bound_objects(ctx):
    assert ctx.bound_framebuffer is ctx.screen
    assert ctx.bound_program is None
    assert ctx.bound_vertex_array is None
    with pytest.raises(RuntimeError, match='program.use'):
        ctx.empty_vertex_array.render(vertices=3)
    program = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    assert ctx.bound_program is None
    color = ctx.texture((2, 2), 'rgba8unorm')
    other = ctx.texture((2, 2), 'rgba8unorm')
    fbo = ctx.framebuffer([color])
    other_fbo = ctx.framebuffer([other])
    fbo.scissor = (0, 0, 2, 2)
    fbo.use()
    program.use()
    program['color'] = (1.0, 0.0, 0.0, 1.0)
    assert ctx.bound_framebuffer is fbo
    assert ctx.bound_program is program
    other_fbo.clear()
    ctx.copy_texture(color, other)
    ctx.texture((2, 2)).read()
    ctx.buffer(size=4, index=True).write(b'abcd')
    ctx.framebuffer([ctx.texture((2, 2))])
    ctx.vertex_array([])
    ctx.program('fullscreen.vert', 'color.frag')
    vao = ctx.vertex_array([], vertices=3)
    vao.render()
    assert ctx.bound_vertex_array is vao
    assert ctx.bound_program is program
    assert ctx.bound_framebuffer is fbo
    assert_pixels(color.read(), RED * 4)
    assert_pixels(other.read(), bytes(16))
    ctx.release(program)
    assert ctx.bound_program is None
    ctx.release(fbo)
    assert ctx.bound_framebuffer is ctx.screen
    assert ctx.debug()['scissor'] is None
    ctx.release(vao)
    assert ctx.bound_vertex_array is None


def test_context_debug(ctx):
    debug = ctx.debug()
    assert (debug['program'], debug['vertex_array'], debug['framebuffer']) == (None, None, None)
    assert (debug['depth_test'], debug['cull_face'], debug['blend'], debug['stencil'], debug['scissor'], debug['polygon_offset']) == (False, None, None, None, None, None)
    assert debug['units'] == {'samplers': {}, 'uniform_buffers': {}}
    color = ctx.texture((4, 4), 'rgba8unorm')
    fbo = ctx.framebuffer([color, ctx.texture((4, 4), 'depth24plus-stencil8')])
    texture = ctx.texture((1, 1), 'rgba8unorm')
    sampler = ctx.sampler(texture)
    buffer = ctx.buffer(size=256)
    program = ctx.program('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'})
    fbo.use()
    fbo.scissor = (1, 1, 2, 2)
    program.use()
    program['color'] = (0.0, 0.5, 1.0, 1.0)
    ctx.empty_vertex_array.use()
    ctx.depth_test = True
    ctx.depth_write = False
    ctx.depth_func = 'lequal'
    ctx.cull_face = 'front'
    ctx.polygon_offset = (1.0, 2.0)
    ctx.blend('src_alpha', 'one_minus_src_alpha')
    ctx.stencil('equal', 3, read_mask=0x0F)
    sampler.use(3)
    ctx.sampler(ctx.texture((1, 1), 'rgba8unorm')).use(4)
    buffer.use(2, offset=0, size=64)
    debug = ctx.debug()
    assert debug['program'] is program
    assert debug['vertex_array'] is ctx.empty_vertex_array
    assert debug['framebuffer'] is fbo
    assert debug['viewport'] == (0, 0, 4, 4)
    assert debug['scissor'] == (1, 1, 2, 2)
    assert (debug['depth_test'], debug['depth_write'], debug['depth_func'], debug['cull_face']) == (True, False, 'lequal', 'front')
    assert debug['polygon_offset'] == (1.0, 2.0)
    assert debug['blend'] == {'src': 'src_alpha', 'dst': 'one_minus_src_alpha', 'equation': 'add', 'src_alpha': 'src_alpha', 'dst_alpha': 'one_minus_src_alpha', 'equation_alpha': 'add'}
    assert debug['stencil']['func'] == 'equal' and debug['stencil']['ref'] == 3 and debug['stencil']['read_mask'] == 0x0F
    assert debug['uniforms'] == {'color': (0.0, 0.5, 1.0, 1.0)}
    assert debug['inactive'] == []
    assert debug['units']['samplers'][3] is sampler
    assert debug['units']['samplers'][4] is not None
    assert debug['units']['uniform_buffers'] == {2: (buffer, 0, 64)}


def test_reset_state(ctx, gl):
    texture = ctx.texture((4, 4))
    sampler = ctx.sampler(texture)
    buffer = ctx.buffer(size=16)
    ctx.depth_test = True
    ctx.depth_write = False
    ctx.depth_func = 'always'
    ctx.cull_face = 'front'
    ctx.polygon_offset = (1.0, 1.0)
    ctx.blend('src_alpha', 'one_minus_src_alpha')
    ctx.stencil('equal', 3, write_mask=0)
    ctx.screen.scissor = (0, 0, 1, 1)
    sampler.use(15)
    buffer.use(7)
    ctx.reset_state()
    assert (ctx.depth_test, ctx.depth_write, ctx.depth_func, ctx.cull_face, ctx.polygon_offset) == (False, True, 'less', None, None)
    value = ctypes.c_int()
    assert not gl.glIsEnabled(0x0B71)
    assert not gl.glIsEnabled(0x0BE2)
    assert not gl.glIsEnabled(0x0B44)
    assert not gl.glIsEnabled(0x0B90)
    assert not gl.glIsEnabled(0x8037)
    assert gl.glIsEnabled(0x0C11)
    assert gl.glIsEnabled(0x8F9D)
    gl.glGetIntegerv(0x0B98, ctypes.byref(value))
    assert value.value & 0xFF == 0xFF
    gl.glGetIntegerv(0x0B72, ctypes.byref(value))
    assert value.value == 1
    gl.glActiveTexture(0x84C0 + 15)
    gl.glGetIntegerv(0x8919, ctypes.byref(value))
    assert value.value == 0
    gl.glGetIntegerv(0x8069, ctypes.byref(value))
    assert value.value == 0
    gl.glActiveTexture(0x84C0)
    gl.glGetIntegeri_v(0x8A28, 7, ctypes.byref(value))
    assert value.value == 0
    ctx.screen.scissor = None
    assert not gl.glIsEnabled(0x0C11)
    ctx.reset_state()
    assert not gl.glIsEnabled(0x0C11)


def test_release(ctx, gl):
    assert not ctx.screen.released and not ctx.empty_vertex_array.released
    assert ctx.empty_vertex_array.vertices == 0 and ctx.empty_vertex_array not in ctx.gc()
    buffer = ctx.buffer(size=16)
    texture = ctx.texture((4, 4))
    objects = [
        (buffer, gl.glIsBuffer),
        (texture, gl.glIsTexture),
        (ctx.texture((4, 4), multisampled=True), gl.glIsRenderbuffer),
        (ctx.framebuffer([texture]), gl.glIsFramebuffer),
        (ctx.vertex_array(buffer.bind('4f', 0)), gl.glIsVertexArray),
        (ctx.program('fullscreen.vert', 'color.frag'), gl.glIsProgram),
        (ctx.sampler(texture), gl.glIsSampler),
        (ctx.pipeline('fullscreen.vert', 'color.frag', uniforms={'color': 'vec4'}, vertex_array=ctx.empty_vertex_array, framebuffer=ctx.screen), None),
        (ctx.external_framebuffer(0, (1, 1)), None),
    ]
    for obj, is_alive in objects:
        glo = getattr(obj, 'glo', None)
        assert not obj.released and obj in ctx.gc()
        assert is_alive is None or is_alive(glo)
        refcount = sys.getrefcount(obj)
        ctx.release(obj)
        assert obj.released and obj not in ctx.gc()
        assert sys.getrefcount(obj) == refcount - 1
        assert is_alive is None or (not is_alive(glo) and obj.glo == 0)
        ctx.release(obj)
        assert sys.getrefcount(obj) == refcount - 1


def test_release_all():
    run_script('''
import ctypes
import moderngl

headless = moderngl.loader(headless=True)
moderngl.init(headless)
ctx = moderngl.get_context()
alive = {name: ctypes.CFUNCTYPE(ctypes.c_ubyte, ctypes.c_uint)(headless.load_opengl_function(name)) for name in ['glIsTexture', 'glIsFramebuffer', 'glIsBuffer', 'glIsProgram']}
texture = ctx.texture((4, 4))
framebuffer = ctx.framebuffer([texture])
buffer = ctx.buffer(size=16)
ctx.shaders['empty.vert'] = '#version 330 core\\nvoid main() { gl_Position = vec4(0.0); }'
ctx.shaders['empty.frag'] = '#version 330 core\\nvoid main() {}'
program = ctx.program('empty.vert', 'empty.frag')
objects = [(texture, 'glIsTexture'), (framebuffer, 'glIsFramebuffer'), (buffer, 'glIsBuffer'), (program, 'glIsProgram')]
glos = [(obj.glo, name) for obj, name in objects]
assert all(alive[name](glo) for glo, name in glos)
ctx.release('all')
assert not any(alive[name](glo) for glo, name in glos)
assert all(obj.released for obj, _ in objects) and ctx.gc() == []
ctx.texture((4, 4)).read()
headless.release()
print('ok', flush=True)
''')


def test_other_thread():
    script = '''
import threading
import moderngl

headless = moderngl.loader(headless=True)
moderngl.init(headless)
ctx = moderngl.get_context()
buffer = ctx.buffer(size=4)
buffer.write(b'abcd')
print('owner thread ok', flush=True)

def worker():
    buffer.write(b'efgh')

thread = threading.Thread(target=worker)
thread.start()
thread.join()
print('unreachable', flush=True)
'''
    res = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True)
    assert res.returncode != 0
    assert 'owner thread ok' in res.stdout
    assert 'unreachable' not in res.stdout
    assert 'OpenGL called from a thread without a moderngl context' in res.stderr
    assert 'in worker' in res.stderr


def test_release_context():
    run_script('''
import moderngl
import numpy as np

def render():
    ctx = moderngl.get_context()
    ctx.shaders['red.vert'] = '#version 330 core\\nvoid main() { vec2 p[3] = vec2[](vec2(-1, -1), vec2(3, -1), vec2(-1, 3)); gl_Position = vec4(p[gl_VertexID], 0, 1); }'
    ctx.shaders['red.frag'] = '#version 330 core\\nlayout (location = 0) out vec4 c; void main() { c = vec4(1, 0, 0, 1); }'
    image = ctx.texture((2, 2), 'rgba8unorm')
    framebuffer = ctx.framebuffer([image])
    pipeline = ctx.pipeline('red.vert', 'red.frag', vertex_array=ctx.empty_vertex_array, vertices=3, framebuffer=framebuffer)
    ctx.reset_state()
    framebuffer.clear()
    pipeline.run()
    np.testing.assert_allclose(list(image.read()[:4]), [255, 0, 0, 255], rtol=0, atol=1)
    return ctx

headless = moderngl.loader(headless=True)
moderngl.init(headless)
assert headless.is_current()
first = render()
first.release('context')
first.release('context')
second = render()
assert second is not first and second.loader is not headless and second.loader.is_current()
second.release('context')
headless.release()
assert not headless.is_current()
headless = moderngl.loader(headless=True)
moderngl.init(headless)
third = render()
assert third is not second and third.loader is headless
captured = moderngl.loader()
assert captured.is_current()
headless.clear_current()
assert not headless.is_current() and not captured.is_current()
captured.make_current()
assert headless.is_current()
other = moderngl.loader(headless=True)
assert other.is_current() and not headless.is_current() and not captured.is_current()
headless.make_current()
other.release()
captured.release()
assert headless.is_current() and not other.is_current() and captured.is_current()
render()
third.release('context')
headless.release()
print('ok', flush=True)
''')
