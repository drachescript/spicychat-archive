# Media backup before removal

The Archive uses a links-only policy. This workflow reads the existing
`media/` namespace in the `spicychat-archiv` R2 bucket, exports independent
ZIP parts with at most 500 MB of original payload each, checks each object's
ETag and exact length, reopens every ZIP and checks every member SHA-256,
then confirms the inventory did not change during export. No R2 mutations.
The manifest preserves exact R2 keys, sizes, ETags, content checksums and
part checksums. Original URLs and historical JSON records remain in R2.

Artifacts are retained for seven days. Download all parts and the manifest,
placing the inner ZIPs and checksum files together in a directory on Hetzner.
GitHub wraps artifact downloads in another ZIP. The artifacts follow repository
visibility/access rules; do not treat a public repository artifact as private.

With an authenticated GitHub CLI:
```sh
mkdir -p archive-media-backup
gh run download RUN_ID --repo drachescript/spicychat-archive --pattern 'archive-media-*' --dir archive-media-backup
gh run download RUN_ID --repo drachescript/spicychat-archive --name media-backup-manifest --dir archive-media-backup
cd archive-media-backup
find . -mindepth 2 -maxdepth 2 -name 'archive-media-*.zip' -exec mv -n {} . \\;
sha256sum -c SHA256SUMS
```

Alternatively download each artifact from the Actions run, unpack only the
outer ZIP, and put the inner ZIPs, manifest and SHA256SUMS in one directory.
All checksum checks must succeed. Do not delete media merely because export
started. Removal is a separate operation after verified offsite receipt;
it must be scoped to the exact media keys with current inventory comparison,
not any other R2 data. The original remote image URLs may expire.
