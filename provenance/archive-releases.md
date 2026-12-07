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

```sh
git rev-parse 'refs/tags/research-archive-2026-12-07^{commit}'
artifact_path=LICENSE  # Replace with the file to verify.
git show "e556ddf0e0ee38a1872d922ef455eb2273aea751:$artifact_path" | sha256sum
```

## Document attribution

For each relevant match, record the version DOI, source commit and path, downstream package and version or commit and path, date observed, and hashes for both files. Preserve the original bytes and applicable notices. For changed files, record the diff and identify which portions match. Matching bytes establish file identity. Record license and attribution observations separately, with links to the relevant notices and package metadata.
