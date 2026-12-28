# Third-party dependencies

## Candidate scope

The software and the original ARC 36 sample are offered under GPL-3.0-only. The FOC_Pocket2 hardware fixture and related artwork have separate [private evaluation terms](samples/FOC_Pocket2/README.md). No license for a trademark, manufacturer asset collection or third-party board is implied.

The runtime installs upstream wheels, including bpy 4.5.3 (wheel metadata GPL-3.0), through pip. The STEP reader uses the cadquery-ocp wheels. The wrapper's metadata does not describe all embedded OCCT library terms. Retain upstream notices and review the corresponding source and redistribution obligations before shipping wheels, executables or an installer containing dependencies. The current source checkout contains no wheelhouse. Offline caches are for local testing.

- [Blender licensing](https://www.blender.org/about/license/)
- [Open CASCADE Technology licensing](https://dev.opencascade.org/resources/licensing)
- [GNU GPL v3](https://www.gnu.org/licenses/gpl-3.0.html)


Dependencies are installed locally from PyPI wheels. No runtime wheels, Blender installations, third-party board data, vendor model collections or external fonts are bundled in this repository. The sample board, its vector lettering and the socket geometry are produced by [the generator](tools/build_arc36.py).

The table links to each pinned release. Names in the last column are short metadata hints only. Consult the license texts and notices in the selected wheel, including any bundled native libraries. The pinned release and SHA-256 are recorded in each lock file.

Core components include [Blender Python](https://pypi.org/project/bpy/4.5.3/), [Gerbonara](https://pypi.org/project/gerbonara/1.5.0/), [Shapely](https://pypi.org/project/shapely/2.1.2/) and the optional [OCP STEP reader](https://pypi.org/project/cadquery-ocp-novtk/7.9.3.1.1/).

## [geo](requirements/geo.txt)

| Dependency | Version | Wheel metadata |
|---|---|---|
| [aiofiles](https://pypi.org/project/aiofiles/25.1.0/) | 25.1.0 | Apache-2.0 |
| [blinker](https://pypi.org/project/blinker/1.9.0/) | 1.9.0 | MIT License |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause |
| [Flask](https://pypi.org/project/Flask/3.1.3/) | 3.1.3 | BSD-3-Clause |
| [gerbonara](https://pypi.org/project/gerbonara/1.5.0/) | 1.5.0 | Apache Software License |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT |
| [h2](https://pypi.org/project/h2/4.4.1/) | 4.4.1 | MIT |
| [hpack](https://pypi.org/project/hpack/4.2.0/) | 4.2.0 | MIT |
| [Hypercorn](https://pypi.org/project/Hypercorn/0.18.0/) | 0.18.0 | MIT |
| [hyperframe](https://pypi.org/project/hyperframe/6.2.1/) | 6.2.1 | MIT |
| [itsdangerous](https://pypi.org/project/itsdangerous/2.2.0/) | 2.2.0 | BSD License |
| [Jinja2](https://pypi.org/project/Jinja2/3.1.6/) | 3.1.6 | BSD License |
| [MarkupSafe](https://pypi.org/project/MarkupSafe/3.0.4/) | 3.0.4 | BSD-3-Clause |
| [numpy](https://pypi.org/project/numpy/2.4.6/) | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [pillow](https://pypi.org/project/pillow/12.3.0/) | 12.3.0 | MIT-CMU |
| [priority](https://pypi.org/project/priority/2.0.0/) | 2.0.0 | MIT License |
| [Quart](https://pypi.org/project/Quart/0.22.0/) | 0.22.0 | MIT |
| [rtree](https://pypi.org/project/rtree/1.4.1/) | 1.4.1 | MIT |
| [setuptools](https://pypi.org/project/setuptools/80.9.0/) | 80.9.0 | MIT |
| [shapely](https://pypi.org/project/shapely/2.1.2/) | 2.1.2 | BSD 3-Clause |
| [Werkzeug](https://pypi.org/project/Werkzeug/3.1.9/) | 3.1.9 | BSD-3-Clause |
| [wheel](https://pypi.org/project/wheel/0.45.1/) | 0.45.1 | MIT License |
| [wsproto](https://pypi.org/project/wsproto/1.3.2/) | 1.3.2 | MIT |

## [studio](requirements/studio.txt)

| Dependency | Version | Wheel metadata |
|---|---|---|
| [bpy](https://pypi.org/project/bpy/4.5.3/) | 4.5.3 | GPL-3.0 |
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | MPL-2.0 |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/3.5.3/) | 3.5.3 | MIT |
| [Cython](https://pypi.org/project/Cython/3.3.2/) | 3.3.2 | Apache-2.0 |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause |
| [numpy](https://pypi.org/project/numpy/1.26.4/) | 1.26.4 | See wheel notices |
| [requests](https://pypi.org/project/requests/2.34.2/) | 2.34.2 | Apache-2.0 |
| [urllib3](https://pypi.org/project/urllib3/2.8.1/) | 2.8.1 | MIT |
| [zstandard](https://pypi.org/project/zstandard/0.26.0/) | 0.26.0 | BSD-3-Clause |

## [step](requirements/step.txt)

| Dependency | Version | Wheel metadata |
|---|---|---|
| [cadquery-ocp-novtk](https://pypi.org/project/cadquery-ocp-novtk/7.9.3.1.1/) | 7.9.3.1.1 | Apache-2.0 |
| [cadquery-ocp-proxy](https://pypi.org/project/cadquery-ocp-proxy/7.9.3.1.1/) | 7.9.3.1.1 | Apache-2.0 |
