import math

PARTICLE_STYLES = ("Points", "Gaussian spheres", "Gaussian blur")
def style_particles(display, bounds, style, size):
    if style == "Points":
        display.Representation = "Points"
        display.PointSize = max(1., 4 * size)
    else:
        display.Representation = "Point Gaussian"
        display.ShaderPreset = "Sphere" if style == "Gaussian spheres" else "Gaussian Blur"
        display.Emissive = 0
        diagonal = math.hypot(*(bounds[i+1] - bounds[i] for i in (0, 2, 4)))
        display.GaussianRadius = max(1e-12, diagonal * size / 200)
