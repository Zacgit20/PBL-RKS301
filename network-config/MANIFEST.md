# Manifest Paket Network Config — Well-Architected SOC 1

Versi 1.5 (Revisi 4 - 28/28 Evidence Live, kanoniskasi line ending LF & sinkronisasi ulang seluruh hash paket) - 1 Januari 2027. Semua path relatif terhadap root paket network-config/. SHA-256 dihitung atas konten file dengan line ending LF (bentuk kanonik Git, dikunci lewat .gitattributes); verifikasi: git show HEAD:network-config/<berkas> | sha256sum.

| Berkas | SHA-256 |
| --- | --- |
| .gitattributes | 6c9165674f41556da120fe11c5583e48c322275b9d12490e1e391db93966d31d |
| README.md | f101acb41ee94a227ae1ce4196237509d720a45ad1fcd5cb26b22c9bc380fb38 |
| config/suricata/itcorner-local.rules | 4538a9795c1332a2a2a2dfaba122bb9cea71e425b0884f546886d723150c684c |
| docs/network/REFERENSI.md | b1c345250911e907ee954ad951e15fc821580c657784c395942a8c6325a8e2a2 |
| docs/network/firewall-rule-matrix.md | 86c2b6ce6b5ad082192a5eeb91cc68f2fae98d98683ac7685788a99cc5ce6d98 |
| docs/network/konfigurasi-edge-internal.md | c2240158f96a93c7239ce50390cb04bdab23e88bf82de79ecbcf6039614dabec |
| docs/network/rencana-ips-opnsense.md | 9747a17982981210cab6f17a702a84ad926e7a0f1822cfba28aa4e32a0333e70 |
| docs/network/spesifikasi-vm-32gb.md | e8664a806aa4b25a72d875f7e94b144146c6339988da4a9417dba85f8d1adfe7 |
| docs/network/suricata-dan-integrasi-soc.md | 336dd2178ff20b4a6b294e6f1b59022aa315a77507ae7f6e8ca7088018cf6fbb |
| docs/network/tabel-ip-vlsm.md | 5d863c24bd2bd72be96922513790a4c33b5869e49b967c7ba60612de20a6d9bc |
| docs/network/topologi-rpp.md | f49b3bce7c0f47d2167e9909d4b89ad9d200c8bff85c1c201b7b4c5d48acf498 |
| docs/network/topologi-soc-1.png | aa4ad4c924b4076673da5931d3b7958317b1f59fd53a636245fc2deccb756162 |
| evidence/network/README.md | c7490dc616f81ba3a358aaec82eaaaa1a352a57ea63a132ac092ef7ecdeea98b |
| evidence/network/fw_internal_ips_divert_alerts_blocked.png | eced98701c99dcf90f778754d98af1024b179c44b09d6f9399cf152cdc17a937 |
| evidence/network/hasil-uji.md | 623e95d37f4c7a7607a0ee293e653cbf8b5b7433a4cecd372448be890372aeb3 |
| evidence/network/uji-host-iptables-vlan30.md | e793ebe06025a97e41957a16d2ccf6f34435527ff73575537dc2fa1d328afff0 |
| evidence/network/uji-kapasitas-32gb.md | 87bd3fc591caad4193862790337837697831365bfce6e0ef59f0ed3f6bb7c074 |
| evidence/network/validasi-paket.md | 1cb0a4a4ea75238f446fd79418e94b6197830409cb9b649fbd60dfe57e6519cf |
| scripts/build_suricata_fixtures.py | 791e53c330390c353556d632953cfe56dee6608eaaa2f1d96e73f2037f479f86 |
| scripts/verify_suricata_alerts.py | c4b6ddd1ea392d11cdb044ac99062a6340514e6ff67a42c115fc8a413fe4e5ab |
| tests/suricata/README.md | aeb67504efd9ccf916f0f16391ffa92270e4a54bbe09262ebd7ab3b936e386c5 |
| tests/suricata/classification.config | 43e324ddd65c7cb93c11523aa8cd6840beffed86278adc168792d1fc47dffc06 |
| tests/suricata/expected.json | 93f17da559ec6082a01425042fb2b1c8b2cc4617c20f353a89e37f40cdffa9aa |
| tests/suricata/negative.pcap | 075e4347ef87182f77616b58e9068f747e28c82160bc23bec3781c267be51ef2 |
| tests/suricata/offline-test.yaml | b0795b4e58bcee3dcfebfd2ba3d1040cdca207132a3475839e597a4a026e129b |
| tests/suricata/positive.pcap | 7294e49102baa9bd45459627f06d09b070dbc4302024be89c5b235a7cfda6419 |
