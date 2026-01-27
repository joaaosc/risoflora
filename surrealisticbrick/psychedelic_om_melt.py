import math
import time
import ctypes

import pyglet
from pyglet import gl

import moderngl

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_OK = True
except Exception:
    PIL_OK = False


TILE_HEX = "#3e4533"  # marrom escuro do azulejo
WINDOW_W, WINDOW_H = 1100, 750


def hex_to_rgb01(h: str):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def make_om_rgba(size=1024):
    """RGBA bytes com 🕉️ centralizado (Pillow recomendado)."""
    if PIL_OK:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        font = None
        candidates = [
            "/System/Library/Fonts/Apple Color Emoji.ttc",
            "/System/Library/Fonts/Supplemental/Apple Color Emoji.ttc",
            "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
            "/usr/share/fonts/truetype/noto/NotoEmoji-Regular.ttf",
            "C:\\Windows\\Fonts\\seguiemj.ttf",
        ]
        for p in candidates:
            try:
                font = ImageFont.truetype(p, int(size * 0.62))
                break
            except Exception:
                pass
        if font is None:
            font = ImageFont.load_default()

        txt = "🕉️"
        cx = cy = size // 2

        # glow suave atrás do símbolo
        for k in range(14, 0, -1):
            a = int(16 * (k / 14.0))
            d.text((cx, cy), txt, font=font, fill=(255, 255, 255, a), anchor="mm")

        d.text((cx, cy), txt, font=font, fill=(255, 255, 255, 255), anchor="mm")
        return img.tobytes()

    # fallback simples caso Pillow não exista
    import numpy as np
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    cx = cy = size / 2.0
    for y in range(size):
        for x in range(size):
            dx = (x - cx) / (size * 0.5)
            dy = (y - cy) / (size * 0.5)
            r = math.sqrt(dx * dx + dy * dy)
            a = 0.0
            a += 1.0 if abs(r - 0.25) < 0.03 else 0.0
            a += 1.0 if r < 0.07 and dy < -0.10 else 0.0
            a = min(a, 1.0)
            arr[y, x, 0:3] = 255
            arr[y, x, 3] = int(255 * a)
    return arr.tobytes()


class App(pyglet.window.Window):
    def __init__(self):
        super().__init__(width=WINDOW_W, height=WINDOW_H, caption="Psychedelic Om — Melt", resizable=True)
        self.ctx = moderngl.create_context()
        self.start_time = time.perf_counter()

        # Fullscreen quad
        self.quad = self.ctx.buffer(
            data=(ctypes.c_float * 16)(
                -1.0, -1.0, 0.0, 0.0,
                 1.0, -1.0, 1.0, 0.0,
                -1.0,  1.0, 0.0, 1.0,
                 1.0,  1.0, 1.0, 1.0,
            )
        )

        # textura do símbolo
        om_bytes = make_om_rgba(1024)
        self.om_tex = self.ctx.texture((1024, 1024), 4, data=om_bytes)
        self.om_tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.om_tex.build_mipmaps()

        # ping-pong feedback
        self._alloc_fbos(self.width, self.height)
        self._build_shaders()

        pyglet.clock.schedule_interval(self._tick, 1 / 60.0)

    def _alloc_fbos(self, w, h):
        def tex():
            t = self.ctx.texture((w, h), 4, dtype="f1")
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            return t

        # main
        self.main_tex = tex()
        self.fbo_main = self.ctx.framebuffer(color_attachments=[self.main_tex])

        # accum ping-pong
        self.accum_a = tex()
        self.accum_b = tex()
        self.fbo_accum_a = self.ctx.framebuffer(color_attachments=[self.accum_a])
        self.fbo_accum_b = self.ctx.framebuffer(color_attachments=[self.accum_b])

        # bright + blur
        self.bright_tex = tex()
        self.fbo_bright = self.ctx.framebuffer(color_attachments=[self.bright_tex])

        self.blur_a = tex()
        self.blur_b = tex()
        self.fbo_blur_a = self.ctx.framebuffer(color_attachments=[self.blur_a])
        self.fbo_blur_b = self.ctx.framebuffer(color_attachments=[self.blur_b])

    def _release_fbos(self):
        for obj in [
            self.main_tex, self.fbo_main,
            self.accum_a, self.accum_b, self.fbo_accum_a, self.fbo_accum_b,
            self.bright_tex, self.fbo_bright,
            self.blur_a, self.blur_b, self.fbo_blur_a, self.fbo_blur_b,
        ]:
            try:
                obj.release()
            except Exception:
                pass

    def _build_shaders(self):
        vshader = """
        #version 330
        in vec2 in_pos;
        in vec2 in_uv;
        out vec2 v_uv;
        void main() {
            v_uv = in_uv;
            gl_Position = vec4(in_pos, 0.0, 1.0);
        }
        """

        tile_r, tile_g, tile_b = hex_to_rgb01(TILE_HEX)

        # Pass 1: cena base (azulejo + halo forte + símbolo)
        f_main = f"""
        #version 330
        uniform float u_time;
        uniform vec2  u_res;
        uniform sampler2D u_om;
        out vec4 fragColor;
        in vec2 v_uv;

        float hash(vec2 p) {{
            p = fract(p * vec2(123.34, 345.45));
            p += dot(p, p + 34.345);
            return fract(p.x * p.y);
        }}
        float noise(vec2 p) {{
            vec2 i = floor(p);
            vec2 f = fract(p);
            float a = hash(i);
            float b = hash(i + vec2(1.0, 0.0));
            float c = hash(i + vec2(0.0, 1.0));
            float d = hash(i + vec2(1.0, 1.0));
            vec2 u = f*f*(3.0-2.0*f);
            return mix(a,b,u.x) + (c-a)*u.y*(1.0-u.x) + (d-b)*u.x*u.y;
        }}
        vec3 hsv2rgb(vec3 c) {{
            vec4 K = vec4(1., 2./3., 1./3., 3.);
            vec3 p = abs(fract(c.xxx + K.xyz)*6. - K.www);
            return c.z * mix(K.xxx, clamp(p - K.xxx, 0., 1.), c.y);
        }}

        void main() {{
            vec2 uv = v_uv;
            vec2 p = uv - 0.5;
            float aspect = u_res.x / u_res.y;
            p.x *= aspect;

            float t = u_time;

            // warp forte (já “alucinado” antes do feedback)
            float n1 = noise(p*3.0 + vec2(0.0, t*0.55));
            float n2 = noise(p*9.0 - vec2(t*0.45, 0.0));
            float n3 = noise(p*17.0 + vec2(t*0.21, t*0.13));
            vec2 warp = vec2(n1-0.5, n2-0.5) * (0.16 + 0.06*sin(t*0.9)) + vec2(n3-0.5) * 0.08;
            vec2 pw = p + warp;

            float r = length(pw);
            float ang = atan(pw.y, pw.x);

            // azulejo base
            vec3 tile = vec3({tile_r:.6f}, {tile_g:.6f}, {tile_b:.6f});
            float grit = noise(p*10.0 + t*0.05) * 0.08 + noise(p*35.0) * 0.035;
            tile += grit;

            // halo MUITO forte (anel + “chamas”)
            float ring1 = smoothstep(0.52, 0.30, r) - smoothstep(0.78, 0.60, r);
            float ring2 = smoothstep(0.30, 0.14, r) - smoothstep(0.44, 0.28, r);
            float flame = noise(vec2(ang*3.0, r*10.0) + vec2(t*0.55, -t*0.30));
            flame = pow(flame, 1.35);

            float ring = ring1 * (0.70 + 1.10*flame) + ring2 * 0.50;

            // ciclagem roxo/azul + variações rápidas tipo LSD
            float hue = 0.69
                + 0.10*sin(t*0.55 + ang*2.0)
                + 0.06*sin(t*1.10 + r*10.0)
                + 0.04*(noise(vec2(ang*2.0, r*6.0) + t*0.35)-0.5);

            vec3 halo = hsv2rgb(vec3(hue, 0.96, 1.0));
            halo *= ring * (1.9 + 1.2*sin(t*0.8));

            // glow central
            float core = smoothstep(0.40, 0.00, r);
            vec3 coreCol = hsv2rgb(vec3(0.72, 0.75, 0.45)) * core * 0.70;

            // símbolo (aberração cromática + wobble)
            vec2 texUv = uv;
            float wob = 0.006*(noise(p*20.0 + t*1.2)-0.5) + 0.004*sin(t*2.0 + r*14.0);
            texUv += vec2(wob, -wob);

            float ca = 0.0045 + 0.0030*sin(t*0.9);
            vec4 s0 = texture(u_om, texUv);
            float tr = texture(u_om, texUv + vec2( ca, 0.0)).r;
            float tg = s0.g;
            float tb = texture(u_om, texUv + vec2(-ca, 0.0)).b;
            vec4 sym = vec4(tr, tg, tb, s0.a);

            float pulse = 0.88 + 0.12*sin(t*1.35);
            vec3 symCol = sym.rgb * (1.20*pulse);

            // composição
            vec3 col = tile;
            col += halo;
            col += coreCol;
            col += symCol * sym.a;

            // vinheta + scanlines
            float vig = smoothstep(1.1, 0.18, length(p));
            float scan = 0.018*sin((uv.y*u_res.y)*1.05 + t*9.0);
            col *= (vig + scan);

            fragColor = vec4(col, 1.0);
        }}
        """

        # Pass 2: FEEDBACK “DERRETIDO”
        # - reamostra o frame anterior com UVs distorcidas + drift
        # - mistura com o frame atual
        # - reforça highlights (para trilhas intensas)
        f_feedback_melt = """
        #version 330
        uniform sampler2D u_curr;
        uniform sampler2D u_prev;
        uniform float u_time;
        uniform vec2  u_res;

        // parâmetros artísticos
        uniform float u_decay;    // persistência do passado
        uniform float u_melt;     // força do derretimento (UV warp)
        uniform float u_push;     // quanto o frame atual empurra no acumulado

        out vec4 fragColor;
        in vec2 v_uv;

        float hash(vec2 p) {
            p = fract(p * vec2(123.34, 345.45));
            p += dot(p, p + 34.345);
            return fract(p.x * p.y);
        }
        float noise(vec2 p) {
            vec2 i = floor(p);
            vec2 f = fract(p);
            float a = hash(i);
            float b = hash(i + vec2(1.0, 0.0));
            float c = hash(i + vec2(0.0, 1.0));
            float d = hash(i + vec2(1.0, 1.0));
            vec2 u = f*f*(3.0-2.0*f);
            return mix(a,b,u.x) + (c-a)*u.y*(1.0-u.x) + (d-b)*u.x*u.y;
        }

        void main() {
            vec2 uv = v_uv;
            vec2 p = uv - 0.5;
            float aspect = u_res.x / u_res.y;
            p.x *= aspect;

            float t = u_time;

            // fluxo “líquido” (campo vetorial baratinho)
            float n1 = noise(p*2.5 + vec2(t*0.18, -t*0.12));
            float n2 = noise(p*6.0 + vec2(-t*0.15, t*0.20));
            float n3 = noise(p*12.0 + vec2(t*0.10, t*0.07));

            vec2 flow = vec2(n1-0.5, n2-0.5);
            flow += vec2(n3-0.5) * 0.65;

            // drift vertical sutil (escorrendo)
            flow += vec2(0.0, -0.08);

            // warp nas UVs ao reamostrar o frame anterior (a mágica do “melt”)
            vec2 duv = flow * u_melt * (0.006 + 0.004*sin(t*0.7));
            vec2 uv_prev = uv + duv;

            // clamp (evita bordas pretas muito agressivas)
            uv_prev = clamp(uv_prev, vec2(0.002), vec2(0.998));

            // leve aberração cromática no próprio feedback
            float ca = (0.0015 + 0.0015*sin(t*0.9)) * (0.6 + 0.4*noise(p*9.0 + t));
            vec3 prev;
            prev.r = texture(u_prev, uv_prev + vec2( ca, 0.0)).r;
            prev.g = texture(u_prev, uv_prev).g;
            prev.b = texture(u_prev, uv_prev + vec2(-ca, 0.0)).b;

            vec3 curr = texture(u_curr, uv).rgb;

            // reforça highlights do prev (trilhas “LSD-ish”)
            float prev_l = max(max(prev.r, prev.g), prev.b);
            float glow_boost = 0.85 + 0.70*smoothstep(0.55, 1.15, prev_l);

            // mistura: passado derretido + empurrão do presente
            vec3 accum = prev * (u_decay * glow_boost);
            accum = max(accum, curr * u_push);              // mantém detalhes atuais
            accum = mix(accum, accum + curr, 0.08);         // “energia” extra

            fragColor = vec4(accum, 1.0);
        }
        """

        # Pass 3: bright extract para bloom (threshold mais baixo)
        f_bright = """
        #version 330
        uniform sampler2D u_tex;
        out vec4 fragColor;
        in vec2 v_uv;
        void main() {
            vec3 c = texture(u_tex, v_uv).rgb;
            float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
            float m = smoothstep(0.55, 0.95, l);   // mais fácil gerar bloom
            fragColor = vec4(c * m, 1.0);
        }
        """

        # Pass 4: blur separável
        f_blur = """
        #version 330
        uniform sampler2D u_tex;
        uniform vec2 u_dir;
        uniform vec2 u_res;
        out vec4 fragColor;
        in vec2 v_uv;
        void main() {
            vec2 px = u_dir / u_res;
            vec3 sum = vec3(0.0);
            sum += texture(u_tex, v_uv - 6.0*px).rgb * 0.03;
            sum += texture(u_tex, v_uv - 3.0*px).rgb * 0.07;
            sum += texture(u_tex, v_uv - 1.5*px).rgb * 0.11;
            sum += texture(u_tex, v_uv).rgb         * 0.16;
            sum += texture(u_tex, v_uv + 1.5*px).rgb * 0.11;
            sum += texture(u_tex, v_uv + 3.0*px).rgb * 0.07;
            sum += texture(u_tex, v_uv + 6.0*px).rgb * 0.03;
            fragColor = vec4(sum, 1.0);
        }
        """

        # Pass 5: composição final (bloom forte + tonemap + leve shift)
        f_final = """
        #version 330
        uniform sampler2D u_base;
        uniform sampler2D u_bloom;
        uniform float u_time;
        out vec4 fragColor;
        in vec2 v_uv;

        vec3 tonemap(vec3 x) {
            x = max(x, vec3(0.0));
            return (x * (2.6 * x + 0.6)) / (x * (2.6 * x + 1.8) + 0.08);
        }

        void main() {
            vec3 base  = texture(u_base, v_uv).rgb;
            vec3 bloom = texture(u_bloom, v_uv).rgb;

            vec3 c = base + bloom * 2.10;  // BLOOM BEM FORTE

            // “color drift” global
            float t = u_time;
            c.r *= 1.0 + 0.05*sin(t*0.55);
            c.g *= 1.0 + 0.03*sin(t*0.65 + 1.1);
            c.b *= 1.0 + 0.06*sin(t*0.80 + 2.0);

            c = tonemap(c);
            fragColor = vec4(c, 1.0);
        }
        """

        self.prog_main = self.ctx.program(vertex_shader=vshader, fragment_shader=f_main)
        self.prog_fb = self.ctx.program(vertex_shader=vshader, fragment_shader=f_feedback_melt)
        self.prog_bright = self.ctx.program(vertex_shader=vshader, fragment_shader=f_bright)
        self.prog_blur = self.ctx.program(vertex_shader=vshader, fragment_shader=f_blur)
        self.prog_final = self.ctx.program(vertex_shader=vshader, fragment_shader=f_final)

        def vao_for(program):
            return self.ctx.vertex_array(program, [(self.quad, "2f 2f", "in_pos", "in_uv")])

        self.vao_main = vao_for(self.prog_main)
        self.vao_fb = vao_for(self.prog_fb)
        self.vao_bright = vao_for(self.prog_bright)
        self.vao_blur = vao_for(self.prog_blur)
        self.vao_final = vao_for(self.prog_final)

    def on_resize(self, width, height):
        super().on_resize(width, height)
        self.ctx.viewport = (0, 0, width, height)
        self._release_fbos()
        self._alloc_fbos(width, height)

    def _tick(self, dt):
        self.on_draw()

    def on_draw(self):
        t = time.perf_counter() - self.start_time
        w, h = self.width, self.height

        # Parâmetros “LSD-ish”
        decay = 0.965   # mais alto = trilhas mais persistentes
        melt  = 1.35    # força do derretimento (UV warp no feedback)
        push  = 1.05    # empurrão do frame atual no acumulado

        # 1) render base
        self.fbo_main.use()
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)

        self.om_tex.use(location=0)
        self.prog_main["u_time"].value = t
        self.prog_main["u_res"].value = (float(w), float(h))
        self.prog_main["u_om"].value = 0
        self.vao_main.render(mode=moderngl.TRIANGLE_STRIP)

        # 2) feedback derretido: escreve em accum_b, lê accum_a
        self.fbo_accum_b.use()
        self.main_tex.use(location=0)
        self.accum_a.use(location=1)
        self.prog_fb["u_curr"].value = 0
        self.prog_fb["u_prev"].value = 1
        self.prog_fb["u_time"].value = t
        self.prog_fb["u_res"].value = (float(w), float(h))
        self.prog_fb["u_decay"].value = decay
        self.prog_fb["u_melt"].value = melt
        self.prog_fb["u_push"].value = push
        self.vao_fb.render(mode=moderngl.TRIANGLE_STRIP)

        # swap
        self.accum_a, self.accum_b = self.accum_b, self.accum_a
        self.fbo_accum_a, self.fbo_accum_b = self.fbo_accum_b, self.fbo_accum_a

        # 3) extrai bright
        self.fbo_bright.use()
        self.accum_a.use(location=0)
        self.prog_bright["u_tex"].value = 0
        self.vao_bright.render(mode=moderngl.TRIANGLE_STRIP)

        # 4) blur horizontal
        self.fbo_blur_a.use()
        self.bright_tex.use(location=0)
        self.prog_blur["u_tex"].value = 0
        self.prog_blur["u_dir"].value = (1.0, 0.0)
        self.prog_blur["u_res"].value = (float(w), float(h))
        self.vao_blur.render(mode=moderngl.TRIANGLE_STRIP)

        # 5) blur vertical
        self.fbo_blur_b.use()
        self.blur_a.use(location=0)
        self.prog_blur["u_tex"].value = 0
        self.prog_blur["u_dir"].value = (0.0, 1.0)
        self.prog_blur["u_res"].value = (float(w), float(h))
        self.vao_blur.render(mode=moderngl.TRIANGLE_STRIP)

        # 6) final
        self.ctx.screen.use()
        self.accum_a.use(location=0)
        self.blur_b.use(location=1)
        self.prog_final["u_base"].value = 0
        self.prog_final["u_bloom"].value = 1
        self.prog_final["u_time"].value = t
        self.vao_final.render(mode=moderngl.TRIANGLE_STRIP)


if __name__ == "__main__":
    try:
        pyglet.options["shadow_window"] = False
        pyglet.gl.Config(major_version=3, minor_version=3, double_buffer=True)
    except Exception:
        pass

    app = App()
    pyglet.app.run()

