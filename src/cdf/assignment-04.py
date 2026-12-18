#! python3
"""Fixed ripple target; sequential geometric carving of a flat clay bed.

The pure-Python solver is also importable for numerical checks. The final
section converts the results into Grasshopper/Rhino geometry when run in GH.
"""
import math

BOARD = 170.0
STOCK_THICKNESS = 16.0
WAVE_SPEED = 42.0
ATTENUATION_LENGTH = 135.0
GRID_COUNT = 168
DEFAULT_SOURCES = [(0, BOARD, 53, 3.4, 106), (BOARD, BOARD, 39, 1.5, 78),
                   (0, 0, 18, 2.2, 36), (BOARD, 0, 36, 2.2, 72)]


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


def smooth(value):
    value = clamp(value, 0.0, 1.0)
    return value * value * (3.0 - 2.0 * value)


def wave_height(distance, elapsed, wavelength, amplitude, packet_length):
    behind_front = WAVE_SPEED * elapsed - distance
    if behind_front <= 0.0 or behind_front >= packet_length:
        return 0.0
    edge_width = min(wavelength / 4.0, packet_length / 2.0)
    envelope = smooth(min(behind_front, packet_length - behind_front) / edge_width)
    return (amplitude * envelope * math.exp(-distance / ATTENUATION_LENGTH)
            * math.cos(2.0 * math.pi * behind_front / wavelength))


def ripple(x, y, sources, elapsed):
    return sum(wave_height(math.hypot(x - sx, y - sy), elapsed, wavelength,
                           amplitude, length)
               for sx, sy, wavelength, amplitude, length in sources)


def sample_height(heights, x, y, count, step):
    gx, gy = clamp(x / step, 0, count - 1), clamp(y / step, 0, count - 1)
    c, r = min(int(gx), count - 2), min(int(gy), count - 2)
    u, v = gx - c, gy - r
    a = r * count + c
    return ((1 - v) * ((1 - u) * heights[a] + u * heights[a + 1])
            + v * ((1 - u) * heights[a + count] + u * heights[a + count + 1]))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cutter_axes(tangent, pitch, roll):
    """X follows the stroke, Y points left, Z is the tilted tool axis."""
    tx, ty = tangent
    p, r = math.radians(pitch), math.radians(roll)
    x = (tx * math.cos(p), ty * math.cos(p), -math.sin(p))
    y0 = (-ty, tx, 0.0)
    z0 = (tx * math.sin(p), ty * math.sin(p), math.cos(p))
    y = tuple(math.cos(r) * a + math.sin(r) * b for a, b in zip(y0, z0))
    z = tuple(-math.sin(r) * a + math.cos(r) * b for a, b in zip(y0, z0))
    return x, y, z


def tool_pose(x, y, tip_z, tangent, pitch, roll, radius):
    """Ellipsoid cutter positioned so its lowest point is the requested tip.
    The asymmetric semiaxes make tool orientation affect the cut envelope.
    """
    axes = cutter_axes(tangent, pitch, roll)
    radii = (radius * 0.72, radius, radius * 1.35)
    covariance = [[sum(s * s * axis[i] * axis[j] for axis, s in zip(axes, radii))
                   for j in range(3)] for i in range(3)]
    inverse = [[sum(axis[i] * axis[j] / (s * s) for axis, s in zip(axes, radii))
                for j in range(3)] for i in range(3)]
    support = math.sqrt(covariance[2][2])
    center = tuple(p + covariance[i][2] / support for i, p in enumerate((x, y, tip_z)))
    return center, axes, radii, inverse, (math.sqrt(covariance[0][0]), math.sqrt(covariance[1][1]))


def path_samples(sources, time, spacing, tool_step, reverse):
    """Trough-centred quarter-circle paths within each finite wave packet."""
    paths = []
    front = WAVE_SPEED * time
    for source_index, (sx, sy, wave, amplitude, packet) in enumerate(sources):
        if amplitude <= 0.0:
            continue
        radial_spacing = wave * spacing
        phase = wave / 2.0
        while phase < packet:
            distance = front - phase
            if distance > tool_step:
                # Each corner points into the board; clip arcs against the square.
                start = math.atan2(BOARD / 2.0 - sy, BOARD / 2.0 - sx) - math.pi / 4.0
                segments = max(2, int(math.ceil(distance * math.pi / 2.0 / tool_step)))
                run = []
                for i in range(segments + 1):
                    angle = start + i * (math.pi / 2.0) / segments
                    x, y = sx + distance * math.cos(angle), sy + distance * math.sin(angle)
                    if -1e-8 <= x <= BOARD + 1e-8 and -1e-8 <= y <= BOARD + 1e-8:
                        run.append((clamp(x, 0, BOARD), clamp(y, 0, BOARD),
                                    (-math.sin(angle), math.cos(angle))))
                    elif run:
                        if len(run) > 1:
                            paths.append((source_index, phase, run))
                        run = []
                if len(run) > 1:
                    paths.append((source_index, phase, run))
            phase += radial_spacing
    return list(reversed(paths)) if reverse else paths


def cell_range(center, radius, step, count):
    return range(max(0, int(math.floor((center - radius) / step))),
                 min(count, int(math.ceil((center + radius) / step)) + 1))


def simulate(sources=DEFAULT_SOURCES, time=3.30, depth=1.8, radius=6.0,
             pitch=12.0, roll=20.0, pileup=0.65, progress=1.0, spacing=1.0,
             reverse=False, count=GRID_COUNT):
    """Return a target and a sequentially cut height field, both in millimetres.

    At each stroke the penetration is relative to the clay left by earlier
    strokes. A sampled oriented cutter envelope removes material. A controllable
    fraction of that removed volume is placed beside the groove after the cut.
    """
    step = BOARD / (count - 1)
    target = [ripple(c * step, r * step, sources, time)
              for r in range(count) for c in range(count)]
    current = [0.0] * (count * count)
    # Trapezoidal area weights preserve the volume integral at the board edge.
    weights = [(0.5 if c in (0, count - 1) else 1.0)
               * (0.5 if r in (0, count - 1) else 1.0)
               for r in range(count) for c in range(count)]
    paths = path_samples(sources, time, spacing, min(radius * 0.4, 1.25), reverse)
    stages, executed, poses, depths = [], [], [], []
    removed_total = deposited_total = 0.0
    total_progress = clamp(progress, 0, 1) * len(paths)
    negative_peak = max(0.1, -min(target))
    for index, (source_index, phase, path) in enumerate(paths):
        fraction = clamp(total_progress - index, 0, 1)
        if fraction <= 0 or depth <= 0:
            break
        original = current[:]
        cut = {}
        ridge = {}
        stroke_poses, stroke_depths, contact = [], [], []
        n = min(len(path), max(1, int(math.ceil(fraction * len(path)))))
        for i, (x, y, tangent) in enumerate(path[:n]):
            # Combined wave interference controls the requested local depth.
            relative = clamp(-ripple(x, y, sources, time) / negative_peak, 0, 1)
            end_fade = smooth(min(i, len(path) - 1 - i) / max(1.0, radius / step))
            cut_depth = depth * (0.35 + 0.65 * relative) * end_fade
            surface = sample_height(original, x, y, count, step)
            tip = max(-STOCK_THICKNESS + 2.0, surface - cut_depth)
            pose = tool_pose(x, y, tip, tangent, pitch, roll, radius)
            center, axes, radii, inv, bounds = pose
            contact.append((x, y, tip))
            stroke_poses.append(pose)
            stroke_depths.append(max(0.0, surface - tip))
            if cut_depth <= 1e-8:
                continue
            cx, cy, cz = center
            ax, ay = bounds
            a = inv[2][2]
            for row in cell_range(cy, ay, step, count):
                dy = row * step - cy
                for col in cell_range(cx, ax, step, count):
                    dx = col * step - cx
                    b = inv[0][2] * dx + inv[1][2] * dy
                    c = inv[0][0] * dx * dx + 2 * inv[0][1] * dx * dy + inv[1][1] * dy * dy - 1
                    discriminant = b * b - a * c
                    if discriminant < 0:
                        continue
                    k = row * count + col
                    lowest = max(-STOCK_THICKNESS + 2.0, cz + (-b - math.sqrt(discriminant)) / a)
                    if lowest < original[k]:
                        cut[k] = min(cut.get(k, original[k]), lowest)
            # The material is pushed to the side selected by roll. Neutral roll
            # produces equal ridges; stronger roll favours the opposite side.
            side_bias = clamp(roll / 45.0, -0.85, 0.85)
            nx, ny = -tangent[1], tangent[0]
            for side, side_weight in ((1, (1 - side_bias) / 2), (-1, (1 + side_bias) / 2)):
                offset = 1.12 * radius
                rx, ry = x + side * nx * offset, y + side * ny * offset
                sigma = max(step * 0.85, radius * 0.38)
                for row in cell_range(ry, sigma * 2.1, step, count):
                    for col in cell_range(rx, sigma * 2.1, step, count):
                        k = row * count + col
                        d2 = (col * step - rx) ** 2 + (row * step - ry) ** 2
                        ridge[k] = ridge.get(k, 0.0) + side_weight * cut_depth * math.exp(-d2 / (2 * sigma * sigma))
        removed = sum((original[k] - z) * weights[k] for k, z in cut.items())
        previous_cut_overlap = sum(weights[k] for k in cut if original[k] < -0.05) * step * step
        previous_ridge_cut = sum(weights[k] for k in cut if original[k] > 0.05) * step * step
        for k, z in cut.items():
            current[k] = z
        # Place displaced volume outside the active cutter footprint, onto the
        # current surface. Later strokes can remove these ridges again.
        available = {k: w for k, w in ridge.items() if k not in cut}
        norm = sum(w * weights[k] for k, w in available.items())
        deposit = removed * pileup if norm > 0 else 0.0
        if norm > 0:
            for k, w in available.items():
                current[k] += deposit * w / norm
        removed_total += removed * step * step
        deposited_total += deposit * step * step
        stages.append(dict(stroke=index + 1, source=source_index + 1,
                           removed_mm3=removed * step * step,
                           deposited_mm3=deposit * step * step,
                           recut_trough_mm2=previous_cut_overlap,
                           recut_ridge_mm2=previous_ridge_cut,
                           min_height=min(current), max_height=max(current)))
        executed.append(contact)
        poses.append(stroke_poses)
        depths.append(stroke_depths)
    net = sum(z * w for z, w in zip(current, weights)) * step * step
    return dict(target=target, clay=current, paths=paths, contacts=executed, poses=poses,
                depths=depths, stages=stages, removed=removed_total, deposited=deposited_total,
                net=net, step=step, count=count)


def make_mesh(heights, count, Rhino):
    """Closed regular top mesh, outward side walls and flat base."""
    mesh = Rhino.Geometry.Mesh()
    step = BOARD / (count - 1)
    for row in range(count):
        for col in range(count):
            mesh.Vertices.Add(col * step, row * step, heights[row * count + col])
    stride = count - 1
    for row in range(stride):
        for col in range(stride):
            a = row * count + col
            mesh.Faces.AddFace(a, a + 1, a + count + 1, a + count)
    rim = list(range(stride))
    rim += [i * count + stride for i in range(stride)]
    rim += [stride * count + i for i in range(stride, 0, -1)]
    rim += [i * count for i in range(stride, 0, -1)]
    base = mesh.Vertices.Count
    for index in rim:
        row, col = divmod(index, count)
        mesh.Vertices.Add(col * step, row * step, -STOCK_THICKNESS)
    bottom = mesh.Vertices.Add(BOARD / 2, BOARD / 2, -STOCK_THICKNESS)
    for i, current in enumerate(rim):
        j = (i + 1) % len(rim)
        mesh.Faces.AddFace(current, base + i, base + j, rim[j])
        mesh.Faces.AddFace(bottom, base + j, base + i)
    mesh.Normals.ComputeNormals()
    mesh.Compact()
    return mesh


def gh_outputs(result, guide, Rhino):
    g = Rhino.Geometry
    relief = make_mesh(result['clay'], result['count'], Rhino)
    target_mesh = make_mesh(result['target'], result['count'], Rhino)
    paths, tcp, axes_visual, guides, cutters = [], [], [], [], []
    depth_values = []
    for contact, poses, depths in zip(result['contacts'], result['poses'], result['depths']):
        if len(contact) >= 2:
            paths.append(g.PolylineCurve([g.Point3d(*p) for p in contact]))
        for i, (pose, depth) in enumerate(zip(poses, depths)):
            center, axes, radii, _, _ = pose
            p = g.Point3d(*center)
            x, y, z = [g.Vector3d(*a) for a in axes]
            plane = g.Plane(p, x, y)
            tcp.append(plane)
            depth_values.append(depth)
            # Sample axis glyphs sparsely; the actual TCP output has all planes.
            if i % max(1, len(poses) // 6) == 0:
                axes_visual.extend([g.LineCurve(p, p + x * 4), g.LineCurve(p, p + y * 4),
                                    g.LineCurve(p, p + z * 9)])
        if poses:
            center, axes, radii, _, _ = poses[len(poses) // 2]
            plane = g.Plane(g.Point3d(*center), g.Vector3d(*axes[0]), g.Vector3d(*axes[1]))
            tool = g.Sphere(g.Point3d(*center), 1.0).ToBrep()
            tool.Transform(g.Transform.Scale(plane, *radii))
            cutters.append(tool)
    if guide >= 1:
        # Lift the display traces just above the carved surface. The Paths
        # output retains the real tip trajectories, including their depth.
        for contact in result['contacts']:
            if len(contact) >= 2:
                points = [g.Point3d(x, y, sample_height(result['clay'], x, y, result['count'],
                                                       result['step']) + 0.5)
                          for x, y, _ in contact]
                guides.append(g.PolylineCurve(points))
    if guide >= 2:
        guides.extend(axes_visual + cutters)
    if guide >= 3:
        reference = target_mesh.DuplicateMesh()
        reference.Transform(g.Transform.Translation(190, 0, 0))
        guides.append(reference)
    return relief, target_mesh, paths, tcp, depth_values, guides


def parameter(name, default):
    value = globals().get(name)
    return default if value is None else float(value)


# The GH wrapper uses precisely the same solver as the standalone audit.
if 'UL_wave' in globals():
    import Rhino
    sources = []
    for prefix, (x, y, wave, amplitude, length) in zip(('UL', 'UR', 'LL', 'LR'), DEFAULT_SOURCES):
        sources.append((x, y, parameter(prefix + '_wave', wave),
                        parameter(prefix + '_height', amplitude), parameter(prefix + '_length', length)))
    elapsed = parameter('Time', 3.3)
    result = simulate(sources, elapsed, parameter('Depth', 1.8), parameter('Radius', 6),
                      parameter('Pitch', 12), parameter('Roll', 20), parameter('Pileup', 0.65),
                      parameter('Progress', 1), parameter('Spacing', 1), parameter('Reverse', 0) >= 0.5)
    Relief, Target, Paths, TCP, Depths, Guides = gh_outputs(result, parameter('Guide', 0), Rhino)
    StrokeID = [index + 1 for index, poses in enumerate(result['poses']) for _ in poses]
    StrokeReport = ['Stroke {} | Source {} | cut {:.0f} mm3 | displaced {:.0f} mm3 | re-cut trough {:.0f} / ridge {:.0f} mm2'.format(
        stage['stroke'], stage['source'], stage['removed_mm3'], stage['deposited_mm3'],
        stage['recut_trough_mm2'], stage['recut_ridge_mm2']) for stage in result['stages']]
    Summary = ('FIXED TARGET {:.2f}s | {}/{} strokes\n'
               'Clay height {:.2f} to {:.2f} mm\n'
               'Removed {:.1f} / displaced {:.1f} mm3\n'
               'Re-cut older troughs {:.1f} mm2 / ridges {:.1f} mm2').format(
        elapsed, len(result['stages']), len(result['paths']), min(result['clay']), max(result['clay']),
        result['removed'], result['deposited'], sum(s['recut_trough_mm2'] for s in result['stages']),
        sum(s['recut_ridge_mm2'] for s in result['stages']))
