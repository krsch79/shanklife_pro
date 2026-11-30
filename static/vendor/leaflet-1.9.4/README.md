# Leaflet 1.9.4

Vendored upstream ES module, stylesheet and original images from the official
`leaflet@1.9.4` npm distribution. The package SHA512 was verified against its
published npm dist.integrity before copying these exact files. No local patches.
License: BSD-2-Clause, retained in LICENSE and the upstream source headers.

Source: https://registry.npmjs.org/leaflet/1.9.4
Project: https://github.com/Leaflet/Leaflet/tree/v1.9.4

The app loads this local code lazily for shot details. Only map tiles come from
OpenStreetMap; these use ordinary browser HTTP caching, visible attribution and
a valid origin Referer. There is no bulk tile download or offline tile cache.
