## Faster discovery and more responsive reads

SkillBridge can load a known skill while a catalog scan is running. Windows checks large catalogs in up to four groups at a time. Each scan still reads the current files and applies the same access rules.

- Listing and search share a single scan slot per server. Cancelling a scan releases that slot once its workers finish.
- Simple manifests can use PyYAML's accelerated safe loader when available. Other manifests follow the existing parsing path.
- All five read-only tools keep their existing schemas. Clients making concurrent requests should match replies by request ID.

In the local Windows benchmark with 200 synthetic skills, the first compact listing took 189 ms, down from 584 ms before the catalog optimizations. Repeated searches took 139 ms, down from 217 ms. These timings exclude network latency and will vary by machine.

See the [benchmark results](https://github.com/Thanapat-Tae/skillbridge/blob/v0.6.0/docs/catalog-v0.6.0-phase-2.md) and [release candidate verification](https://github.com/Thanapat-Tae/skillbridge/blob/v0.6.0/docs/verification-v0.6.0rc1.md).
