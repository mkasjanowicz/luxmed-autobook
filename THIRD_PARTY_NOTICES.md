# Third-party notices and protocol provenance

LuxMed AutoBook is an independent, unofficial project. It is not affiliated with,
endorsed by, or supported by LUX MED. “LUX MED” and “Portal Pacjenta” identify the
external service; this project does not redistribute its logos, website assets,
patient data, or credentials.

## Adapted protocol implementation

The Python implementation in `app/providers/luxmed.py` adapts API request/response
structures and workflows documented by these MIT-licensed projects. It is a new
adapter, not an embedded copy of either complete application.

| Upstream | Inspected commit | Work adapted | Copyright / license |
| --- | --- | --- | --- |
| [dyrkin/luxmed-bot](https://github.com/dyrkin/luxmed-bot) | `a5b7abc83389e718651ce8c6dbb005e72ae694b0` | Mobile OAuth → portal session bootstrap; dictionaries; term fields; XSRF; lock/valuation/confirm/release; mobile Events; lazy day loading | Copyright (c) 2019 Yevhen Zadyra — MIT, complete notice in `licenses/dyrkin-luxmed-bot-MIT.txt` |
| [pawliczka/LuxmedSniper](https://github.com/pawliczka/LuxmedSniper) | `c1fa41844dee80a0b0180981d091d7a60f1bb26e` | Direct web login alternative; `terms/index`; group-based clinic filtering; patient-specific dictionaries | Copyright (c) 2020 Paweł Barań — MIT, complete notice in `licenses/pawliczka-LuxmedSniper-MIT.txt` |

Both original copyright and permission notices are retained in the distributed
source archive. Please retain this file and those notices in redistributed
copies or substantial adaptations of this implementation.

### Relevant upstream source files

- [LuxmedApi.scala](https://github.com/dyrkin/luxmed-bot/blob/a5b7abc83389e718651ce8c6dbb005e72ae694b0/api/src/main/scala/com/lbs/api/LuxmedApi.scala)
- [ApiBase.scala](https://github.com/dyrkin/luxmed-bot/blob/a5b7abc83389e718651ce8c6dbb005e72ae694b0/api/src/main/scala/com/lbs/api/ApiBase.scala)
- [ApiService.scala](https://github.com/dyrkin/luxmed-bot/blob/a5b7abc83389e718651ce8c6dbb005e72ae694b0/server/src/main/scala/com/lbs/server/service/ApiService.scala)
- [Booking request converters](https://github.com/dyrkin/luxmed-bot/blob/a5b7abc83389e718651ce8c6dbb005e72ae694b0/server/src/main/scala/com/lbs/server/util/package.scala)
- [Response and request models](https://github.com/dyrkin/luxmed-bot/tree/a5b7abc83389e718651ce8c6dbb005e72ae694b0/api/src/main/scala/com/lbs/api/json/model)
- [LuxmedSniper adapter](https://github.com/pawliczka/LuxmedSniper/blob/c1fa41844dee80a0b0180981d091d7a60f1bb26e/luxmed_sniper.py)

Inspection date: 2026-12-05. Upstream code is evidence of a protocol used by those
projects, **not an official API compatibility guarantee**.

## Dependencies

Python dependencies are installed through the project requirements files and
remain subject to their own licenses. Container base images and optional reverse
proxy images likewise retain their original licenses. No dependency source is
vendored into this project. A distributor shipping built images must preserve
notices required by their dependencies and chosen image contents.

## Bundled front-end library and map data

| Component | Version | Location | License |
| --- | --- | --- | --- |
| [Leaflet](https://leafletjs.com/) | 1.9.4 (npm `sha512-nxS1ynzJOmOlHp+iL3FyWqK89GtNL8U8rvlMOsQdTTssxZwCXh8N2NB3GDQOL+YR3XnWyZAxwQixURb+FA74PA==`) | `app/static/vendor/leaflet/` | BSD 2-Clause, complete notice in `licenses/leaflet-BSD-2-Clause.txt` |
| [Onest](https://github.com/simpals/onest) typeface | 2.001, variable, Latin and Latin Extended subsets (WOFF2) | `app/static/fonts/` | SIL Open Font License 1.1, Copyright 2021 The Onest Project Authors; complete license in `licenses/onest-OFL-1.1.txt` |

The font files are unmodified subsets served locally; no font is loaded from a third-party
host. Under the OFL they may be bundled with this MIT-licensed software but not sold on
their own. The application icons and `app/static/icons/mark.svg` are original project artwork
derived from the project logo.

The facility map loads raster tiles from the OpenStreetMap Foundation tile server
(`tile.openstreetmap.org`) only while the map is open, following its tile usage policy
(attribution on the map, origin-only Referer, browser caching). Map data © OpenStreetMap
contributors, available under the Open Database License.

## Intentional changes from upstream

- Correct timezone conversion with `Europe/Warsaw`, including winter/summer time;
  no fixed two-hour UTC subtraction.
- Final valuation checked before confirmation; missing price is never interpreted
  as zero, and referral or conflict workflows require the official portal.
- A timed-out confirmation is marked uncertain and is never blindly repeated.
- No request bodies, tokens, cookies, passwords, or patient response bodies are
  logged by the adapter.
- Session cookies and authorization are isolated per request, including when a
  single HTTP client serves multiple application sessions.
- Telephone, video, and in-person appointments are distinguished by the actual
  service catalog; unknown remote modalities are not assumed to be telephone.
