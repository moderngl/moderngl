import os

import moderngl
import pygame

os.environ['SDL_WINDOWS_DPI_AWARENESS'] = 'permonitorv2'
pygame.display.init()
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG, 1)

pygame.init()
pygame.display.set_mode((480, 270), flags=pygame.OPENGL | pygame.DOUBLEBUF, vsync=True)

ctx = moderngl.get_context()

large = ctx.texture((1920, 1080), 'rgba8unorm')

ctx.shaders['fullscreen.vert'] = '''
    #version 330 core

    vec2 vertices[3] = vec2[](
        vec2(-1.0, -1.0),
        vec2(3.0, -1.0),
        vec2(-1.0, 3.0)
    );

    out vec2 v_uv;

    void main() {
        gl_Position = vec4(vertices[gl_VertexID], 0.0, 1.0);
        v_uv = vertices[gl_VertexID] * 0.5 + 0.5;
    }
'''

ctx.shaders['scene.frag'] = '''
    #version 330 core

    uniform float time;

    in vec2 v_uv;

    layout (location = 0) out vec4 out_color;

    void main() {
        vec2 grid = step(0.5, fract(v_uv * 64.0 + vec2(time * 0.1, 0.0)));
        vec3 color = mix(vec3(0.1, 0.2, 0.6), vec3(0.9, 0.6, 0.2), abs(grid.x - grid.y));
        float marker = step(0.85, v_uv.y) * step(v_uv.x, 0.15);
        out_color = vec4(mix(color, vec3(1.0, 0.0, 0.0), marker), 1.0);
    }
'''

ctx.shaders['downscale.frag'] = '''
    #version 330 core

    uniform sampler2D Texture;

    in vec2 v_uv;

    layout (location = 0) out vec4 out_color;

    void main() {
        vec2 texel = 1.0 / vec2(textureSize(Texture, 0));
        vec4 color = vec4(0.0);
        color += texture(Texture, v_uv + texel * vec2(-1.0, -1.0));
        color += texture(Texture, v_uv + texel * vec2(1.0, -1.0));
        color += texture(Texture, v_uv + texel * vec2(-1.0, 1.0));
        color += texture(Texture, v_uv + texel * vec2(1.0, 1.0));
        out_color = color * 0.25;
    }
'''

scene = ctx.pipeline(
    'fullscreen.vert',
    'scene.frag',
    uniforms={'time': 'float'},
    vertex_array=ctx.empty_vertex_array,
    vertices=3,
    framebuffer=ctx.framebuffer([large]),
)

downscale = ctx.pipeline(
    'fullscreen.vert',
    'downscale.frag',
    samplers={'Texture': 0},
    vertex_array=ctx.empty_vertex_array,
    vertices=3,
    framebuffer=ctx.screen,
    resources=ctx.resources(samplers={0: ctx.sampler(large, wrap_x='clamp_to_edge', wrap_y='clamp_to_edge')}),
)

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

    ctx.start_frame()
    scene['time'] = pygame.time.get_ticks() / 1000.0
    scene.run()
    downscale.run()
    ctx.end_frame()

    pygame.display.flip()

pygame.quit()
