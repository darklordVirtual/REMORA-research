# Archived release provenance

Use the [project DOI](https://doi.org/10.5281/zenodo.24954853) for general references and the [version DOI](https://doi.org/10.5281/zenodo.24954854) when citing this source snapshot.

| Field | Value |
| --- | --- |
| Version DOI | [10.5281/zenodo.24954854](https://doi.org/10.5281/zenodo.24954854) |
| GitHub tag | [`research-archive-2026-12-07`](https://github.com/darklordVirtual/REMORA-research/releases/tag/research-archive-2026-12-07) |
| Source commit | [`e556ddf0e0ee38a1872d922ef455eb2273aea751`](https://github.com/darklordVirtual/REMORA-research/commit/e556ddf0e0ee38a1872d922ef455eb2273aea751) |
| License | BUSL-1.1 with the applicable Additional Research Grant. See the license and notices at the source commit for scope. |

## Verify a file

In a clone of this repository, resolve the published tag and compare the result to the full source commit above. Set `artifact_path` to a repository-relative file path, then compute the SHA-256 of the raw Git blob. Use the same algorithm on the extracted file from the Zenodo archive or third-party package. Hash the files directly, without normalizing line endings or reformatting them.

```bash
set -o pipefail
git rev-parse 'refs/tags/research-archive-2026-12-07^{commit}'
artifact_path=LICENSE  # Replace with the file to verify.
git show "e556ddf0e0ee38a1872d922ef455eb2273aea751:$artifact_path" | sha256sum
```

## Document attribution

For each relevant match, record the version DOI, source commit and path, downstream package and version or commit and path, date observed, and hashes for both files. Preserve the original bytes and applicable notices. For changed files, record the diff and identify which portions match. Matching bytes establish file identity. Record license and attribution observations separately, with links to the relevant notices and package metadata.

## Reference file digests

SHA-256 of the raw Git blobs at the source commit. This list covers the reference files below.

```text
b5de2d3a20e685cbd04f8053deaff1125095d0f7edf3e8211a2847d73c17d80a  LICENSE
ee024f3a9fd9425cf4562f4a937d59cfb4234ecfb6c2a7f5acacd2f4721ff253  NEGATIVE_RESULTS.md
17d821785c132bef88d2439ccc1d00682e309dbcc03fdea2815abe6865a6597d  artifacts/interop/index.json
bb1061ea908212b8f8a100d11dc1f93f8d52ceb607da8aba05adbbe35b9614b4  conformance/decision-to-effect-v1/EXECUTION-TRACE.md
756d313d2c70a932a802bb3ca4e6b2ca0fe586f315db9812a0ebc00c2978d690  conformance/decision-to-effect-v1/ONE-PAGE.md
4c027c9d2a010d379fb465563b544f61b178df6fe83c3b484780a84e953d23e2  conformance/decision-to-effect-v1/README.md
c3d997cc318a1b0b515bc79f69d41956859fceab5f785bd7517bd1319660a433  conformance/decision-to-effect-v1/adapter.py
e557e590d4afe9b53d0607e7188edd0c120d78f72a35ca9cac4c6d4d16a6dfa1  conformance/decision-to-effect-v1/adapter_remora.py
bf5980854cacbf5c68fce716899f685edef6156c1962abcd0814a8299ac86b4a  conformance/decision-to-effect-v1/adapter_skeleton.py
bdd5ac337be412556951cce5868676849c20e3cea16f75af2751bad3802977b5  conformance/decision-to-effect-v1/run-record.json
4f49db34e5a40df5f91c2e72d02f32eb9eb682422bab6ff4358226d01d4dd842  conformance/decision-to-effect-v1/run_conformance.py
f281a56de348444f94824c48b6eb19b9edfdeea093f8387927163b3a6b65ba2c  conformance/decision-to-effect-v1/vectors.json
```
