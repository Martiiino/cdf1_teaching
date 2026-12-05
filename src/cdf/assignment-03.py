"""Assignment 3. Inspect the final grain model in Rhino 8 or Grasshopper.

The GH and GHX definitions contain the payload. This readable source also
runs through Rhino 8 RunPythonScript beside assignment-03.ghx and verifies
the full payload without creating or changing any Rhino document objects.
"""
import base64
import hashlib
import json
import os
import re
import struct
import xml.etree.ElementTree as ET
import zlib

import Rhino as R
import System
from System.Drawing import Color


def payload_from_ghx():
    """Read the three literal payload declarations from the adjacent GHX."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assignment-03.ghx')
    for item in ET.parse(path).getroot().iter('item'):
        if item.get('name') != 'Text' or not item.text:
            continue
        try:
            source = base64.b64decode(item.text).decode('utf-8')
        except (ValueError, UnicodeError):
            continue
        if not source.startswith('EMBEDDED_MODEL = '):
            continue
        fields = []
        for name in ('EMBEDDED_MODEL', 'EMBEDDED_GRAINS', 'EMBEDDED_METADATA'):
            match = re.search(r"^" + name + r" = '([A-Za-z0-9+/=]+)'$", source, re.M)
            if not match:
                raise ValueError('Missing embedded field: ' + name)
            fields.append(match.group(1))
        return tuple(fields)
    raise ValueError('No assignment payload was found in the adjacent GHX.')


def read_payload(model_data, grain_data, metadata_data, validate_hash):
    model = R.FileIO.File3dm.FromByteArray(System.Convert.FromBase64String(model_data))
    if model is None:
        raise ValueError('The embedded Rhino preview could not be opened.')
    raw = zlib.decompress(base64.b64decode(grain_data))
    meta = json.loads(base64.b64decode(metadata_data).decode('utf-8'))
    signature, count = struct.unpack_from('<8sI', raw)
    if signature != b'GRAINS8\0' or count != meta['particles'] or len(raw) != 12 + count * 16:
        raise ValueError('The embedded XYZR header, count or length is inconsistent.')
    if validate_hash and hashlib.sha256(raw).hexdigest() != meta['binary_sha256']:
        raise ValueError('The embedded XYZR SHA-256 does not match.')
    return model, raw, meta, count


def inspect(model, raw, metadata, count, grain_index, preview):
    geometry, colors = [], []
    routes = 0
    for obj in model.Objects:
        g = obj.Geometry
        if isinstance(g, R.Geometry.Brep):
            geometry.append(g)
            colors.append(Color.FromArgb(190, 202, 207))
        elif isinstance(g, R.Geometry.Mesh):
            geometry.append(g)
            colors.append(Color.FromArgb(197, 149, 99))
        elif isinstance(g, R.Geometry.Curve):
            routes += 1
    index = min(count, max(1, int(grain_index or 1)))
    x, y, z, radius = struct.unpack_from('<4f', raw, 12 + (index - 1) * 16)
    if preview:
        stride = max(1, (count + 7999) // 8000)
        for i in range(0, count, stride):
            a, b, c = struct.unpack_from('<3f', raw, 12 + i * 16)
            geometry.append(R.Geometry.Point3d(a, b, c))
            colors.append(Color.FromArgb(133, 86, 51))
        geometry.append(R.Geometry.Sphere(R.Geometry.Point3d(x, y, z), radius).ToBrep())
        colors.append(Color.FromArgb(239, 94, 31))
    print('{:,} grains | {} route loops | Rhino 8'.format(count, routes))
    print('Single-track target: {:.2f} deg, {:.2f} mm crest'.format(
        metadata['single_track_flank_deg'], metadata['single_track_crest_mm']))
    print('Grain {:,}: X {:.4f}, Y {:.4f}, Z {:.4f}, R {:.4f} mm'.format(index, x, y, z, radius))
    print('Edge scatter: {:,} grains ({}%).'.format(metadata['fringe_count'], metadata['fringe_percentage']))
    print('Approximate fall and roll. The final state is embedded in this definition.')
    return geometry, colors


if R.RhinoApp.ExeVersion != 8:
    raise RuntimeError('Use Rhino 8.')
playing_in_gh = 'ghenv' in globals()
if playing_in_gh:
    fields = (EMBEDDED_MODEL, EMBEDDED_GRAINS, EMBEDDED_METADATA)
    check_hash = bool(Verify)
else:
    fields = payload_from_ghx()
    check_hash = True
model, raw, metadata, count = read_payload(*(fields + (check_hash,)))
geometry, colors = inspect(model, raw, metadata, count,
                           GrainIndex if playing_in_gh else count,
                           GrainPreview if playing_in_gh else False)
if check_hash:
    print('Embedded XYZR SHA-256 verified.')
