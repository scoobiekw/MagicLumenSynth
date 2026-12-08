"""Host services: CPU work a module's manifest asks for ("services": ["light"]), since modules
have no Python of their own. The graph runner makes one of each per instance and, before the
instance's pass, calls `uniforms(params, unit)` and sets what it returns. `unit` is the first
texture unit after the instance's samplers (inputs and field-driven parameters), for a service
that binds a texture. params are the instance's current values, gliding ones included.

light   The instance's Light, from its `light` and `wavelength` parameters, rebuilt only when
        they change (so at most once a frame, also while one glides). Sets:
          vec3 light_color    the Light's own white: linear Rec.709, luminance 1
          float light_lambda  its wavelength in nm: what one fringe of path difference is
        Laser only for now; the other Lights (#51) add the spectral table here.
"""
from . import spectral


class LightService:
    def __init__(self, ctx):
        self.ctx = ctx
        self._key = None
        self._uniforms = {}

    def uniforms(self, params, unit):
        key = (params["light"], params["wavelength"])
        if key != self._key:
            wavelength = float(params["wavelength"])
            self._uniforms = {"light_color": tuple(float(v) for v in spectral.line_color(wavelength)),
                              "light_lambda": wavelength}
            self._key = key
        return self._uniforms

    def release(self):
        pass


SERVICES = {"light": LightService}
