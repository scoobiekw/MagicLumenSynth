"""Host services: CPU work a module's manifest asks for ("services": ["light"]), since modules
have no Python of their own. The graph runner makes one of each per instance and, before the
instance's pass, calls `uniforms(params, unit)` and sets what it returns. `unit` is the first
texture unit after the instance's samplers (inputs and field-driven parameters), for a service
that binds a texture. params are the instance's current values, gliding ones included, with
parameters that follow the host (the Stage white) filled in.

light   The instance's Light: its spectral table (spectral.py), from the `light`, `wavelength`,
        `wavelength_2`, `bandwidth` and `temperature` parameters, rebuilt only when one the
        Light uses changes (so at most once a frame, also while one glides). Sets:
          sampler2D light_table  the table, (TABLE_SIZE x 2) RGBA32F, linear, clamp-to-edge;
                                 row 0 Re E, row 1 Im E, as (r, g, b, luminance). Read texel
                                 centres: x = (u (TABLE_SIZE - 1) + 0.5) / TABLE_SIZE, y = 0.25
                                 or 0.75, u = delta / light_extent
          vec3 light_color       the Light's own white: linear Rec.709, luminance 1
          float light_lambda     the carrier wavelength in nm: what one fringe of path is
          float light_extent     the path difference (nm) the table spans
          int light_repeats      1: the table repeats every light_extent; 0: past it, E = 0
"""
import moderngl

from . import spectral

LIGHT_PARAMETERS = {"laser": ("wavelength",), "two_lines": ("wavelength", "wavelength_2"),
                    "band": ("wavelength", "bandwidth"), "white": ("temperature",)}


class LightService:
    def __init__(self, ctx):
        self.ctx = ctx
        self.texture = None
        self.builds = 0             # how many times the table has been built (tests, benches)
        self._key = None
        self._uniforms = {}

    def uniforms(self, params, unit):
        light = params["light"]
        key = (light, *(float(params[p]) for p in LIGHT_PARAMETERS[light]))
        if key != self._key:
            t = spectral.table(light, **dict(zip(LIGHT_PARAMETERS[light], key[1:])))
            if self.texture is None:
                self.texture = self.ctx.texture((spectral.TABLE_SIZE, 2), 4, dtype="f4")
                self.texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
                self.texture.repeat_x = self.texture.repeat_y = False        # clamp to edge
            self.texture.write(t.texels.tobytes())
            self._uniforms = {"light_color": t.color, "light_lambda": t.carrier_nm,
                              "light_extent": t.extent_nm, "light_repeats": int(t.repeats)}
            self._key = key
            self.builds += 1
        self.texture.use(unit)
        return {**self._uniforms, "light_table": unit}

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None


SERVICES = {"light": LightService}
